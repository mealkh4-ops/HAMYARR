import os
import threading
import time
import tempfile
from datetime import datetime, timedelta
from flask import Flask
import requests

import config
from database import (
    init_db, save_user, get_user, check_subscription,
    get_remaining_quota, consume_quota, activate_subscription,
    block_user, get_all_users,
)
from services.image_tools import compress_image, generate_qr
from services.pdf_ops import extract_pages, merge_pdfs, get_pdf_info

API_BASE = f"https://api.splus.ir/bot{config.BOT_TOKEN}"

web_app = Flask(__name__)

# وضعیت هر کاربر در حافظه
user_state = {}


@web_app.route('/')
@web_app.route('/health')
def health():
    return "FileYar bot is running", 200


# ---------- لایه API سروش ----------
def api(method, **params):
    try:
        r = requests.post(f"{API_BASE}/{method}", json=params, timeout=60)
        return r.json()
    except Exception as e:
        print(f"[API ERROR] {method}: {e}", flush=True)
        return {"ok": False}


def send(chat_id, text, reply_to=None, parse_mode=None):
    p = {"chat_id": chat_id, "text": text}
    if reply_to:
        p["reply_to_message_id"] = reply_to
    if parse_mode:
        p["parse_mode"] = parse_mode
    return api("sendMessage", **p)


def send_photo(chat_id, photo_path, caption=None, reply_to=None):
    try:
        with open(photo_path, 'rb') as f:
            data = {"chat_id": chat_id}
            if caption:
                data["caption"] = caption
            if reply_to:
                data["reply_to_message_id"] = reply_to
            r = requests.post(f"{API_BASE}/sendPhoto", data=data,
                              files={"photo": f}, timeout=120)
            return r.json()
    except Exception as e:
        print(f"[SEND PHOTO ERROR] {e}", flush=True)
        return {"ok": False}


def send_document(chat_id, doc_path, caption=None, reply_to=None):
    try:
        with open(doc_path, 'rb') as f:
            data = {"chat_id": chat_id}
            if caption:
                data["caption"] = caption
            if reply_to:
                data["reply_to_message_id"] = reply_to
            r = requests.post(f"{API_BASE}/sendDocument", data=data,
                              files={"document": f}, timeout=180)
            return r.json()
    except Exception as e:
        print(f"[SEND DOC ERROR] {e}", flush=True)
        return {"ok": False}


def get_file_url(file_id):
    res = api("getFile", file_id=file_id)
    if not res.get("ok"):
        return None
    file_path = res["result"].get("file_path")
    if not file_path:
        return None
    return f"https://api.splus.ir/file/bot{config.BOT_TOKEN}/{file_path}"


def download_file(file_id, dest_path):
    url = get_file_url(file_id)
    if not url:
        return False
    try:
        with requests.get(url, stream=True, timeout=180) as r:
            r.raise_for_status()
            with open(dest_path, 'wb') as f:
                for chunk in r.iter_content(chunk_size=8192):
                    f.write(chunk)
        return True
    except Exception as e:
        print(f"[DOWNLOAD ERROR] {e}", flush=True)
        return False


def can_use(chat_id):
    if check_subscription(chat_id):
        return True, "unlimited"
    remaining = get_remaining_quota(chat_id, config.FREE_LIMIT)
    return (remaining > 0), remaining


def get_prices():
    try:
        r = requests.get("https://call1.tgju.org/ajax.json",
                         timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        cur = r.json().get("current", {})

        def find(*keys):
            for k in keys:
                p = cur.get(k, {}).get("p", "")
                if p and p != "0":
                    return p
            return "—"

        return (
            "💰 قیمت‌های لحظه‌ای\n"
            f"💵 دلار: {find('price_dollar_rl', 'dollar_rl')} ریال\n"
            f"🥇 طلا: {find('geram18')} ریال\n"
            f"🪙 سکه: {find('sekee', 'sekke_emami')} ریال"
        )
    except Exception as e:
        return f"⚠️ خطا: {e}"


# ---------- کیبوردها ----------
def main_reply_keyboard():
    return {
        "keyboard": [
            [{"text": "📋 منو"}],
        ],
        "resize_keyboard": True,
        "one_time_keyboard": False,
    }


def menu_inline_keyboard():
    return {
        "inline_keyboard": [
            [
                {"text": "📄 تقطیع PDF", "callback_data": "menu_extract"},
                {"text": "🔗 ادغام PDF", "callback_data": "menu_merge"},
            ],
            [
                {"text": "🖼 فشرده‌سازی عکس", "callback_data": "menu_compress"},
                {"text": "🔳 ساخت QR", "callback_data": "menu_qr"},
            ],
            [
                {"text": "💰 قیمت لحظه‌ای", "callback_data": "menu_price"},
                {"text": "👤 حساب من", "callback_data": "menu_account"},
            ],
        ]
    }


def send_with_reply_keyboard(chat_id, text, reply_to=None):
    p = {
        "chat_id": chat_id,
        "text": text,
        "reply_markup": main_reply_keyboard(),
    }
    if reply_to:
        p["reply_to_message_id"] = reply_to
    return api("sendMessage", **p)


def send_with_inline_keyboard(chat_id, text, reply_to=None):
    p = {
        "chat_id": chat_id,
        "text": text,
        "reply_markup": menu_inline_keyboard(),
    }
    if reply_to:
        p["reply_to_message_id"] = reply_to
    return api("sendMessage", **p)


def answer_callback(callback_id, text=None, show_alert=False):
    p = {"callback_query_id": callback_id}
    if text:
        p["text"] = text
        p["show_alert"] = show_alert
    return api("answerCallbackQuery", **p)


# ---------- منطق ربات ----------
def handle_message(m):
    msg_id = m["message_id"]
    chat = m.get("chat", {})
    cid = chat["id"]
    first_name = chat.get("first_name", "")
    username = chat.get("username", "")

    save_user(cid, first_name, username)

    user = get_user(cid)
    if user and user[3] == 1:
        return

    txt = (m.get("text") or "").strip()
    doc = m.get("document")
    state = user_state.get(cid, {})

    # ---------- دستورات ادمین ----------
    if cid == config.ADMIN_ID and txt:
        if txt == "/users":
            rows = get_all_users()
            report = "👥 کاربران:\n"
            for r in rows[:30]:
                report += f"{'🚫' if r[3] else '✅'} {r[0]} | {r[1]}\n"
            send(cid, report or "خالی", msg_id)
            return
        if txt.startswith("/activate "):
            try:
                target = int(txt.split()[1])
                activate_subscription(target, "monthly", 30)
                send(cid, f"✅ اشتراک ۳۰ روزه برای {target} فعال شد.", msg_id)
            except Exception:
                send(cid, "فرمت: /activate 123456789", msg_id)
            return
        if txt.startswith("/block "):
            try:
                block_user(int(txt.split()[1]))
                send(cid, "کاربر مسدود شد.", msg_id)
            except Exception:
                send(cid, "فرمت: /block 123456789", msg_id)
            return

    # ---------- /start ----------
    if txt == "/start":
        if check_subscription(cid):
            status = "💎 اشتراک ویژه فعال"
        else:
            remaining = get_remaining_quota(cid, config.FREE_LIMIT)
            status = f"🆓 رایگان - سهمیه: {remaining} از {config.FREE_LIMIT}"
        send_with_reply_keyboard(
            cid,
            f"سلام {first_name}! 👋\nبه فایل‌یار خوش آمدید.\n\n"
            f"وضعیت: {status}\n\n"
            "برای دیدن امکانات، دکمه «📋 منو» را بزنید.",
            msg_id,
        )
        return

    # ---------- دکمه منو ----------
    if txt == "📋 منو":
        send_with_inline_keyboard(
            cid,
            "📋 منوی فایل‌یار\nیکی از گزینه‌ها را انتخاب کنید:",
            msg_id,
        )
        return

    # ---------- قیمت ----------
    if txt == "قیمت":
        send(cid, get_prices(), msg_id)
        return

    # ---------- شروع حالت ادغام ----------
    if txt in ("ادغام", "/merge", "merge"):
        user_state[cid] = {"action": "merge_collect", "files": []}
        send(cid, "🔗 حالت ادغام فعال شد.\n"
                  "چند فایل PDF بفرستید. وقتی تمام شد، بنویسید «تمام».\n"
                  "برای لغو: «لغو»", msg_id)
        return

    if txt in ("لغو", "/cancel", "cancel"):
        user_state.pop(cid, None)
        send(cid, "لغو شد.", msg_id)
        return

    # ---------- دریافت PDF ----------
    if doc:
        mime = doc.get("mime_type", "")
        file_name = doc.get("file_name", "")
        if not (mime == "application/pdf" or file_name.lower().endswith(".pdf")):
            send(cid, "⚠️ فقط فایل PDF پذیرفته می‌شود.", msg_id)
            return

        allowed, remaining = can_use(cid)
        if not allowed:
            send(cid, "⛔ سهمیه رایگان تمام شده. لطفاً اشتراک تهیه کنید.", msg_id)
            return

        if state.get("action") == "merge_collect":
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_path = os.path.join(tmpdir, f"part_{len(state['files'])}.pdf")
                if not download_file(doc["file_id"], tmp_path):
                    send(cid, "⚠️ خطا در دریافت فایل.", msg_id)
                    return
                stable_dir = os.path.join(tempfile.gettempdir(), f"merge_{cid}")
                os.makedirs(stable_dir, exist_ok=True)
                stable_path = os.path.join(stable_dir, f"part_{len(state['files'])}.pdf")
                os.replace(tmp_path, stable_path)
                state["files"].append(stable_path)
                user_state[cid] = state
                send(cid, f"✅ فایل {len(state['files'])} دریافت شد. "
                          f"فایل بعدی را بفرستید یا «تمام» بنویسید.", msg_id)
            return

        with tempfile.TemporaryDirectory() as tmpdir:
            in_path = os.path.join(tmpdir, "input.pdf")
            if not download_file(doc["file_id"], in_path):
                send(cid, "⚠️ خطا در دریافت فایل.", msg_id)
                return
            try:
                total, has_text = get_pdf_info(in_path)
            except Exception as e:
                send(cid, f"⚠️ PDF معتبر نیست: {str(e)[:80]}", msg_id)
                return

            stable_dir = os.path.join(tempfile.gettempdir(), f"pdf_{cid}")
            os.makedirs(stable_dir, exist_ok=True)
            stable_path = os.path.join(stable_dir, "current.pdf")
            os.replace(in_path, stable_path)

            user_state[cid] = {"action": "await_pages", "path": stable_path,
                               "total": total}
            note = "" if has_text else "\n⚠️ توجه: این PDF ممکن است اسکن‌شده باشد و متن قابل کپی نداشته باشد."
            send(cid,
                 f"📄 PDF دریافت شد ({total} صفحه).{note}\n\n"
                 "برای تقطیع، بازه صفحات را بفرستید. مثال:\n"
                 "• «5-10» → صفحات ۵ تا ۱۰\n"
                 "• «1,3,5-7» → صفحات ۱ و ۳ و ۵ تا ۷\n\n"
                 "یا برای دریافت کل فایل بدون تغییر، بنویسید «همه».\n"
                 "برای لغو: «لغو»",
                 msg_id)
        return

    # ---------- پردازش پاسخ متنی حالت‌ها ----------
    if state.get("action") == "await_pages" and txt:
        if txt == "همه":
            try:
                send_document(cid, state["path"], caption="📄 فایل PDF شما",
                              reply_to=msg_id)
                if not check_subscription(cid):
                    consume_quota(cid)
                user_state.pop(cid, None)
            except Exception as e:
                send(cid, f"⚠️ خطا: {str(e)[:80]}", msg_id)
            return

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "extracted.pdf")
            try:
                _, count = extract_pages(state["path"], out_path, txt)
            except ValueError as e:
                send(cid, f"⚠️ {e}\nدوباره بفرستید یا «لغو» بزنید.", msg_id)
                return
            except Exception as e:
                send(cid, f"⚠️ خطا: {str(e)[:80]}", msg_id)
                return

            send_document(cid, out_path,
                          caption=f"✅ {count} صفحه استخراج شد (متن حفظ شده).",
                          reply_to=msg_id)
            if not check_subscription(cid):
                consume_quota(cid)
            user_state.pop(cid, None)
            try:
                os.remove(state["path"])
            except Exception:
                pass
        return

    if state.get("action") == "merge_collect" and txt == "تمام":
        files = state.get("files", [])
        if len(files) < 2:
            send(cid, "⚠️ حداقل دو فایل PDF لازم است. فایل بعدی را بفرستید یا «لغو» بزنید.", msg_id)
            return
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "merged.pdf")
            try:
                _, count = merge_pdfs(files, out_path)
            except Exception as e:
                send(cid, f"⚠️ خطا در ادغام: {str(e)[:80]}", msg_id)
                return
            send_document(cid, out_path,
                          caption=f"✅ {count} صفحه از {len(files)} فایل ادغام شد (متن حفظ شده).",
                          reply_to=msg_id)
            if not check_subscription(cid):
                consume_quota(cid)
            for f in files:
                try:
                    os.remove(f)
                except Exception:
                    pass
            user_state.pop(cid, None)
        return

    # ---------- عکس ----------
    photos = m.get("photo")
    if photos:
        allowed, remaining = can_use(cid)
        if not allowed:
            send(cid, "⛔ سهمیه رایگان تمام شده.", msg_id)
            return
        file_id = photos[-1]["file_id"]
        with tempfile.TemporaryDirectory() as tmpdir:
            in_path = os.path.join(tmpdir, "in.jpg")
            out_path = os.path.join(tmpdir, "out.jpg")
            if not download_file(file_id, in_path):
                send(cid, "⚠️ خطا در دریافت فایل.", msg_id)
                return
            try:
                compress_image(in_path, out_path, quality=50)
                send_photo(cid, out_path, caption="✅ عکس فشرده شد.", reply_to=msg_id)
                if not check_subscription(cid):
                    consume_quota(cid)
                    if isinstance(remaining, int):
                        send(cid, f"🔋 سهمیه باقی‌مانده: {remaining - 1}", msg_id)
            except Exception as e:
                send(cid, f"⚠️ خطا: {str(e)[:80]}", msg_id)
        return

    # ---------- متن → QR ----------
    if txt:
        if txt.startswith("http"):
            with tempfile.TemporaryDirectory() as tmpdir:
                out_path = os.path.join(tmpdir, "qr.png")
                try:
                    generate_qr(txt, out_path)
                    send_photo(cid, out_path, caption="✅ QR ساخته شد.", reply_to=msg_id)
                except Exception as e:
                    send(cid, f"⚠️ خطا: {str(e)[:80]}", msg_id)
        else:
            send(cid, "لطفاً PDF یا عکس بفرستید، یا دکمه «📋 منو» را بزنید.", msg_id)


# ---------- پردازش callback_query ----------
def handle_callback(cq):
    cq_id = cq["id"]
    cid = cq["from"]["id"]
    msg = cq.get("message", {})
    msg_id = msg.get("message_id")
    data = cq.get("data", "")

    answer_callback(cq_id)

    if data == "menu_extract":
        send(cid,
             "📄 برای تقطیع PDF:\n"
             "1) یک فایل PDF بفرستید.\n"
             "2) سپس بازه صفحات را بفرستید. مثال: 5-10 یا 1,3,5-7",
             msg_id)
    elif data == "menu_merge":
        user_state[cid] = {"action": "merge_collect", "files": []}
        send(cid,
             "🔗 حالت ادغام فعال شد.\n"
             "چند فایل PDF بفرستید. وقتی تمام شد، بنویسید «تمام».\n"
             "برای لغو: «لغو»",
             msg_id)
    elif data == "menu_compress":
        send(cid, "🖼 یک عکس بفرستید تا فشرده‌اش کنم.", msg_id)
    elif data == "menu_qr":
        send(cid, "🔳 یک لینک یا متن بفرستید تا QR بسازم.", msg_id)
    elif data == "menu_price":
        send(cid, get_prices(), msg_id)
    elif data == "menu_account":
        if check_subscription(cid):
            status = "💎 اشتراک ویژه فعال"
        else:
            remaining = get_remaining_quota(cid, config.FREE_LIMIT)
            status = f"🆓 رایگان - سهمیه: {remaining} از {config.FREE_LIMIT}"
        send(cid, f"👤 حساب شما\nوضعیت: {status}", msg_id)
    else:
        send(cid, "⚠️ گزینه ناشناخته.", msg_id)


# ---------- حلقه polling ----------
def bot_loop():
    offset = 0
    print("🤖 FileYar bot polling started...", flush=True)
    while True:
        try:
            res = api(
                "getUpdates",
                offset=offset,
                timeout=30,
                limit=100,
                allowed_updates=["message", "callback_query"],
            )
            if not res.get("ok"):
                time.sleep(3)
                continue
            for u in res.get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message")
                cq = u.get("callback_query")
                try:
                    if msg:
                        handle_message(msg)
                    elif cq:
                        handle_callback(cq)
                except Exception as e:
                    print(f"[HANDLER ERROR] {e}", flush=True)
        except Exception as e:
            print(f"[LOOP ERROR] {e}", flush=True)
            time.sleep(3)


if __name__ == "__main__":
    init_db()
    threading.Thread(target=bot_loop, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    web_app.run(host="0.0.0.0", port=port)
