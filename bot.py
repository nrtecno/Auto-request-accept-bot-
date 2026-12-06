import os
import re
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatAdministratorRights
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes
)
from database import (
    init_db, add_user, get_all_users, add_managed_chat, get_managed_chats,
    remove_managed_chat, toggle_link_block, is_link_block_enabled,
    add_promotion, get_promotions, set_setting, get_setting
)

# === CONFIG ===
BOT_TOKEN = os.environ.get("BOT_TOKEN")
OWNER_ID = int(os.environ.get("OWNER_ID", "0"))  # Aapka Telegram user ID
NR_HACKZ_LINK = "https://t.me/nr_hackz"
PROMO_USERNAME = "nrgkd2"
PROMO_TEXT = "promot my channel"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ==================== USER SIDE ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    add_user(user.id, user.username, user.first_name)

    # Owner ko alag menu
    if user.id == OWNER_ID:
        await owner_menu(update, context)
        return

    keyboard = [
        [InlineKeyboardButton("➕ Add to group or channel", callback_data="add_to_chat")],
        [InlineKeyboardButton("📢 Promotion", url=f"https://t.me/{PROMO_USERNAME}?text={PROMO_TEXT.replace(' ', '%20')}")],
        [InlineKeyboardButton("🔗 Links Block", callback_data="links_block_menu")],
    ]
    await update.message.reply_text(
        "Welcome! Choose an option:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def add_to_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Button 1: Add to group or channel"""
    query = update.callback_query
    await query.answer()

    # Bot ko admin banane ke liye default rights set karein
    rights = ChatAdministratorRights(
        is_anonymous=False,
        can_manage_chat=True,
        can_delete_messages=True,
        can_manage_video_chats=True,
        can_restrict_members=True,
        can_promote_members=False,  # Admin promotion nahi
        can_change_info=True,
        can_invite_users=True,
        can_pin_messages=True,
    )
    await context.bot.set_my_default_administrator_rights(rights=rights)

    # User ko link bhejein jisse wo bot ko apne group/channel me add kar sake
    bot_username = context.bot.username
    add_url = f"https://t.me/{bot_username}?startgroup=true&admin=true"
    await query.edit_message_text(
        "Bot ko apne group ya channel me add karne ke liye niche diye gaye link par click karein:\n"
        f"👉 {add_url}",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("Add Bot to Group/Channel", url=add_url)]
        ])
    )

async def links_block_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Button 3: Links Block - ON/OFF menu"""
    query = update.callback_query
    await query.answer()
    # Yahan user ke groups ki list dikhani hai jisme bot admin hai
    # (Simplification: sirf un groups ke liye jo user ne add kiye hain)
    chats = get_managed_chats()
    if not chats:
        await query.edit_message_text("Aapne abhi tak koi group/channel add nahi kiya hai.")
        return

    keyboard = []
    for chat in chats:
        status = "🟢 ON" if chat["link_block_enabled"] else "🔴 OFF"
        keyboard.append([
            InlineKeyboardButton(
                f"{chat['title']} [{status}]",
                callback_data=f"toggle_link_{chat['chat_id']}"
            )
        ])
    await query.edit_message_text(
        "Apne group/channel ke liye Links Block ON/OFF karein:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def toggle_link_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = int(query.data.split("_")[-1])
    current = is_link_block_enabled(chat_id)
    toggle_link_block(chat_id, not current)
    new_status = "ON" if not current else "OFF"
    await query.edit_message_text(f"Links Block ab **{new_status}** hai.", parse_mode="Markdown")

# ==================== AUTO REQUEST ACCEPT ====================

async def handle_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Join requests ko automatically accept karein"""
    request = update.chat_join_request
    if request:
        try:
            await context.bot.approve_chat_join_request(
                chat_id=request.chat.id,
                user_id=request.from_user.id
            )
            logger.info(f"Accepted join request from {request.from_user.id} in {request.chat.id}")
        except Exception as e:
            logger.error(f"Join request approve error: {e}")

# ==================== LINK DELETION (ANTI-LINK) ====================

URL_PATTERN = re.compile(
    r'(https?://\S+|t\.me/\S+|www\.\S+)', re.IGNORECASE
)

async def delete_links(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Group me bheje gaye links ko delete karein (agar ON hai)"""
    message = update.effective_message
    if not message or not message.text:
        return

    chat_id = message.chat_id
    if not is_link_block_enabled(chat_id):
        return

    # Check if sender is group owner or admin (owner links bhej sakta hai)
    try:
        member = await context.bot.get_chat_member(chat_id, message.from_user.id)
        if member.status in ["creator", "administrator"]:
            return  # Admin/owner ko allow karein
    except Exception:
        pass

    if URL_PATTERN.search(message.text):
        try:
            await message.delete()
            await message.reply_text("🚫 Links are not allowed in this group.")
        except Exception as e:
            logger.error(f"Delete link error: {e}")

# ==================== AUTO BUTTON ON CHANNEL POSTS ====================

async def add_button_to_channel_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Channel/Group me post ke niche 'More Useful Channels' button add karein"""
    post = update.channel_post or update.effective_message
    if not post:
        return

    keyboard = [
        [InlineKeyboardButton("📢 More Useful Channels", callback_data="show_more_channels")]
    ]
    try:
        await post.reply_text(
            "👇 More Useful Channels",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    except Exception as e:
        logger.error(f"Button add error: {e}")

async def show_more_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """'More Useful Channels' button click par list dikhayein"""
    query = update.callback_query
    await query.answer()

    keyboard = []
    # Sabse upar NR Hackz
    keyboard.append([InlineKeyboardButton("🔓 @nr_hackz - Hacking & Cyber", url=NR_HACKZ_LINK)])

    # Admin dwara add kiye gaye promotions
    promos = get_promotions()
    for p in promos:
        label = f"📢 {p['chat_username']} - {p['description']}"
        url = p['chat_link'] or f"https://t.me/{p['chat_username'].lstrip('@')}"
        keyboard.append([InlineKeyboardButton(label, url=url)])

    # Bot jahan admin hai (managed chats)
    for chat in get_managed_chats():
        try:
            link = await context.bot.export_chat_invite_link(chat["chat_id"])
            keyboard.append([InlineKeyboardButton(f"👥 {chat['title']}", url=link)])
        except Exception:
            pass

    await query.edit_message_text(
        "📋 **More Useful Channels & Groups:**",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# ==================== OWNER SIDE ====================

async def owner_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Owner ke liye admin panel"""
    keyboard = [
        [InlineKeyboardButton("1️⃣ Advertisement", callback_data="admin_ad")],
        [InlineKeyboardButton("2️⃣ Channels / Groups", callback_data="admin_channels")],
        [InlineKeyboardButton("3️⃣ Broadcast", callback_data="admin_broadcast")],
    ]
    text = "Welcome Boss 👋\nChoose an option:"
    if update.callback_query:
        await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

async def admin_ad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Advertisement: channel link/username + description"""
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "Kripya channel/group ka link ya username bhejein (e.g., @mychannel ya https://t.me/mychannel):"
    )
    context.user_data["admin_step"] = "ad_link"

async def admin_ad_link_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("admin_step") != "ad_link":
        return
    context.user_data["ad_link"] = update.message.text.strip()
    context.user_data["admin_step"] = "ad_desc"
    await update.message.reply_text("Ab is channel/group ka description bhejein:")

async def admin_ad_desc_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("admin_step") != "ad_desc":
        return
    desc = update.message.text.strip()
    link = context.user_data.pop("ad_link", "")
    username = link if link.startswith("@") else f"@{link.split('/')[-1]}"
    add_promotion(username, link, desc)
    context.user_data.pop("admin_step", None)
    await update.message.reply_text("✅ Channel/Group list me add ho gaya!")

async def admin_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Channels/Groups list with Remove button"""
    query = update.callback_query
    await query.answer()
    chats = get_managed_chats()
    if not chats:
        await query.edit_message_text("Abhi koi channel/group nahi hai jisme bot admin hai.")
        return

    keyboard = []
    for chat in chats:
        keyboard.append([
            InlineKeyboardButton(
                f"❌ Remove: {chat['title']}",
                callback_data=f"remove_chat_{chat['chat_id']}"
            )
        ])
    await query.edit_message_text(
        "Admin channels/groups (Remove button se hatayein):",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def remove_chat_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = int(query.data.split("_")[-1])
    try:
        await context.bot.leave_chat(chat_id)
    except Exception:
        pass
    remove_managed_chat(chat_id)
    await query.edit_message_text("✅ Channel/Group remove kar diya gaya aur bot ne leave kar diya.")

async def admin_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Broadcast ON/OFF menu"""
    query = update.callback_query
    await query.answer()
    status = get_setting("broadcast_on")
    keyboard = [
        [InlineKeyboardButton("🟢 ON", callback_data="broadcast_on")],
        [InlineKeyboardButton("🔴 OFF", callback_data="broadcast_off")],
    ]
    await query.edit_message_text(
        f"Broadcast status: {'ON' if status == '1' else 'OFF'}\nChoose:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def broadcast_on(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    set_setting("broadcast_on", "1")
    context.user_data["broadcast_mode"] = True
    await query.edit_message_text("Broadcast ON. Ab jo message bhejenge wo sabhi users ko jayega. /cancel se band karein.")

async def broadcast_off(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    set_setting("broadcast_on", "0")
    context.user_data.pop("broadcast_mode", None)
    await query.edit_message_text("Broadcast OFF kar diya gaya.")

async def handle_broadcast_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Broadcast message ko sabhi users ko bhejein"""
    if not context.user_data.get("broadcast_mode"):
        return
    if get_setting("broadcast_on") != "1":
        return

    users = get_all_users()
    success = 0
    for u in users:
        try:
            await context.bot.copy_message(
                chat_id=u["user_id"],
                from_chat_id=update.message.chat_id,
                message_id=update.message.message_id
            )
            success += 1
        except Exception:
            pass
    await update.message.reply_text(f"✅ Broadcast complete. Sent to {success}/{len(users)} users.")
    # Broadcast mode off rakhein (optional)
    context.user_data.pop("broadcast_mode", None)

# ==================== MAIN ====================

def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()

    # --- User Handlers ---
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(add_to_chat, pattern="^add_to_chat$"))
    app.add_handler(CallbackQueryHandler(links_block_menu, pattern="^links_block_menu$"))
    app.add_handler(CallbackQueryHandler(toggle_link_handler, pattern="^toggle_link_"))

    # --- Auto Join Request Handler ---
    app.add_handler(MessageHandler(filters.StatusUpdate.CHAT_JOIN_REQUEST, handle_join_request))

    # --- Link Deletion Handler (Group Messages) ---
    app.add_handler(MessageHandler(filters.TEXT & filters.ChatType.GROUPS, delete_links))

    # --- Channel Post Button Handler ---
    app.add_handler(MessageHandler(filters.ChatType.CHANNEL, add_button_to_channel_post))
    app.add_handler(CallbackQueryHandler(show_more_channels, pattern="^show_more_channels$"))

    # --- Owner Handlers ---
    app.add_handler(CallbackQueryHandler(admin_ad, pattern="^admin_ad$"))
    app.add_handler(CallbackQueryHandler(admin_channels, pattern="^admin_channels$"))
    app.add_handler(CallbackQueryHandler(admin_broadcast, pattern="^admin_broadcast$"))
    app.add_handler(CallbackQueryHandler(remove_chat_handler, pattern="^remove_chat_"))
    app.add_handler(CallbackQueryHandler(broadcast_on, pattern="^broadcast_on$"))
    app.add_handler(CallbackQueryHandler(broadcast_off, pattern="^broadcast_off$"))

    # Owner advertisement steps
    app.add_handler(MessageHandler(
        filters.TEXT & filters.User(OWNER_ID),
        admin_ad_link_received
    ), group=1)
    app.add_handler(MessageHandler(
        filters.TEXT & filters.User(OWNER_ID),
        admin_ad_desc_received
    ), group=2)

    # Owner broadcast message handler
    app.add_handler(MessageHandler(
        filters.ALL & filters.User(OWNER_ID),
        handle_broadcast_message
    ), group=3)

    # Jab bot ko kisi group/channel me add kiya jaye
    async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
        result = update.my_chat_member
        if result and result.new_chat_member.status in ["administrator", "member"]:
            chat = result.chat
            add_managed_chat(chat.id, chat.title or "Untitled", chat.type, update.effective_user.id)

    app.add_handler(MessageHandler(filters.StatusUpdate.MY_CHAT_MEMBER, on_my_chat_member))

    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
