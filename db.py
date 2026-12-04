"""ชั้นข้อมูล: คุยกับ Postgres ของ Supabase ทุก query ส่งค่าผ่าน parameter ห้ามต่อสตริงเข้า query

ตาราง
  users(id, name UNIQUE)
  topics(id, title)  ->  options(id, topic_id, text, pos)
  votes(user_id, topic_id, option_id)  PRIMARY KEY (user_id, topic_id)  = 1 คน 1 โหวตต่อหัวข้อ
  auth_state(key, failed, locked_until)                                = นับครั้งที่ใส่รหัสผิด
ทุกตารางเปิด Row Level Security และไม่มี policy จึงเข้าผ่าน Supabase Data API (anon key) ไม่ได้
แอปนี้เชื่อมต่อด้วย connection string ของ database โดยตรง ซึ่งไม่ถูกจำกัดด้วย RLS
"""
import hmac
import time

import psycopg
import streamlit as st
from psycopg.errors import ForeignKeyViolation, UniqueViolation
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

import security as sec

MAX_FAILS = 5        # ใส่รหัสผิดได้กี่ครั้งก่อนถูกล็อก
LOCK_SECONDS = 300   # ล็อกกี่วินาที

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS users (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        name text NOT NULL UNIQUE,
        first_name text,
        last_name text,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS topics (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        title text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS options (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        topic_id uuid NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
        text text NOT NULL,
        pos int NOT NULL,
        UNIQUE (id, topic_id)
    )""",
    """CREATE TABLE IF NOT EXISTS votes (
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        topic_id uuid NOT NULL,
        option_id uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (user_id, topic_id),
        FOREIGN KEY (option_id, topic_id) REFERENCES options(id, topic_id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS name_requests (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
        new_name text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS auth_state (
        key text PRIMARY KEY,
        failed int NOT NULL DEFAULT 0,
        locked_until double precision NOT NULL DEFAULT 0
    )""",
    # Migrations: CREATE TABLE IF NOT EXISTS does not add columns to existing tables.
    "ALTER TABLE topics ADD COLUMN IF NOT EXISTS is_open boolean NOT NULL DEFAULT true",
    "ALTER TABLE users DROP COLUMN IF EXISTS pw_hash",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name text",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_name text",
    """UPDATE users
       SET first_name = COALESCE(NULLIF(first_name, ''), split_part(name, ' ', 1)),
           last_name = COALESCE(NULLIF(last_name, ''), CASE
               WHEN position(' ' IN name) > 0
               THEN substring(name FROM position(' ' IN name) + 1)
               ELSE ''
           END)
       WHERE first_name IS NULL OR last_name IS NULL""",
    "ALTER TABLE users ALTER COLUMN first_name SET NOT NULL",
    "ALTER TABLE users ALTER COLUMN last_name SET NOT NULL",
    "ALTER TABLE options ADD COLUMN IF NOT EXISTS pos integer NOT NULL DEFAULT 0",
    "ALTER TABLE users ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE topics ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE options ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE votes ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE name_requests ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE auth_state ENABLE ROW LEVEL SECURITY",
]


class DuplicateNameError(Exception):
    """ชื่อนี้มีคนใช้แล้ว"""


@st.cache_resource
def get_pool():
    pool = ConnectionPool(
        conninfo=st.secrets["SUPABASE_DB_URL"],
        min_size=1,
        max_size=4,
        # prepare_threshold=None: ใช้ได้กับทั้ง session และ transaction pooler ของ Supabase
        kwargs={"prepare_threshold": None, "connect_timeout": 10},
        check=ConnectionPool.check_connection,  # ตรวจว่าสายยังไม่ขาดก่อนให้ใช้
        open=True,
    )
    try:
        pool.wait(timeout=15)
        with pool.connection() as conn:
            for stmt in SCHEMA:
                conn.execute(stmt)
    except Exception:
        pool.close()
        raise
    return pool


def _run(query, params=None):
    with get_pool().connection() as conn:  # commit เมื่อจบ ถ้า error จะ rollback ให้เอง
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(query, params)
            return cur.fetchall() if cur.description else []


# ---------- การยืนยันตัวตน + ล็อกเมื่อใส่รหัสผิดหลายครั้ง ----------

def lock_remaining(key):
    rows = _run("SELECT locked_until FROM auth_state WHERE key = %(key)s", {"key": key})
    if rows and rows[0]["locked_until"]:
        return max(0, int(rows[0]["locked_until"] - time.time()))
    return 0


def _record_failure(key):
    _run(
        """
        INSERT INTO auth_state (key, failed, locked_until) VALUES (%(key)s, 1, 0)
        ON CONFLICT (key) DO UPDATE SET
            failed = CASE WHEN auth_state.failed + 1 >= %(max)s
                          THEN 0 ELSE auth_state.failed + 1 END,
            locked_until = CASE WHEN auth_state.failed + 1 >= %(max)s
                                THEN %(until)s ELSE auth_state.locked_until END
        """,
        {"key": key, "max": MAX_FAILS, "until": time.time() + LOCK_SECONDS},
    )


def _clear_failures(key):
    _run("DELETE FROM auth_state WHERE key = %(key)s", {"key": key})


def check_admin(admin_id, password, expected_id, expected_password):
    """ตรวจ ID + รหัสผ่านแอดมินจาก secrets คืน ("ok"|"bad"|"locked", วินาทีที่ถูกล็อก)"""
    key = "admin"
    secs = lock_remaining(key)
    if secs > 0:
        return "locked", secs
    # เทียบทั้งสองค่าเสมอ (ไม่ตัดจบเมื่อค่าแรกผิด) และใช้ compare_digest กัน timing attack
    id_ok = hmac.compare_digest((admin_id or "").encode("utf-8"), str(expected_id).encode("utf-8"))
    pw_ok = hmac.compare_digest((password or "").encode("utf-8"), str(expected_password).encode("utf-8"))
    if id_ok and pw_ok:
        _clear_failures(key)
        return "ok", 0
    _record_failure(key)
    secs = lock_remaining(key)
    return ("locked", secs) if secs > 0 else ("bad", 0)


# ---------- user ----------

def list_users():
    return _run(
        "SELECT id::text AS id, name, first_name, last_name FROM users ORDER BY lower(name)"
    )


def get_user(uid):
    rows = _run(
        "SELECT id::text AS id, name, first_name, last_name FROM users WHERE id = %(id)s::uuid",
        {"id": uid},
    )
    return rows[0] if rows else None

def get_user_by_name(name):
    rows = _run(
        """
        SELECT id::text AS id, name, first_name, last_name
        FROM users
        WHERE name = %(name)s
        """,
        {"name": name},
    )
    return rows[0] if rows else None

def create_user(first_name, last_name):
    full_name = f"{first_name} {last_name}"
    try:
        _run(
            "INSERT INTO users (name, first_name, last_name) VALUES (%(name)s, %(first)s, %(last)s)",
            {"name": full_name, "first": first_name, "last": last_name},
        )
    except UniqueViolation:
        raise DuplicateNameError()


def rename_user(uid, first_name, last_name):
    full_name = f"{first_name} {last_name}"
    try:
        _run(
            "UPDATE users SET name = %(name)s, first_name = %(first)s, last_name = %(last)s WHERE id = %(id)s::uuid",
            {"name": full_name, "first": first_name, "last": last_name, "id": uid},
        )
    except UniqueViolation:
        raise DuplicateNameError()


def delete_user(uid):
    # ลบ user พร้อมโหวตและคำขอเปลี่ยนชื่อ (ON DELETE CASCADE) และสถานะล็อก
    _run(
        """
        WITH d AS (DELETE FROM auth_state WHERE key = %(akey)s)
        DELETE FROM users WHERE id = %(id)s::uuid
        """,
        {"id": uid, "akey": f"user:{uid}"},
    )


# ---------- หัวข้อโหวต ----------

def create_topic(title, options):
    _run(
        """
        WITH t AS (INSERT INTO topics (title) VALUES (%(title)s) RETURNING id)
        INSERT INTO options (topic_id, text, pos)
        SELECT t.id, o.text, o.ord - 1
        FROM t, unnest(%(opts)s::text[]) WITH ORDINALITY AS o(text, ord)
        """,
        {"title": title, "opts": options},
    )


def list_topics():
    # Use a correlated subquery rather than GROUP BY so topic columns do not
    # depend on PostgreSQL's functional-dependency/grouping behavior.
    return _run(
        """
        SELECT
            t.id::text AS id,
            t.title,
            t.is_open,
            coalesce(
                (
                    SELECT json_agg(
                        json_build_object('id', o.id::text, 'text', o.text)
                        ORDER BY o.pos, o.id
                    )
                    FROM options o
                    WHERE o.topic_id = t.id
                ),
                '[]'::json
            ) AS options
        FROM topics t
        ORDER BY t.created_at DESC
        """
    )


def update_topic(tid, title, options):
    """แก้หัวข้อและตัวเลือก โดยคงคะแนนของตัวเลือกข้อความเดิมไว้"""
    with get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("UPDATE topics SET title = %(title)s WHERE id = %(id)s::uuid", {"title": title, "id": tid})
            cur.execute("SELECT id::text AS id, text FROM options WHERE topic_id = %(id)s::uuid ORDER BY pos", {"id": tid})
            old = cur.fetchall()
            by_text = {r["text"].casefold(): r for r in old}
            keep_ids = []
            for pos, text in enumerate(options):
                found = by_text.get(text.casefold())
                if found:
                    oid = found["id"]
                    cur.execute("UPDATE options SET text = %(text)s, pos = %(pos)s WHERE id = %(id)s::uuid", {"text": text, "pos": pos, "id": oid})
                    keep_ids.append(oid)
                else:
                    cur.execute("INSERT INTO options (topic_id, text, pos) VALUES (%(tid)s::uuid, %(text)s, %(pos)s) RETURNING id::text AS id", {"tid": tid, "text": text, "pos": pos})
                    keep_ids.append(cur.fetchone()["id"])
            if keep_ids:
                cur.execute("DELETE FROM options WHERE topic_id = %(tid)s::uuid AND NOT (id = ANY(%(ids)s::uuid[]))", {"tid": tid, "ids": keep_ids})
            else:
                cur.execute("DELETE FROM options WHERE topic_id = %(tid)s::uuid", {"tid": tid})


def set_topic_open(tid, is_open):
    _run("UPDATE topics SET is_open = %(open)s WHERE id = %(id)s::uuid", {"id": tid, "open": is_open})


def delete_topic(tid):
    _run("DELETE FROM topics WHERE id = %(id)s::uuid", {"id": tid})


def voted_topic_ids(uid):
    rows = _run("SELECT topic_id::text AS id FROM votes WHERE user_id = %(id)s::uuid", {"id": uid})
    return {r["id"] for r in rows}


def cast_vote(uid, tid, oid):
    """โหวต 1 ครั้งต่อหัวข้อ คืน True ถ้าสำเร็จ (primary key ของ votes กันโหวตซ้ำแม้กดพร้อมกัน)"""
    try:
        rows = _run(
            """
            INSERT INTO votes (user_id, topic_id, option_id)
            SELECT %(uid)s::uuid, o.topic_id, o.id
            FROM options o
            WHERE o.id = %(oid)s::uuid AND o.topic_id = %(tid)s::uuid
            ON CONFLICT DO NOTHING
            RETURNING 1 AS ok
            """,
            {"uid": uid, "tid": tid, "oid": oid},
        )
    except ForeignKeyViolation:  # user หรือหัวข้อถูกลบระหว่างทาง
        return False
    return bool(rows)


def all_results():
    """คืน {topic_id: [(ข้อความตัวเลือก, จำนวนโหวต), ...]} (ใช้เฉพาะหน้าแอดมิน)"""
    rows = _run(
        """
        SELECT o.topic_id::text AS tid, o.text, o.pos, count(v.user_id) AS votes
        FROM options o
        LEFT JOIN votes v ON v.option_id = o.id
        GROUP BY o.id
        ORDER BY o.topic_id, o.pos
        """
    )
    out = {}
    for r in rows:
        out.setdefault(r["tid"], []).append((r["text"], r["votes"]))
    return out


# ---------- คำขอเปลี่ยนชื่อ ----------

def create_name_request(uid, new_name):
    """คืน "ok" | "pending" (มีคำขอค้างอยู่แล้ว) | "taken" (ชื่อซ้ำ)"""
    if _run("SELECT 1 FROM users WHERE name = %(n)s", {"n": new_name}):
        return "taken"
    rows = _run(
        """
        INSERT INTO name_requests (user_id, new_name) VALUES (%(uid)s::uuid, %(name)s)
        ON CONFLICT (user_id) DO NOTHING
        RETURNING 1 AS ok
        """,
        {"uid": uid, "name": new_name},
    )
    return "ok" if rows else "pending"


def get_user_request(uid):
    rows = _run(
        "SELECT new_name FROM name_requests WHERE user_id = %(id)s::uuid", {"id": uid}
    )
    return rows[0] if rows else None


def list_requests():
    return _run(
        """
        SELECT r.id::text AS id, u.name AS old_name, r.new_name
        FROM name_requests r JOIN users u ON u.id = r.user_id
        ORDER BY r.created_at
        """
    )


def approve_request(rid):
    try:
        _run(
            """
            WITH r AS (
                DELETE FROM name_requests WHERE id = %(rid)s::uuid RETURNING user_id, new_name
            )
            UPDATE users u SET name = r.new_name FROM r WHERE u.id = r.user_id
            """,
            {"rid": rid},
        )
    except UniqueViolation:
        raise DuplicateNameError()


def reject_request(rid):
    _run("DELETE FROM name_requests WHERE id = %(rid)s::uuid", {"rid": rid})
