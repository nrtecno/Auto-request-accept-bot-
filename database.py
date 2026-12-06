import sqlite3
from contextlib import contextmanager

DB_PATH = "bot_data.db"

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def init_db():
    with get_db() as db:
        # Users (bot ke saare users)
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT
            )
        """)
        # Groups/Channels jahan bot admin hai
        db.execute("""
            CREATE TABLE IF NOT EXISTS managed_chats (
                chat_id INTEGER PRIMARY KEY,
                title TEXT,
                chat_type TEXT,
                link_block_enabled INTEGER DEFAULT 0,
                added_by INTEGER
            )
        """)
        # Promotion list (Admin dwara add kiye gaye)
        db.execute("""
            CREATE TABLE IF NOT EXISTS promotions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_username TEXT,
                chat_link TEXT,
                description TEXT,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Broadcast toggle status
        db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('broadcast_on', '0')")

# ---------- User Functions ----------
def add_user(user_id, username, first_name):
    with get_db() as db:
        db.execute("INSERT OR IGNORE INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
                   (user_id, username, first_name))

def get_all_users():
    with get_db() as db:
        return db.execute("SELECT user_id FROM users").fetchall()

# ---------- Managed Chats Functions ----------
def add_managed_chat(chat_id, title, chat_type, added_by):
    with get_db() as db:
        db.execute("INSERT OR REPLACE INTO managed_chats (chat_id, title, chat_type, added_by) VALUES (?, ?, ?, ?)",
                   (chat_id, title, chat_type, added_by))

def get_managed_chats():
    with get_db() as db:
        return db.execute("SELECT * FROM managed_chats").fetchall()

def remove_managed_chat(chat_id):
    with get_db() as db:
        db.execute("DELETE FROM managed_chats WHERE chat_id = ?", (chat_id,))

def toggle_link_block(chat_id, enabled: bool):
    with get_db() as db:
        db.execute("UPDATE managed_chats SET link_block_enabled = ? WHERE chat_id = ?",
                   (1 if enabled else 0, chat_id))

def is_link_block_enabled(chat_id):
    with get_db() as db:
        row = db.execute("SELECT link_block_enabled FROM managed_chats WHERE chat_id = ?", (chat_id,)).fetchone()
        return bool(row and row["link_block_enabled"])

# ---------- Promotion Functions ----------
def add_promotion(chat_username, chat_link, description):
    with get_db() as db:
        db.execute("INSERT INTO promotions (chat_username, chat_link, description) VALUES (?, ?, ?)",
                   (chat_username, chat_link, description))

def get_promotions():
    with get_db() as db:
        return db.execute("SELECT * FROM promotions ORDER BY id DESC").fetchall()

# ---------- Settings Functions ----------
def set_setting(key, value):
    with get_db() as db:
        db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))

def get_setting(key):
    with get_db() as db:
        row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None
