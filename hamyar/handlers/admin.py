from database import get_all_users, activate_subscription, block_user
import config

async def admin_command(update, context):
    if update.message.chat_id != config.ADMIN_ID:
        return
    txt = update.message.text.strip()
    if txt == "/users":
        rows = get_all_users()
        report = "👥 کاربران:\n"
        for r in rows[:30]:
            report += f"{r[0]} | {r[1]} | {'🚫' if r[3] else '✅'}\n"
        await update.message.reply_text(report or "خالی")
    elif txt.startswith("/activate "):
        try:
            target = int(txt.split()[1])
            activate_subscription(target, "monthly", 30)
            await update.message.reply_text(f"✅ اشتراک برای {target} فعال شد.")
        except Exception:
            await update.message.reply_text("فرمت: /activate 123456789")
    elif txt.startswith("/block "):
        try:
            block_user(int(txt.split()[1]))
            await update.message.reply_text("کاربر مسدود شد.")
        except Exception:
            await update.message.reply_text("فرمت: /block 123456789")
