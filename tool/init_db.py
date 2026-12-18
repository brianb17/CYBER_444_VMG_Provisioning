#!/usr/bin/env python3
import os
import sqlite3

DB_PATH = os.environ.get("CMDB_PATH", "/opt/vmg-provisioning/state/cmdb.db")
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

cur.execute("""
CREATE TABLE IF NOT EXISTS inventory (
    vmid INTEGER PRIMARY KEY,
    hostname TEXT UNIQUE NOT NULL,
    offering TEXT NOT NULL,
    owner TEXT NOT NULL,
    ip_address TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    requester TEXT NOT NULL,
    action TEXT NOT NULL,
    offering TEXT NOT NULL,
    hostname TEXT NOT NULL,
    approver TEXT,
    status TEXT NOT NULL,
    reason TEXT,
    timestamp TEXT NOT NULL
)
""")

conn.commit()
conn.close()
print(f"[+] Initialized SQLite database at {DB_PATH}")
