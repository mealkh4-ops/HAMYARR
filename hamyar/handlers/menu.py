import os
import tempfile
from services.image_tools import compress_image, generate_qr, images_to_pdf
from services.pdf_tools import merge_pdfs, pdf_to_images
from services.ocr_tool import extract_text, translate_text
from database import (
    check_subscription, get_remaining_quota, consume_quota,
    set_state, get_state, clear_state,
)
import config

def can_use(chat_id):
    if check_subscription(chat_id):
        return True, "unlimited"
    remaining = get_remaining_quota(chat_id, config.FREE_LIMIT)
    return (remaining > 0), remaining

def menu_text():
    return (
        "📎 منوی فایل‌یار:\n\n"
        "/img2pdf — تبدیل چند عکس به PDF\n"
        "/pdf2img — تبدیل PDF به عکس\n"
        "/mergepdf — ادغام چند PDF\n"
        "/compress — فشرده‌سازی عکس\n"
        "/qr — ساخت QR\n"
        "برای لغو: /cancel"
    )

def handle_command(chat_id, msg_id, txt, send, send_photo, send_document):
    if txt == "/menu":
        send(chat_id, menu_text(), msg_id); return True
    if txt == "/cancel":
        clear_state(chat_id); send(chat_id, "لغو شد.", msg_id); return True
    if txt == "/img2pdf":
        allowed, _ = can_use(chat_id)
        if not allowed: send(chat_id, "⛔ محدودیت.", msg_id); return True
        set_state(chat_id, "img2pdf", [])
        send(chat_id, "🖼 عکس‌ها را بفرستید. /done برای ساخت PDF.", msg_id); return True
    if txt == "/mergepdf":
        allowed, _ = can_use(chat_id)
        if not allowed: send(chat_id, "⛔ محدودیت.", msg_id); return True
        set_state(chat_id, "mergepdf", [])
        send(chat_id, "📄 PDFها را بفرستید. /done برای ادغام.", msg_id); return True
    if txt == "/pdf2img":
        allowed, _ = can_use(chat_id)
        if not allowed: send(chat_id, "⛔ محدودیت.", msg_id); return True
        set_state(chat_id, "pdf2img_wait", [])
        send(chat_id, "📄 یک PDF بفرستید.", msg_id); return True
    if txt == "/compress":
        allowed, _ = can_use(chat_id)
        if not allowed: send(chat_id, "⛔ محدودیت.", msg_id); return True
        set_state(chat_id, "compress_wait", [])
        send(chat_id, "🖼 یک عکس بفرستید.", msg_id); return True
    if txt == "/qr":
        allowed, _ = can_use(chat_id)
        if not allowed: send(chat_id, "⛔ محدودیت.", msg_id); return True
        set_state(chat_id, "qr_wait", [])
        send(chat_id, "🔗 لینک یا متن را بفرستید.", msg_id); return True
    if txt == "/done":
        action, payload = get_state(chat_id)
        if action == "img2pdf" and payload:
            return _finish_img2pdf(chat_id, msg_id, payload, send, send_document)
        if action == "mergepdf" and payload:
            return _finish_mergepdf(chat_id, msg_id, payload, send, send_document)
        send(chat_id, "چیزی برای پردازش نیست.", msg_id); return True
    return False

def _finish_img2pdf(chat_id, msg_id, payload, send, send_document):
    with tempfile.TemporaryDirectory() as tmpdir:
        out = os.path.join(tmpdir, "output.pdf")
        try:
            images_to_pdf(payload, out)
            send_document(chat_id, out, caption=f"✅ PDF از {len(payload)} عکس.", reply_to=msg_id)
            if not check_subscription(chat_id): consume_quota(chat_id)
        except Exception as e:
            send(chat_id, f"⚠️ خطا: {str(e)[:80]}", msg_id)
    for p in payload:
        try: os.remove(p)
        except: pass
    clear_state(chat_id); return True

def _finish_mergepdf(chat_id, msg_id, payload, send, send_document):
    with tempfile.TemporaryDirectory() as tmpdir:
        out = os.path.join(tmpdir, "merged.pdf")
        try:
            merge_pdfs(payload, out)
            send_document(chat_id, out, caption=f"✅ {len(payload)} فایل ادغام شد.", reply_to=msg_id)
            if not check_subscription(chat_id): consume_quota(chat_id)
        except Exception as e:
            send(chat_id, f"⚠️ خطا: {str(e)[:80]}", msg_id)
    for p in payload:
        try: os.remove(p)
        except: pass
    clear_state(chat_id); return True

def handle_photo(chat_id, msg_id, photos, send, send_photo, send_document, download_file):
    action, payload = get_state(chat_id)
    if action == "img2pdf":
        file_id = photos[-1]["file_id"]
        tmp = os.path.join(tempfile.gettempdir(), f"img_{chat_id}_{len(payload)}.jpg")
        if download_file(file_id, tmp):
            payload.append(tmp)
            set_state(chat_id, "img2pdf", payload)
            send(chat_id, f"📥 عکس {len(payload)} ذخیره شد. /done برای ساخت PDF.", msg_id)
        else:
            send(chat_id, "⚠️ خطا در دریافت عکس.", msg_id)
        return
    if action == "compress_wait":
        file_id = photos[-1]["file_id"]
        with tempfile.TemporaryDirectory() as tmpdir:
            in_p = os.path.join(tmpdir, "in.jpg"); out_p = os.path.join(tmpdir, "out.jpg")
            if not download_file(file_id, in_p):
                send(chat_id, "⚠️ خطا در دریافت فایل.", msg_id); clear_state(chat_id); return
            try:
                compress_image(in_p, out_p, quality=50)
                send_photo(chat_id, out_p, caption="✅ عکس فشرده شد.", reply_to=msg_id)
                if not check_subscription(chat_id): consume_quota(chat_id)
            except Exception as e:
                send(chat_id, f"⚠️ خطا: {str(e)[:80]}", msg_id)
        clear_state(chat_id); return
    # ocr یا عکس به متن
    if action == "ocr_wait":
        file_id = photos[-1]["file_id"]
        with tempfile.TemporaryDirectory() as tmpdir:
            in_p = os.path.join(tmpdir, "in.jpg")
            if not download_file(file_id, in_p):
                send(chat_id, "⚠️ خطا در دریافت فایل.", msg_id); clear_state(chat_id); return
            try:
                text = extract_text(in_p)
                send(chat_id, f"📝 متن استخراج‌شده:\n\n{text[:3500]}", msg_id)
                if not check_subscription(chat_id): consume_quota(chat_id)
            except Exception as e:
                send(chat_id, f"⚠️ خطا: {str(e)[:80]}", msg_id)
        clear_state(chat_id); return
    send(chat_id, "برای کار با عکس، از منو استفاده کنید.", msg_id)

def handle_document(chat_id, msg_id, doc, send, send_document, download_file):
    action, payload = get_state(chat_id)
    mime = doc.get("mime_type", ""); file_id = doc["file_id"]
    if action == "mergepdf":
        if "pdf" not in mime:
            send(chat_id, "⚠️ فقط PDF بفرستید.", msg_id); return
        tmp = os.path.join(tempfile.gettempdir(), f"pdf_{chat_id}_{len(payload)}.pdf")
        if download_file(file_id, tmp):
            payload.append(tmp); set_state(chat_id, "mergepdf", payload)
            send(chat_id, f"📥 PDF {len(payload)} ذخیره شد. /done برای ادغام.", msg_id)
        else:
            send(chat_id, "⚠️ خطا در دریافت فایل.", msg_id)
        return
    if action == "pdf2img_wait":
        if "pdf" not in mime:
            send(chat_id, "⚠️ فقط PDF بفرستید.", msg_id); return
        with tempfile.TemporaryDirectory() as tmpdir:
            in_p = os.path.join(tmpdir, "in.pdf")
            if not download_file(file_id, in_p):
                send(chat_id, "⚠️ خطا در دریافت فایل.", msg_id); clear_state(chat_id); return
            try:
                images = pdf_to_images(in_p, tmpdir)
                for p in images[:10]:
                    send_document(chat_id, p, reply_to=msg_id)
                if not check_subscription(chat_id): consume_quota(chat_id)
            except Exception as e:
                send(chat_id, f"⚠️ خطا: {str(e)[:80]}", msg_id)
        clear_state(chat_id); return
    send(chat_id, "برای کار با فایل، از منو استفاده کنید.", msg_id)

def handle_text_qr(chat_id, msg_id, txt, send, send_photo):
    action, _ = get_state(chat_id)
    if action == "qr_wait":
        with tempfile.TemporaryDirectory() as tmpdir:
            out = os.path.join(tmpdir, "qr.png")
            try:
                generate_qr(txt, out)
                send_photo(chat_id, out, caption="✅ QR ساخته شد.", reply_to=msg_id)
                if not check_subscription(chat_id): consume_quota(chat_id)
            except Exception as e:
                send(chat_id, f"⚠️ خطا: {str(e)[:80]}", msg_id)
        clear_state(chat_id); return True
    return False

def handle_translate_text(chat_id, msg_id, txt, send):
    action, _ = get_state(chat_id)
    if action == "translate_wait":
        result = translate_text(txt, target="fa")
        send(chat_id, f"🌐 ترجمه:\n\n{result[:3500]}", msg_id)
        if not check_subscription(chat_id): consume_quota(chat_id)
        clear_state(chat_id); return True
    return False