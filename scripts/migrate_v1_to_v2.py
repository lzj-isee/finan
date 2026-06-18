"""一次性迁移：把 v1 的 ``sse_etf_volume`` 迁到 v2 结构。

v1（旧）
--------
表 ``sse_etf_volume(stat_date, sec_code, sec_name, etf_type, tot_vol)``
名称内联在每行里。

v2（新）
--------
- ``etf_volume(trade_date, code, etf_type, tot_vol)`` —— 列改名、去掉名称列；
- ``fund_meta(code, name, kind, updated_at)`` —— 从旧表的 (sec_code, sec_name)
  抽出，作为全项目唯一的 code→name 来源。

安全
----
- 迁移前自动把 ``data/finan.db`` 备份到 ``data/finan.db.<时间戳>.bak``；
- 迁移是事务的，全程在一个事务里跑，失败回滚、不留半成品；
- 迁移后校验行数一致，不一致就报错退出。

可重复执行：检测到旧表已不存在 / 新表已存在时跳过相应步骤。
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import sys
import time

from finan.common import db as dbm
from finan.etf import meta as meta_mod
from finan.etf import volume as volume_mod

log = logging.getLogger("finan.migrate")
DB_PATH = dbm.DEFAULT_DB

OLD_TABLE = "sse_etf_volume"


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    cur = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    )
    return cur.fetchone() is not None


def main() -> int:
    setup_logging()

    if not os.path.exists(DB_PATH):
        log.error("数据库不存在：%s，无需迁移。", DB_PATH)
        return 1

    # 1. 备份
    ts = time.strftime("%Y%m%d-%H%M%S")
    bak = f"{DB_PATH}.{ts}.bak"
    shutil.copy2(DB_PATH, bak)
    log.info("已备份数据库 -> %s", bak)

    conn = sqlite3.connect(DB_PATH)
    conn.isolation_level = None  # 手动控制事务
    try:
        conn.execute("BEGIN")
        _migrate(conn)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        log.exception("迁移失败，已回滚。数据库未改动，可用备份恢复：%s", bak)
        return 2
    finally:
        conn.close()

    _verify()
    return 0


def _migrate(conn: sqlite3.Connection) -> None:
    # 旧表不在，说明已迁移过
    if not table_exists(conn, OLD_TABLE):
        log.info("旧表 %s 不存在，跳过迁移。", OLD_TABLE)
        return

    old_count = conn.execute(f"SELECT COUNT(*) FROM {OLD_TABLE}").fetchone()[0]
    log.info("旧表 %s 共 %d 行", OLD_TABLE, old_count)

    # 2. 建 fund_meta 并填充（取每个 code 最新一次出现的 name）
    meta_mod.init(conn)
    rows = conn.execute(
        f"""
        SELECT sec_code, sec_name
        FROM (
            SELECT sec_code, sec_name,
                   ROW_NUMBER() OVER (PARTITION BY sec_code ORDER BY stat_date DESC) rn
            FROM {OLD_TABLE}
        ) WHERE rn = 1
        """
    ).fetchall()
    code_name = {c: n for c, n in rows}
    log.info("从旧表抽出 %d 个不同的 code → fund_meta", len(code_name))
    meta_mod.upsert_many(conn, code_name, kind="etf")

    # 3. 建新 etf_volume 并搬运（改列名 + 去名称列）。
    # 表是 init 刚建的、空的，用普通 INSERT...SELECT 即可（ON CONFLICT 在 INSERT...SELECT
    # 下有解析问题，且此处无需去重）。
    volume_mod.init(conn)
    conn.execute(
        f"""
        INSERT INTO etf_volume (trade_date, code, etf_type, tot_vol)
        SELECT stat_date, sec_code, etf_type, tot_vol
        FROM {OLD_TABLE}
        """
    )
    new_count = conn.execute("SELECT COUNT(*) FROM etf_volume").fetchone()[0]
    log.info("已搬运到 etf_volume，共 %d 行", new_count)

    if new_count != old_count:
        raise RuntimeError(
            f"行数不一致：旧表 {old_count} vs 新表 {new_count}，中止（会回滚）"
        )

    # 4. 删除旧表
    conn.execute(f"DROP TABLE {OLD_TABLE}")
    log.info("已删除旧表 %s", OLD_TABLE)


def _verify() -> None:
    conn = sqlite3.connect(DB_PATH)
    try:
        v = conn.execute("SELECT COUNT(*), COUNT(DISTINCT trade_date), MIN(trade_date), MAX(trade_date) FROM etf_volume").fetchone()
        m = conn.execute("SELECT COUNT(*) FROM fund_meta").fetchone()[0]
        log.info("✅ etf_volume: %d 行, %d 个交易日, %s ~ %s", v[0], v[1], v[2], v[3])
        log.info("✅ fund_meta:  %d 个 code", m)
        if not table_exists(conn, OLD_TABLE):
            log.info("✅ 旧表 sse_etf_volume 已不存在")
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
