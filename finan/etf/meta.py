"""证券元信息表 ``fund_meta``：全项目唯一的 code → 名称来源。

各数据表（份额/净值/行情）只存 code，名称集中放这里，采集时 upsert。
好处：

- 名称去重，不进数据表；
- 顺带成为 code→name 的**持久缓存**（采集时只查"库里没有的新 code"，
  避免每天重复查相同的几百个代码——这是早期全量回溯变慢的主因之一）；
- 自然处理基金改名/新增/退市。
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from finan.common import db as dbm
from finan.sources import sse

#: 元信息表 DDL。``kind`` 标识类型（etf / stock / ...），便于多域共用。
_CREATE_FUND_META = """
CREATE TABLE IF NOT EXISTS fund_meta (
    code       TEXT PRIMARY KEY,   -- 证券代码
    name       TEXT,                -- 扩位简称 / 显示名
    kind       TEXT,                -- 类型：etf / stock / ...
    updated_at TEXT                 -- 最近一次更新（ISO 时间）
);
"""


def init(conn: sqlite3.Connection) -> None:
    """建表（已存在则跳过）。"""
    conn.execute(_CREATE_FUND_META)


def upsert_many(conn: sqlite3.Connection, code_name: dict[str, str], kind: str = "etf") -> int:
    """批量 upsert ``{code: name}``，刷新 updated_at。

    :return: 写入行数。
    """
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = [
        {"code": c, "name": n, "kind": kind, "updated_at": now}
        for c, n in code_name.items()
    ]
    return dbm.upsert(conn, "fund_meta", rows, conflict=("code",))


def get_known_codes(conn: sqlite3.Connection, kind: str = "etf") -> set[str]:
    """返回库里已记录的某类 code 集合（用于增量查询：只查新 code）。"""
    cur = conn.execute("SELECT code FROM fund_meta WHERE kind = ?", (kind,))
    return {r[0] for r in cur}


def ensure_names(
    conn: sqlite3.Connection,
    codes: list[str],
    kind: str = "etf",
) -> dict[str, str]:
    """确保给定 code 的名称已入库：只对库里没有的新 code 查 SSE，再 upsert。

    :return: ``{code: name}``（含库里已有 + 本次新查的）。
    """
    codes = list(dict.fromkeys(c for c in codes if c))  # 去重保序
    if not codes:
        return {}

    known = get_known_codes(conn, kind=kind)
    missing = [c for c in codes if c not in known]
    result: dict[str, str] = {c: "" for c in codes}

    if missing:
        fetched = sse.fetch_expand_names(missing)
        upsert_many(conn, fetched, kind=kind)
        result.update(fetched)
        # 库里已有但本次没覆盖的（missing 中查不到的），补读
        still_missing = [c for c in missing if c not in fetched]
        if still_missing:
            existing = conn.execute(
                "SELECT code, name FROM fund_meta WHERE code IN (%s)"
                % ",".join("?" * len(still_missing)),
                still_missing,
            ).fetchall()
            result.update(dict(existing))
    else:
        existing = conn.execute(
            "SELECT code, name FROM fund_meta WHERE code IN (%s)"
            % ",".join("?" * len(codes)),
            codes,
        ).fetchall()
        result.update(dict(existing))

    return result
