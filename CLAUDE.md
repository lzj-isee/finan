# CLAUDE.md

收集金融数据（A 股 / ETF / 基金）的 Python 项目。

## 统一入口（最重要）

日常只跑一个脚本——**先增量更新库，再启动交互看板**：

```bash
uv run python scripts/serve.py
```

- 采集逻辑在 `finan/etf/volume.py`：增量从库中最晚日期的次日补到今天；库为空才回溯到 2016-01-01。
- 看板 `finan/web/app.py`（Streamlit）：按代码 / 关键词 / 正则匹配 ETF，看份额时序。
- 单独跑：采集 `scripts/backfill_etf_volume.py`；只起看板 `uv run streamlit run finan/web/app.py`。

## 环境（uv）

- 包管理器 **uv**，Python 3.12。**一律用 `uv run python …`，不要用系统 `python` / `pip`**。
- 换机器：`uv sync`（按 `uv.lock` 精确装；镜像见 `~/.config/uv/uv.toml`，已配清华源）。
- 加依赖：`uv add <pkg>`（写入 `pyproject.toml`）；临时装用 `uv pip install`。

## 项目结构

业务逻辑放 `finan/` 包，命令行入口放 `scripts/`（每个都能 `uv run python` 独立跑）。

```
finan/
├── common/     # 公共：http(Session+tenacity重试) db(连接+通用upsert)
├── sources/    # 数据源 HTTP 客户端：sse.py
├── etf/        # ETF 域：meta(元信息表) volume(份额)
├── analysis/   # 分析：只读查库 → pandas.DataFrame
├── reports/    # 静态 HTML 报告（Plotly）
└── web/        # Streamlit 交互看板
```

## 约定（重要）

- **包**：逻辑进 `finan/`，入口进 `scripts/`；`finan` 已可编辑安装，**无需改 `sys.path`**。采集脚本用标准 `logging`，`urllib3` 等噪音库压到 WARNING。
- **数据库**：单库 `data/finan.db`，表名 `<域>_<指标>`（`etf_volume` / `etf_nav` / …）。
- **列名统一**：日期列 `trade_date`、代码列 `code`，主键 `(trade_date, code)`，方便跨表 join。
- **名称不进数据表**：统一放 `fund_meta(code, name, kind, updated_at)`，采集时 upsert（跨天复用，避免每天重复查简称）。
- **采集容错**：瞬时错误由 `common/http.py` 的 tenacity 重试兜住；重试耗尽仍失败则**整批中止**（不留静默数据洞），已 commit 的天不丢，重跑增量续上。

## 已摸清的数据源

- **SSE ETF 规模**：JSONP 接口 `query.sse.com.cn/commonQuery.do`（核心 `sqlId=COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L`）+ `queryExpandName.do` 补扩位简称。`requests` 直调，无需浏览器。详见 [`docs/data-sources/sse-etf-volume.md`](docs/data-sources/sse-etf-volume.md)。

## Playwright 注意事项

- **仅作"接口探针"用，日常采集走 `requests`**（见 `scripts/probe_etf_api.py`）。
- 用**系统 Microsoft Edge**（`channel="msedge"`）驱动，**不需要 `playwright install chromium`**（官方 CDN 境内不通，npmmirror 也缺 cft 构建）。
