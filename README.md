# finan — 金融数据采集

收集各类金融数据（A 股、ETF、基金等）的 Python 项目。

## 快速开始

```bash
# 1. 安装依赖（按 uv.lock 精确安装）
uv sync

# 2. 一键：更新库 + 启动看板（推荐日常只跑这个）
uv run python scripts/serve.py
```

`scripts/serve.py` 先**增量更新** ETF 份额库（库为空时自动追溯到 2016-01-01；否则只补最晚日期的次日到今天），再启动 Streamlit 交互看板（`http://localhost:8501`，自动打开浏览器）。

看板「ETF 份额查询」Tab：输入代码或关键词（`510300` / `沪深300` / `红利低波`，支持正则）匹配 ETF，看总份额时序，默认最近 1 年、可拖动调节；候选按区间平均份额降序、可设 Top N。详见 [`docs/scripts/serve.md`](docs/scripts/serve.md)。

> 镜像已配置（清华源，见 `~/.config/uv/uv.toml`），换机器直接 `uv sync` 即可。

## 技术栈

- **运行/依赖管理**：[uv](https://docs.astral.sh/uv/)（Python 3.12）
- **HTTP 采集**：`requests`（+ `tenacity` 重试）
- **浏览器探针**：`playwright`（仅用于发现动态页面的 JSON 接口，日常采集不依赖浏览器）
- **分析**：`pandas`
- **报告**：`plotly`（静态 HTML）
- **交互看板**：`streamlit`（本地起一个浏览器即可查询，无需部署）

## 目录结构

```
finan/
├── finan/                # 采集/分析/报告/看板 包
│   ├── common/           # 公共层：http(Session+重试) db(连接+通用upsert)
│   ├── sources/          # 数据源 HTTP 客户端：sse.py
│   ├── etf/              # ETF 域：meta(元信息表) volume(份额)
│   ├── analysis/         # 分析(只读查库→DataFrame)
│   ├── reports/          # 静态报告(HTML+Plotly)
│   └── web/              # 交互看板(Streamlit)：代码/关键词查份额，可调时间
├── scripts/              # 命令行脚本：一键入口、采集、探针、迁移
├── data/                 # SQLite 数据 + 生成的 HTML 报告（运行后自动生成，已 gitignore）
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

## 文档

- 数据源说明：[`docs/data-sources/`](docs/data-sources/)
- 脚本用途：[`docs/scripts/`](docs/scripts/)
