from database import check_subscription, get_remaining_quota
import config

async def start(update, context):
    chat_id = update.message.chat_id
    if check_subscription(chat_id):
        status = "💎 اشتراک ویژه فعال است"
    else:
        remaining = get_remaining_quota(chat_id, config.FREE_LIMIT)
        status = f"🆓 رایگان - سهمیه باقی‌مانده: {remaining} از {config.FREE_LIMIT}"
    text = (
        f"سلام! 👋 به **فایل‌یار** خوش آمدید.\n\n"
        f"وضعیت: {status}\n\n"
        "لطفاً عکس یا فایل خود را ارسال کنید."
    )
    await update.message.reply_text(text, parse_mode="Markdown")
