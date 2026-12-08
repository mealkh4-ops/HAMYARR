import os
import zipfile
from pypdf import PdfWriter, PdfReader
from pdf2image import convert_from_path
import config

def merge_pdfs(pdf_paths, output_path):
    writer = PdfWriter()
    for path in pdf_paths:
        reader = PdfReader(path)
        for page in reader.pages:
            writer.add_page(page)
    with open(output_path, "wb") as f:
        writer.write(f)
    return output_path

def pdf_to_images(pdf_path, output_dir):
    """تبدیل PDF به عکس با محدودیت ۳۰ صفحه"""
    reader = PdfReader(pdf_path)
    total_pages = len(reader.pages)
    if total_pages > config.MAX_PDF_PAGES:
        raise ValueError(f"تعداد صفحات ({total_pages}) از حد مجاز ({config.MAX_PDF_PAGES}) بیشتر است.")
    images = convert_from_path(pdf_path, dpi=150)
    paths = []
    for i, img in enumerate(images):
        path = os.path.join(output_dir, f"page_{i+1}.jpg")
        img.save(path, "JPEG")
        paths.append(path)
    return paths

def images_to_zip(image_paths, zip_path):
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for p in image_paths:
            zf.write(p, arcname=os.path.basename(p))
    return zip_path