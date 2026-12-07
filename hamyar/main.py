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
from services.image_tools import compress_image, generate_qr, images_to_pdf
from services.pdf_tools import merge_pdfs, pdf_to_images
from services.ocr_tool import extract_text

API_BASE = f"https://api.splus.ir/bot{config.BOT_TOKEN}"

web_app = Flask(__name__)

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
            if caption: data["caption"] = caption
            if reply_to: data["reply_to_message_id"] = reply_to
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
            if caption: data["caption"] = caption
            if reply_to: data["reply_to_message_id"] = reply_to
            r = requests.post(f"{API_BASE}/sendDocument", data=data,
                              files={"document": f}, timeout=180)
            return r.json()
    except Exception as e:
        print(f"[SEND DOC ERROR] {e}", flush=True)
        return {"ok": False}

def get_file_url(file_id):
    """آدرس دانلود فایل را از سروش می‌گیرد"""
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
        return  # مسدود

    txt = (m.get("text") or "").strip()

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
        send(cid,
             f"سلام {first_name}! 👋\nبه فایل‌یار خوش آمدید.\n\n"
             f"وضعیت: {status}\n\n"
             "• عکس بفرستید تا فشرده کنم\n"
             "• متن بفرستید تا QR بسازم\n"
             "• «قیمت» بفرستید تا قیمت‌های لحظه‌ای بگیرید",
             msg_id)
        return

    # ---------- قیمت ----------
    if txt == "قیمت":
        send(cid, get_prices(), msg_id)
        return

    # ---------- عکس ----------
    photos = m.get("photo")
    if photos:
        allowed, remaining = can_use(cid)
        if not allowed:
            send(cid, "⛔ سهمیه رایگان تمام شده. لطفاً اشتراک تهیه کنید.", msg_id)
            return
        # بزرگترین سایز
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

    # ---------- متن → QR یا ترجمه ----------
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
            send(cid, "لطفاً عکس بفرستید یا لینک بدهید.", msg_id)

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

# ---------- حلقه polling ----------
def bot_loop():
    offset = 0
    print("🤖 FileYar bot polling started...", flush=True)
    while True:
        try:
            res = api("getUpdates", offset=offset, timeout=30,
                      limit=100, allowed_updates=["message"])
            if not res.get("ok"):
                time.sleep(3)
                continue
            for u in res.get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message")
                if msg:
                    try:
                        handle_message(msg)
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
