import os
import json
import sqlite3
from datetime import datetime, timedelta

DB_NAME = os.path.join(os.path.dirname(__file__), "fileyar.db")

GRADES = ["هفتم", "هشتم", "نهم", "دهم", "یازدهم", "دوازدهم"]
FIELDS = ["ریاضی فیزیک", "علوم تجربی", "علوم انسانی", "معارف اسلامی"]
SECOND_GRADES = ["دهم", "یازدهم", "دوازدهم"]
def was_motivation_sent_today(chat_id):
    today = datetime.now().date().isoformat()
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT last_sent FROM daily_motivations WHERE chat_id=?", (chat_id,))
    row = c.fetchone()
    conn.close()
    return row and row[0] == today

def mark_motivation_sent(chat_id):
    today = datetime.now().date().isoformat()
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO daily_motivations (chat_id, last_sent) VALUES (?, ?)
                 ON CONFLICT(chat_id) DO UPDATE SET last_sent=excluded.last_sent''',
              (chat_id, today))
    conn.commit()
    conn.close()

def get_approved_users():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT chat_id, grade FROM users WHERE is_approved=1 AND is_blocked=0")
    rows = c.fetchall()
    conn.close()
    return rows
def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (chat_id INTEGER PRIMARY KEY,
                  first_name TEXT,
                  username TEXT,
                  phone TEXT,
                  grade TEXT,
                  field TEXT,
                  referrer_id INTEGER,
                  is_blocked INTEGER DEFAULT 0,
                  is_approved INTEGER DEFAULT 0,
                  created_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS subscriptions
                 (chat_id INTEGER PRIMARY KEY,
                  expires_at TEXT,
                  is_active INTEGER DEFAULT 0)''')
    c.execute('''CREATE TABLE IF NOT EXISTS daily_usage
                 (chat_id INTEGER PRIMARY KEY,
                  count INTEGER DEFAULT 0,
                  reset_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS payments
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  chat_id INTEGER,
                  amount INTEGER,
                  receipt_file_id TEXT,
                  status TEXT,
                  created_at TEXT,
                  reviewed_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS user_state
                 (chat_id INTEGER PRIMARY KEY,
                  action TEXT,
                  payload TEXT,
                  updated_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS notes
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  title TEXT,
                  kind TEXT,           -- 'note' | 'sample'
                  grade TEXT,
                  field TEXT,
                  file_id TEXT,
                  file_type TEXT,
                  uploaded_by INTEGER,
                  created_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS motivations
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  text TEXT,
                  created_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS daily_motivations
             (chat_id INTEGER PRIMARY KEY,
              last_sent TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS daily_motivations
             (chat_id INTEGER PRIMARY KEY,
              last_sent TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS referrals
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  inviter_id INTEGER,
                  invitee_id INTEGER UNIQUE,
                  purchased INTEGER DEFAULT 0,
                  created_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS withdrawals
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  chat_id INTEGER,
                  amount INTEGER,
                  card_number TEXT,
                  status TEXT,
                  created_at TEXT,
                  reviewed_at TEXT)''')
    conn.commit()
    conn.close()

# ---------- کاربران ----------
def save_user(chat_id, first_name, username):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO users (chat_id, first_name, username, created_at)
                 VALUES (?, ?, ?, ?)
                 ON CONFLICT(chat_id) DO UPDATE SET
                 first_name=excluded.first_name,
                 username=excluded.username''',
              (chat_id, first_name, username, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_user(chat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE chat_id=?", (chat_id,))
    row = c.fetchone()
    conn.close()
    return row

def update_user(chat_id, **fields):
    if not fields: return
    keys = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [chat_id]
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute(f"UPDATE users SET {keys} WHERE chat_id=?", vals)
    conn.commit()
    conn.close()

def block_user(chat_id):
    update_user(chat_id, is_blocked=1)

def approve_user(chat_id):
    update_user(chat_id, is_approved=1)

def get_all_users():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''SELECT u.chat_id, u.first_name, u.phone, u.grade, u.field,
                        u.is_blocked, u.is_approved, s.is_active, s.expires_at
                 FROM users u LEFT JOIN subscriptions s ON u.chat_id = s.chat_id
                 ORDER BY u.chat_id''')
    rows = c.fetchall()
    conn.close()
    return rows

# ---------- اشتراک ----------
def check_subscription(chat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT is_active, expires_at FROM subscriptions WHERE chat_id=?", (chat_id,))
    row = c.fetchone()
    conn.close()
    if row and row[0] == 1 and datetime.fromisoformat(row[1]) > datetime.now():
        return True
    return False

def activate_subscription(chat_id, days=30):
    expires_at = (datetime.now() + timedelta(days=days)).isoformat()
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO subscriptions (chat_id, expires_at, is_active)
                 VALUES (?, ?, 1)
                 ON CONFLICT(chat_id) DO UPDATE SET
                 expires_at=excluded.expires_at, is_active=1''',
              (chat_id, expires_at))
    conn.commit()
    conn.close()

def get_subscription_expiry(chat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT expires_at FROM subscriptions WHERE chat_id=? AND is_active=1", (chat_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else None

# ---------- سهمیه ----------
def get_remaining_quota(chat_id, limit):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    now = datetime.now()
    c.execute("SELECT count, reset_at FROM daily_usage WHERE chat_id=?", (chat_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return limit
    count, reset_at_str = row
    if now >= datetime.fromisoformat(reset_at_str):
        conn.close()
        return limit
    conn.close()
    return max(0, limit - count)

def consume_quota(chat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    now = datetime.now()
    reset_at = now + timedelta(hours=24)
    c.execute("SELECT count, reset_at FROM daily_usage WHERE chat_id=?", (chat_id,))
    row = c.fetchone()
    if row:
        count, old_reset_str = row
        if now >= datetime.fromisoformat(old_reset_str):
            c.execute("UPDATE daily_usage SET count=1, reset_at=? WHERE chat_id=?",
                      (reset_at.isoformat(), chat_id))
        else:
            c.execute("UPDATE daily_usage SET count=count+1 WHERE chat_id=?", (chat_id,))
    else:
        c.execute("INSERT INTO daily_usage (chat_id, count, reset_at) VALUES (?, 1, ?)",
                  (chat_id, reset_at.isoformat()))
    conn.commit()
    conn.close()

# ---------- state ----------
def set_state(chat_id, action, payload=None):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO user_state (chat_id, action, payload, updated_at)
                 VALUES (?, ?, ?, ?)
                 ON CONFLICT(chat_id) DO UPDATE SET
                 action=excluded.action, payload=excluded.payload, updated_at=excluded.updated_at''',
              (chat_id, action, json.dumps(payload or []), datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_state(chat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT action, payload FROM user_state WHERE chat_id=?", (chat_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        return None, None
    return row[0], json.loads(row[1])

def clear_state(chat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM user_state WHERE chat_id=?", (chat_id,))
    conn.commit()
    conn.close()

# ---------- پرداخت ----------
def add_payment(chat_id, amount, receipt_file_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO payments (chat_id, amount, receipt_file_id, status, created_at)
                 VALUES (?, ?, ?, 'pending', ?)''',
              (chat_id, amount, receipt_file_id, datetime.now().isoformat()))
    conn.commit()
    pid = c.lastrowid
    conn.close()
    return pid

def get_pending_payments():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''SELECT p.id, p.chat_id, p.amount, p.receipt_file_id, u.first_name
                 FROM payments p LEFT JOIN users u ON p.chat_id = u.chat_id
                 WHERE p.status='pending' ORDER BY p.id''')
    rows = c.fetchall()
    conn.close()
    return rows

def get_payment(pid):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT * FROM payments WHERE id=?", (pid,))
    row = c.fetchone()
    conn.close()
    return row

def set_payment_status(pid, status):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("UPDATE payments SET status=?, reviewed_at=? WHERE id=?",
              (status, datetime.now().isoformat(), pid))
    conn.commit()
    conn.close()

# ---------- جزوه/نمونه سوال ----------
def add_note(title, kind, grade, field, file_id, file_type, uploaded_by):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO notes (title, kind, grade, field, file_id, file_type, uploaded_by, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
              (title, kind, grade, field, file_id, file_type, uploaded_by, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_notes(kind, grade, field):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    if field:
        c.execute('''SELECT id, title, file_id, file_type FROM notes
                     WHERE kind=? AND grade=? AND (field=? OR field IS NULL OR field='')
                     ORDER BY id DESC''', (kind, grade, field))
    else:
        c.execute('''SELECT id, title, file_id, file_type FROM notes
                     WHERE kind=? AND grade=? ORDER BY id DESC''', (kind, grade))
    rows = c.fetchall()
    conn.close()
    return rows

def get_note(nid):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT * FROM notes WHERE id=?", (nid,))
    row = c.fetchone()
    conn.close()
    return row

def delete_note(nid):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM notes WHERE id=?", (nid,))
    conn.commit()
    conn.close()

def rename_note(nid, new_title):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("UPDATE notes SET title=? WHERE id=?", (new_title, nid))
    conn.commit()
    conn.close()

# ---------- جملات انگیزشی ----------
def add_motivation(text):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("INSERT INTO motivations (text, created_at) VALUES (?, ?)",
              (text, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def list_motivations():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, text FROM motivations ORDER BY id DESC")
    rows = c.fetchall()
    conn.close()
    return rows

def delete_motivation(mid):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM motivations WHERE id=?", (mid,))
    conn.commit()
    conn.close()

def get_random_motivation():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT text FROM motivations ORDER BY RANDOM() LIMIT 1")
    row = c.fetchone()
    conn.close()
    return row[0] if row else "امروز روز توست! ✨"

# ---------- دعوت ----------
def add_referral(inviter_id, invitee_id):
    if inviter_id == invitee_id: return
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        c.execute('''INSERT OR IGNORE INTO referrals (inviter_id, invitee_id, purchased, created_at)
                     VALUES (?, ?, 0, ?)''',
                  (inviter_id, invitee_id, datetime.now().isoformat()))
        conn.commit()
    except Exception as e:
        print(f"[REFERRAL ERROR] {e}", flush=True)
    conn.close()

def mark_referral_purchased(invitee_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("UPDATE referrals SET purchased=1 WHERE invitee_id=?", (invitee_id,))
    conn.commit()
    conn.close()

def get_referral_stats(inviter_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT COUNT(*), SUM(purchased) FROM referrals WHERE inviter_id=?", (inviter_id,))
    row = c.fetchone()
    conn.close()
    total = row[0] or 0
    purchased = row[1] or 0
    from config import REFERRAL_BONUS
    return total, purchased, purchased * REFERRAL_BONUS

# ---------- تسویه ----------
def add_withdrawal(chat_id, amount, card_number):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO withdrawals (chat_id, amount, card_number, status, created_at)
                 VALUES (?, ?, ?, 'pending', ?)''',
              (chat_id, amount, card_number, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_pending_withdrawals():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''SELECT w.id, w.chat_id, w.amount, w.card_number, u.first_name
                 FROM withdrawals w LEFT JOIN users u ON w.chat_id = u.chat_id
                 WHERE w.status='pending' ORDER BY w.id''')
    rows = c.fetchall()
    conn.close()
    return rows

def set_withdrawal_status(wid, status):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("UPDATE withdrawals SET status=?, reviewed_at=? WHERE id=?",
              (status, datetime.now().isoformat(), wid))
    conn.commit()
    conn.close()

def get_withdrawn_total(chat_id):
    """مجموع مبالغ تسویه‌شده (approved) کاربر"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT COALESCE(SUM(amount),0) FROM withdrawals WHERE chat_id=? AND status='approved'",
              (chat_id,))
    row = c.fetchone()
    conn.close()
    return row[0]

def get_pending_withdrawal_total(chat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT COALESCE(SUM(amount),0) FROM withdrawals WHERE chat_id=? AND status='pending'",
              (chat_id,))
    row = c.fetchone()
    conn.close()
    return row[0]
