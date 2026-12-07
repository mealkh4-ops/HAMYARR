import os
import tempfile
from services.image_tools import compress_image, generate_qr
from middlewares import can_use_feature
from database import consume_quota

async def handle_photo(update, context):
    chat_id = update.message.chat_id
    allowed, remaining = can_use_feature(chat_id)
    if not allowed:
        await update.message.reply_text("⛔ سهمیه رایگان شما تمام شده است.")
        return
    photo = update.message.photo[-1]
    file = await context.bot.get_file(photo.file_id)
    with tempfile.TemporaryDirectory() as tmpdir:
        input_path = os.path.join(tmpdir, "input.jpg")
        await file.download_to_drive(input_path)
        output_path = os.path.join(tmpdir, "compressed.jpg")
        compress_image(input_path, output_path, quality=50)
        with open(output_path, "rb") as f:
            await update.message.reply_photo(f, caption="✅ عکس فشرده شد.")
        consume_quota(chat_id)
        if isinstance(remaining, int):
            await update.message.reply_text(f"🔋 سهمیه باقی‌مانده: {remaining - 1}")

async def handle_text(update, context):
    text = update.message.text.strip()
    if text == "قیمت":
        await update.message.reply_text("💰 قیمت‌ها: (منطق قبلی را اینجا قرار دهید)")
    elif text.startswith("http"):
        await update.message.reply_text("🔗 لینک دریافت شد.")
    else:
        await update.message.reply_text("لطفاً عکس بفرستید یا از منو استفاده کنید.")
