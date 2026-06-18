"""一次性探针：用系统 Edge 打开 SSE ETF 规模页，抓出背后的 JSON 接口。
拿到 sqlId 和真实 URL/参数后，正式采集改用 requests 直调 JSON。
"""
from playwright.sync_api import sync_playwright

URL = "https://www.sse.com.cn/market/funddata/volumn/etfvolumn/"

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page()

    captured = []

    def on_response(resp):
        u = resp.url
        # 放宽：所有 query.sse / datasheet / json / .do 的请求都记下来
        if any(k in u for k in ("query.sse", "datasheet", "query.do", "sse.com.cn/api")) or u.endswith(".json"):
            try:
                body = resp.text()
            except Exception as e:
                body = f"<read body failed: {e}>"
            captured.append((u, body, resp.status))

    page.on("response", on_response)

    page.goto(URL, wait_until="networkidle", timeout=60000)
    # 表格默认渲染当天；若空，可能是收盘前。再等一下确保数据到位
    page.wait_for_timeout(3000)
    # 尝试点击查询按钮触发加载
    try:
        page.click(".search_btn", timeout=3000)
        page.wait_for_timeout(3000)
    except Exception:
        pass

    browser.close()

print(f"\n===== 捕获到 {len(captured)} 个 query.do 请求 =====\n")
for i, (u, body, status) in enumerate(captured, 1):
    print(f"----- 请求 {i}  [HTTP {status}] -----")
    print("URL:", u)
    print("返回体(前 2000 字):\n", body[:2000])
    print()
