"""ETF 分析：从库里读份额/净值，做计算，返回 DataFrame。

只读、不碰网络。等净值数据（etf/nav）入库后，这里会有
``volume_vs_nav(code)`` 之类把份额与净值对齐的相关性分析。
"""

from __future__ import annotations

import sqlite3

import pandas as pd

from finan.common import db as dbm


def load_volume(code: str | None = None, db_path: str = dbm.DEFAULT_DB) -> pd.DataFrame:
    """读取 ETF 份额时序数据。

    :param code: 指定基金代码则只返回该基金；不指定则返回全量。
    :return: 列 ``[trade_date, code, etf_type, tot_vol]``，
        ``trade_date`` 已解析为 ``datetime``。
    """
    conn = sqlite3.connect(db_path)
    try:
        q = "SELECT trade_date, code, etf_type, tot_vol FROM etf_volume"
        params: tuple = ()
        if code:
            q += " WHERE code = ?"
            params = (code,)
        df = pd.read_sql_query(q, conn, params=params, parse_dates=["trade_date"])
    finally:
        conn.close()
    return df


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
