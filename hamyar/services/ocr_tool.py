import logging
import os
import shutil

import pytesseract
from PIL import Image, ImageOps
import translators as ts

logger = logging.getLogger(__name__)

# On Render/Debian Tesseract is normally available in PATH.
_tesseract = shutil.which("tesseract")
if _tesseract:
    pytesseract.pytesseract.tesseract_cmd = _tesseract


def extract_text(image_path, lang="fas+eng"):
    """Extract Persian/English text from an image with useful diagnostics."""
    try:
        if not os.path.isfile(image_path):
            return "⚠️ فایل تصویر پیدا نشد."

        if not shutil.which("tesseract") and not os.path.isfile(
            pytesseract.pytesseract.tesseract_cmd
        ):
            logger.error("Tesseract executable was not found in PATH.")
            return "⚠️ موتور OCR روی سرور نصب نیست. تنظیمات Build در Render را بررسی کنید."

        with Image.open(image_path) as source:
            img = ImageOps.exif_transpose(source).convert("RGB")

        available = set(pytesseract.get_languages(config=""))
        requested = [item for item in lang.split("+") if item]
        missing = [item for item in requested if item not in available]
        if missing:
            logger.error("Tesseract language data missing: %s; available=%s",
                         missing, sorted(available))
            return ("⚠️ فایل زبان OCR نصب نیست: " + ", ".join(missing)
                    + ". در Render بسته‌های tesseract-ocr-fas و tesseract-ocr-eng را نصب کنید.")

        img = ImageOps.grayscale(img)
        text = pytesseract.image_to_string(
            img, lang=lang, config="--oem 3 --psm 6", timeout=45
        ).strip()

        if not text:
            return "⚠️ متنی در تصویر شناسایی نشد. لطفاً تصویر واضح‌تر و مستقیم‌تر بفرستید."
        return text

    except pytesseract.TesseractNotFoundError:
        logger.exception("Tesseract executable not found.")
        return "⚠️ موتور Tesseract در سرور پیدا نشد. Build پروژه در Render را بررسی کنید."
    except pytesseract.TesseractError as exc:
        logger.exception("Tesseract OCR failed.")
        return f"⚠️ خطای موتور OCR: {str(exc)[:250]}"
    except Exception as exc:
        logger.exception("Unexpected OCR error.")
        return f"⚠️ خطای پردازش تصویر: {str(exc)[:250]}"


def translate_text(text, target="fa"):
    if not text or not text.strip():
        return "⚠️ متن برای ترجمه خالی است."

    services = ["google", "bing", "alibaba", "baidu", "youdao"]
    for service in services:
        try:
            result = ts.translate_text(
                text, translator=service,
                from_language="auto", to_language=target,
            )
            if result and result.strip():
                return result
        except Exception:
            logger.exception("Translation service %s failed.", service)

    return "⚠️ ترجمه در دسترس نیست. لطفاً بعداً امتحان کنید."
