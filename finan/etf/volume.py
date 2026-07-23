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

#: 完整性校验：当天行数低于"基准行数 × 此比例"视为接口返回不完整，触发重试。
#: SSE 接口偶发返回极少量数据（连 total 字段也偏小），不校验会留下静默数据洞。
COMPLETENESS_RATIO = 0.5
#: 完整性校验的重试次数（不含首次拉取）。取 6 而非 3：疑似软限流反爬时，
#: 服务端冷却窗口可能几十秒到分钟级，多次重试才有机会撞上完整响应；配合
#: 指数退避，最坏情况单日约 2 分钟后放弃（抛错中止，等下次增量重跑续上）。
COMPLETENESS_RETRIES = 6
#: 退避基数（秒）：第 N 次重试前睡 ``BACKOFF_BASE * 2**(N-1)``，封顶 BACKOFF_MAX。
BACKOFF_BASE = 2.0
#: 退避上限（秒）：避免单次等待过长。
BACKOFF_MAX = 60.0
#: 基准窗口：取目标日之前这么多个"有数据日期"的行数，用其最大值当基准。
#: 用最大值而非"最近一天"，是为防级联——若最近一天本身就是空洞（行数个位数），
#: "最近一天"基准会塌成个位数，阈值跟着塌到 1，校验形同虚设、空洞向后蔓延。
#: 取窗口内最大值，基准稳定锚在正常水位（~860-880），单个甚至连续若干个空洞都
#: 不会击穿阈值。窗口取 20，远大于 SSE 偶发不完整的连续天数，足够稳。
BASELINE_WINDOW = 20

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


def _baseline_count(conn: sqlite3.Connection, trade_date: str) -> int:
    """完整性校验基准：目标日之前最近 ``BASELINE_WINDOW`` 个有数据日期的行数最大值。

    返回 0 表示无历史可比（库空 / 首日回填），此时无法校验。

    .. note::
        刻意取窗口内**最大值**而非"最近一天"。SSE 偶发返回不完整数据会留下
        只有几行的"空洞日"；若基准取最近一天，前一天是空洞时阈值会塌到个位数，
        当天同样残缺的几行直接 PASS，空洞逐日向后蔓延（实测 2026-07-09/10/17/23
        即如此漏放）。取窗口最大值，基准锚在正常水位（~860-880），单个甚至连续
        若干个空洞都不会击穿阈值，校验始终有效。
    """
    row = conn.execute(
        "SELECT MAX(n) FROM ("
        "  SELECT trade_date, COUNT(*) AS n FROM etf_volume "
        "  WHERE trade_date < ? GROUP BY trade_date "
        "  ORDER BY trade_date DESC LIMIT ?"
        ")",
        (trade_date, BASELINE_WINDOW),
    ).fetchone()
    return row[0] if row and row[0] is not None else 0


def _fetch_with_completeness_check(
    conn: sqlite3.Connection, trade_date: str
) -> list[dict]:
    """拉取某日份额，若行数显著低于基准则重试，仍偏少则抛错。

    SSE 接口偶发返回不完整数据（``total`` 也偏小），首次拉取可能只有几行——
    疑似软限流反爬（给截断的"假完整"页而非 403）。与 :func:`_baseline_count`
    （近 ``BASELINE_WINDOW`` 个有数据日期行数的最大值）对比，低于
    ``COMPLETENESS_RATIO`` 则重试 ``COMPLETENESS_RETRIES`` 次（指数退避），
    取行数最多的一份；仍不达标抛 :class:`RuntimeError` 中止——不留静默数据洞，
    等限流冷却后重跑增量续上。

    节假日/未更新返回空列表，不在此校验（空是正常的"无数据"）。
    """
    rows = sse.fetch_etf_volume(trade_date)
    if not rows:
        return []

    baseline = _baseline_count(conn, trade_date)
    if baseline == 0:
        # 库空 / 首日：无历史可比，跳过校验。
        return rows

    threshold = baseline * COMPLETENESS_RATIO
    best = rows
    for attempt in range(1, COMPLETENESS_RETRIES + 1):
        if len(best) >= threshold:
            break
        delay = min(BACKOFF_BASE * (2 ** (attempt - 1)), BACKOFF_MAX)
        log.warning(
            "[%s] 行数 %d 远低于基准 %d（阈值 %.0f，近 %d 日最大值），"
            "接口疑似返回不完整（或软限流），%.0fs 后重试 %d/%d …",
            trade_date,
            len(best),
            baseline,
            threshold,
            BASELINE_WINDOW,
            delay,
            attempt,
            COMPLETENESS_RETRIES,
        )
        # 指数退避（2→4→8→16→32→60）：软限流反爬时给服务端冷却窗口，
        # 比固定短间隔更易拿到完整数据。
        time.sleep(delay)
        candidate = sse.fetch_etf_volume(trade_date)
        if len(candidate) > len(best):
            best = candidate

    if len(best) < threshold:
        raise RuntimeError(
            f"{trade_date} 行数 {len(best)} 远低于基准 {baseline}"
            f"（阈值 {threshold:.0f}，近 {BASELINE_WINDOW} 日最大值），"
            f"重试 {COMPLETENESS_RETRIES} 次仍不完整，疑似接口异常或软限流；"
            f"已中止避免留数据洞，稍后重跑增量即可续上。"
        )
    return best


def collect_one_date(conn: sqlite3.Connection, trade_date: str) -> list[dict]:
    """采集单个交易日的 ETF 份额，补全名称并过滤缺名行。

    名称通过 :func:`meta.ensure_names`：只对库里没有的新 code 查 SSE（已入库的
    code 直接复用，跨天缓存）。缺名称的 code 忽略。

    :param conn: 已 :func:`init` 的连接。
    :param trade_date: ``YYYY-MM-DD``。
    :return: 可直接写库的行列表；非交易日返回空列表。
    :raises RuntimeError: 接口返回行数显著偏少且重试无效（避免静默数据洞）。
    """
    rows = _fetch_with_completeness_check(conn, trade_date)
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
