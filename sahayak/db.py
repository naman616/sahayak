"""SQLite helpers. A new connection per call keeps Streamlit threads safe."""
import json
import sqlite3

from . import config

SCHEMA = """
create table if not exists users(id integer primary key autoincrement, created_at text default (datetime('now')),
  language text default 'en', consent_at text, consent_version text);
create table if not exists profiles(user_id integer primary key, data text not null default '{}');
create table if not exists messages(id integer primary key autoincrement, user_id integer, role text, content text,
  ts text default (datetime('now')));
create table if not exists audit(id integer primary key autoincrement, ts text, user_id integer, actor text,
  event text, detail text);
create table if not exists sessions(id integer primary key autoincrement, user_id integer, steps integer default 0,
  cost_usd real default 0, created_at text default (datetime('now')));
create table if not exists documents(id integer primary key autoincrement, user_id integer, doc_type text,
  filename text, vault_path text, extracted text, problems text, uploaded_at text default (datetime('now')));
create table if not exists schemes(id text, version integer, data text, active integer default 1,
  updated_at text default (datetime('now')), primary key(id, version));
create table if not exists applications(id integer primary key autoincrement, user_id integer, scheme_id text,
  status text, reference_no text, fields text default '{}', next_action text, portal_base text,
  created_at text default (datetime('now')), updated_at text default (datetime('now')));
create table if not exists followups(id integer primary key autoincrement, application_id integer, user_id integer,
  due_date text, note text, done integer default 0);
create table if not exists status_events(id integer primary key autoincrement, application_id integer, user_id integer,
  ts text default (datetime('now')), status text, note text);
"""


def conn():
    config.ensure_dirs()
    c = sqlite3.connect(config.DB_PATH, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    with conn() as c:
        c.execute("pragma journal_mode=WAL")   # readers do not block the writer: several phones can use the app at once
        c.executescript(SCHEMA)


def q(sql, args=()):
    c = conn()
    try:
        return [dict(r) for r in c.execute(sql, args).fetchall()]
    finally:
        c.close()


def x(sql, args=(), rowcount=False):
    """Execute a write. Returns lastrowid (or rowcount)."""
    c = conn()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.rowcount if rowcount else cur.lastrowid
    finally:
        c.close()


def audit(user_id, actor, event, detail=None):
    """Every tool call and decision goes here. Detail is masked before it is stored."""
    from .security import mask_obj
    d = json.dumps(mask_obj(detail or {}), ensure_ascii=False, default=str)
    x("insert into audit(ts,user_id,actor,event,detail) values(datetime('now'),?,?,?,?)", (user_id, actor, event, d))


def new_user(language="en") -> int:
    uid = x("insert into users(language) values(?)", (language,))
    x("insert into profiles(user_id,data) values(?, '{}')", (uid,))
    return uid


def get_profile(user_id) -> dict:
    r = q("select data from profiles where user_id=?", (user_id,))
    return json.loads(r[0]["data"]) if r else {}


def set_profile(user_id, data: dict):
    x("insert into profiles(user_id,data) values(?,?) on conflict(user_id) do update set data=excluded.data",
      (user_id, json.dumps(data, ensure_ascii=False)))
