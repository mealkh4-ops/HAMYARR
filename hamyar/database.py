import os
import json
import sqlite3
from datetime import datetime, timedelta

DB_NAME = os.path.join(os.path.dirname(__file__), "fileyar.db")

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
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
    c.execute('''CREATE TABLE IF NOT EXISTS user_state
                 (chat_id INTEGER PRIMARY KEY,
                  action TEXT,
                  payload TEXT,
                  updated_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS categories
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  name TEXT UNIQUE,
                  parent_id INTEGER DEFAULT NULL,
                  created_at TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS notes
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  title TEXT,
                  category_id INTEGER,
                  file_id TEXT,
                  file_type TEXT,
                  uploaded_by INTEGER,
                  created_at TEXT)''')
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
                 action=excluded.action,
                 payload=excluded.payload,
                 updated_at=excluded.updated_at''',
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

# ---------- دسته‌بندی ----------
def add_category(name):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO categories (name, parent_id, created_at) VALUES (?, NULL, ?)",
              (name, datetime.now().isoformat()))
    conn.commit()
    c.execute("SELECT id FROM categories WHERE name=?", (name,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else None

def get_categories():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, name FROM categories ORDER BY name")
    rows = c.fetchall()
    conn.close()
    return rows

def delete_category(cat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM notes WHERE category_id=?", (cat_id,))
    c.execute("DELETE FROM categories WHERE id=?", (cat_id,))
    conn.commit()
    conn.close()

def rename_category(cat_id, new_name):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("UPDATE categories SET name=? WHERE id=?", (new_name, cat_id))
    conn.commit()
    conn.close()

# ---------- جزوه‌ها ----------
def add_note(title, category_id, file_id, file_type, uploaded_by):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO notes (title, category_id, file_id, file_type, uploaded_by, created_at)
                 VALUES (?, ?, ?, ?, ?, ?)''',
              (title, category_id, file_id, file_type, uploaded_by, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_notes_by_category(cat_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, title, file_id, file_type FROM notes WHERE category_id=? ORDER BY id DESC",
              (cat_id,))
    rows = c.fetchall()
    conn.close()
    return rows

def get_note(note_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, title, category_id, file_id, file_type FROM notes WHERE id=?", (note_id,))
    row = c.fetchone()
    conn.close()
    return row

def delete_note(note_id):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM notes WHERE id=?", (note_id,))
    conn.commit()
    conn.close()

def rename_note(note_id, new_title):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("UPDATE notes SET title=? WHERE id=?", (new_title, note_id))
    conn.commit()
    conn.close() 