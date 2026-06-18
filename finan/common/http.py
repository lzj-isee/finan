"""共享 HTTP 客户端。

所有数据源（SSE / akshare / tushare …）共用：

- 一个 :class:`requests.Session`（连接池，复用 TCP 连接，比每次新建快很多）；
- 统一的请求头（UA / Referer）；
- 统一的瞬时错误重试（指数退避，tenacity）；
- JSONP 外层剥壳。
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import requests
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

log = logging.getLogger("finan.common.http")

#: 全局共享 Session（进程内连接池）。
session = requests.Session()

#: 默认请求头。Referer 对多数源不严格校验，但带上更稳，避免风控。
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120 Safari/537.36"
    ),
    "Referer": "https://www.sse.com.cn/",
}

#: JSONP 外层形如 `callbackName(...);`，用来剥掉回调包一层。
_JSONP_RE = re.compile(r"^[a-zA-Z_$][\w$]*\((.*)\);?\s*$", re.DOTALL)

#: 默认单接口超时（秒）。
DEFAULT_TIMEOUT = 20

#: 瞬时错误重试装饰器：网络抖动 / 超时 / 连接错误 / 5xx / 429（限流）自动重试。
#:
#: - 指数退避：1s → 2s → 4s（上限 10s），足够应对偶发限流；
#: - 最多 4 次（1 次首发 + 3 次重试），仍失败则抛出，由上层决定如何处理。
_RETRY_NETWORK = retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type(requests.RequestException),
    before_sleep=before_sleep_log(log, logging.WARNING),
    reraise=True,
)


def strip_jsonp(text: str) -> Any:
    """剥掉 JSONP 的 ``callback(...)`` 外层，返回解析后的对象。"""
    m = _JSONP_RE.match(text.strip())
    return json.loads(m.group(1) if m else text)


@_RETRY_NETWORK
def get_jsonp(
    url: str,
    params: dict,
    *,
    timeout: int = DEFAULT_TIMEOUT,
    headers: dict | None = None,
) -> Any:
    """发起一次 JSONP GET 请求并剥掉回调外层。瞬时错误自动重试。

    :param url: 请求地址。
    :param params: 查询参数。
    :param timeout: 超时（秒）。
    :param headers: 额外请求头（与 :data:`DEFAULT_HEADERS` 合并）。
    :return: 解析后的 JSON 对象。
    """
    h = {**DEFAULT_HEADERS, **(headers or {})}
    resp = session.get(url, params=params, headers=h, timeout=timeout)
    resp.raise_for_status()  # 4xx/5xx 抛 RequestException，触发重试
    return strip_jsonp(resp.text)
