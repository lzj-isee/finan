"""ETF 分析：从库里读份额/净值，做计算，返回 DataFrame。

只读、不碰网络。等净值数据（etf/nav）入库后，这里会有
``volume_vs_nav(code)`` 之类把份额与净值对齐的相关性分析。
"""

from __future__ import annotations

import re
import sqlite3

import pandas as pd

from finan.common import db as dbm


def _regexp(pattern: str, value) -> int:
    """SQLite ``REGEXP`` 算子的 Python 实现：``value`` 是否匹配正则 ``pattern``。

    注册后即可用 ``column REGEXP ?``。``re.search`` 语义（部分匹配），
    所以 ``红利`` 能匹配 ``红利低波ETF``，``^510`` 匹配以 510 开头的代码。
    非法正则交给调用方在校验阶段抛出，这里只兜底返回 0。
    """
    if value is None:
        return 0
    try:
        return 1 if re.search(pattern, value) else 0
    except re.error:
        return 0


def load_volume(
    code: str | list[str] | None = None,
    start: str | None = None,
    end: str | None = None,
    db_path: str = dbm.DEFAULT_DB,
) -> pd.DataFrame:
    """读取 ETF 份额时序数据，可按 code / 日期区间过滤。

    :param code: 单个代码（``str``）或代码列表；``None`` 返回全量。
    :param start: 起始日期（含），``YYYY-MM-DD``。
    :param end: 截止日期（含），``YYYY-MM-DD``。
    :return: 列 ``[trade_date, code, etf_type, tot_vol]``，
        ``trade_date`` 已解析为 ``datetime``，按 ``(code, trade_date)`` 排序。
    """
    conn = sqlite3.connect(db_path)
    try:
        q = "SELECT trade_date, code, etf_type, tot_vol FROM etf_volume WHERE 1=1"
        params: list = []
        if code:
            codes = [code] if isinstance(code, str) else list(code)
            q += f" AND code IN ({','.join('?' * len(codes))})"
            params.extend(codes)
        if start:
            q += " AND trade_date >= ?"
            params.append(start)
        if end:
            q += " AND trade_date <= ?"
            params.append(end)
        q += " ORDER BY code, trade_date"
        df = pd.read_sql_query(q, conn, params=params, parse_dates=["trade_date"])
    finally:
        conn.close()
    return df


def search_meta(
    keyword: str,
    regex: bool = False,
    db_path: str = dbm.DEFAULT_DB,
) -> pd.DataFrame:
    """匹配 ``fund_meta``：按名称 / 代码 过滤，支持普通子串或正则。

    :param keyword: 查询串。

        - ``regex=False``（默认）：``%keyword%`` 子串匹配（LIKE），适合
          ``"510300"`` / ``"沪深300"`` / ``"红利低波"`` 这类直接关键词。
        - ``regex=True``：把 keyword 当 Python 正则，用 SQLite 的 ``REGEXP``
          算子做 ``re.search`` 级部分匹配。非法正则会抛 ``re.error``。
          常见用法（详见网页说明）：

            * ``红利.*低波`` — 红利后接低波（中间可有别的字）
            * ``沪深300|中证500|科创50`` — 多个指数一起匹配（``|``）
            * ``^510`` — 代码以 510 开头（``^`` 锚定）
            * ``50ETF$`` — 名称以 50ETF 结尾（``$`` 锚定）
            * ``红利(100|50|低波)`` — 分组，红利率100/50/低波任一

    :return: 列 ``[code, name, kind]``，按 code 排序；无匹配返回空表。
    """
    keyword = (keyword or "").strip()
    if not keyword:
        return pd.DataFrame(columns=["code", "name", "kind"])

    if regex:
        # 先编译校验，非法正则直接抛，让上层给用户清晰提示。
        re.compile(keyword)

    conn = sqlite3.connect(db_path)
    conn.create_function("REGEXP", 2, _regexp)
    try:
        if regex:
            where, params = "name REGEXP ? OR code REGEXP ?", (keyword, keyword)
        else:
            kw = f"%{keyword}%"
            where, params = "name LIKE ? OR code LIKE ?", (kw, kw)
        df = pd.read_sql_query(
            f"""
            SELECT code, name, kind FROM fund_meta
            WHERE {where}
            ORDER BY code
            """,
            conn,
            params=params,
        )
    finally:
        conn.close()
    return df


def date_bounds(
    db_path: str = dbm.DEFAULT_DB,
) -> tuple[str | None, str | None]:
    """返回 etf_volume 的 ``(最早日期, 最晚日期)``，无数据返回 ``(None, None)``。"""
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT MIN(trade_date), MAX(trade_date) FROM etf_volume"
        ).fetchone()
    finally:
        conn.close()
    return (row[0], row[1]) if row else (None, None)


def top_by_latest_volume(n: int = 10, db_path: str = dbm.DEFAULT_DB) -> pd.DataFrame:
    """最近一个交易日份额最大的 n 只 ETF（带名称）。"""
    conn = sqlite3.connect(db_path)
    try:
        df = pd.read_sql_query(
            """
            SELECT v.code, m.name, v.tot_vol
            FROM etf_volume v
            LEFT JOIN fund_meta m ON m.code = v.code
            WHERE v.trade_date = (SELECT MAX(trade_date) FROM etf_volume)
            ORDER BY v.tot_vol DESC
            LIMIT ?
            """,
            conn,
            params=(n,),
        )
    finally:
        conn.close()
    return df


if __name__ == "__main__":
    print("=== 最近交易日份额 Top 10 ===")
    print(top_by_latest_volume(10).to_string(index=False))
