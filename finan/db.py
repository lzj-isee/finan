"""SQLite 存储层。

负责建库、写入（幂等 upsert）和"上次记录到哪天"的查询——
增量补历史依赖后者。
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Iterator

#: 默认数据库文件路径。
DEFAULT_DB = "data/finan.db"

#: ETF 规模表 DDL。
_CREATE_ETF_VOLUME = """
CREATE TABLE IF NOT EXISTS sse_etf_volume (
    stat_date TEXT NOT NULL,        -- 统计日期 YYYY-MM-DD
    sec_code TEXT NOT NULL,         -- 证券代码（基金代码）
    sec_name  TEXT NOT NULL,        -- 基金扩位简称（页面上显示的名字）
    etf_type  TEXT,                 -- 类型：单市 / 跨市
    tot_vol   REAL NOT NULL,        -- 总份额（万份）
    PRIMARY KEY (stat_date, sec_code)
);
"""


@contextmanager
def connect(db_path: str = DEFAULT_DB) -> Iterator[sqlite3.Connection]:
    """打开一个 SQLite 连接，自动在退出时提交并关闭。

    用法::

        with db.connect() as conn:
            db.init(conn)
            db.upsert_etf_volume(conn, rows)
    """
    # sqlite3 不会自动建父目录，手动建一下。
    parent = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(parent, exist_ok=True)

    conn = sqlite3.connect(db_path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(conn: sqlite3.Connection) -> None:
    """建表（已存在则跳过）。"""
    conn.execute(_CREATE_ETF_VOLUME)


def upsert_etf_volume(conn: sqlite3.Connection, rows: list[dict]) -> int:
    """批量写入 ETF 规模行（``stat_date + sec_code`` 冲突则覆盖，幂等）。

    :param rows: 每行需含 ``stat_date / sec_code / sec_name / etf_type / tot_vol``。
    :return: 实际写入的行数。
    """
    if not rows:
        return 0
    conn.executemany(
        """
        INSERT INTO sse_etf_volume
            (stat_date, sec_code, sec_name, etf_type, tot_vol)
        VALUES
            (:stat_date, :sec_code, :sec_name, :etf_type, :tot_vol)
        ON CONFLICT(stat_date, sec_code) DO UPDATE SET
            sec_name = excluded.sec_name,
            etf_type = excluded.etf_type,
            tot_vol  = excluded.tot_vol
        """,
        rows,
    )
    return conn.total_changes


def get_last_date(conn: sqlite3.Connection) -> str | None:
    """返回库中已记录的最晚 stat_date（YYYY-MM-DD），无数据返回 None。"""
    cur = conn.execute("SELECT MAX(stat_date) FROM sse_etf_volume")
    row = cur.fetchone()
    return row[0] if row and row[0] else None


def get_date_count(conn: sqlite3.Connection) -> int:
    """返回库中已记录的不同日期数（粗略进度参考）。"""
    cur = conn.execute("SELECT COUNT(DISTINCT stat_date) FROM sse_etf_volume")
    return cur.fetchone()[0]
