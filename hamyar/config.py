import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
FREE_LIMIT = int(os.getenv("FREE_LIMIT", "5"))

# پرداخت
CARD_NUMBER = os.getenv("CARD_NUMBER", "0000-0000-0000-0000")
CARD_HOLDER = os.getenv("CARD_HOLDER", "نام صاحب کارت")
SUBSCRIPTION_PRICE = int(os.getenv("SUBSCRIPTION_PRICE", "99000"))  # تومان
SUBSCRIPTION_DAYS = 30

# دعوت
REFERRAL_BONUS = int(os.getenv("REFERRAL_BONUS", "50000"))  # تومان
MIN_WITHDRAW = int(os.getenv("MIN_WITHDRAW", "100000"))

# پشتیبانی
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "@Akh_133")