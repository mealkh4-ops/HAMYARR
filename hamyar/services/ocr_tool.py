import pytesseract
from PIL import Image

def extract_text(image_path, lang="fas+eng"):
    img = Image.open(image_path)
    return pytesseract.image_to_string(img, lang=lang)
