# finan — 金融数据采集

收集各类金融数据（A 股、ETF、基金等）的 Python 项目。

## 技术栈

- **运行/依赖管理**：[uv](https://docs.astral.sh/uv/)（Python 3.12）
- **HTTP 采集**：`requests`
- **浏览器探针**：`playwright`（仅用于发现动态页面的 JSON 接口，日常采集不依赖浏览器）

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
├── finan/          # 采集逻辑包（sse 接口客户端 / sqlite 存储 / 编排）
├── scripts/        # 命令行脚本（探针、采集入口，每个可独立运行）
├── data/           # 落库数据（SQLite，运行后自动生成）
├── docs/           # 项目文档（数据源说明、脚本用途等）
├── CLAUDE.md       # AI 协作约定（uv 用法、项目规范）
└── pyproject.toml  # 依赖声明
```

## 当前能力

- **上交所 ETF 总份额**（`finan.etf_volume` + `scripts/backfill_etf_volume.py`）
  - 补历史：回溯到 2016-01-01；增量：从库中最晚日期的次日补到今天。
  - 落库到 `data/finan.db`，表 `sse_etf_volume`。
  - 详见 [`docs/data-sources/sse-etf-volume.md`](docs/data-sources/sse-etf-volume.md)。

## 文档

- 数据源说明：[`docs/data-sources/`](docs/data-sources/)
- 脚本用途：[`docs/scripts/`](docs/scripts/)
