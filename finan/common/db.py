"""SQLite 存储层（多数据域共用）。

约定
----
- 所有时间序列表的日期列统一叫 ``trade_date``，证券代码列统一叫 ``code``，
  主键 `` (trade_date, code)``，方便跨表 join。
- 表名按 ``<域>_<指标>``（如 ``etf_volume`` / ``etf_nav`` / ``stock_daily``）。
- 证券名称不进数据表，统一放 :func:`init` 建的 ``fund_meta`` 元信息表
  （见各域的 ``meta`` 模块）。
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Iterator

#: 默认数据库文件路径。
DEFAULT_DB = "data/finan.db"


@contextmanager
def connect(db_path: str = DEFAULT_DB) -> Iterator[sqlite3.Connection]:
    """打开一个 SQLite 连接，自动在退出时提交并关闭。

    用法::

        with db.connect() as conn:
            ...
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


def upsert(conn: sqlite3.Connection, table: str, rows: list[dict], conflict: tuple[str, ...]) -> int:
    """批量幂等写入。

    :param table: 目标表名。
    :param rows: 行列表，按第一个行的 key 集合作为列。
    :param conflict: 冲突判定列（主键），冲突时用新值覆盖。
    :return: 实际写入行数（``conn.total_changes`` 调用前后差值）。
    """
    if not rows:
        return 0
    cols = list(rows[0].keys())
    col_list = ", ".join(cols)
    placeholders = ", ".join(f":{c}" for c in cols)
    update_cols = ", ".join(f"{c} = excluded.{c}" for c in cols if c not in conflict)
    if update_cols:
        sql = (
            f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) "
            f"ON CONFLICT({', '.join(conflict)}) DO UPDATE SET {update_cols}"
        )
    else:
        # 所有列都在冲突列里（如纯主键表），用 DO NOTHING。
        sql = (
            f"INSERT INTO {table} ({col_list}) VALUES ({placeholders}) "
            f"ON CONFLICT({', '.join(conflict)}) DO NOTHING"
        )
    conn.executemany(sql, rows)
    return len(rows)


def get_last_trade_date(conn: sqlite3.Connection, table: str) -> str | None:
    """返回某表中最晚的 ``trade_date``，无数据返回 None。"""
    cur = conn.execute(f"SELECT MAX(trade_date) FROM {table}")
    row = cur.fetchone()
    return row[0] if row and row[0] else None


def get_trade_date_count(conn: sqlite3.Connection, table: str) -> int:
    """返回某表中不同的 ``trade_date`` 数（进度参考）。"""
    cur = conn.execute(f"SELECT COUNT(DISTINCT trade_date) FROM {table}")
    return cur.fetchone()[0]
