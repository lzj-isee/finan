"""ETF 总份额（规模）：建表 + 采集编排（补历史 / 增量）。

数据来自 SSE 接口（:mod:`finan.sources.sse`），名称走 :mod:`finan.etf.meta`
的 ``fund_meta`` 表（只对库里没有的新 code 查简称，跨天复用）。

核心思路
--------
- 按自然日逐天推进，从 ``start`` 到今天；跳过周末。
- 节假日接口返回空数据，自动跳过（不需要单独的交易日历）。
- 增量补历史：默认从"库里最晚 trade_date +1 天"开始；库为空时才追溯到
  :data:`DEFAULT_START`，避免重复拉取已入库的历史。
- 只保留查到名称的行（缺名称的忽略）；写库用幂等 upsert，反复跑同一天不产生脏数据。
- 网络层瞬时错误由 :mod:`finan.common.http` 重试兜住；重试耗尽仍失败则抛异常中止
  （之前已 commit 的天不丢，排查后重跑增量续上）。
"""

from __future__ import annotations

import logging
import sqlite3
import time
from datetime import date, timedelta
from typing import Iterator

from finan.common import db as dbm
from finan.etf import meta as meta_mod
from finan.sources import sse

log = logging.getLogger("finan.etf.volume")

#: 库为空时的默认追溯起点。
DEFAULT_START = date(2016, 1, 1)

#: 每个交易日之间的休眠（秒），对源站礼貌一些，降低被风控概率。
REQUEST_SLEEP = 0.2

#: 表名。
TABLE = "etf_volume"

#: 份额表 DDL。名称不进此表（走 fund_meta）。
_CREATE_ETF_VOLUME = """
CREATE TABLE IF NOT EXISTS etf_volume (
    trade_date TEXT NOT NULL,       -- 交易日 YYYY-MM-DD
    code       TEXT NOT NULL,       -- 证券代码（基金代码）
    etf_type   TEXT,                -- 类型：单市 / 跨市
    tot_vol    REAL NOT NULL,        -- 总份额（万份）
    PRIMARY KEY (trade_date, code)
);
"""


def init(conn: sqlite3.Connection) -> None:
    """建表（份额表 + 元信息表，已存在则跳过）。"""
    conn.execute(_CREATE_ETF_VOLUME)
    meta_mod.init(conn)


def _weekdays(start: date, end: date) -> Iterator[date]:
    """生成 [start, end] 区间内的工作日（周一到周五）。"""
    d = start
    while d <= end:
        if d.weekday() < 5:  # 0=Mon ... 4=Fri
            yield d
        d += timedelta(days=1)


def collect_one_date(conn: sqlite3.Connection, trade_date: str) -> list[dict]:
    """采集单个交易日的 ETF 份额，补全名称并过滤缺名行。

    名称通过 :func:`meta.ensure_names`：只对库里没有的新 code 查 SSE（已入库的
    code 直接复用，跨天缓存）。缺名称的 code 忽略。

    :param conn: 已 :func:`init` 的连接。
    :param trade_date: ``YYYY-MM-DD``。
    :return: 可直接写库的行列表；非交易日返回空列表。
    """
    rows = sse.fetch_etf_volume(trade_date)
    if not rows:
        return []

    codes = [r["SEC_CODE"] for r in rows]
    names = meta_mod.ensure_names(conn, codes)

    out: list[dict] = []
    for r in rows:
        code = r["SEC_CODE"]
        name = names.get(code)
        if not name:
            # 缺扩位简称的行忽略
            continue
        out.append(
            {
                "trade_date": r["STAT_DATE"],
                "code": code,
                "etf_type": r.get("ETF_TYPE"),
                "tot_vol": float(r["TOT_VOL"]),
            }
        )
    return out


def backfill(
    conn: sqlite3.Connection,
    start: date,
    end: date | None = None,
) -> tuple[int, int]:
    """在 [start, end] 区间逐个交易日补数据并写入库。

    :param conn: 已 :func:`init` 的连接。
    :param start: 起始日期（含）。
    :param end: 截止日期（含），默认今天。
    :return: ``(写入了多少个交易日, 共多少行)``。
    """
    end = end or date.today()
    days_done = 0
    rows_total = 0

    n_days = sum(1 for _ in _weekdays(start, end))
    for i, d in enumerate(_weekdays(start, end), 1):
        trade_date = d.isoformat()
        # 瞬时错误已在网络层 retry 兜住；走到这里仍抛出的是真实问题，直接中断
        # （之前的天已 commit，不会丢）。排查/恢复后重跑增量即可续上。
        rows = collect_one_date(conn, trade_date)

        if not rows:
            log.info("[%d/%d] %s 无数据（节假日/未更新）", i, n_days, trade_date)
        else:
            dbm.upsert(conn, TABLE, rows, conflict=("trade_date", "code"))
            conn.commit()
            rows_total += len(rows)
            days_done += 1
            log.info("[%d/%d] %s 入库 %d 行", i, n_days, trade_date, len(rows))

        time.sleep(REQUEST_SLEEP)

    log.info("本次完成：新增/更新 %d 个交易日，共 %d 行", days_done, rows_total)
    return days_done, rows_total


def backfill_incremental(
    conn: sqlite3.Connection,
    start_default: date = DEFAULT_START,
) -> tuple[int, int] | None:
    """增量补历史：从库里最晚日期的下一天开始，库空则追溯到 start_default。

    用法：日常只要调用这个函数即可——一周忘了跑，就只补这一周；首次运行则
    从 2016-01-01 追溯。

    :return: 传给 :func:`backfill` 的结果；若无可补日期返回 None。
    """
    last = dbm.get_last_trade_date(conn, TABLE)
    if last is None:
        start = start_default
        log.info("库为空，从 %s 开始追溯", start)
    else:
        start = date.fromisoformat(last) + timedelta(days=1)
        today = date.today()
        if start > today:
            log.info("已是最新（库中最晚 %s，今天 %s），无需补", last, today.isoformat())
            return None
        log.info("增量补：从库中最晚 %s 的次日 %s 开始", last, start.isoformat())

    return backfill(conn, start)
