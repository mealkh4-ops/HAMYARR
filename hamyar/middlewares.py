from database import get_user, save_user, check_subscription, get_remaining_quota
import config

async def user_middleware(update, context):
    if not update.message:
        return True
    chat = update.message.chat
    save_user(chat.id, getattr(chat, "first_name", "") or "", getattr(chat, "username", "") or "")
    user = get_user(chat.id)
    if user and user[3] == 1:
        await update.message.reply_text("⛔ شما از ربات مسدود شده‌اید.")
        return False
    return True

def can_use_feature(chat_id):
    if check_subscription(chat_id):
        return True, "unlimited"
    remaining = get_remaining_quota(chat_id, config.FREE_LIMIT)
    if remaining > 0:
        return True, remaining
    return False, 0
