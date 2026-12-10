import os
import time
import threading
import tempfile
import traceback
import queue
import jdatetime
from datetime import datetime, timedelta
from flask import Flask
import requests

import config
from database import (
    init_db, save_user, get_user, update_user, block_user, approve_user, get_all_users,
    check_subscription, activate_subscription, get_subscription_expiry,
    get_remaining_quota, consume_quota,
    set_state, get_state, clear_state,
    add_payment, get_pending_payments, get_payment, set_payment_status,
    add_note, get_notes, get_note, delete_note, rename_note,
    add_motivation, list_motivations, delete_motivation, get_random_motivation,
    add_referral, mark_referral_purchased, get_referral_stats,
    add_withdrawal, get_pending_withdrawals, set_withdrawal_status,
    get_withdrawn_total, get_pending_withdrawal_total,
    was_motivation_sent_today, mark_motivation_sent, get_approved_users,
    GRADES, FIELDS, SECOND_GRADES,
)
from handlers.menu import (
    handle_command, handle_photo, handle_document, handle_text_qr,
    handle_translate_text,
)
from services.pdf_tools import pdf_to_images, images_to_zip

API_BASE = f"https://api.splus.ir/bot{config.BOT_TOKEN}"
web_app = Flask(__name__)

# صف پردازش PDF
pdf_queue = queue.Queue()

@web_app.route('/')
@web_app.route('/health')
def health():
    return "Hamyar bot is running", 200

# ================== API ==================
def api(method, **params):
    try:
        r = requests.post(f"{API_BASE}/{method}", json=params, timeout=60)
        try: data = r.json()
        except Exception:
            print(f"[API NON-JSON] {method} status={r.status_code}", flush=True)
            return {"ok": False}
        if not data.get("ok"):
            print(f"[API NOT OK] {method} -> {data}", flush=True)
        return data
    except Exception as e:
        print(f"[API EXC] {method}: {e}", flush=True)
        return {"ok": False, "description": str(e)}

def send(chat_id, text, reply_to=None):
    p = {"chat_id": chat_id, "text": text}
    if reply_to: p["reply_to_message_id"] = reply_to
    return api("sendMessage", **p)

def send_inline(chat_id, text, buttons, reply_to=None):
    p = {"chat_id": chat_id, "text": text, "reply_markup": {"inline_keyboard": buttons}}
    if reply_to: p["reply_to_message_id"] = reply_to
    return api("sendMessage", **p)

def edit_message(chat_id, message_id, text, buttons=None):
    p = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if buttons: p["reply_markup"] = {"inline_keyboard": buttons}
    return api("editMessageText", **p)

def answer_callback(cb_id, text=""):
    return api("answerCallbackQuery", callback_query_id=cb_id, text=text)

def send_photo(chat_id, path, caption=None, reply_to=None):
    try:
        with open(path, 'rb') as f:
            data = {"chat_id": chat_id}
            if caption: data["caption"] = caption
            if reply_to: data["reply_to_message_id"] = reply_to
            return requests.post(f"{API_BASE}/sendPhoto", data=data,
                                 files={"photo": f}, timeout=120).json()
    except Exception as e:
        print(f"[SEND PHOTO EXC] {e}", flush=True); return {"ok": False}

def send_document(chat_id, path, caption=None, reply_to=None):
    try:
        with open(path, 'rb') as f:
            data = {"chat_id": chat_id}
            if caption: data["caption"] = caption
            if reply_to: data["reply_to_message_id"] = reply_to
            return requests.post(f"{API_BASE}/sendDocument", data=data,
                                 files={"document": f}, timeout=180).json()
    except Exception as e:
        print(f"[SEND DOC EXC] {e}", flush=True); return {"ok": False}

def send_document_by_id(chat_id, file_id, caption=None, reply_to=None):
    p = {"chat_id": chat_id, "document": file_id}
    if caption: p["caption"] = caption
    if reply_to: p["reply_to_message_id"] = reply_to
    return api("sendDocument", **p)

def send_photo_by_id(chat_id, file_id, caption=None, reply_to=None):
    p = {"chat_id": chat_id, "photo": file_id}
    if caption: p["caption"] = caption
    if reply_to: p["reply_to_message_id"] = reply_to
    return api("sendPhoto", **p)

def get_file_url(file_id):
    res = api("getFile", file_id=file_id)
    if not res.get("ok"): return None
    fp = res["result"].get("file_path")
    if not fp: return None
    return f"https://api.splus.ir/file/bot{config.BOT_TOKEN}/{fp}"

def download_file(file_id, dest):
    url = get_file_url(file_id)
    if not url: return False
    try:
        with requests.get(url, stream=True, timeout=180) as r:
            r.raise_for_status()
            with open(dest, 'wb') as f:
                for chunk in r.iter_content(8192):
                    f.write(chunk)
        return True
    except Exception as e:
        print(f"[DOWNLOAD] {e}", flush=True); return False

# ================== احراز هویت ==================
def is_fully_registered(user):
    return bool(user and user[3] and user[4])

def is_approved(user):
    return bool(user and user[8] == 1)

def get_iran_time():
    return datetime.utcnow() + timedelta(hours=3, minutes=30)

# ================== شمارش معکوس ==================
def days_until_jalali(date_str):
    """تاریخ شمسی 'YYYY-MM-DD' را می‌گیرد و تعداد روز باقی‌مانده را برمی‌گرداند."""
    try:
        y, m, d = map(int, date_str.split("-"))
        target = jdatetime.date(y, m, d).togregorian()
        today = get_iran_time().date()
        return (target - today).days
    except Exception:
        return None

def build_motivation_message(grade, text):
    msg = f"💬 {text}\n\n"
    if grade == "دوازدهم":
        days = days_until_jalali(config.KONKUR_DATE)
        if days is not None and days >= 0:
            msg += f"🎯 {days} روز تا کنکور سراسری"
    elif grade == "نهم":
        days = days_until_jalali(config.TIZHOOSHAN_DATE)
        if days is not None and days >= 0:
            msg += f"🎯 {days} روز تا آزمون تیزهوشان"
    return msg

# ================== پردازش PDF در thread جدا ==================
def pdf_worker():
    """worker پردازش PDF را از صف می‌گیرد و انجام می‌دهد"""
    while True:
        job = pdf_queue.get()
        try:
            cid, msg_id, pdf_path = job
            with tempfile.TemporaryDirectory() as tmpdir:
                try:
                    images = pdf_to_images(pdf_path, tmpdir)
                except ValueError as ve:
                    send(cid, f"⚠️ {ve}", msg_id)
                    continue
                except Exception as e:
                    send(cid, f"⚠️ خطا در تبدیل PDF: {str(e)[:80]}", msg_id)
                    continue
                zip_path = os.path.join(tmpdir, "pages.zip")
                images_to_zip(images, zip_path)
                send_document(cid, zip_path,
                              caption=f"✅ {len(images)} صفحه به ZIP تبدیل شد.",
                              reply_to=msg_id)
        except Exception:
            print("[PDF WORKER ERROR]", flush=True); traceback.print_exc()
        finally:
            pdf_queue.task_done()

# ================== منوها ==================
def show_main_menu(chat_id, msg_id=None):
    buttons = [
        [{"text": "🛠 ابزارها", "callback_data": "m:tools"}],
        [{"text": "📚 جزوات", "callback_data": "m:notes"}],
        [{"text": "📝 نمونه سوال", "callback_data": "m:samples"}],
        [{"text": "💬 جمله انگیزشی", "callback_data": "m:motiv"}],
        [{"text": "👥 دعوت از دوستان", "callback_data": "m:invite"}],
        [{"text": "👤 پروفایل", "callback_data": "m:profile"}],
    ]
    _send_or_edit(chat_id, msg_id, "🏠 منوی اصلی همیار\nیک گزینه را انتخاب کنید:", buttons)

def show_tools_menu(chat_id, msg_id=None):
    buttons = [
        [{"text": "🖼 عکس به PDF", "callback_data": "t:img2pdf"}],
        [{"text": "📄 PDF به عکس", "callback_data": "t:pdf2img"}],
        [{"text": "📝 عکس به متن (OCR)", "callback_data": "t:ocr"}],
        [{"text": "🌐 ترجمه متن", "callback_data": "t:translate"}],
        [{"text": "🔗 ساخت QR", "callback_data": "t:qr"}],
        [{"text": "🔙 بازگشت", "callback_data": "m:home"}],
    ]
    _send_or_edit(chat_id, msg_id, "🛠 ابزارها:", buttons)

def show_admin_menu(chat_id, msg_id=None):
    buttons = [
        [{"text": "💰 فیش‌های در انتظار", "callback_data": "a:pays"}],
        [{"text": "💸 تسویه‌های در انتظار", "callback_data": "a:withs"}],
        [{"text": "📚 مدیریت جزوات", "callback_data": "a:notes"}],
        [{"text": "📝 مدیریت نمونه سوال", "callback_data": "a:samples"}],
        [{"text": "💬 مدیریت جملات", "callback_data": "a:motiv"}],
        [{"text": "📊 آمار", "callback_data": "a:stats"}],
        [{"text": "📢 پیام همگانی", "callback_data": "a:broadcast"}],
    ]
    _send_or_edit(chat_id, msg_id, "🛠 پنل مدیریت همیار:", buttons)

def _send_or_edit(chat_id, msg_id, text, buttons):
    if msg_id:
        res = edit_message(chat_id, msg_id, text, buttons)
        if not res.get("ok"):
            send_inline(chat_id, text, buttons)
    else:
        send_inline(chat_id, text, buttons)

def show_pending_approval(chat_id, msg_id=None):
    buttons = [
        [{"text": "📤 ارسال فیش واریزی", "callback_data": "p:receipt"}],
        [{"text": "📞 پشتیبانی", "url": f"https://splus.ir/{config.SUPPORT_USERNAME.replace('@','')}"}],
    ]
    text = (
        "⏳ در انتظار تأیید پرداخت\n\n"
        f"💳 شماره کارت: {config.CARD_NUMBER}\n"
        f"👤 {config.CARD_HOLDER}\n"
        f"💰 {config.SUBSCRIPTION_PRICE:,} تومان\n\n"
        "پس از واریز، فیش را ارسال کنید."
    )
    _send_or_edit(chat_id, msg_id, text, buttons)

def start_registration(chat_id, msg_id=None):
    buttons = [[{"text": "📱 ارسال شماره من", "callback_data": "reg:phone"}]]
    _send_or_edit(chat_id, msg_id,
                  "برای شروع، شماره خود را ارسال کنید (دستی یا دکمه):",
                  buttons)

def show_grade_selection(chat_id, msg_id=None):
    buttons = []; row = []
    for g in GRADES:
        row.append({"text": g, "callback_data": f"reg:grade:{g}"})
        if len(row) == 3: buttons.append(row); row = []
    if row: buttons.append(row)
    _send_or_edit(chat_id, msg_id, "پایه تحصیلی خود را انتخاب کنید:", buttons)

def show_field_selection(chat_id, msg_id=None):
    buttons = [[{"text": f, "callback_data": f"reg:field:{f}"}] for f in FIELDS]
    _send_or_edit(chat_id, msg_id, "رشته تحصیلی خود را انتخاب کنید:", buttons)

def show_payment_info(chat_id, msg_id=None):
    text = (
        "💳 برای فعال‌سازی اشتراک:\n\n"
        f"شماره کارت: {config.CARD_NUMBER}\n"
        f"به نام: {config.CARD_HOLDER}\n"
        f"مبلغ: {config.SUBSCRIPTION_PRICE:,} تومان\n\n"
        "سپس فیش واریزی را ارسال کنید."
    )
    buttons = [[{"text": "📤 ارسال فیش", "callback_data": "p:receipt"}]]
    _send_or_edit(chat_id, msg_id, text, buttons)

# ================== Callback ==================
def handle_callback(cb):
    cb_id = cb["id"]
    data = cb.get("data", "")
    msg = cb.get("message", {})
    chat_id = msg.get("chat", {}).get("id")
    msg_id = msg.get("message_id")
    answer_callback(cb_id)
    if not chat_id or not data: return

    user = get_user(chat_id)
    is_admin = (chat_id == config.ADMIN_ID)

    # کالبک‌های ثبت‌نام همیشه مجاز
    if data == "reg:phone":
        send(chat_id, "از دکمه «ارسال شماره» استفاده کنید یا شماره را دستی بفرستید.", msg_id)
        return
    if data.startswith("reg:grade:"):
        grade = data.split(":", 2)[2]
        update_user(chat_id, grade=grade)
        if grade in SECOND_GRADES:
            show_field_selection(chat_id, msg_id)
        else:
            update_user(chat_id, field="")
            show_payment_info(chat_id, msg_id)
        return
    if data.startswith("reg:field:"):
        field = data.split(":", 2)[2]
        update_user(chat_id, field=field)
        show_payment_info(chat_id, msg_id)
        return

    # پرداخت
    if data == "p:receipt":
        set_state(chat_id, "receipt_wait", [])
        send(chat_id, "📤 تصویر فیش واریزی را ارسال کنید.", msg_id)
        return

    # اگر ادمین نیست، بقیه callbackها نیازمند احراز هویت و پرداخت است
    if not is_admin:
        if not is_fully_registered(user):
            start_registration(chat_id, msg_id); return
        if not is_approved(user):
            show_pending_approval(chat_id, msg_id); return
        if not check_subscription(chat_id):
            show_payment_info(chat_id, msg_id); return

    # منوی اصلی
    if data == "m:home": show_main_menu(chat_id, msg_id); return
    if data == "m:tools": show_tools_menu(chat_id, msg_id); return
    if data == "m:notes": show_content(chat_id, msg_id, "note"); return
    if data == "m:samples": show_content(chat_id, msg_id, "sample"); return
    if data == "m:motiv":
        send(chat_id, build_motivation_message(user[4], get_random_motivation()), msg_id); return
    if data == "m:invite": show_invite(chat_id, msg_id); return
    if data == "m:profile": show_profile(chat_id, msg_id); return

    # ابزارها
    if data == "t:img2pdf":
        set_state(chat_id, "img2pdf", [])
        send(chat_id, "🖼 عکس‌ها را بفرستید. /done برای ساخت PDF.", msg_id); return
    if data == "t:pdf2img":
        set_state(chat_id, "pdf2img_wait", [])
        send(chat_id, "📄 یک PDF بفرستید (حداکثر ۳۰ صفحه).", msg_id); return
    if data == "t:ocr":
        set_state(chat_id, "ocr_wait", [])
        send(chat_id, "📷 یک عکس با متن بفرستید.", msg_id); return
    if data == "t:translate":
        set_state(chat_id, "translate_wait", [])
        send(chat_id, "📝 متن را بفرستید.", msg_id); return
    if data == "t:qr":
        set_state(chat_id, "qr_wait", [])
        send(chat_id, "🔗 لینک یا متن را بفرستید.", msg_id); return

    # دعوت
    if data == "inv:withdraw":
        total, purchased, credit = get_referral_stats(chat_id)
        withdrawn = get_withdrawn_total(chat_id)
        pending = get_pending_withdrawal_total(chat_id)
        available = credit - withdrawn - pending
        if available < config.MIN_WITHDRAW:
            send(chat_id, f"⚠️ حداقل برداشت {config.MIN_WITHDRAW:,} است.\nموجودی: {available:,}", msg_id)
            return
        set_state(chat_id, "withdraw_card_wait", {"amount": available})
        send(chat_id, f"مبلغ {available:,} تومان. شماره کارت را بفرستید.", msg_id)
        return

    # ادمین
    if not is_admin: return
    if data == "a:home": show_admin_menu(chat_id, msg_id); return
    if data == "a:pays":
        rows = get_pending_payments()
        if not rows: send(chat_id, "فیش در انتظاری نیست.", msg_id); return
        for pid, cid, amt, rfid, name in rows:
            buttons = [[{"text": "✅ تأیید", "callback_data": f"a:payok:{pid}"},
                        {"text": "❌ رد", "callback_data": f"a:payno:{pid}"}]]
            send_inline(chat_id, f"💳 فیش #{pid}\n👤 {name} ({cid})\n💰 {amt:,}", buttons)
        return
    if data.startswith("a:payok:"):
        pid = int(data.split(":")[2])
        payment = get_payment(pid)
        if payment and payment[4] == "pending":
            set_payment_status(pid, "approved")
            cid = payment[1]
            activate_subscription(cid, config.SUBSCRIPTION_DAYS)
            approve_user(cid)
            mark_referral_purchased(cid)
            send(cid, "✅ پرداخت تأیید شد. اشتراک فعال شد.")
            show_main_menu(cid)
            send(chat_id, f"✅ فیش #{pid} تأیید شد.", msg_id)
        return
    if data.startswith("a:payno:"):
        pid = int(data.split(":")[2])
        payment = get_payment(pid)
        if payment and payment[4] == "pending":
            set_payment_status(pid, "rejected")
            send(payment[1], "❌ فیش شما رد شد.")
            send(chat_id, f"❌ فیش #{pid} رد شد.", msg_id)
        return
    if data == "a:withs":
        rows = get_pending_withdrawals()
        if not rows: send(chat_id, "درخواستی نیست.", msg_id); return
        for wid, cid, amt, card, name in rows:
            buttons = [[{"text": "✅ پرداخت شد", "callback_data": f"a:withok:{wid}"},
                        {"text": "❌ رد", "callback_data": f"a:withno:{wid}"}]]
            send_inline(chat_id, f"💸 تسویه #{wid}\n👤 {name} ({cid})\n💰 {amt:,}\n💳 {card}", buttons)
        return
    if data.startswith("a:withok:"):
        wid = int(data.split(":")[2])
        set_withdrawal_status(wid, "approved")
        send(chat_id, f"✅ تسویه #{wid} تأیید شد.", msg_id); return
    if data.startswith("a:withno:"):
        wid = int(data.split(":")[2])
        set_withdrawal_status(wid, "rejected")
        send(chat_id, f"❌ تسویه #{wid} رد شد.", msg_id); return
    if data in ("a:notes", "a:samples"):
        kind = "note" if data == "a:notes" else "sample"
        buttons = [[{"text": g, "callback_data": f"a:grade:{kind}:{g}"}] for g in GRADES]
        _send_or_edit(chat_id, msg_id, f"مدیریت {kind}:", buttons); return
    if data.startswith("a:grade:"):
        _, _, kind, grade = data.split(":", 3)
        if grade in SECOND_GRADES:
            buttons = [[{"text": f, "callback_data": f"a:field:{kind}:{grade}:{f}"}] for f in FIELDS]
            _send_or_edit(chat_id, msg_id, "رشته را انتخاب کنید:", buttons)
        else:
            show_admin_content(chat_id, msg_id, kind, grade, "")
        return
    if data.startswith("a:field:"):
        _, _, kind, grade, field = data.split(":", 4)
        show_admin_content(chat_id, msg_id, kind, grade, field); return
    if data.startswith("a:upload:"):
        _, _, kind, grade, field = data.split(":", 4)
        set_state(chat_id, "upload_note_wait_file",
                  {"kind": kind, "grade": grade, "field": field})
        send(chat_id, "📄 فایل را بفرستید.", msg_id); return
    if data.startswith("a:delnote:"):
        delete_note(int(data.split(":")[2]))
        send(chat_id, "✅ حذف شد.", msg_id); return
    if data.startswith("a:rennote:"):
        set_state(chat_id, "rename_note", {"nid": int(data.split(":")[2])})
        send(chat_id, "عنوان جدید را بفرستید.", msg_id); return
    if data == "a:motiv":
        rows = list_motivations()
        text = "💬 جملات:\n" + "\n".join(f"{i}. {t}" for i, t in rows[:20])
        buttons = [[{"text": "➕ افزودن", "callback_data": "a:motivadd"}],
                   [{"text": "🔙", "callback_data": "a:home"}]]
        _send_or_edit(chat_id, msg_id, text or "خالی", buttons); return
    if data == "a:motivadd":
        set_state(chat_id, "motiv_add", [])
        send(chat_id, "متن جمله را بفرستید.", msg_id); return
    if data == "a:stats":
        users = get_all_users()
        total = len(users); approved = sum(1 for u in users if u[6])
        subs = sum(1 for u in users if check_subscription(u[0]))
        text = f"📊 آمار\n👥 کل: {total}\n✅ تأیید: {approved}\n💎 اشتراک: {subs}"
        _send_or_edit(chat_id, msg_id, text, [[{"text": "🔙", "callback_data": "a:home"}]]); return
    if data == "a:broadcast":
        set_state(chat_id, "broadcast_wait", [])
        send(chat_id, "متن پیام را بفرستید.", msg_id); return

def show_content(chat_id, msg_id, kind):
    user = get_user(chat_id)
    if not user: return
    notes = get_notes(kind, user[4], user[5] or "")
    if not notes:
        send(chat_id, "محتوایی موجود نیست.", msg_id); return
    buttons = [[{"text": f"📄 {t}", "callback_data": f"c:{nid}"}] for nid, t, fid, ft in notes]
    buttons.append([{"text": "🔙", "callback_data": "m:home"}])
    _send_or_edit(chat_id, msg_id, f"محتوای {kind}:", buttons)

def show_admin_content(chat_id, msg_id, kind, grade, field):
    notes = get_notes(kind, grade, field)
    buttons = [[{"text": f"📄 {t}", "callback_data": f"a:noteview:{nid}"}] for nid, t, fid, ft in notes]
    buttons.append([{"text": "⬆️ آپلود", "callback_data": f"a:upload:{kind}:{grade}:{field}"}])
    buttons.append([{"text": "🔙", "callback_data": "a:home"}])
    _send_or_edit(chat_id, msg_id, "جزوه‌ها:", buttons)

def show_invite(chat_id, msg_id):
    total, purchased, credit = get_referral_stats(chat_id)
    withdrawn = get_withdrawn_total(chat_id)
    pending = get_pending_withdrawal_total(chat_id)
    available = credit - withdrawn - pending
    link = f"https://splus.ir/hamyarr_bot?start=ref_{chat_id}"
    text = (
        f"👥 دعوت از دوستان\n\n🔗 {link}\n\n"
        f"📊 وارد شده: {total}\n💎 خریدار: {purchased}\n"
        f"💰 اعتبار: {credit:,}\n📤 تسویه: {withdrawn:,}\n"
        f"⏳ در انتظار: {pending:,}\n✅ قابل برداشت: {available:,}\n\n"
        f"حداقل: {config.MIN_WITHDRAW:,} تومان"
    )
    buttons = [[{"text": "💸 درخواست برداشت", "callback_data": "inv:withdraw"}],
               [{"text": "🔙", "callback_data": "m:home"}]]
    _send_or_edit(chat_id, msg_id, text, buttons)

def show_profile(chat_id, msg_id):
    user = get_user(chat_id)
    if not user: return
    expiry = get_subscription_expiry(chat_id)
    text = (
        f"👤 پروفایل\n\nنام: {user[1] or '—'}\n"
        f"شماره: {user[3] or '—'}\nپایه: {user[4] or '—'}\n"
        f"رشته: {user[5] or '—'}\n"
        f"وضعیت: {'💎 فعال تا ' + expiry[:10] if expiry else '🆓 غیرفعال'}"
    )
    _send_or_edit(chat_id, msg_id, text, [[{"text": "🔙", "callback_data": "m:home"}]])

# ================== Message handler ==================
def handle_message(m):
    msg_id = m["message_id"]
    chat = m.get("chat", {})
    cid = chat["id"]
    save_user(cid, chat.get("first_name", ""), chat.get("username", ""))

    user = get_user(cid)
    if user and user[7] == 1: return

    txt = (m.get("text") or "").strip()
    contact = m.get("contact")
    print(f"[MSG] cid={cid} text={txt!r} contact={bool(contact)}", flush=True)

    # دریافت شماره
    if contact:
        if contact.get("user_id") == cid:
            update_user(cid, phone=contact["phone_number"])
            send(cid, "✅ شماره ثبت شد.")
            user = get_user(cid)
            if user and user[4]:  # پایه دارد
                show_payment_info(cid)
            else:
                show_grade_selection(cid)
        else:
            send(cid, "⚠️ لطفاً شماره خودتان را ارسال کنید.")
        return

    # /start
    if txt and txt.startswith("/start"):
        parts = txt.split(maxsplit=1)
        if len(parts) > 1 and parts[1].startswith("ref_"):
            try:
                inviter_id = int(parts[1][4:])
                if not user or not user[3]:
                    add_referral(inviter_id, cid)
            except: pass
        if not is_fully_registered(user):
            start_registration(cid); return
        if not is_approved(user):
            show_pending_approval(cid); return
        if not check_subscription(cid):
            show_payment_info(cid); return
        show_main_menu(cid); return

    # state های کاربر (فقط بعد از تأیید)
    action, payload = get_state(cid)
    if action == "receipt_wait":
        photos = m.get("photo"); doc = m.get("document")
        if photos: file_id = photos[-1]["file_id"]
        elif doc: file_id = doc["file_id"]
        else:
            send(cid, "لطفاً تصویر فیش را بفرستید.", msg_id); return
        pid = add_payment(cid, config.SUBSCRIPTION_PRICE, file_id)
        clear_state(cid)
        send(cid, f"✅ فیش دریافت شد (#{pid}).\n⏳ در انتظار تأیید.", msg_id)
        admin_buttons = [[{"text": "✅ تأیید", "callback_data": f"a:payok:{pid}"},
                          {"text": "❌ رد", "callback_data": f"a:payno:{pid}"}]]
        send_inline(config.ADMIN_ID,
                    f"💳 فیش #{pid}\n👤 {user[1] if user else cid} ({cid})\n💰 {config.SUBSCRIPTION_PRICE:,}",
                    admin_buttons)
        send_photo_by_id(config.ADMIN_ID, file_id, caption=f"فیش #{pid}")
        return

    # اگر احراز هویت/پرداخت کامل نیست، فقط ثبت‌نام یا فیش
    if not is_fully_registered(user):
        if txt and not txt.startswith("/"):
            send(cid, "ابتدا شماره خود را ثبت کنید.", msg_id)
        start_registration(cid); return
    if not is_approved(user):
        show_pending_approval(cid); return
    if not check_subscription(cid):
        show_payment_info(cid); return

    # از اینجا به بعد کاربر مجاز است
    if action == "withdraw_card_wait" and txt:
        amount = payload["amount"]
        add_withdrawal(cid, amount, txt)
        clear_state(cid)
        send(cid, f"✅ درخواست {amount:,} تومان ثبت شد.", msg_id)
        send(config.ADMIN_ID, f"💸 درخواست تسویه\n👤 {cid}\n💰 {amount:,}\n💳 {txt}")
        return

    if cid == config.ADMIN_ID:
        if action == "upload_note_wait_file":
            doc = m.get("document"); photos = m.get("photo")
            if doc: file_id, ftype = doc["file_id"], "document"
            elif photos: file_id, ftype = photos[-1]["file_id"], "photo"
            else:
                send(cid, "لطفاً فایل بفرستید.", msg_id); return
            set_state(cid, "upload_note_wait_title",
                      {"kind": payload["kind"], "grade": payload["grade"],
                       "field": payload["field"], "file_id": file_id, "ftype": ftype})
            send(cid, "عنوان را بفرستید.", msg_id); return
        if action == "upload_note_wait_title" and txt:
            add_note(txt, payload["kind"], payload["grade"], payload["field"],
                     payload["file_id"], payload["ftype"], cid)
            clear_state(cid)
            send(cid, "✅ ذخیره شد.", msg_id)
            show_admin_menu(cid); return
        if action == "motiv_add" and txt:
            add_motivation(txt); clear_state(cid)
            send(cid, "✅ جمله اضافه شد.", msg_id); return
        if action == "broadcast_wait" and txt:
            users = get_all_users(); ok = 0
            for u in users:
                if u[5]: continue
                if send(u[0], txt).get("ok"): ok += 1
                time.sleep(0.1)
            clear_state(cid)
            send(cid, f"📢 به {ok} کاربر ارسال شد.", msg_id); return
        if action == "rename_note" and txt:
            rename_note(payload["nid"], txt); clear_state(cid)
            send(cid, "✅ تغییر کرد.", msg_id); return

    if cid == config.ADMIN_ID and txt == "/admin":
        show_admin_menu(cid); return

    # دستورات
    if txt and txt.startswith("/"):
        if handle_command(cid, msg_id, txt, send, send_photo, send_document):
            return

    # عکس
    photos = m.get("photo")
    if photos:
        handle_photo(cid, msg_id, photos, send, send_photo, send_document, download_file)
        return

    # فایل: PDF به عکس در thread جدا
    doc = m.get("document")
    if doc:
        action, _ = get_state(cid)
        if action == "pdf2img_wait":
            if "pdf" not in doc.get("mime_type", ""):
                send(cid, "⚠️ فقط PDF بفرستید.", msg_id); return
            with tempfile.TemporaryDirectory() as tmpdir:
                pdf_path = os.path.join(tmpdir, "in.pdf")
                if not download_file(doc["file_id"], pdf_path):
                    send(cid, "⚠️ خطا در دریافت فایل.", msg_id); return
                # ذخیره PDF در مسیر پایدارتر
                stable_dir = tempfile.mkdtemp(prefix="hamyar_pdf_")
                stable_pdf = os.path.join(stable_dir, "in.pdf")
                os.replace(pdf_path, stable_pdf)
                clear_state(cid)
                send(cid, "⏳ PDF دریافت شد. در صف پردازش قرار گرفت. نتیجه ارسال می‌شود.", msg_id)
                pdf_queue.put((cid, msg_id, stable_pdf))
            return
        handle_document(cid, msg_id, doc, send, send_document, download_file)
        return

    # متن: QR / ترجمه
    if txt:
        if handle_text_qr(cid, msg_id, txt, send, send_photo): return
        if handle_translate_text(cid, msg_id, txt, send): return
        send(cid, "برای شروع /start را بزنید.", msg_id)

# ================== زمان‌بند پیام انگیزشی ==================
def daily_motivation_worker():
    """هر روز ساعت ۶ صبح تهران پیام انگیزشی می‌فرستد."""
    while True:
        try:
            now_iran = get_iran_time()
            target = now_iran.replace(hour=6, minute=0, second=0, microsecond=0)
            if now_iran >= target:
                target = target + timedelta(days=1)
            wait_seconds = (target - now_iran).total_seconds()
            print(f"[MOTIV] next send in {int(wait_seconds)}s", flush=True)
            time.sleep(wait_seconds)
            # ارسال
            users = get_approved_users()
            for cid, grade in users:
                if was_motivation_sent_today(cid): continue
                text = get_random_motivation()
                msg = build_motivation_message(grade or "", text)
                if send(cid, msg).get("ok"):
                    mark_motivation_sent(cid)
                time.sleep(0.1)
            print("[MOTIV] daily send completed", flush=True)
        except Exception:
            print("[MOTIV ERROR]", flush=True); traceback.print_exc()
            time.sleep(60)

# ================== Polling ==================
def bot_loop():
    offset = 0
    print("🤖 Hamyar bot polling started...", flush=True)
    try:
        me = requests.post(f"{API_BASE}/getMe", timeout=15).json()
        print(f"[getMe] {me}", flush=True)
        requests.post(f"{API_BASE}/deleteWebhook", timeout=15)
    except Exception as e:
        print(f"[INIT EXC] {e}", flush=True)
    while True:
        try:
            res = api("getUpdates", offset=offset, timeout=30, limit=100,
                      allowed_updates=["message", "callback_query"])
            if not res.get("ok"): time.sleep(3); continue
            for u in res.get("result", []):
                offset = u["update_id"] + 1
                if u.get("callback_query"):
                    try: handle_callback(u["callback_query"])
                    except Exception:
                        print("[CB ERROR]", flush=True); traceback.print_exc()
                    continue
                msg = u.get("message")
                if msg:
                    try: handle_message(msg)
                    except Exception:
                        print("[MSG ERROR]", flush=True); traceback.print_exc()
        except Exception:
            print("[LOOP ERROR]", flush=True); traceback.print_exc()
            time.sleep(3)

if __name__ == "__main__":
    init_db()
    # دو worker برای PDF
    for _ in range(2):
        threading.Thread(target=pdf_worker, daemon=True).start()
    # زمان‌بند پیام انگیزشی
    threading.Thread(target=daily_motivation_worker, daemon=True).start()
    # ربات
    threading.Thread(target=bot_loop, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    web_app.run(host="0.0.0.0", port=port)
