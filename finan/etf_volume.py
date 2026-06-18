"""SSE ETF 总份额采集编排：补历史 + 增量。

核心思路
--------
- 按自然日逐天推进，从 ``start`` 到今天。
- 跳过周末（证券市场双休不开市）。
- 节假日接口返回空数据，自动跳过（不需要单独的交易日历）。
- 增量补历史：默认从"库里最晚日期 +1 天"开始；
  库为空时才追溯到 :data:`DEFAULT_START`，避免重复拉取已入库的历史。
- 只保留查到"扩位简称"的行（缺简称的忽略，见需求约定）。
- 写库用幂等 upsert，反复跑同一天不会产生重复/脏数据。
"""

from __future__ import annotations

import logging
import sqlite3
import time
from datetime import date, datetime, timedelta
from typing import Iterator

from . import db, sse

log = logging.getLogger("finan.etf_volume")

#: 库为空时的默认追溯起点。
DEFAULT_START = date(2016, 1, 1)

#: 每个交易日之间的休眠（秒），对源站礼貌一些，降低被风控概率。
REQUEST_SLEEP = 0.2


def _weekdays(start: date, end: date) -> Iterator[date]:
    """生成 [start, end] 区间内的工作日（周一到周五）。"""
    d = start
    while d <= end:
        if d.weekday() < 5:  # 0=Mon ... 4=Fri
            yield d
        d += timedelta(days=1)


def collect_one_date(stat_date: str) -> list[dict]:
    """采集单个日期的 ETF 规模，拼好扩位简称。

    :param stat_date: ``YYYY-MM-DD``。
    :return: 可直接写入库的行列表（已过滤掉无扩位简称的）；非交易日返回空列表。
    """
    rows = sse.fetch_etf_volume(stat_date)
    if not rows:
        return []

    codes = [r["SEC_CODE"] for r in rows]
    names = sse.fetch_expand_names(codes)

    out: list[dict] = []
    for r in rows:
        code = r["SEC_CODE"]
        name = names.get(code)
        if not name:
            # 缺扩位简称的行忽略
            continue
        out.append(
            {
                "stat_date": r["STAT_DATE"],
                "sec_code": code,
                "sec_name": name,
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

    :param conn: 已 ``init_db`` 的数据库连接。
    :param start: 起始日期（含）。
    :param end: 截止日期（含），默认今天。
    :return: ``(写入了多少个交易日, 共多少行)``。
    """
    end = end or date.today()
    days_done = 0
    rows_total = 0

    n_days = sum(1 for _ in _weekdays(start, end))
    for i, d in enumerate(_weekdays(start, end), 1):
        stat_date = d.isoformat()
        # 瞬时错误已在网络层 retry 兜住；走到这里仍抛出的是真实问题，
        # 直接中断（之前的天已 commit，不会丢）。排查/恢复后重跑增量即可续上。
        rows = collect_one_date(stat_date)

        if not rows:
            # 非交易日（周末已跳过，这里通常是节假日）或当天尚未出数据
            log.info("[%d/%d] %s 无数据（节假日/未更新）", i, n_days, stat_date)
        else:
            db.upsert_etf_volume(conn, rows)
            conn.commit()
            rows_total += len(rows)
            days_done += 1
            log.info(
                "[%d/%d] %s 入库 %d 行", i, n_days, stat_date, len(rows)
            )

        time.sleep(REQUEST_SLEEP)

    log.info("本次完成：新增/更新 %d 个交易日，共 %d 行", days_done, rows_total)
    return days_done, rows_total


def backfill_incremental(
    conn: sqlite3.Connection,
    start_default: date = DEFAULT_START,
) -> tuple[int, int] | None:
    """增量补历史：从库里最晚日期的下一天开始，库空则追溯到 start_default。

    用法：日常只要调用这个函数即可——
    一周忘了跑，就只补这一周；首次运行则从 2016-01-01 追溯。

    :return: 传给 :func:`backfill` 的结果；若无可补日期返回 None。
    """
    last = db.get_last_date(conn)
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
