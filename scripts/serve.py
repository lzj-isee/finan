"""一键入口：先增量更新 ETF 份额库，再启动交互式网页。

用法
----
::

    uv run python scripts/serve.py              # 更新库 + 起网页（默认）
    uv run python scripts/serve.py --no-update  # 跳过更新，直接起网页
    uv run python scripts/serve.py --port 8502  # 指定端口

更新走 :mod:`finan.etf.volume` 的增量回填（库为空时自动从 2016-01-01 追溯；
已有数据则只补库中最晚日期的次日到今天）。网页是 Streamlit 应用
（:mod:`finan.web.app`）。

也可分别用各自脚本：采集见 ``scripts/backfill_etf_volume.py``，
单独起网页见 ``uv run streamlit run finan/web/app.py``。
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
from datetime import date

from finan.common import db as dbm
from finan.etf import volume

log = logging.getLogger("finan.serve")

#: Streamlit app 文件（相对项目根）。
APP_PATH = "finan/web/app.py"

#: 默认端口。
DEFAULT_PORT = 8501


def setup_logging() -> None:
    """配置终端日志，压掉 urllib3 噪音。"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    for noisy in ("urllib3", "urllib3.connectionpool", "requests", "charset_normalizer"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def update_db(db_path: str) -> None:
    """增量更新 ETF 份额库。"""
    log.info("=== 步骤 1/2：增量更新 ETF 份额库 ===")
    with dbm.connect(db_path) as conn:
        volume.init(conn)
        res = volume.backfill_incremental(conn)
        if res is None:
            log.info("库已是最新，跳过采集。")
        else:
            days, rows = res
            log.info("采集完成：%d 个交易日，%d 行。", days, rows)
        last = dbm.get_last_trade_date(conn, volume.TABLE)
        total_days = dbm.get_trade_date_count(conn, volume.TABLE)
    log.info("当前库中最晚日期 %s，共 %d 个交易日。", last, total_days)


def launch_app(port: int) -> int:
    """启动 Streamlit 网页（前台运行，会阻塞直到用户关掉）。"""
    log.info("=== 步骤 2/2：启动 Streamlit 网页（http://localhost:%d）===", port)
    cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        APP_PATH,
        "--server.port",
        str(port),
        "--server.headless",
        "false",
        "--browser.gatherUsageStats",
        "false",
    ]
    # 继承当前环境，用项目 .venv 的 python。
    return subprocess.call(cmd)


def parse_args() -> argparse.Namespace:
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    default_db = os.path.join(root, dbm.DEFAULT_DB)

    p = argparse.ArgumentParser(description="一键：更新 ETF 份额库 + 启动交互式网页。")
    p.add_argument(
        "--db",
        default=default_db,
        help=f"SQLite 路径（默认 {default_db}）。",
    )
    p.add_argument(
        "--no-update",
        action="store_true",
        help="跳过库更新，直接起网页。",
    )
    p.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"网页端口（默认 {DEFAULT_PORT}）。",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()
    setup_logging()

    if not args.no_update:
        try:
            update_db(args.db)
        except Exception:
            log.exception("更新库失败；中止启动。排查后重跑，或用 --no-update 先看网页。")
            return 1
    else:
        log.info("跳过库更新（--no-update）。")

    return launch_app(args.port)


if __name__ == "__main__":
    raise SystemExit(main())
