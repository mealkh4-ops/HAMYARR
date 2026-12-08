import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
FREE_LIMIT = int(os.getenv("FREE_LIMIT", "5"))

CARD_NUMBER = os.getenv("CARD_NUMBER", "6219-8614-3913-5897")
CARD_HOLDER = os.getenv("CARD_HOLDER", "نام صاحب کارت")
SUBSCRIPTION_PRICE = int(os.getenv("SUBSCRIPTION_PRICE", "99000"))
SUBSCRIPTION_DAYS = 30

REFERRAL_BONUS = int(os.getenv("REFERRAL_BONUS", "50000"))
MIN_WITHDRAW = int(os.getenv("MIN_WITHDRAW", "100000"))

SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "@support")

# محدودیت PDF به عکس
MAX_PDF_PAGES = 30

# تاریخ‌های شمارش معکوس (شمسی)
KONKUR_DATE = os.getenv("KONKUR_DATE", "1404-01-15")
TIZHOOSHAN_DATE = os.getenv("TIZHOOSHAN_DATE", "1404-02-10")