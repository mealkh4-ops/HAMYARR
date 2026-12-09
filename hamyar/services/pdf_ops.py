from pypdf import PdfReader, PdfWriter

def parse_pages_spec(spec, total_pages):
    """
    رشته‌ای مثل "5-10,15,20-25" را به لیست ایندکس صفحات (0-based) تبدیل می‌کند.
    خروجی: لیستی از ایندکس‌های معتبر، مرتب و بدون تکرار.
    """
    pages = set()
    parts = [p.strip() for p in spec.replace("،", ",").split(",") if p.strip()]
    for part in parts:
        if "-" in part:
            try:
                a, b = part.split("-", 1)
                start = int(a.strip())
                end = int(b.strip())
            except ValueError:
                raise ValueError(f"بازه نامعتبر: {part}")
            if start < 1 or end < 1 or start > end:
                raise ValueError(f"بازه نامعتبر: {part}")
            for p in range(start, min(end, total_pages) + 1):
                pages.add(p - 1)
        else:
            try:
                p = int(part)
            except ValueError:
                raise ValueError(f"شماره نامعتبر: {part}")
            if p < 1 or p > total_pages:
                raise ValueError(f"صفحه {p} خارج از محدوده (1 تا {total_pages})")
            pages.add(p - 1)
    if not pages:
        raise ValueError("هیچ صفحه‌ای انتخاب نشد.")
    return sorted(pages)

def extract_pages(input_path, output_path, pages_spec):
    """
    صفحات مشخص‌شده را از PDF استخراج می‌کند. ساختار متنی حفظ می‌شود.
    """
    reader = PdfReader(input_path)
    total = len(reader.pages)
    indices = parse_pages_spec(pages_spec, total)
    writer = PdfWriter()
    for i in indices:
        writer.add_page(reader.pages[i])
    with open(output_path, "wb") as f:
        writer.write(f)
    return output_path, len(indices)

def merge_pdfs(input_paths, output_path):
    """
    چند PDF را به هم می‌چسباند. ساختار متنی هر صفحه حفظ می‌شود.
    """
    writer = PdfWriter()
    total = 0
    for path in input_paths:
        reader = PdfReader(path)
        for page in reader.pages:
            writer.add_page(page)
            total += 1
    with open(output_path, "wb") as f:
        writer.write(f)
    return output_path, total

def get_pdf_info(input_path):
    """تعداد صفحات و آیا متنی است یا اسکن‌شده (تقریبی)."""
    reader = PdfReader(input_path)
    total = len(reader.pages)
    # بررسی تقریبی متنی بودن: وجود متن در ۲ صفحه اول
    has_text = False
    for i in range(min(2, total)):
        try:
            if (reader.pages[i].extract_text() or "").strip():
                has_text = True
                break
        except Exception:
            pass
    return total, has_text
