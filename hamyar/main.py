import os
import time
import threading
import tempfile
import traceback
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
    GRADES, FIELDS, SECOND_GRADES,
)
from handlers.menu import (
    handle_command, handle_photo, handle_document, handle_text_qr,
    handle_translate_text,
)

API_BASE = f"https://api.splus.ir/bot{config.BOT_TOKEN}"
web_app = Flask(__name__)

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
    text = "🏠 منوی اصلی همیار\nیک گزینه را انتخاب کنید:"
    _send_or_edit(chat_id, msg_id, text, buttons)

def show_tools_menu(chat_id, msg_id=None):
    buttons = [
        [{"text": "🖼 عکس به PDF", "callback_data": "t:img2pdf"}],
        [{"text": "📄 PDF به عکس", "callback_data": "t:pdf2img"}],
        [{"text": "📝 عکس به متن (OCR)", "callback_data": "t:ocr"}],
        [{"text": "🌐 ترجمه متن", "callback_data": "t:translate"}],
        [{"text": "🔗 ساخت QR", "callback_data": "t:qr"}],
        [{"text": "🔙 بازگشت", "callback_data": "m:home"}],
    ]
    text = "🛠 ابزارها را انتخاب کنید:"
    _send_or_edit(chat_id, msg_id, text, buttons)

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
    text = "🛠 پنل مدیریت همیار"
    _send_or_edit(chat_id, msg_id, text, buttons)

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
        f"💳 شماره کارت: `{config.CARD_NUMBER}`\n"
        f"👤 به نام: {config.CARD_HOLDER}\n"
        f"💰 مبلغ: {config.SUBSCRIPTION_PRICE:,} تومان\n\n"
        "پس از واریز، فیش را ارسال کنید."
    )
    _send_or_edit(chat_id, msg_id, text, buttons)

# ================== ثبت‌نام ==================
def start_registration(chat_id, msg_id=None):
    buttons = [
        [{"text": "📱 ارسال شماره من", "callback_data": "reg:phone"}],
    ]
    _send_or_edit(chat_id, msg_id, "برای شروع، شماره خود را ارسال کنید:", buttons)

def show_grade_selection(chat_id, msg_id=None):
    buttons = []
    row = []
    for i, g in enumerate(GRADES):
        row.append({"text": g, "callback_data": f"reg:grade:{g}"})
        if len(row) == 3:
            buttons.append(row); row = []
    if row: buttons.append(row)
    _send_or_edit(chat_id, msg_id, "پایه تحصیلی خود را انتخاب کنید:", buttons)

def show_field_selection(chat_id, msg_id=None):
    buttons = [[{"text": f, "callback_data": f"reg:field:{f}"}] for f in FIELDS]
    _send_or_edit(chat_id, msg_id, "رشته تحصیلی خود را انتخاب کنید:", buttons)

def show_payment_info(chat_id, msg_id=None):
    text = (
        "💳 برای فعال‌سازی اشتراک، مبلغ را واریز کنید:\n\n"
        f"شماره کارت: `{config.CARD_NUMBER}`\n"
        f"به نام: {config.CARD_HOLDER}\n"
        f"مبلغ: {config.SUBSCRIPTION_PRICE:,} تومان\n\n"
        "سپس فیش واریزی را ارسال کنید."
    )
    buttons = [[{"text": "📤 ارسال فیش واریزی", "callback_data": "p:receipt"}]]
    _send_or_edit(chat_id, msg_id, text, buttons)

# ================== Callback ==================
def handle_callback(cb):
    cb_id = cb["id"]
    data = cb.get("data", "")
    msg = cb.get("message", {})
    chat_id = msg.get("chat", {}).get("id")
    msg_id = msg.get("message_id")
    answer_callback(cb_id)
    if not chat_id or not data:
        return

    user = get_user(chat_id)
    is_admin = (chat_id == config.ADMIN_ID)

    # ---------- ثبت‌نام ----------
    if data == "reg:phone":
        send(chat_id, "لطفاً از دکمه «ارسال شماره من» در پایین استفاده کنید یا شماره را دستی بفرستید.", msg_id)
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

    # ---------- پرداخت ----------
    if data == "p:receipt":
        set_state(chat_id, "receipt_wait", [])
        send(chat_id, "📤 لطفاً تصویر فیش واریزی را ارسال کنید.", msg_id)
        return

    # ---------- منوی اصلی ----------
    if data == "m:home":
        show_main_menu(chat_id, msg_id); return
    if data == "m:tools":
        show_tools_menu(chat_id, msg_id); return
    if data == "m:notes":
        show_content(chat_id, msg_id, "note"); return
    if data == "m:samples":
        show_content(chat_id, msg_id, "sample"); return
    if data == "m:motiv":
        send(chat_id, f"💬 {get_random_motivation()}", msg_id); return
    if data == "m:invite":
        show_invite(chat_id, msg_id); return
    if data == "m:profile":
        show_profile(chat_id, msg_id); return

    # ---------- ابزارها ----------
    if data == "t:img2pdf":
        set_state(chat_id, "img2pdf", [])
        send(chat_id, "🖼 عکس‌ها را بفرستید. /done برای ساخت PDF.", msg_id); return
    if data == "t:pdf2img":
        set_state(chat_id, "pdf2img_wait", [])
        send(chat_id, "📄 یک PDF بفرستید.", msg_id); return
    if data == "t:ocr":
        set_state(chat_id, "ocr_wait", [])
        send(chat_id, "📷 یک عکس با متن بفرستید.", msg_id); return
    if data == "t:translate":
        set_state(chat_id, "translate_wait", [])
        send(chat_id, "📝 متن مورد نظر را بفرستید.", msg_id); return
    if data == "t:qr":
        set_state(chat_id, "qr_wait", [])
        send(chat_id, "🔗 لینک یا متن را بفرستید.", msg_id); return

    # ---------- دعوت ----------
    if data == "inv:withdraw":
        total, purchased, credit = get_referral_stats(chat_id)
        withdrawn = get_withdrawn_total(chat_id)
        pending = get_pending_withdrawal_total(chat_id)
        available = credit - withdrawn - pending
        if available < config.MIN_WITHDRAW:
            send(chat_id, f"⚠️ حداقل برداشت {config.MIN_WITHDRAW:,} تومان است.\nموجودی: {available:,} تومان", msg_id)
            return
        set_state(chat_id, "withdraw_card_wait", {"amount": available})
        send(chat_id, f"مبلغ {available:,} تومان درخواست برداشت.\nشماره کارت را بفرستید.", msg_id)
        return

    # ---------- پنل ادمین ----------
    if not is_admin:
        return
    if data == "a:home":
        show_admin_menu(chat_id, msg_id); return
    if data == "a:pays":
        rows = get_pending_payments()
        if not rows:
            send(chat_id, "فیش در انتظاری نیست.", msg_id); return
        for pid, cid, amt, rfid, name in rows:
            buttons = [
                [{"text": "✅ تأیید", "callback_data": f"a:payok:{pid}"},
                 {"text": "❌ رد", "callback_data": f"a:payno:{pid}"}],
            ]
            send_inline(chat_id, f"💳 فیش #{pid}\n👤 {name} ({cid})\n💰 {amt:,} تومان", buttons)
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
            send(payment[1], "❌ فیش شما رد شد. لطفاً با پشتیبانی تماس بگیرید.")
            send(chat_id, f"❌ فیش #{pid} رد شد.", msg_id)
        return
    if data == "a:withs":
        rows = get_pending_withdrawals()
        if not rows:
            send(chat_id, "درخواست تسویه‌ای نیست.", msg_id); return
        for wid, cid, amt, card, name in rows:
            buttons = [
                [{"text": "✅ پرداخت شد", "callback_data": f"a:withok:{wid}"},
                 {"text": "❌ رد", "callback_data": f"a:withno:{wid}"}],
            ]
            send_inline(chat_id, f"💸 تسویه #{wid}\n👤 {name} ({cid})\n💰 {amt:,}\n💳 {card}", buttons)
        return
    if data.startswith("a:withok:"):
        wid = int(data.split(":")[2])
        set_withdrawal_status(wid, "approved")
        send(chat_id, f"✅ تسویه #{wid} تأیید شد.", msg_id)
        return
    if data.startswith("a:withno:"):
        wid = int(data.split(":")[2])
        set_withdrawal_status(wid, "rejected")
        send(chat_id, f"❌ تسویه #{wid} رد شد.", msg_id)
        return
    if data in ("a:notes", "a:samples"):
        kind = "note" if data == "a:notes" else "sample"
        buttons = [[{"text": g, "callback_data": f"a:grade:{kind}:{g}"}] for g in GRADES]
        _send_or_edit(chat_id, msg_id, f"مدیریت {kind} - پایه را انتخاب کنید:", buttons)
        return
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
        show_admin_content(chat_id, msg_id, kind, grade, field)
        return
    if data.startswith("a:upload:"):
        _, _, kind, grade, field = data.split(":", 4)
        set_state(chat_id, "upload_note_wait_file",
                  {"kind": kind, "grade": grade, "field": field})
        send(chat_id, "📄 فایل را بفرستید.", msg_id)
        return
    if data.startswith("a:delnote:"):
        nid = int(data.split(":")[2])
        delete_note(nid)
        send(chat_id, "✅ حذف شد.", msg_id)
        return
    if data.startswith("a:rennote:"):
        nid = int(data.split(":")[2])
        set_state(chat_id, "rename_note", {"nid": nid})
        send(chat_id, "عنوان جدید را بفرستید.", msg_id)
        return
    if data == "a:motiv":
        rows = list_motivations()
        text = "💬 جملات انگیزشی:\n" + "\n".join(f"{i}. {t}" for i, t in rows[:20])
        buttons = [[{"text": "➕ افزودن", "callback_data": "a:motivadd"}],
                   [{"text": "🔙 بازگشت", "callback_data": "a:home"}]]
        _send_or_edit(chat_id, msg_id, text or "خالی", buttons)
        return
    if data == "a:motivadd":
        set_state(chat_id, "motiv_add", [])
        send(chat_id, "متن جمله را بفرستید.", msg_id)
        return
    if data == "a:stats":
        users = get_all_users()
        total = len(users)
        approved = sum(1 for u in users if u[6])
        subs = sum(1 for u in users if check_subscription(u[0]))
        text = f"📊 آمار\n👥 کل: {total}\n✅ تأیید: {approved}\n💎 اشتراک: {subs}"
        _send_or_edit(chat_id, msg_id, text, [[{"text": "🔙", "callback_data": "a:home"}]])
        return
    if data == "a:broadcast":
        set_state(chat_id, "broadcast_wait", [])
        send(chat_id, "متن پیام را بفرستید.", msg_id)
        return

def show_content(chat_id, msg_id, kind):
    user = get_user(chat_id)
    if not user:
        send(chat_id, "ابتدا ثبت‌نام کنید.", msg_id); return
    grade = user[4]; field = user[5] or ""
    notes = get_notes(kind, grade, field)
    if not notes:
        send(chat_id, "محتوایی برای پایه/رشته شما موجود نیست.", msg_id); return
    buttons = [[{"text": f"📄 {t}", "callback_data": f"c:{nid}"}] for nid, t, fid, ft in notes]
    buttons.append([{"text": "🔙", "callback_data": "m:home"}])
    _send_or_edit(chat_id, msg_id, f"محتوای {kind} پایه {grade}:", buttons)

def show_admin_content(chat_id, msg_id, kind, grade, field):
    notes = get_notes(kind, grade, field)
    buttons = [[{"text": f"📄 {t}", "callback_data": f"a:noteview:{nid}"}] for nid, t, fid, ft in notes]
    buttons.append([{"text": "⬆️ آپلود جدید", "callback_data": f"a:upload:{kind}:{grade}:{field}"}])
    buttons.append([{"text": "🔙", "callback_data": "a:home"}])
    _send_or_edit(chat_id, msg_id, "جزوه‌ها:", buttons)

def show_invite(chat_id, msg_id):
    total, purchased, credit = get_referral_stats(chat_id)
    withdrawn = get_withdrawn_total(chat_id)
    pending = get_pending_withdrawal_total(chat_id)
    available = credit - withdrawn - pending
    link = f"https://splus.ir/hamyarr_bot?start=ref_{chat_id}"
    text = (
        f"👥 دعوت از دوستان\n\n"
        f"🔗 لینک اختصاصی شما:\n{link}\n\n"
        f"📊 آمار:\n"
        f"• افراد وارد شده: {total}\n"
        f"• خریداران: {purchased}\n"
        f"• اعتبار: {credit:,} تومان\n"
        f"• تسویه‌شده: {withdrawn:,} تومان\n"
        f"• در انتظار: {pending:,} تومان\n"
        f"• قابل برداشت: {available:,} تومان\n\n"
        f"حداقل برداشت: {config.MIN_WITHDRAW:,} تومان"
    )
    buttons = [[{"text": "💸 درخواست برداشت", "callback_data": "inv:withdraw"}],
               [{"text": "🔙", "callback_data": "m:home"}]]
    _send_or_edit(chat_id, msg_id, text, buttons)

def show_profile(chat_id, msg_id):
    user = get_user(chat_id)
    if not user:
        send(chat_id, "ابتدا ثبت‌نام کنید.", msg_id); return
    expiry = get_subscription_expiry(chat_id)
    text = (
        f"👤 پروفایل شما\n\n"
        f"نام: {user[1] or '—'}\n"
        f"شماره: {user[3] or '—'}\n"
        f"پایه: {user[4] or '—'}\n"
        f"رشته: {user[5] or '—'}\n"
        f"وضعیت: {'💎 فعال تا ' + expiry[:10] if expiry else '🆓 غیرفعال'}"
    )
    buttons = [[{"text": "🔙", "callback_data": "m:home"}]]
    _send_or_edit(chat_id, msg_id, text, buttons)

# ================== Message handler ==================
def handle_message(m):
    msg_id = m["message_id"]
    chat = m.get("chat", {})
    cid = chat["id"]
    save_user(cid, chat.get("first_name", ""), chat.get("username", ""))

    user = get_user(cid)
    if user and user[7] == 1: return  # blocked

    txt = (m.get("text") or "").strip()
    contact = m.get("contact")
    print(f"[MSG] cid={cid} text={txt!r} contact={bool(contact)}", flush=True)

    # --- دریافت شماره تماس ---
    if contact:
        if contact.get("user_id") == cid:
            update_user(cid, phone=contact["phone_number"])
            send(cid, "✅ شماره ثبت شد.")
            show_grade_selection(cid)
        else:
            send(cid, "⚠️ لطفاً شماره خودتان را ارسال کنید.")
        return

    # --- /start با referral ---
    if txt and txt.startswith("/start"):
        parts = txt.split(maxsplit=1)
        if len(parts) > 1 and parts[1].startswith("ref_"):
            try:
                inviter_id = int(parts[1][4:])
                if not user or not user[3]:  # کاربر جدید یا بدون شماره
                    add_referral(inviter_id, cid)
            except: pass

        # اگر کاربر کامل ثبت‌نام نشده
        if not user or not user[3] or not user[4]:
            start_registration(cid); return

        # اگر تأیید نشده
        if user[8] != 1:
            show_pending_approval(cid); return

        # اگر اشتراک ندارد
        if not check_subscription(cid):
            show_payment_info(cid); return

        show_main_menu(cid); return

    # --- state های کاربر ---
    action, payload = get_state(cid)
    if action == "receipt_wait":
        photos = m.get("photo")
        doc = m.get("document")
        if photos:
            file_id = photos[-1]["file_id"]
        elif doc:
            file_id = doc["file_id"]
        else:
            send(cid, "لطفاً تصویر فیش را بفرستید.", msg_id); return
        pid = add_payment(cid, config.SUBSCRIPTION_PRICE, file_id)
        clear_state(cid)
        send(cid, f"✅ فیش دریافت شد (#{pid}).\n⏳ در انتظار تأیید ادمین.", msg_id)
        # ارسال به ادمین
        admin_buttons = [[{"text": "✅ تأیید", "callback_data": f"a:payok:{pid}"},
                          {"text": "❌ رد", "callback_data": f"a:payno:{pid}"}]]
        send_inline(config.ADMIN_ID,
                    f"💳 فیش جدید #{pid}\n👤 {user[1]} ({cid})\n💰 {config.SUBSCRIPTION_PRICE:,}",
                    admin_buttons)
        send_photo_by_id(config.ADMIN_ID, file_id, caption=f"فیش #{pid}")
        return

    if action == "withdraw_card_wait" and txt:
        amount = payload["amount"]
        add_withdrawal(cid, amount, txt)
        clear_state(cid)
        send(cid, f"✅ درخواست برداشت {amount:,} تومان ثبت شد.", msg_id)
        send(config.ADMIN_ID, f"💸 درخواست تسویه جدید\n👤 {cid}\n💰 {amount:,}\n💳 {txt}")
        return

    # --- state های ادمین ---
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
            add_motivation(txt)
            clear_state(cid); send(cid, "✅ جمله اضافه شد.", msg_id); return
        if action == "broadcast_wait" and txt:
            users = get_all_users()
            ok = 0
            for u in users:
                if u[5]: continue
                if send(u[0], txt).get("ok"): ok += 1
                time.sleep(0.1)
            clear_state(cid)
            send(cid, f"📢 به {ok} کاربر ارسال شد.", msg_id); return
        if action == "rename_note" and txt:
            rename_note(payload["nid"], txt)
            clear_state(cid); send(cid, "✅ تغییر کرد.", msg_id); return

    # --- /admin ---
    if cid == config.ADMIN_ID and txt == "/admin":
        show_admin_menu(cid); return

    # --- دستورات ابزار ---
    if txt and txt.startswith("/"):
        if handle_command(cid, msg_id, txt, send, send_photo, send_document):
            return

    # --- عکس ---
    photos = m.get("photo")
    if photos:
        handle_photo(cid, msg_id, photos, send, send_photo, send_document, download_file)
        return

    # --- فایل ---
    doc = m.get("document")
    if doc:
        handle_document(cid, msg_id, doc, send, send_document, download_file)
        return

    # --- متن: QR / ترجمه ---
    if txt:
        if handle_text_qr(cid, msg_id, txt, send, send_photo): return
        if handle_translate_text(cid, msg_id, txt, send): return
        send(cid, "برای شروع /start را بزنید.", msg_id)

# ================== Polling ==================
def bot_loop():
    offset = 0
    print("🤖 Hamyar bot polling started...", flush=True)
    try:
        me = requests.post(f"{API_BASE}/getMe", timeout=15).json()
        print(f"[getMe] {me}", flush=True)
        delwh = requests.post(f"{API_BASE}/deleteWebhook", timeout=15).json()
        print(f"[deleteWebhook] {delwh}", flush=True)
    except Exception as e:
        print(f"[INIT EXC] {e}", flush=True)

    while True:
        try:
            res = api("getUpdates", offset=offset, timeout=30, limit=100,
                      allowed_updates=["message", "callback_query"])
            if not res.get("ok"):
                time.sleep(3); continue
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
    threading.Thread(target=bot_loop, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    web_app.run(host="0.0.0.0", port=port)