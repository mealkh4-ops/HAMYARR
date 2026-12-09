import os
import sqlite3
from datetime import datetime, timedelta

DB_NAME = os.path.join(os.path.dirname(__file__), "fileyar.db")


def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    # ---------- جداول قبلی ----------
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (chat_id INTEGER PRIMARY KEY,
                  first_name TEXT,
                  username TEXT,
                  is_blocked INTEGER DEFAULT 0,
                  created_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS subscriptions
                 (chat_id INTEGER PRIMARY KEY,
                  plan TEXT,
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
                  authority TEXT UNIQUE,
                  status TEXT,
                  created_at TEXT)''')

    # ---------- جداول جدید: درس / فصل / منابع ----------
    c.execute('''CREATE TABLE IF NOT EXISTS subjects
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  name TEXT UNIQUE NOT NULL,
                  created_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS chapters
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  subject_id INTEGER NOT NULL,
                  name TEXT NOT NULL,
                  created_at TEXT,
                  UNIQUE(subject_id, name),
                  FOREIGN KEY(subject_id) REFERENCES subjects(id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS materials
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  chapter_id INTEGER NOT NULL,
                  kind TEXT NOT NULL,            -- 'jozve' | 'sample' | 'book'
                  title TEXT,
                  file_id TEXT NOT NULL,
                  file_name TEXT,
                  uploaded_by INTEGER,
                  created_at TEXT,
                  FOREIGN KEY(chapter_id) REFERENCES chapters(id))''')

    conn.commit()
    conn.close()


# ---------- کاربران ----------
def get_user(chat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE chat_id=?", (chat_id,))
    row = c.fetchone()
    conn.close()
    return row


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


def block_user(chat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("UPDATE users SET is_blocked=1 WHERE chat_id=?", (chat_id,))
    conn.commit()
    conn.close()


def get_all_users():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''SELECT u.chat_id, u.first_name, u.username, u.is_blocked,
                        s.is_active, s.expires_at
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
    if row and row[0] == 1:
        if datetime.fromisoformat(row[1]) > datetime.now():
            return True
    return False


def activate_subscription(chat_id, plan, days=30):
    expires_at = (datetime.now() + timedelta(days=days)).isoformat()
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO subscriptions (chat_id, plan, expires_at, is_active)
                 VALUES (?, ?, ?, 1)
                 ON CONFLICT(chat_id) DO UPDATE SET
                 plan=excluded.plan, expires_at=excluded.expires_at, is_active=1''',
              (chat_id, plan, expires_at))
    conn.commit()
    conn.close()


# ---------- سهمیه روزانه ----------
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


# ---------- درس‌ها ----------
def add_subject(name):
    """درس جدید اضافه می‌کند. اگر وجود داشته باشد None برمی‌گرداند."""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO subjects (name, created_at) VALUES (?, ?)",
                  (name.strip(), datetime.now().isoformat()))
        conn.commit()
        sid = c.lastrowid
        conn.close()
        return sid
    except sqlite3.IntegrityError:
        conn.close()
        return None


def get_subject_by_name(name):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, name FROM subjects WHERE name=?", (name.strip(),))
    row = c.fetchone()
    conn.close()
    return row


def get_all_subjects():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, name FROM subjects ORDER BY name")
    rows = c.fetchall()
    conn.close()
    return rows


# ---------- فصل‌ها ----------
def add_chapter(subject_id, name):
    """فصل جدید برای یک درس. اگر تکراری باشد None برمی‌گرداند."""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO chapters (subject_id, name, created_at) VALUES (?, ?, ?)",
                  (subject_id, name.strip(), datetime.now().isoformat()))
        conn.commit()
        cid = c.lastrowid
        conn.close()
        return cid
    except sqlite3.IntegrityError:
        conn.close()
        return None


def get_chapters_by_subject(subject_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, name FROM chapters WHERE subject_id=? ORDER BY id",
              (subject_id,))
    rows = c.fetchall()
    conn.close()
    return rows


# ---------- منابع (جزوه / نمونه سوال / کتاب) ----------
def add_material(chapter_id, kind, title, file_id, file_name, uploaded_by):
    if kind not in ("jozve", "sample", "book"):
        raise ValueError("نوع فایل نامعتبر است.")
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO materials
                 (chapter_id, kind, title, file_id, file_name, uploaded_by, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?)''',
              (chapter_id, kind, title, file_id, file_name, uploaded_by,
               datetime.now().isoformat()))
    conn.commit()
    mid = c.lastrowid
    conn.close()
    return mid


def get_materials(chapter_id, kind):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''SELECT id, title, file_id, file_name
                 FROM materials
                 WHERE chapter_id=? AND kind=?
                 ORDER BY id DESC''',
              (chapter_id, kind))
    rows = c.fetchall()
    conn.close()
    return rows


def delete_material(material_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM materials WHERE id=?", (material_id,))
    conn.commit()
    conn.close()