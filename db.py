"""データの保存と読み出し。DATABASE_URLがなければパソコン内のflyer_lab.dbに保存する。"""
import json
import secrets
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
import streamlit as st

JST = timezone(timedelta(hours=9))
meta = sa.MetaData()

flyers = sa.Table(
    "flyers", meta,
    sa.Column("id", sa.String, primary_key=True),
    sa.Column("fields", sa.Text, nullable=False),     # 人が確認した内容(JSON)
    sa.Column("ai_fields", sa.Text),                  # AIが最初に読み取った内容(JSON)
    sa.Column("ai_same", sa.Integer),                 # 公開時、人が直さずに済んだ項目数
    sa.Column("easy_content", sa.Text, nullable=False),
    sa.Column("is_public", sa.Boolean, nullable=False),
    sa.Column("created_at", sa.String, nullable=False),
    sa.Column("updated_at", sa.String, nullable=False),
)
notices = sa.Table(
    "notices", meta,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("flyer_id", sa.String, nullable=False, index=True),
    sa.Column("body", sa.Text, nullable=False),
    sa.Column("created_at", sa.String, nullable=False),
)
# 翻訳。targetは、チラシなら「チラシ番号」、お知らせなら「notice:お知らせ番号」
translations = sa.Table(
    "translations", meta,
    sa.Column("target", sa.String, primary_key=True),
    sa.Column("source", sa.Text, nullable=False),     # 訳す前の日本語(JSON)
    sa.Column("texts", sa.Text, nullable=False),      # {"en": {...}, "zh": {...}}(JSON)
)
events = sa.Table(
    "events", meta,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("flyer_id", sa.String, nullable=False, index=True),
    sa.Column("kind", sa.String, nullable=False),
    sa.Column("created_at", sa.String, nullable=False),
)


@st.cache_resource
def engine():
    url = st.secrets.get("DATABASE_URL", "sqlite:///flyer_lab.db")
    for old in ("postgresql://", "postgres://"):
        if url.startswith(old):
            url = "postgresql+psycopg://" + url[len(old):]
    options = {}
    if url.startswith("postgresql"):
        # Supabaseの接続プーラーでも動くように、準備済み文を使わない
        options["connect_args"] = {"prepare_threshold": None}
    e = sa.create_engine(url, pool_pre_ping=True, **options)
    meta.create_all(e)
    return e


def now():
    return datetime.now(JST).strftime("%Y-%m-%d %H:%M")


def _run(statement):
    with engine().begin() as con:
        con.execute(statement)


def _to_dict(row):
    d = dict(row._mapping)
    d["fields"] = json.loads(d["fields"])
    d["ai_fields"] = json.loads(d["ai_fields"]) if d["ai_fields"] else None
    return d


def add_flyer(fields, easy_content, ai_fields, ai_same):
    flyer_id = secrets.token_urlsafe(8)
    _run(flyers.insert().values(
        id=flyer_id,
        fields=json.dumps(fields, ensure_ascii=False),
        ai_fields=json.dumps(ai_fields, ensure_ascii=False) if ai_fields else None,
        ai_same=ai_same, easy_content=easy_content, is_public=True, created_at=now(), updated_at=now(),
    ))
    return flyer_id


def update_flyer(flyer_id, fields, easy_content, is_public):
    _run(flyers.update().where(flyers.c.id == flyer_id).values(
        fields=json.dumps(fields, ensure_ascii=False),
        easy_content=easy_content, is_public=is_public, updated_at=now(),
    ))


def get_flyer(flyer_id):
    with engine().connect() as con:
        row = con.execute(sa.select(flyers).where(flyers.c.id == flyer_id)).first()
    return _to_dict(row) if row else None


def list_flyers():
    with engine().connect() as con:
        rows = con.execute(sa.select(flyers).order_by(flyers.c.created_at.desc())).all()
    return [_to_dict(r) for r in rows]


def add_notice(flyer_id, body):
    with engine().begin() as con:
        result = con.execute(notices.insert().values(flyer_id=flyer_id, body=body, created_at=now()))
    return result.inserted_primary_key[0]


def delete_notice(notice_id):
    _run(translations.delete().where(translations.c.target == f"notice:{notice_id}"))
    _run(notices.delete().where(notices.c.id == notice_id))


def save_translation(target, source, texts):
    with engine().begin() as con:
        con.execute(translations.delete().where(translations.c.target == target))
        con.execute(translations.insert().values(
            target=target,
            source=json.dumps(source, ensure_ascii=False, sort_keys=True),
            texts=json.dumps(texts, ensure_ascii=False),
        ))


def get_translation(target, source):
    """翻訳を返す。日本語が訳した後に変わっていたら、古い訳を見せないように None を返す。"""
    with engine().connect() as con:
        row = con.execute(sa.select(translations).where(translations.c.target == target)).first()
    if not row or row.source != json.dumps(source, ensure_ascii=False, sort_keys=True):
        return None
    return json.loads(row.texts)


def list_notices(flyer_id):
    query = sa.select(notices).where(notices.c.flyer_id == flyer_id).order_by(notices.c.id.desc())
    with engine().connect() as con:
        return [dict(r._mapping) for r in con.execute(query)]


def add_event(flyer_id, kind):
    _run(events.insert().values(flyer_id=flyer_id, kind=kind, created_at=now()))


def count_events():
    """{チラシ番号: {種類: 回数}}"""
    query = sa.select(events.c.flyer_id, events.c.kind, sa.func.count()).group_by(
        events.c.flyer_id, events.c.kind)
    result = {}
    with engine().connect() as con:
        for flyer_id, kind, n in con.execute(query):
            result.setdefault(flyer_id, {})[kind] = n
    return result
