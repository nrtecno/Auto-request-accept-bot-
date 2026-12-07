import os
import logging
import libsql_client

logger = logging.getLogger(__name__)

TURSO_URL = os.environ.get("TURSO_DATABASE_URL")
TURSO_TOKEN = os.environ.get("TURSO_AUTH_TOKEN")

# Client Initialize
if not TURSO_URL or not TURSO_TOKEN:
    logger.warning("Turso credentials missing! Database will not work.")
    client = None
else:
    client = libsql_client.create_client_sync(url=TURSO_URL, auth_token=TURSO_TOKEN)

def init_db():
    if not client: return
    try:
        client.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT
            )
        """)
        client.execute("""
            CREATE TABLE IF NOT EXISTS managed_chats (
                chat_id INTEGER PRIMARY KEY,
                title TEXT,
                chat_type TEXT,
                link_block_enabled INTEGER DEFAULT 0,
                added_by INTEGER
            )
        """)
        client.execute("""
            CREATE TABLE IF NOT EXISTS promotions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_username TEXT,
                chat_link TEXT,
                description TEXT
            )
        """)
        client.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        # Insert default setting
        client.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('broadcast_on', '0')")
        logger.info("Turso Database Initialized successfully.")
    except Exception as e:
        logger.error(f"Database Init Error: {e}")

def add_user(user_id, username, first_name):
    if not client: return
    client.execute("INSERT OR IGNORE INTO users (user_id, username, first_name) VALUES (?, ?, ?)", [user_id, username, first_name])

def get_all_users():
    if not client: return []
    res = client.execute("SELECT user_id FROM users")
    return res.rows

def add_managed_chat(chat_id, title, chat_type, added_by):
    if not client: return
    client.execute("INSERT OR REPLACE INTO managed_chats (chat_id, title, chat_type, added_by) VALUES (?, ?, ?, ?)", [chat_id, title, chat_type, added_by])

def get_managed_chats():
    if not client: return []
    res = client.execute("SELECT * FROM managed_chats")
    return res.rows

def remove_managed_chat(chat_id):
    if not client: return
    client.execute("DELETE FROM managed_chats WHERE chat_id = ?", [chat_id])

def toggle_link_block(chat_id, enabled: bool):
    if not client: return
    client.execute("UPDATE managed_chats SET link_block_enabled = ? WHERE chat_id = ?", [1 if enabled else 0, chat_id])

def is_link_block_enabled(chat_id):
    if not client: return False
    res = client.execute("SELECT link_block_enabled FROM managed_chats WHERE chat_id = ?", [chat_id])
    if res.rows:
        return bool(res.rows[0]["link_block_enabled"])
    return False

def add_promotion(chat_username, chat_link, description):
    if not client: return
    client.execute("INSERT INTO promotions (chat_username, chat_link, description) VALUES (?, ?, ?)", [chat_username, chat_link, description])

def get_promotions():
    if not client: return []
    res = client.execute("SELECT * FROM promotions ORDER BY id DESC")
    return res.rows

def set_setting(key, value):
    if not client: return
    client.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", [key, value])

def get_setting(key):
    if not client: return None
    res = client.execute("SELECT value FROM settings WHERE key = ?", [key])
    if res.rows:
        return res.rows[0]["value"]
    return None
