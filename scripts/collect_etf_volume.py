"""采集上交所 ETF 逐日总份额。

数据来自两个接口拼接（详见 docs/data-sources/sse-etf-volume.md）：
  1. commonQuery.do         —— 取每只 ETF 的日期/代码/总份额(万份)
  2. queryExpandName.do     —— 按代码批量查「扩位简称」（页面上显示的名字）

输出：日期  代码  扩位简称  总份额(万份)
"""

import re
import time
import json
from urllib.parse import quote_plus

import requests

BASE = "https://query.sse.com.cn"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
    ),
    "Referer": "https://www.sse.com.cn/market/funddata/volumn/etfvolumn/",
}

JSONP_RE = re.compile(r"^[a-zA-Z_$][\w$]*\((.*)\);?\s*$", re.DOTALL)


def _strip_jsonp(text: str):
    """剥掉 JSONP 外层 callback(...)，返回 dict。"""
    m = JSONP_RE.match(text.strip())
    return json.loads(m.group(1) if m else text)


def fetch_etf_page(stat_date: str, page_no: int, page_size: int = 1000):
    """取一页 ETF 份额数据。stat_date 留空表示当天。"""
    cb = "cb1"
    params = {
        "jsonCallBack": cb,
        "isPagination": "true",
        "pageHelp.pageSize": page_size,
        "pageHelp.pageNo": page_no,
        "pageHelp.beginPage": page_no,
        "pageHelp.endPage": page_no,
        "pageHelp.cacheSize": "1",
        "sqlId": "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L",
        "STAT_DATE": stat_date,
        "_": str(int(time.time() * 1000)),
    }
    r = requests.get(f"{BASE}/commonQuery.do", params=params, headers=HEADERS, timeout=20)
    r.raise_for_status()
    data = _strip_jsonp(r.text)
    page = data.get("pageHelp", {})
    return data, page


def fetch_all_etf(stat_date: str = ""):
    """分页取全量，返回 list[dict]。"""
    rows = []
    page_no = 1
    while True:
        _, page = fetch_etf_page(stat_date, page_no)
        chunk = page.get("data", []) or []
        rows.extend(chunk)
        total = int(page.get("total") or 0)
        page_size = int(page.get("pageSize") or 1000)
        if len(rows) >= total or not chunk:
            break
        page_no += 1
    return rows


def fetch_expand_names(codes: list[str]) -> dict[str, str]:
    """按代码批量查扩位简称，返回 {code: name}。queryExpandName 单次约 25~100 个。"""
    names = {}
    batch = 50
    for i in range(0, len(codes), batch):
        sub = codes[i : i + batch]
        params = {
            "jsonCallBack": "cb2",
            "secCodes": ",".join(sub),
            "_": str(int(time.time() * 1000)),
        }
        r = requests.get(
            f"{BASE}/security/stock/queryExpandName.do",
            params=params,
            headers=HEADERS,
            timeout=20,
        )
        r.raise_for_status()
        data = _strip_jsonp(r.text)
        for pair in data.get("result", []) or []:
            code, name = pair[0], pair[1]
            names[code] = name
    return names


def main():
    rows = fetch_all_etf(stat_date="")
    if not rows:
        print("未取到数据（可能今日尚未收盘更新）")
        return

    codes = [r["SEC_CODE"] for r in rows]
    names = fetch_expand_names(codes)

    print(f"共 {len(rows)} 只 ETF\n")
    print(f"{'日期':<12}{'代码':<10}{'扩位简称':<22}{'总份额(万份)':>14}")
    print("-" * 60)
    for r in rows:
        code = r["SEC_CODE"]
        print(
            f"{r['STAT_DATE']:<12}{code:<10}{names.get(code, r.get('SEC_NAME','')):<22}"
            f"{r['TOT_VOL']:>14}"
        )


if __name__ == "__main__":
    main()
