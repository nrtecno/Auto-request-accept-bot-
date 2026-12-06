import os
import re
import time
import logging
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatAdministratorRights
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ChatJoinRequestHandler,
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

# Simple admin cache to reduce API calls
_admin_cache = {}
CACHE_TTL = 60  # seconds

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


# ==================== USER SIDE ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    add_user(user.id, user.username, user.first_name)

    if user.id == OWNER_ID:
        await owner_menu(update, context)
        return

    keyboard = [
        [InlineKeyboardButton("➕ Add to group or channel", callback_data="add_to_chat")],
        [InlineKeyboardButton("📢 Promotion", callback_data="promotion_btn")],
        [InlineKeyboardButton("🔗 Links Block", callback_data="links_block_menu")],
    ]
    await update.message.reply_text(
        "👋 Welcome! Choose an option:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def add_to_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add bot to a group or channel with admin rights."""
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
        "Bot ko apne group ya channel me **admin** bana kar add karein:\n\n"
        "⚠️ **Zaroori**: Bot ko admin banate waqt saari permissions enable karein, "
        "sirf 'Add new admins' chhod dein."
    )
    keyboard = [
        [InlineKeyboardButton("➕ Add to Group", url=group_url)],
        [InlineKeyboardButton("➕ Add to Channel", url=channel_url)],
    ]
    await query.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(keyboard))


async def promotion_btn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        f"📢 Promotion ke liye @{PROMO_USERNAME} ko message karein.\n\n"
        f"Message mein likhein: *{PROMO_TEXT}*",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(f"💬 Message @{PROMO_USERNAME}", url=f"https://t.me/{PROMO_USERNAME}")]
        ]),
    )


async def links_block_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """User's managed chats list with ON/OFF toggle."""
    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    chats = get_managed_chats()
    user_chats = [c for c in chats if c["added_by"] == user_id]

    if not user_chats:
        await query.edit_message_text("Aapne abhi tak koi group/channel add nahi kiya hai.")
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
        "Apne group/channel ke liye Links Block ON/OFF karein:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def toggle_link_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = int(query.data.split("_")[-1])

    # Verify ownership
    chats = {c["chat_id"]: c for c in get_managed_chats()}
    if chat_id not in chats:
        await query.answer("Chat not found", show_alert=True)
        return
    if chats[chat_id]["added_by"] != update.effective_user.id:
        await query.answer("Aap ye chat manage nahi kar sakte.", show_alert=True)
        return

    current = is_link_block_enabled(chat_id)
    toggle_link_block(chat_id, not current)
    new_status = "ON 🟢" if not current else "OFF 🔴"
    await query.edit_message_text(f"Links Block ab **{new_status}** hai.", parse_mode="Markdown")


async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton("➕ Add to group or channel", callback_data="add_to_chat")],
        [InlineKeyboardButton("📢 Promotion", callback_data="promotion_btn")],
        [InlineKeyboardButton("🔗 Links Block", callback_data="links_block_menu")],
    ]
    await query.edit_message_text(
        "👋 Main Menu:", reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ==================== AUTO JOIN REQUEST ACCEPT ====================

async def handle_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Auto-approve join requests when bot is admin."""
    req = update.chat_join_request
    if not req:
        return
    try:
        await context.bot.approve_chat_join_request(
            chat_id=req.chat.id, user_id=req.from_user.id
        )
        logger.info(f"Join request approved: user={req.from_user.id}, chat={req.chat.id}")
    except Exception as e:
        logger.error(f"Join request approve error: {e}")


# ==================== LINK DELETION ====================

async def delete_links(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Delete links sent by non-admins (when ON)."""
    msg = update.effective_message
    if not msg or not msg.from_user:
        return

    chat_id = msg.chat_id
    if not is_link_block_enabled(chat_id):
        return

    # Allow creator/admin/owner to send links
    if await is_chat_admin(context, chat_id, msg.from_user.id):
        return

    text = msg.text or msg.caption or ""
    if not text:
        return

    if URL_PATTERN.search(text):
        try:
            await msg.delete()
            try:
                warn = await msg.reply_text("🚫 Links are not allowed in this group.")
                context.job_queue.run_once(
                    lambda c: c.bot.delete_message(chat_id, warn.message_id),
                    when=10,
                    name=f"del_{chat_id}_{warn.message_id}",
                )
            except Exception:
                pass
        except Exception as e:
            logger.error(f"Delete link error: {e}")


# ==================== ADD "MORE USEFUL CHANNELS" BUTTON ====================

async def add_button_to_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add 'More Useful Channels' button to channel posts and admin group posts."""
    msg = update.channel_post or update.message
    if not msg:
        return

    chat_type = update.effective_chat.type

    # For groups, only trigger for admin/creator posts (to avoid spam)
    if chat_type in ("group", "supergroup"):
        if not msg.from_user:
            return
        if not await is_chat_admin(context, msg.chat_id, msg.from_user.id):
            return
        # Skip bot's own messages
        if msg.from_user.id == context.bot.id:
            return

    keyboard = [[InlineKeyboardButton(
        "📢 More Useful Channels",
        callback_data="show_more_channels",
    )]]
    try:
        await msg.reply_text(
            "👇 Tap to see more useful channels & groups:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
    except Exception as e:
        logger.error(f"Add button error: {e}")


async def show_more_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show the combined channels list."""
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("🔓 @nr_hackz — Hacking & Cyber", url=NR_HACKZ_LINK)]
    ]

    # Admin-added promotions
    for p in get_promotions():
        uname = p["chat_username"].lstrip("@")
        url = p["chat_link"] or f"https://t.me/{uname}"
        keyboard.append([InlineKeyboardButton(
            f"📢 {p['chat_username']} — {p['description']}", url=url
        )])

    # Managed chats (bot is admin here)
    for chat in get_managed_chats():
        try:
            if chat["chat_type"] == "channel":
                link = f"https://t.me/{chat['chat_id']}"
            else:
                link = await context.bot.export_chat_invite_link(chat["chat_id"])
            keyboard.append([InlineKeyboardButton(
                f"👥 {chat['title']}", url=link
            )])
        except Exception:
            pass

    try:
        await query.edit_message_text(
            "📋 **More Useful Channels & Groups:**",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(keyboard),
            disable_web_page_preview=True,
        )
    except Exception:
        # "Message is not modified" — ignore
        pass


# ==================== OWNER SIDE ====================

async def owner_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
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
    query = update.callback_query
    await query.answer()
    context.user_data["admin_step"] = "ad_link"
    await query.edit_message_text(
        "📢 Advertisement\n\n"
        "Channel/group ka link ya username bhejein:\n"
        "Examples: `@mychannel` ya `https://t.me/mychannel`\n\n"
        "Cancel karne ke liye /cancel bhejein.",
        parse_mode="Markdown",
    )


async def admin_ad_link_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["ad_link"] = update.message.text.strip()
    context.user_data["admin_step"] = "ad_desc"
    await update.message.reply_text("✅ Link mil gaya. Ab is channel/group ka description bhejein:")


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
    await update.message.reply_text("✅ Channel/Group list me add ho gaya!")


async def admin_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chats = get_managed_chats()
    if not chats:
        await query.edit_message_text("Abhi koi channel/group nahi hai jisme bot admin hai.")
        return

    keyboard = []
    for chat in chats:
        keyboard.append([InlineKeyboardButton(
            f"❌ Remove: {chat['title']}",
            callback_data=f"remove_chat_{chat['chat_id']}",
        )])
    keyboard.append([InlineKeyboardButton("🔙 Back", callback_data="back_to_owner_menu")])
    await query.edit_message_text(
        "Admin channels/groups (Remove button se bot leave ho jayega):",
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
    await query.edit_message_text("✅ Channel/Group list se remove kar diya aur bot ne leave kar diya.")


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
        f"📣 Broadcast Status: **{current}**\n\n"
        "ON: Aapka agla har message saare bot users ko chala jayega.\n"
        "OFF: Broadcast band ho jayega.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def broadcast_on(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    set_setting("broadcast_on", "1")
    await query.edit_message_text(
        "✅ Broadcast ON ho gaya.\n\nAb jo bhi message aap bhejenge, wo saare users ko chala jayega.\n"
        "Band karne ke liye Broadcast menu se OFF karein."
    )


async def broadcast_off(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    set_setting("broadcast_on", "0")
    await query.edit_message_text("❌ Broadcast OFF kar diya gaya.")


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
    await msg.reply_text(f"📣 Broadcast done!\n✅ Sent: {success}\n❌ Failed: {fail}")


async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("❌ Cancelled. Kuch pending nahi hai.")


# ==================== MY_CHAT_MEMBER (Bot added/removed) ====================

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
                    "✅ Bot admin ban gaya!\n\n"
                    "Ab ye features active hain:\n"
                    "• Auto join request accept\n"
                    "• Link auto-delete (agar ON ho)\n"
                    "• 'More Useful Channels' button on posts"
                ),
            )
        except Exception as e:
            logger.warning(f"Welcome message failed: {e}")

    elif new_status in ("left", "kicked"):
        remove_managed_chat(chat.id)


# ==================== OWNER ROUTER ====================

async def owner_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Route owner's plain messages based on current state."""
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

    init_db()
    app = Application.builder().token(BOT_TOKEN).build()

    # Commands (always first)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel_cmd))

    # User callbacks
    app.add_handler(CallbackQueryHandler(add_to_chat, pattern="^add_to_chat$"))
    app.add_handler(CallbackQueryHandler(promotion_btn, pattern="^promotion_btn$"))
    app.add_handler(CallbackQueryHandler(links_block_menu, pattern="^links_block_menu$"))
    app.add_handler(CallbackQueryHandler(toggle_link_handler, pattern="^toggle_link_"))
    app.add_handler(CallbackQueryHandler(show_more_channels, pattern="^show_more_channels$"))
    app.add_handler(CallbackQueryHandler(back_to_menu, pattern="^back_to_menu$"))

    # Owner callbacks
    app.add_handler(CallbackQueryHandler(admin_ad, pattern="^admin_ad$"))
    app.add_handler(CallbackQueryHandler(admin_channels, pattern="^admin_channels$"))
    app.add_handler(CallbackQueryHandler(admin_broadcast, pattern="^admin_broadcast$"))
    app.add_handler(CallbackQueryHandler(remove_chat_handler, pattern="^remove_chat_"))
    app.add_handler(CallbackQueryHandler(broadcast_on, pattern="^broadcast_on$"))
    app.add_handler(CallbackQueryHandler(broadcast_off, pattern="^broadcast_off$"))
    app.add_handler(CallbackQueryHandler(back_to_owner_menu, pattern="^back_to_owner_menu$"))

    # Status updates
    app.add_handler(ChatJoinRequestHandler(handle_join_request))
    app.add_handler(MessageHandler(filters.StatusUpdate.MY_CHAT_MEMBER, on_my_chat_member))

    # Channel posts → add button
    app.add_handler(MessageHandler(filters.ChatType.CHANNEL, add_button_to_post))

    # Group messages → link delete + add button (admins only)
    group_msg_filter = filters.ChatType.GROUPS & (filters.TEXT | filters.CAPTION) & ~filters.COMMAND
    app.add_handler(MessageHandler(group_msg_filter, delete_links))
    app.add_handler(MessageHandler(group_msg_filter, add_button_to_post))

    # Owner plain messages (last, filtered)
    app.add_handler(MessageHandler(filters.User(OWNER_ID) & ~filters.COMMAND, owner_router))

    logger.info("🚀 Bot starting...")
    app.run_polling(
        drop_pending_updates=True,
        allowed_updates=Update.ALL_TYPES,  # CRITICAL: join requests need this
    )


if __name__ == "__main__":
    main()
