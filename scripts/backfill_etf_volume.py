"""补全 / 增量采集 上交所 ETF 总份额，写入 SQLite。

用法
----
# 日常增量（推荐加到定时任务）：从库里最晚日期的次日补到今天；
# 库为空时自动追溯到 2016-01-01。
uv run python scripts/backfill_etf_volume.py

# 强制从某个日期重新补（含该日往后，覆盖式 upsert）
uv run python scripts/backfill_etf_volume.py --since 2024-01-01

# 指定数据库路径
uv run python scripts/backfill_etf_volume.py --db /path/to/finan.db

文档见 docs/data-sources/sse-etf-volume.md、docs/architecture.md。
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date

from finan.common import db as dbm
from finan.etf import volume


def setup_logging(verbose: bool = False) -> None:
    """配置终端日志：带时间戳和级别，方便人工执行时排查。

    - 默认 INFO；``-v`` 打开 ``finan`` 包的 DEBUG。
    - urllib3 / requests 的连接日志始终压到 WARNING，避免刷屏。
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    if verbose:
        logging.getLogger("finan").setLevel(logging.DEBUG)
    # 压掉 requests/urllib3 的逐条连接日志，终端清爽。
    for noisy in ("urllib3", "urllib3.connectionpool", "requests", "charset_normalizer"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="采集上交所 ETF 总份额到 SQLite。")
    p.add_argument(
        "--db",
        default=dbm.DEFAULT_DB,
        help=f"SQLite 路径（默认 {dbm.DEFAULT_DB}）。",
    )
    p.add_argument(
        "--since",
        help="强制从该日期(YYYY-MM-DD，含)起补，覆盖式 upsert；"
        "不传则增量：从库中最晚日期的次日补到今天。",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="输出 DEBUG 级别日志。")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    setup_logging(args.verbose)

    with dbm.connect(args.db) as conn:
        volume.init(conn)
        if args.since:
            volume.backfill(conn, date.fromisoformat(args.since))
        else:
            volume.backfill_incremental(conn)

        last = dbm.get_last_trade_date(conn, volume.TABLE)
        days = dbm.get_trade_date_count(conn, volume.TABLE)
        logging.getLogger("finan").info(
            "完成。库中最晚日期 %s，共覆盖 %d 个交易日。", last, days
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
