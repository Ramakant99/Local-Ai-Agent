import sqlite3
import json
import os
from datetime import datetime
from backend.tools import get_workspace_root

def get_db_path():
    try:
        return os.path.join(get_workspace_root(), "workspace_assistant.db")
    except Exception:
        return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "workspace_assistant.db")

def get_db_connection():
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Sessions table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """)
    
    # Messages table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        sender TEXT NOT NULL,
        recipient TEXT,
        content TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        tool_calls TEXT,
        FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
    )
    """)
    
    # File hashes table for incremental indexing
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS file_index (
        path TEXT PRIMARY KEY,
        hash TEXT NOT NULL,
        last_indexed TEXT NOT NULL
    )
    """)
    
    conn.commit()
    conn.close()

def create_session(session_id: str, name: str):
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.execute(
        "INSERT INTO sessions (id, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (session_id, name, now, now)
    )
    conn.commit()
    conn.close()

def list_sessions():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sessions ORDER BY updated_at DESC")
    sessions = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return sessions

def delete_session(session_id: str):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    cursor.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
    conn.commit()
    conn.close()

def save_message(session_id: str, sender: str, recipient: str, content: str, tool_calls: list = None):
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    tool_calls_json = json.dumps(tool_calls) if tool_calls else None
    
    cursor.execute(
        "INSERT INTO messages (session_id, sender, recipient, content, timestamp, tool_calls) VALUES (?, ?, ?, ?, ?, ?)",
        (session_id, sender, recipient, content, now, tool_calls_json)
    )
    cursor.execute(
        "UPDATE sessions SET updated_at = ? WHERE id = ?",
        (now, session_id)
    )
    conn.commit()
    conn.close()

def get_session_messages(session_id: str):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM messages WHERE session_id = ? ORDER BY id ASC", (session_id,))
    messages = []
    for row in cursor.fetchall():
        d = dict(row)
        if d["tool_calls"]:
            d["tool_calls"] = json.loads(d["tool_calls"])
        messages.append(d)
    conn.close()
    return messages

# File index utilities
def get_indexed_files():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT path, hash FROM file_index")
    files = {row["path"]: row["hash"] for row in cursor.fetchall()}
    conn.close()
    return files

def update_file_index(path: str, file_hash: str):
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.execute(
        "INSERT OR REPLACE INTO file_index (path, hash, last_indexed) VALUES (?, ?, ?)",
        (path, file_hash, now)
    )
    conn.commit()
    conn.close()

def remove_from_file_index(path: str):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM file_index WHERE path = ?", (path,))
    conn.commit()
    conn.close()
