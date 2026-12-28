CREATE TABLE IF NOT EXISTS lots (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    spaces INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS manual_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_code TEXT NOT NULL REFERENCES lots(code),
    business_date TEXT NOT NULL,
    entry_kind TEXT NOT NULL,
    amount_fen INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS transactions (
    txn_id TEXT PRIMARY KEY,
    lot_code TEXT NOT NULL,
    business_date TEXT NOT NULL,
    txn_type TEXT NOT NULL,
    amount_fen INTEGER NOT NULL,
    fee_fen INTEGER NOT NULL,
    occurred_at TEXT NOT NULL,
    status TEXT NOT NULL,
    memo TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'pull',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_txn_lot_date ON transactions(lot_code, business_date);
CREATE TABLE IF NOT EXISTS statement_files (
    business_date TEXT PRIMARY KEY,
    statement_version INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS statement_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    business_date TEXT NOT NULL,
    lot_code TEXT NOT NULL,
    txn_id TEXT NOT NULL,
    txn_type TEXT NOT NULL,
    signed_amount_fen INTEGER NOT NULL,
    fee_fen INTEGER NOT NULL,
    occurred_at TEXT NOT NULL,
    status TEXT NOT NULL,
    memo TEXT NOT NULL DEFAULT '',
    UNIQUE(business_date, txn_id)
);
CREATE TABLE IF NOT EXISTS reconciliations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_code TEXT NOT NULL,
    business_date TEXT NOT NULL,
    statement_version INTEGER NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    gateway_txn_count INTEGER NOT NULL DEFAULT 0,
    local_txn_count INTEGER NOT NULL DEFAULT 0,
    gateway_net_fen INTEGER NOT NULL DEFAULT 0,
    local_net_fen INTEGER NOT NULL DEFAULT 0,
    gateway_fee_fen INTEGER NOT NULL DEFAULT 0,
    local_fee_fen INTEGER NOT NULL DEFAULT 0,
    diff_count INTEGER NOT NULL DEFAULT 0,
    computed_at TEXT NOT NULL,
    UNIQUE(lot_code, business_date)
);
CREATE TABLE IF NOT EXISTS reconciliation_diffs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_code TEXT NOT NULL,
    business_date TEXT NOT NULL,
    diff_key TEXT NOT NULL,
    diff_type TEXT NOT NULL,
    txn_id TEXT NOT NULL,
    txn_type TEXT,
    local_signed_fen INTEGER,
    gateway_signed_fen INTEGER,
    local_fee_fen INTEGER,
    gateway_fee_fen INTEGER,
    detail TEXT NOT NULL DEFAULT '',
    UNIQUE(lot_code, business_date, diff_key)
);
CREATE TABLE IF NOT EXISTS manual_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_code TEXT NOT NULL,
    business_date TEXT NOT NULL,
    diff_key TEXT NOT NULL,
    decision TEXT NOT NULL,
    comment TEXT NOT NULL DEFAULT '',
    decided_by TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    decision_version INTEGER NOT NULL DEFAULT 0,
    UNIQUE(lot_code, business_date, diff_key)
);
CREATE TABLE IF NOT EXISTS webhook_events (
    event_id TEXT PRIMARY KEY,
    body_hash TEXT NOT NULL,
    event_type TEXT NOT NULL,
    received_at TEXT NOT NULL,
    receipt TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    lot_code TEXT,
    business_date TEXT,
    diff_key TEXT,
    detail TEXT NOT NULL DEFAULT ''
);
