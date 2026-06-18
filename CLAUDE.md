# CLAUDE.md

本项目（finan）用于收集金融数据。

## 环境

- 包管理器：**uv**（项目用 uv 管理虚拟环境，`.venv/` 已存在）
- Python 版本：3.12（由 uv 管理）
- 全局配置：`~/.config/uv/uv.toml` 已配置清华镜像源

## uv 使用约定（重要）

本项目用 uv 管理依赖和运行 Python，**不要直接用系统 `python` / `pip`**。

### 运行 Python / 脚本

```bash
# 在项目环境里运行任意脚本（自动使用 .venv，无需手动 activate）
uv run python script.py
uv run python -c "import akshare; print(akshare.__version__)"
uv run jupyter notebook        # 跑 notebook
```

> 绝大多数情况用 `uv run` 即可，**不需要** `source .venv/bin/activate`。

### 安装依赖

```bash
# 管理项目依赖（会写入 pyproject.toml，推荐）
uv add akshare pandas
uv add --dev ruff pytest

# 单次安装到当前 venv（pip 兼容接口，不写 pyproject）
uv pip install requests
```

> 优先用 `uv add`，它能跟踪到 `pyproject.toml`；`uv pip install` 只在临时装包时用。

### 同步环境 / 锁依赖

```bash
uv sync        # 按 uv.lock 安装精确版本的依赖（换机器/CI 时用）
uv lock        # 重新解析、更新 uv.lock
```

### 列出已装包

```bash
uv pip list
uv tree        # 查看依赖树
```

### Python 版本管理

```bash
uv python list            # 查看 uv 管理的 Python
uv python pin 3.12        # 固定项目 Python 版本
```

## 项目现状

- 项目已 `uv init`，`finan` 已配为可编辑安装包（`uv sync` 后可直接 `import finan`）
- 当前依赖：`playwright`（浏览器探针）、`requests`（HTTP 采集）、`tenacity`（瞬时错误重试+指数退避）、`pandas`（分析）、`plotly`（报告图表）、`streamlit`（交互看板）
- 已采集：上交所 ETF 总份额（`scripts/backfill_etf_volume.py`，落库 `data/finan.db`）
- 一键入口：`uv run python scripts/serve.py`（增量更新库 + 启动 Streamlit 看板 `finan/web/app.py`）
- 架构设计见 [`docs/architecture.md`](docs/architecture.md)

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
├── scripts/              # 命令行脚本：探针 + 采集入口，每个可 uv run 独立运行
├── data/                 # SQLite 数据 + 生成的 HTML 报告（运行后自动生成）
├── docs/                 # 文档（架构、数据源、脚本用途）
└── pyproject.toml
```

## 包约定

- **业务逻辑放 `finan/` 包**，**命令行入口放 `scripts/`**。
- 跑脚本一律 `uv run python scripts/xxx.py`；`finan` 已可编辑安装，无需改 `sys.path`。
- 采集脚本用标准 `logging`，`urllib3` 等噪音库压到 WARNING，终端清爽。

## 数据库约定（重要）

- 单库 `data/finan.db`，表名 `<域>_<指标>`：`etf_volume` / `etf_nav` / …
- **日期列统一 `trade_date`，代码列统一 `code`**，主键 `(trade_date, code)`，方便跨表 join。
- **名称不进数据表**：统一放 `fund_meta(code, name, kind, updated_at)`，采集时 upsert
  （跨天复用，避免每天重复查简称）。

## 已摸清的数据源

- **SSE ETF 规模**：JSONP 接口 `query.sse.com.cn/commonQuery.do`，可用 `requests` 直调（无需浏览器）。详见 [`docs/data-sources/sse-etf-volume.md`](docs/data-sources/sse-etf-volume.md)。

## Playwright 注意事项

- 项目用 **系统 Microsoft Edge**（`channel="msedge"`）驱动，**不需要 `playwright install chromium`**。
- Playwright 官方 CDN 在境内不通，npmmirror 也缺 cft 构建；用系统 Edge 正好绕开下载问题。
- Playwright 仅作"接口探针"用，日常采集走 `requests`。

## 待定事项

- 存储方案（SQLite / Parquet / DuckDB 等）
- 更新调度方式（cron / launchd / 脚本手动）
- 正式采集脚本（基于已摸清的 ETF 接口）
