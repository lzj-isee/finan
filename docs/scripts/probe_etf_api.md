# 脚本说明

每个脚本自包含、可独立运行：

```bash
uv run python scripts/<脚本名>.py
```

## `probe_etf_api.py` — ETF 规模接口探针

**用途**：用无头浏览器打开 SSE ETF 规模页面，监听网络请求，抓出页面背后真正加载数据的 JSON 接口（URL、参数、返回体）。

**为什么需要它**：SSE 官网的表格是 JS 动态渲染的，HTML 里没有数据，`sqlId` 等关键参数是动态拼接的、静态分析很难挖出来。跑一次这个探针，就能从真实网络流量里拿到完整接口定义。

**运行方式**：

```bash
uv run python scripts/probe_etf_api.py
```

**依赖**：`playwright` + 系统 Microsoft Edge（用 `channel="msedge"` 直接驱动，无需下载 Chromium 内核）。

**运行结果**：抓到了核心接口 `query.sse.com.cn/commonQuery.do`，`sqlId=COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L`。接口详情见 [`docs/data-sources/sse-etf-volume.md`](../data-sources/sse-etf-volume.md)。

**后续定位**：接口已摸清，**正式采集不再需要 Playwright**，改用轻量的 `requests` 直调 JSON。本脚本作为接口发现的记录保留，平时不参与日常采集。

---

（后续正式采集脚本补充于此）
