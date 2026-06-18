"""上海证券交易所（SSE）数据接口客户端。

只负责"取数"：把页面背后的 JSONP 接口封装成普通 Python 函数，
调用方拿到的是已剥掉 JSONP 外层的纯数据。

接口文档见 docs/data-sources/sse-etf-volume.md。
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import requests
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

log = logging.getLogger("finan.sse")

#: 接口根地址。
BASE = "https://query.sse.com.cn"

#: 请求头。SSE 对 Referer 不严格校验，但带上更稳，避免被风控。
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120 Safari/537.36"
    ),
    "Referer": "https://www.sse.com.cn/market/funddata/volumn/etfvolumn/",
}

#: ETF 规模接口的 sqlId。
ETF_VOLUME_SQL_ID = "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L"

#: JSONP 外层形如 `callbackName(...);`，用来剥掉回调包一层。
_JSONP_RE = re.compile(r"^[a-zA-Z_$][\w$]*\((.*)\);?\s*$", re.DOTALL)

#: 默认单接口超时（秒）。
DEFAULT_TIMEOUT = 20

#: 默认每页条数。站点原生分页是 25；这里取 100，是"温和服务端"和"减少往返"
#: 的折中。万一某日 ETF 数量超过单页容量，:func:`fetch_etf_volume` 会自动翻页。
DEFAULT_PAGE_SIZE = 100

#: 瞬时错误重试装饰器：网络抖动 / 超时 / 连接错误 / 5xx / 429（限流）自动重试。
#:
#: - 指数退避：1s → 2s → 4s（上限 10s），足够应对偶发限流；
#: - 最多 4 次（1 次首发 + 3 次重试），仍失败则抛出，由上层决定跳过该日。
_RETRY_NETWORK = retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type(requests.RequestException),
    before_sleep=before_sleep_log(log, logging.WARNING),
    reraise=True,
)


@_RETRY_NETWORK
def _get_jsonp(url: str, params: dict, timeout: int = DEFAULT_TIMEOUT) -> Any:
    """发起一次 JSONP GET 请求并剥掉回调外层。瞬时错误自动重试。"""
    resp = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()  # 4xx/5xx 抛 RequestException，会触发重试
    return _strip_jsonp(resp.text)


def _strip_jsonp(text: str) -> Any:
    """剥掉 JSONP 的 ``callback(...)`` 外层，返回解析后的 dict。"""
    m = _JSONP_RE.match(text.strip())
    return json.loads(m.group(1) if m else text)


def _timestamp() -> str:
    """当前毫秒时间戳，作为防缓存参数 ``_``。"""
    return str(int(time.time() * 1000))


def fetch_etf_volume_page(
    stat_date: str = "",
    page_no: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[list[dict], int]:
    """取某一日 ETF 规模数据的单页。

    :param stat_date: 统计日期，``YYYY-MM-DD``；留空表示当天。
    :param page_no: 页码，从 1 开始。
    :param page_size: 每页条数。
    :return: ``(rows, total)``，``rows`` 为该页数据列表，``total`` 为总数。
    """
    params = {
        "jsonCallBack": "cb1",
        "isPagination": "true",
        "pageHelp.pageSize": page_size,
        "pageHelp.pageNo": page_no,
        "pageHelp.beginPage": page_no,
        "pageHelp.endPage": page_no,
        "pageHelp.cacheSize": "1",
        "sqlId": ETF_VOLUME_SQL_ID,
        "STAT_DATE": stat_date,
        "_": _timestamp(),
    }
    data = _get_jsonp(f"{BASE}/commonQuery.do", params, timeout=timeout)
    page = data.get("pageHelp", {}) or {}
    rows = page.get("data", []) or []
    total = int(page.get("total") or 0)
    return rows, total


def fetch_etf_volume(stat_date: str = "", page_size: int = DEFAULT_PAGE_SIZE) -> list[dict]:
    """取某一日的全量 ETF 规模数据（自动翻页，处理 >1 页的情况）。

    非交易日（周末、节假日）接口返回空列表。

    :param stat_date: 统计日期，``YYYY-MM-DD``；留空表示当天。
    :param page_size: 每页条数；某日数据超过该值会自动翻页直到取完。
    :return: 当日所有 ETF 行的列表，每行形如
        ``{"STAT_DATE", "ETF_TYPE", "SEC_CODE", "SEC_NAME", "TOT_VOL", "NUM"}``。
    """
    rows: list[dict] = []
    page_no = 1
    while True:
        chunk, total = fetch_etf_volume_page(
            stat_date, page_no=page_no, page_size=page_size
        )
        if not chunk:
            break
        rows.extend(chunk)
        if len(rows) >= total:
            break
        page_no += 1
    return rows


def fetch_expand_names(codes: list[str], timeout: int = DEFAULT_TIMEOUT) -> dict[str, str]:
    """按证券代码批量查询"基金扩位简称"（页面表格里实际显示的名字）。

    :param codes: 证券代码列表。
    :return: ``{code: 扩位简称}`` 映射；查不到的代码不会出现在返回里。
    """
    names: dict[str, str] = {}
    batch = 50  # 接口对单次 secCodes 数量有限制，分批稳妥
    for i in range(0, len(codes), batch):
        sub = codes[i : i + batch]
        params = {
            "jsonCallBack": "cb2",
            "secCodes": ",".join(sub),
            "_": _timestamp(),
        }
        data = _get_jsonp(
            f"{BASE}/security/stock/queryExpandName.do", params, timeout=timeout
        )
        for pair in data.get("result", []) or []:
            code, name = pair[0], pair[1]
            names[code] = name
    return names
