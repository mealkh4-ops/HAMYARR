import pytesseract
from PIL import Image
import translators as ts

def extract_text(image_path, lang="fas+eng"):
    img = Image.open(image_path)
    try:
        return pytesseract.image_to_string(img, lang=lang)
    except Exception as e:
        return f"⚠️ OCR خطا: {str(e)[:80]}"

def translate_text(text, target="fa"):
    """ترجمه با چند سرویس پشتیبان (مثل فایل قدیمی)"""
    services = ["google", "bing", "alibaba", "baidu", "youdao"]
    for service in services:
        try:
            result = ts.translate_text(
                text,
                translator=service,
                from_language="auto",
                to_language=target,
            )
            if result and result.strip():
                return result
        except Exception as e:
            print(f"[TRANSLATE {service} FAILED] {str(e)[:80]}", flush=True)
            continue
    return "⚠️ ترجمه در دسترس نیست. لطفاً بعداً امتحان کنید."