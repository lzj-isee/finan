# finan — 金融数据采集

收集各类金融数据（A 股、ETF、基金等）的 Python 项目。

## 技术栈

- **运行/依赖管理**：[uv](https://docs.astral.sh/uv/)（Python 3.12）
- **HTTP 采集**：`requests`
- **浏览器探针**：`playwright`（仅用于发现动态页面的 JSON 接口，日常采集不依赖浏览器）
- **交互看板**：`streamlit`（本地起一个浏览器即可查询，无需部署）

## 快速开始

```bash
# 1. 安装依赖（按 uv.lock 精确安装）
uv sync

# 2. 运行脚本
uv run python scripts/<脚本名>.py
```

> 镜像已配置（清华源，见 `~/.config/uv/uv.toml`），换机器直接 `uv sync` 即可。

## 目录结构

```
finan/
├── finan/                # 采集/分析/报告 包
│   ├── common/           # 公共层：http(Session+重试) db(连接+通用upsert)
│   ├── sources/          # 数据源 HTTP 客户端：sse.py
│   ├── etf/              # ETF 域：meta(元信息表) volume(份额)
│   ├── analysis/         # 分析(只读查库→DataFrame)
│   ├── reports/          # 报告(静态HTML+Plotly)
│   └── web/              # 交互看板(Streamlit)：代码/关键词查份额，可调时间
├── scripts/              # 命令行脚本（探针、采集、迁移）
├── data/                 # SQLite 数据 + 生成的 HTML 报告
├── docs/                 # 文档（架构、数据源、脚本用途）
└── pyproject.toml
```

> 架构与设计取舍见 [`docs/architecture.md`](docs/architecture.md)。

## 当前能力

- **上交所 ETF 总份额**（`finan.etf.volume` + `scripts/backfill_etf_volume.py`）
  - 补历史：回溯到 2016-01-01；增量：从库中最晚日期的次日补到今天。
  - 落库到 `data/finan.db`，表 `etf_volume`（名称走 `fund_meta`）。
  - 详见 [`docs/data-sources/sse-etf-volume.md`](docs/data-sources/sse-etf-volume.md)。
- **分析**（`finan.analysis.etf`）：份额时序、Top 排行，返回 `pandas.DataFrame`。
- **报告**（`finan.reports.etf_volume`）：渲染成静态 HTML（Plotly 图表）。

## 一键：更新库 + 看板

```bash
uv run python scripts/serve.py   # 增量更新 ETF 份额库，再启动交互式网页（localhost:8501）
```

网页 Tab「ETF 份额查询」：输入代码或关键词（`510300` / `沪深300` / `红利低波`）匹配 ETF，
看总份额时序，默认最近 1 年可拖动调节。详见 [`docs/scripts/serve.md`](docs/scripts/serve.md)。

## 文档

- 数据源说明：[`docs/data-sources/`](docs/data-sources/)
- 脚本用途：[`docs/scripts/`](docs/scripts/)
