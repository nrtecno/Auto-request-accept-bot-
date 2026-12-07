import os
import re
import time
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatAdministratorRights
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ChatJoinRequestHandler, ChatMemberHandler,
    filters, ContextTypes
)
from database import (
    init_db, add_user, get_all_users,
    add_managed_chat, get_managed_chats, remove_managed_chat,
    toggle_link_block, is_link_block_enabled,
    add_promotion, get_promotions,
    set_setting, get_setting
)

# ==================== CONFIG ====================
BOT_TOKEN = os.environ.get("BOT_TOKEN")
OWNER_ID = int(os.environ.get("OWNER_ID", "0"))
NR_HACKZ_LINK = "https://t.me/nr_hackz"
PROMO_USERNAME = "nrgkd2"
PROMO_TEXT = "promot my channel"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

URL_PATTERN = re.compile(r"(https?://\S+|t\.me/\S+|www\.\S+)", re.IGNORECASE)

_admin_cache = {}
CACHE_TTL = 60

async def is_chat_admin(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int) -> bool:
    key = (chat_id, user_id)
    if key in _admin_cache:
        status, ts = _admin_cache[key]
        if time.time() - ts < CACHE_TTL:
            return status
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        result = member.status in ["creator", "administrator"]
        _admin_cache[key] = (result, time.time())
        return result
    except Exception:
        return False

# ==================== RENDER KEEP-ALIVE SERVER ====================
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running successfully!")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

def run_health_check():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    logger.info(f"Health check server started on port {port}")
    server.serve_forever()

# ==================== USER SIDE ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    add_user(user.id, user.username, user.first_name)

    if user.id == OWNER_ID:
        await owner_menu(update, context)
        return

    keyboard = [
        [InlineKeyboardButton("➕ Add to Group/Channel", callback_data="add_to_chat")],
        [InlineKeyboardButton("📢 Promotion", callback_data="promotion_btn")],
        [InlineKeyboardButton("🔗 Links Block", callback_data="links_block_menu")],
    ]
    await update.message.reply_text(
        "👋 **Welcome!**\nSelect an option:",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )

async def add_to_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    try:
        rights = ChatAdministratorRights(
            is_anonymous=False,
            can_manage_chat=True,
            can_delete_messages=True,
            can_manage_video_chats=True,
            can_restrict_members=True,
            can_promote_members=False,
            can_change_info=True,
            can_invite_users=True,
            can_post_stories=True,
            can_edit_stories=True,
            can_delete_stories=True,
            can_pin_messages=True,
            can_post_messages=True,
            can_edit_messages=True,
        )
        await context.bot.set_my_default_administrator_rights(rights=rights)
    except Exception as e:
        logger.warning(f"set_my_default_administrator_rights failed: {e}")

    bot_username = context.bot.username
    group_url = f"https://t.me/{bot_username}?startgroup=true&admin=true"
    channel_url = f"https://t.me/{bot_username}?startchannel=true&admin=true"

    text = (
        "➕ **Add Bot as Admin**\n\n"
        "⚠️ Enable **ALL** permissions except 'Add new admins'."
    )
    keyboard = [
        [InlineKeyboardButton("Add to Group", url=group_url)],
        [InlineKeyboardButton("Add to Channel", url=channel_url)],
    ]
    await query.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

async def promotion_btn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        f"📢 **Promotion**\n\nMessage @{PROMO_USERNAME} with:\n`{PROMO_TEXT}`",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(f"💬 Message @{PROMO_USERNAME}", url=f"https://t.me/{PROMO_USERNAME}")]
        ]),
    )

async def links_block_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    chats = get_managed_chats()
    user_chats = [c for c in chats if c["added_by"] == user_id]

    if not user_chats:
        await query.edit_message_text("❌ No groups/channels added yet.")
        return

    keyboard = []
    for chat in user_chats:
        status = "🟢 ON" if chat["link_block_enabled"] else "🔴 OFF"
        keyboard.append([
            InlineKeyboardButton(
                f"{chat['title']} [{status}]",
                callback_data=f"toggle_link_{chat['chat_id']}",
            )
        ])
    keyboard.append([InlineKeyboardButton("🔙 Back", callback_data="back_to_menu")])
    await query.edit_message_text(
        "🔗 **Links Block Settings**\nSelect a chat:",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )

async def toggle_link_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = int(query.data.split("_")[-1])

    chats = {c["chat_id"]: c for c in get_managed_chats()}
    if chat_id not in chats:
        await query.answer("Chat not found.", show_alert=True)
        return
    if chats[chat_id]["added_by"] != update.effective_user.id:
        await query.answer("You cannot manage this chat.", show_alert=True)
        return

    current = is_link_block_enabled(chat_id)
    toggle_link_block(chat_id, not current)
    new_status = "ON 🟢" if not current else "OFF 🔴"
    await query.edit_message_text(f"Links Block is now **{new_status}**.", parse_mode="Markdown")

async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton("➕ Add to Group/Channel", callback_data="add_to_chat")],
        [InlineKeyboardButton("📢 Promotion", callback_data="promotion_btn")],
        [InlineKeyboardButton("🔗 Links Block", callback_data="links_block_menu")],
    ]
    await query.edit_message_text(
        "👋 **Welcome!**\nSelect an option:",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# ==================== AUTO JOIN REQUEST ACCEPT ====================

async def handle_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    req = update.chat_join_request
    if not req:
        return
    try:
        await context.bot.approve_chat_join_request(
            chat_id=req.chat.id, user_id=req.from_user.id
        )
    except Exception as e:
        logger.error(f"Join request approve error: {e}")

# ==================== LINK DELETION ====================

async def delete_links(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg or not msg.from_user:
        return

    chat_id = msg.chat_id
    if not is_link_block_enabled(chat_id):
        return

    if await is_chat_admin(context, chat_id, msg.from_user.id):
        return

    text = msg.text or msg.caption or ""
    if not text:
        return

    if URL_PATTERN.search(text):
        try:
            await msg.delete()
            try:
                warn = await msg.reply_text("🚫 Links are not allowed.")
                context.job_queue.run_once(
                    lambda c: c.bot.delete_message(chat_id, warn.message_id),
                    when=5,
                )
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Delete link error: {e}")

# ==================== ADD BUTTON FUNCTION ====================

async def add_button_to_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.channel_post or update.message
    if not msg:
        return

    if msg.from_user and msg.from_user.id == context.bot.id:
        return

    chat_type = update.effective_chat.type

    if chat_type in ("group", "supergroup"):
        if msg.from_user:
            if not await is_chat_admin(context, msg.chat_id, msg.from_user.id):
                return
        else:
            return

    keyboard = [[InlineKeyboardButton(
        "📢 More Useful Channels or Groups",
        callback_data="show_more_channels",
    )]]
    
    try:
        await context.bot.send_message(
            chat_id=msg.chat_id,
            text="Click here", 
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
    except Exception as e:
        logger.error(f"❌ Button post karne mein error: {e}")

# ==================== SHOW CHANNELS (2 COLUMN GRID) ====================

async def build_links_keyboard(context, show_all=False):
    """Helper function to build 2-column layout"""
    buttons = []
    
    # 1. Fixed Channel
    buttons.append(InlineKeyboardButton("🔓 @nr_hackz", url=NR_HACKZ_LINK))
    
    # 2. Promotions
    for p in get_promotions():
        uname = p["chat_username"].lstrip("@")
        url = p["chat_link"] or f"https://t.me/{uname}"
        buttons.append(InlineKeyboardButton(f"📢 {p['description']}", url=url))

    # 3. Managed Chats
    for chat in get_managed_chats():
        try:
            link = await context.bot.export_chat_invite_link(chat["chat_id"])
            buttons.append(InlineKeyboardButton(f"👥 {chat['title']}", url=link))
        except Exception:
            pass

    # Limit to 6 if not showing all (3 rows of 2)
    if not show_all and len(buttons) > 6:
        buttons = buttons[:6]

    # Make 2 columns
    keyboard = []
    for i in range(0, len(buttons), 2):
        row = buttons[i:i+2]
        keyboard.append(row)

    # Add 'All Links' button if there are more than 6 links and we are not showing all
    if not show_all and len(buttons) >= 6:
        keyboard.append([InlineKeyboardButton("🔗 All Links", callback_data="show_all_links")])
    
    return keyboard

async def show_more_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    keyboard = await build_links_keyboard(context, show_all=False)

    try:
        await query.edit_message_text(
            "📋 **More Useful Channels & Groups:**",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard),
            disable_web_page_preview=True,
        )
    except Exception:
        pass

async def show_all_links(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer("Loading all links...")

    keyboard = await build_links_keyboard(context, show_all=True)

    try:
        await query.edit_message_text(
            "📋 **All Useful Channels & Groups:**",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard),
            disable_web_page_preview=True,
        )
    except Exception:
        pass

# ==================== OWNER SIDE ====================

async def owner_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("1️⃣ Advertisement", callback_data="admin_ad")],
        [InlineKeyboardButton("2️⃣ Channels / Groups", callback_data="admin_channels")],
        [InlineKeyboardButton("3️⃣ Broadcast", callback_data="admin_broadcast")],
    ]
    text = "👑 **Welcome Boss**\nSelect an option:"
    if update.callback_query:
        await update.callback_query.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))

async def admin_ad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data["admin_step"] = "ad_link"
    await query.edit_message_text(
        "📢 **Advertisement**\n\nSend channel link or username:\n`@channel` or `https://t.me/channel`\n\n/cancel to abort.",
        parse_mode="Markdown",
    )

async def admin_ad_link_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["ad_link"] = update.message.text.strip()
    context.user_data["admin_step"] = "ad_desc"
    await update.message.reply_text("✅ Link received. Now send a short description:")

async def admin_ad_desc_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    desc = update.message.text.strip()
    link = context.user_data.pop("ad_link", "")
    context.user_data.pop("admin_step", None)

    if link.startswith("@"):
        username = link
        final_link = f"https://t.me/{link.lstrip('@')}"
    else:
        parts = link.rstrip("/").split("/")
        username = f"@{parts[-1]}" if parts else link
        final_link = link

    add_promotion(username, final_link, desc)
    await update.message.reply_text("✅ Successfully added to the list!")

async def admin_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chats = get_managed_chats()
    if not chats:
        await query.edit_message_text("❌ No groups/channels found where bot is admin.")
        return

    keyboard = []
    for chat in chats:
        keyboard.append([InlineKeyboardButton(
            f"❌ Remove: {chat['title']}",
            callback_data=f"remove_chat_{chat['chat_id']}",
        )])
    keyboard.append([InlineKeyboardButton("🔙 Back", callback_data="back_to_owner_menu")])
    await query.edit_message_text(
        "🗂 **Admin Channels/Groups**\n(Click Remove to make bot leave):",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )

async def remove_chat_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = int(query.data.split("_")[-1])
    try:
        await context.bot.leave_chat(chat_id)
    except Exception as e:
        logger.warning(f"Leave chat error: {e}")
    remove_managed_chat(chat_id)
    await query.edit_message_text("✅ Removed and left the chat.")

async def admin_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    status = get_setting("broadcast_on")
    current = "ON 🟢" if status == "1" else "OFF 🔴"
    keyboard = [
        [InlineKeyboardButton("🟢 ON", callback_data="broadcast_on")],
        [InlineKeyboardButton("🔴 OFF", callback_data="broadcast_off")],
        [InlineKeyboardButton("🔙 Back", callback_data="back_to_owner_menu")],
    ]
    await query.edit_message_text(
        f"📣 **Broadcast: {current}**\n\n"
        "ON: Next message goes to all users.\n"
        "OFF: Broadcast disabled.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )

async def broadcast_on(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    set_setting("broadcast_on", "1")
    await query.edit_message_text("✅ Broadcast is **ON**.\nSend your message now.\n\n/cancel to stop.", parse_mode="Markdown")

async def broadcast_off(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    set_setting("broadcast_on", "0")
    await query.edit_message_text("❌ Broadcast is **OFF**.")

async def back_to_owner_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await owner_menu(update, context)

async def handle_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if get_setting("broadcast_on") != "1":
        return
    msg = update.message
    if not msg:
        return

    users = get_all_users()
    success, fail = 0, 0
    for u in users:
        try:
            await context.bot.copy_message(
                chat_id=u["user_id"],
                from_chat_id=msg.chat_id,
                message_id=msg.message_id,
            )
            success += 1
        except Exception:
            fail += 1
    await msg.reply_text(f"📣 **Broadcast Complete**\n✅ Sent: {success}\n❌ Failed: {fail}", parse_mode="Markdown")

async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("❌ Cancelled.")

# ==================== MY_CHAT_MEMBER ====================

async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    result = update.my_chat_member
    if not result:
        return

    new_status = result.new_chat_member.status
    old_status = result.old_chat_member.status
    chat = result.chat
    adder_id = update.effective_user.id if update.effective_user else 0

    if new_status == "administrator" and old_status in ("member", "left", "kicked"):
        add_managed_chat(chat.id, chat.title or "Untitled", chat.type, adder_id)
        try:
            await context.bot.send_message(
                chat_id=chat.id,
                text=(
                    "✅ **Bot is now Admin!**\n\n"
                    "Features active:\n"
                    "• Auto-accept join requests\n"
                    "• Link auto-delete\n"
                    "• Useful Channels button"
                ),
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning(f"Welcome message failed: {e}")

    elif new_status in ("left", "kicked"):
        remove_managed_chat(chat.id)

# ==================== OWNER ROUTER ====================

async def owner_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    step = context.user_data.get("admin_step")
    if step == "ad_link":
        return await admin_ad_link_received(update, context)
    if step == "ad_desc":
        return await admin_ad_desc_received(update, context)

    if get_setting("broadcast_on") == "1":
        return await handle_broadcast(update, context)

# ==================== MAIN ====================

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is not set!")
    if OWNER_ID == 0:
        raise RuntimeError("OWNER_ID environment variable is not set!")

    threading.Thread(target=run_health_check, daemon=True).start()

    init_db()
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel_cmd))

    app.add_handler(CallbackQueryHandler(add_to_chat, pattern="^add_to_chat$"))
    app.add_handler(CallbackQueryHandler(promotion_btn, pattern="^promotion_btn$"))
    app.add_handler(CallbackQueryHandler(links_block_menu, pattern="^links_block_menu$"))
    app.add_handler(CallbackQueryHandler(toggle_link_handler, pattern="^toggle_link_"))
    app.add_handler(CallbackQueryHandler(show_more_channels, pattern="^show_more_channels$"))
    app.add_handler(CallbackQueryHandler(show_all_links, pattern="^show_all_links$"))
    app.add_handler(CallbackQueryHandler(back_to_menu, pattern="^back_to_menu$"))

    app.add_handler(CallbackQueryHandler(admin_ad, pattern="^admin_ad$"))
    app.add_handler(CallbackQueryHandler(admin_channels, pattern="^admin_channels$"))
    app.add_handler(CallbackQueryHandler(admin_broadcast, pattern="^admin_broadcast$"))
    app.add_handler(CallbackQueryHandler(remove_chat_handler, pattern="^remove_chat_"))
    app.add_handler(CallbackQueryHandler(broadcast_on, pattern="^broadcast_on$"))
    app.add_handler(CallbackQueryHandler(broadcast_off, pattern="^broadcast_off$"))
    app.add_handler(CallbackQueryHandler(back_to_owner_menu, pattern="^back_to_owner_menu$"))

    app.add_handler(ChatJoinRequestHandler(handle_join_request))
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))

    app.add_handler(MessageHandler(filters.ChatType.CHANNEL & ~filters.COMMAND, add_button_to_post))
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & ~filters.COMMAND, add_button_to_post))
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & (filters.TEXT | filters.CAPTION) & ~filters.COMMAND, delete_links))

    app.add_handler(MessageHandler(filters.User(OWNER_ID) & ~filters.COMMAND, owner_router))

    logger.info("🚀 Bot starting...")
    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
