import pytesseract
from PIL import Image
from deep_translator import GoogleTranslator

def extract_text(image_path, lang="fas+eng"):
    img = Image.open(image_path)
    return pytesseract.image_to_string(img, lang=lang)

def translate_text(text, target="fa"):
    try:
        return GoogleTranslator(source="auto", target=target).translate(text)
    except Exception as e:
        return f"⚠️ ترجمه در دسترس نیست: {e}" 