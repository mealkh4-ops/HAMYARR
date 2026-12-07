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
    init_db, save_user, get_user, check_subscription,
    get_remaining_quota, consume_quota, activate_subscription,
    block_user, get_all_users,
    set_state, get_state, clear_state,
    add_category, get_categories, delete_category, rename_category,
    add_note, get_notes_by_category, get_note, delete_note, rename_note,
)
from handlers.menu import (
    handle_command, handle_photo, handle_document, handle_text_qr,
    menu_text, can_use,
)

API_BASE = f"https://api.splus.ir/bot{config.BOT_TOKEN}"
web_app = Flask(__name__)

@web_app.route('/')
@web_app.route('/health')
def health():
    return "FileYar bot is running", 200

# ================== API ==================
def api(method, **params):
    url = f"{API_BASE}/{method}"
    try:
        r = requests.post(url, json=params, timeout=60)
        try:
            data = r.json()
        except Exception:
            print(f"[API NON-JSON] {method} status={r.status_code} body={r.text[:200]}", flush=True)
            return {"ok": False, "description": f"non-json status={r.status_code}"}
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
    p = {"chat_id": chat_id, "text": text,
         "reply_markup": {"inline_keyboard": buttons}}
    if reply_to: p["reply_to_message_id"] = reply_to
    return api("sendMessage", **p)

def edit_message(chat_id, message_id, text, buttons=None):
    p = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if buttons:
        p["reply_markup"] = {"inline_keyboard": buttons}
    return api("editMessageText", **p)

def answer_callback(callback_id, text=""):
    return api("answerCallbackQuery", callback_query_id=callback_id, text=text)

def send_photo(chat_id, path, caption=None, reply_to=None):
    try:
        with open(path, 'rb') as f:
            data = {"chat_id": chat_id}
            if caption: data["caption"] = caption
            if reply_to: data["reply_to_message_id"] = reply_to
            r = requests.post(f"{API_BASE}/sendPhoto", data=data,
                              files={"photo": f}, timeout=120)
            j = r.json()
            if not j.get("ok"):
                print(f"[SEND PHOTO NOT OK] {j}", flush=True)
            return j
    except Exception as e:
        print(f"[SEND PHOTO EXC] {e}", flush=True)
        return {"ok": False}

def send_document(chat_id, path, caption=None, reply_to=None):
    try:
        with open(path, 'rb') as f:
            data = {"chat_id": chat_id}
            if caption: data["caption"] = caption
            if reply_to: data["reply_to_message_id"] = reply_to
            r = requests.post(f"{API_BASE}/sendDocument", data=data,
                              files={"document": f}, timeout=180)
            j = r.json()
            if not j.get("ok"):
                print(f"[SEND DOC NOT OK] {j}", flush=True)
            return j
    except Exception as e:
        print(f"[SEND DOC EXC] {e}", flush=True)
        return {"ok": False}

def send_document_by_id(chat_id, file_id, caption=None, reply_to=None):
    p = {"chat_id": chat_id, "document": file_id}
    if caption: p["caption"] = caption
    if reply_to: p["reply_to_message_id"] = reply_to
    return api("sendDocument", **p)

def get_file_url(file_id):
    res = api("getFile", file_id=file_id)
    if not res.get("ok"):
        return None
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
        print(f"[DOWNLOAD] {e}", flush=True)
        return False

# ================== قیمت ==================
def get_prices():
    try:
        r = requests.get("https://call1.tgju.org/ajax.json",
                         timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        cur = r.json().get("current", {})
        def find(*keys):
            for k in keys:
                p = cur.get(k, {}).get("p", "")
                if p and p != "0": return p
            return "—"
        return (
            "💰 قیمت‌های لحظه‌ای\n"
            f"💵 دلار: {find('price_dollar_rl', 'dollar_rl')} ریال\n"
            f"🥇 طلا: {find('geram18')} ریال\n"
            f"🪙 سکه: {find('sekee', 'sekke_emami')} ریال"
        )
    except Exception as e:
        return f"⚠️ خطا: {e}"

# ================== منوها ==================
def show_user_menu(chat_id, msg_id=None):
    buttons = [
        [{"text": "📚 جزوه‌ها", "callback_data": "user:categories"}],
        [{"text": "🖼 عکس به PDF", "callback_data": "user:img2pdf"}],
        [{"text": "📄 PDF به عکس", "callback_data": "user:pdf2img"}],
        [{"text": "🔗 ساخت QR", "callback_data": "user:qr"}],
        [{"text": "👤 حساب من", "callback_data": "user:account"}],
    ]
    text = "📎 منوی فایل‌یار\nیک گزینه را انتخاب کنید:"
    if msg_id:
        res = edit_message(chat_id, msg_id, text, buttons)
        if not res.get("ok"):
            send_inline(chat_id, text, buttons)
    else:
        send_inline(chat_id, text, buttons)

def show_admin_menu(chat_id, msg_id=None):
    buttons = [
        [{"text": "📂 مدیریت دسته‌بندی‌ها", "callback_data": "adm:cats"}],
        [{"text": "📝 مدیریت جزوه‌ها", "callback_data": "adm:notes"}],
        [{"text": "➕ افزودن دسته‌بندی", "callback_data": "adm:addcat"}],
        [{"text": "⬆️ آپلود جزوه جدید", "callback_data": "adm:upload"}],
        [{"text": "👥 کاربران", "callback_data": "adm:users"}],
        [{"text": "📊 آمار", "callback_data": "adm:stats"}],
        [{"text": "📢 پیام همگانی", "callback_data": "adm:broadcast"}],
    ]
    text = "🛠 پنل مدیریت فایل‌یار"
    if msg_id:
        res = edit_message(chat_id, msg_id, text, buttons)
        if not res.get("ok"):
            send_inline(chat_id, text, buttons)
    else:
        send_inline(chat_id, text, buttons)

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

    is_admin = (chat_id == config.ADMIN_ID)

    # ---------- کاربر ----------
    if data == "user:menu":
        show_user_menu(chat_id, msg_id); return
    if data == "user:categories":
        cats = get_categories()
        if not cats:
            send(chat_id, "هنوز دسته‌بندی‌ای ساخته نشده.", msg_id); return
        buttons = [[{"text": f"📁 {name}", "callback_data": f"user:cat:{cid}"}]
                   for cid, name in cats]
        buttons.append([{"text": "🔙 بازگشت", "callback_data": "user:menu"}])
        edit_message(chat_id, msg_id, "📚 دسته‌بندی‌ها:", buttons); return
    if data.startswith("user:cat:"):
        cat_id = int(data.split(":")[2])
        notes = get_notes_by_category(cat_id)
        if not notes:
            send(chat_id, "در این دسته جزوه‌ای نیست.", msg_id); return
        buttons = [[{"text": f"📄 {t}", "callback_data": f"user:note:{nid}"}]
                   for nid, t, fid, ft in notes]
        buttons.append([{"text": "🔙 بازگشت", "callback_data": "user:categories"}])
        edit_message(chat_id, msg_id, "جزوه‌های این دسته:", buttons); return
    if data.startswith("user:note:"):
        note_id = int(data.split(":")[2])
        note = get_note(note_id)
        if note:
            send_document_by_id(chat_id, note[3], caption=f"📄 {note[1]}", reply_to=msg_id)
        return
    if data == "user:img2pdf":
        set_state(chat_id, "img2pdf", [])
        send(chat_id, "🖼 عکس‌ها را بفرستید. /done برای ساخت PDF.", msg_id); return
    if data == "user:pdf2img":
        set_state(chat_id, "pdf2img_wait", [])
        send(chat_id, "📄 یک PDF بفرستید.", msg_id); return
    if data == "user:qr":
        set_state(chat_id, "qr_wait", [])
        send(chat_id, "🔗 لینک یا متن را بفرستید.", msg_id); return
    if data == "user:account":
        if check_subscription(chat_id):
            text = "💎 اشتراک ویژه فعال"
        else:
            rem = get_remaining_quota(chat_id, config.FREE_LIMIT)
            text = f"🆓 رایگان - سهمیه: {rem}/{config.FREE_LIMIT}"
        buttons = [[{"text": "🔙 بازگشت", "callback_data": "user:menu"}]]
        edit_message(chat_id, msg_id, text, buttons); return

    # ---------- ادمین ----------
    if not is_admin:
        return
    if data == "adm:menu":
        show_admin_menu(chat_id, msg_id); return
    if data == "adm:cats":
        cats = get_categories()
        buttons = [[{"text": f"📁 {name}", "callback_data": f"adm:catview:{cid}"}]
                   for cid, name in cats]
        buttons.append([{"text": "➕ افزودن", "callback_data": "adm:addcat"}])
        buttons.append([{"text": "🔙 بازگشت", "callback_data": "adm:menu"}])
        edit_message(chat_id, msg_id, "📂 دسته‌بندی‌ها:", buttons); return
    if data.startswith("adm:catview:"):
        cat_id = int(data.split(":")[2])
        buttons = [
            [{"text": "✏️ تغییر نام", "callback_data": f"adm:rencat:{cat_id}"}],
            [{"text": "🗑 حذف دسته", "callback_data": f"adm:delcat:{cat_id}"}],
            [{"text": "🔙 بازگشت", "callback_data": "adm:cats"}],
        ]
        edit_message(chat_id, msg_id, "مدیریت دسته:", buttons); return
    if data.startswith("adm:rencat:"):
        cat_id = int(data.split(":")[2])
        set_state(chat_id, "rename_category", {"cat_id": cat_id})
        send(chat_id, "نام جدید دسته را بفرستید.", msg_id); return
    if data.startswith("adm:delcat:"):
        cat_id = int(data.split(":")[2])
        delete_category(cat_id)
        send(chat_id, "✅ دسته حذف شد.", msg_id)
        show_admin_menu(chat_id); return
    if data == "adm:addcat":
        set_state(chat_id, "add_category", [])
        send(chat_id, "نام دسته جدید را بفرستید.", msg_id); return
    if data == "adm:notes":
        cats = get_categories()
        if not cats:
            send(chat_id, "اول یک دسته بسازید.", msg_id); return
        buttons = [[{"text": f"📁 {name}", "callback_data": f"adm:catnotes:{cid}"}]
                   for cid, name in cats]
        buttons.append([{"text": "🔙 بازگشت", "callback_data": "adm:menu"}])
        edit_message(chat_id, msg_id, "دسته را انتخاب کنید:", buttons); return
    if data.startswith("adm:catnotes:"):
        cat_id = int(data.split(":")[2])
        notes = get_notes_by_category(cat_id)
        buttons = [[{"text": f"📄 {t}", "callback_data": f"adm:noteview:{nid}"}]
                   for nid, t, fid, ft in notes]
        buttons.append([{"text": "⬆️ آپلود جدید", "callback_data": f"adm:upload:{cat_id}"}])
        buttons.append([{"text": "🔙 بازگشت", "callback_data": "adm:notes"}])
        edit_message(chat_id, msg_id, "جزوه‌ها:", buttons); return
    if data.startswith("adm:noteview:"):
        note_id = int(data.split(":")[2])
        buttons = [
            [{"text": "✏️ تغییر عنوان", "callback_data": f"adm:rennote:{note_id}"}],
            [{"text": "🗑 حذف", "callback_data": f"adm:delnote:{note_id}"}],
            [{"text": "🔙 بازگشت", "callback_data": "adm:notes"}],
        ]
        edit_message(chat_id, msg_id, "مدیریت جزوه:", buttons); return
    if data.startswith("adm:rennote:"):
        note_id = int(data.split(":")[2])
        set_state(chat_id, "rename_note", {"note_id": note_id})
        send(chat_id, "عنوان جدید را بفرستید.", msg_id); return
    if data.startswith("adm:delnote:"):
        note_id = int(data.split(":")[2])
        delete_note(note_id)
        send(chat_id, "✅ جزوه حذف شد.", msg_id)
        show_admin_menu(chat_id); return
    if data == "adm:upload" or data.startswith("adm:upload:"):
        if data.startswith("adm:upload:") and data != "adm:upload":
            cat_id = int(data.split(":")[2])
            set_state(chat_id, "upload_note_wait_file", {"cat_id": cat_id})
            send(chat_id, "📄 فایل یا عکس جزوه را بفرستید.", msg_id)
        else:
            cats = get_categories()
            if not cats:
                send(chat_id, "اول یک دسته بسازید.", msg_id); return
            buttons = [[{"text": f"📁 {name}", "callback_data": f"adm:upload:{cid}"}]
                       for cid, name in cats]
            edit_message(chat_id, msg_id, "دسته را انتخاب کنید:", buttons)
        return
    if data == "adm:users":
        rows = get_all_users()
        text = "👥 کاربران:\n" + "\n".join(
            f"{'🚫' if r[3] else '✅'} {r[0]} | {r[1]}" for r in rows[:30]
        )
        buttons = [[{"text": "🔙 بازگشت", "callback_data": "adm:menu"}]]
        edit_message(chat_id, msg_id, text or "خالی", buttons); return
    if data == "adm:stats":
        rows = get_all_users()
        subs = sum(1 for r in rows if r[4] and r[5] and datetime.fromisoformat(r[5]) > datetime.now())
        text = f"📊 آمار:\n👥 کل: {len(rows)}\n💎 اشتراک فعال: {subs}"
        buttons = [[{"text": "🔙 بازگشت", "callback_data": "adm:menu"}]]
        edit_message(chat_id, msg_id, text, buttons); return
    if data == "adm:broadcast":
        set_state(chat_id, "broadcast_wait", [])
        send(chat_id, "متن پیام همگانی را بفرستید.", msg_id); return

# ================== Message handler ==================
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
    print(f"[MSG] cid={cid} text={txt!r}", flush=True)

    # --- ادمین: /admin ---
    if cid == config.ADMIN_ID and txt == "/admin":
        show_admin_menu(cid)
        return

    # --- state های ادمین ---
    if cid == config.ADMIN_ID:
        action, payload = get_state(cid)

        if action == "add_category" and txt:
            add_category(txt)
            clear_state(cid)
            send(cid, f"✅ دسته «{txt}» ساخته شد.", msg_id)
            show_admin_menu(cid)
            return
        if action == "rename_category" and txt:
            rename_category(payload["cat_id"], txt)
            clear_state(cid)
            send(cid, f"✅ نام دسته به «{txt}» تغییر کرد.", msg_id)
            show_admin_menu(cid)
            return
        if action == "rename_note" and txt:
            rename_note(payload["note_id"], txt)
            clear_state(cid)
            send(cid, f"✅ عنوان جزوه به «{txt}» تغییر کرد.", msg_id)
            show_admin_menu(cid)
            return
        if action == "broadcast_wait" and txt:
            rows = get_all_users()
            ok = 0
            for r in rows:
                if r[3]: continue
                if send(r[0], txt).get("ok"):
                    ok += 1
                time.sleep(0.1)
            clear_state(cid)
            send(cid, f"📢 پیام به {ok} کاربر ارسال شد.", msg_id)
            return
        if action == "upload_note_wait_file":
            doc = m.get("document")
            photos = m.get("photo")
            if doc:
                file_id, ftype = doc["file_id"], "document"
            elif photos:
                file_id, ftype = photos[-1]["file_id"], "photo"
            else:
                send(cid, "لطفاً فایل یا عکس بفرستید.", msg_id); return
            set_state(cid, "upload_note_wait_title",
                      {"cat_id": payload["cat_id"], "file_id": file_id, "ftype": ftype})
            send(cid, "حالا عنوان جزوه را بفرستید.", msg_id)
            return
        if action == "upload_note_wait_title" and txt:
            add_note(txt, payload["cat_id"], payload["file_id"], payload["ftype"], cid)
            clear_state(cid)
            send(cid, f"✅ جزوه «{txt}» ذخیره شد.", msg_id)
            show_admin_menu(cid)
            return

    # --- دستورات منو ---
    if txt and txt.startswith("/"):
        if handle_command(cid, msg_id, txt, send, send_photo, send_document):
            return

    # --- /start ---
    if txt == "/start":
        show_user_menu(cid)
        return

    # --- قیمت ---
    if txt == "قیمت":
        send(cid, get_prices(), msg_id)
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

    # --- متن: QR یا راهنما ---
    if txt:
        action, _ = get_state(cid)
        if action == "qr_wait":
            if handle_text_qr(cid, msg_id, txt, send, send_photo):
                return
        send(cid, "برای مشاهده منو /start را بزنید.", msg_id)

# ================== Polling loop ==================
def bot_loop():
    offset = 0
    print("🤖 FileYar bot polling started...", flush=True)
    print(f"[DEBUG] BOT_TOKEN set: {bool(config.BOT_TOKEN)}", flush=True)
    print(f"[DEBUG] ADMIN_ID: {config.ADMIN_ID}", flush=True)
    print(f"[DEBUG] API_BASE prefix: {API_BASE[:40]}...", flush=True)

    try:
        me = requests.post(f"{API_BASE}/getMe", timeout=15).json()
        print(f"[DEBUG] getMe -> {me}", flush=True)
    except Exception as e:
        print(f"[DEBUG] getMe EXC: {e}", flush=True)

    try:
        delwh = requests.post(f"{API_BASE}/deleteWebhook", timeout=15).json()
        print(f"[DEBUG] deleteWebhook -> {delwh}", flush=True)
    except Exception as e:
        print(f"[DEBUG] deleteWebhook EXC: {e}", flush=True)

    while True:
        try:
            res = api("getUpdates", offset=offset, timeout=30, limit=100,
                      allowed_updates=["message", "callback_query"])
            ok = res.get("ok")
            cnt = len(res.get("result", []))
            desc = res.get("description", "")
            print(f"[DEBUG] getUpdates ok={ok} count={cnt} desc={desc}", flush=True)
            if not ok:
                time.sleep(3)
                continue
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