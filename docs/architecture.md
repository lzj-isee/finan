# 项目架构与设计

本文件记录 finan 项目的结构约定与设计取舍，**面向后续持续新增数据源、分析和报告**。
随项目演进更新。

## 设计原则

- **按"数据域"纵向切分**：每个数据（ETF份额 / ETF净值 / 个股行情）的建表 + 采集 + 编排放在一起，自成模块。
- **共享基础设施横向抽出**：HTTP、数据库、交易日历等公共能力集中在 `common/`，供所有数据域复用。
- **采集、分析、报告三层分离**：
  - `finan/` 只负责"把数据弄进库里"（采集）；
  - `analysis/` 只读查库，输出 `pandas.DataFrame`（分析，不碰网络）；
  - `reports/` 消费 analysis 的结果，渲染成网页（报告）。

## 目标结构

```
finan/
├── common/                  # 公共基础设施
│   ├── db.py               # 连接 + 通用 upsert + get_last_trade_date（多表共用）
│   ├── http.py             # 共享 requests.Session + 重试 + UA/Referer
│   └── calendar.py         # 交易日历（后续：真交易日，多数据源共用）
│
├── sources/                 # 按数据源分的 HTTP 客户端（薄）
│   └── sse.py              # 所有 SSE endpoint：ETF份额/ETF净值/个股行情…
│                          #   （akshare/tushare 将来各加一个文件）
│
├── etf/                     # ETF 数据域
│   ├── volume.py           # 份额：建表 + 采集编排
│   ├── nav.py              # 净值（新）
│   └── meta.py             # ★ code→扩位简称 单独建表 fund_meta，所有 ETF 表共用
│
├── stock/                   # 个股域（后续）
│   └── daily.py
│
├── analysis/                # 分析（只读查库，输出 DataFrame）
│   └── etf.py               # 例如：净值 vs 份额 相关性
│
└── reports/                 # 网页汇总（消费 analysis 结果）
    └── ...                 # 静态 HTML + Plotly

scripts/
├── collect/                 # 采集入口：backfill_etf_volume.py, backfill_etf_nav.py
├── analyze/                 # 分析入口
└── report/                  # 报告生成入口
```

> 当前代码（`finan/sse.py` / `finan/db.py` / `finan/etf_volume.py`）是 v0，
> 待按本结构重构（见文末"重构清单"）。

## 关键设计决定

| 议题 | 约定 | 理由 |
|------|------|------|
| **数据库** | 单库 `data/finan.db`，多表，表名按 `<域>_<指标>`（`etf_volume` / `etf_nav` / `stock_daily`） | 单文件好管理、跨表 join 直接；数据量大到 GB 级再考虑拆 |
| **日期列名** | 全项目统一用 `trade_date`（v0 的 `stat_date` 待改名） | 跨表 join 不用对齐列名 |
| **基金/证券名称** | 独立 `fund_meta(code, name)` 表，采集时 upsert；数据表只存 code | 去重名称 + 处理改名/新增/退市；顺带解决"跨天重复查简称"的慢 |
| **主键** | 时间序列统一 `(trade_date, code)` | 天然去重，幂等 upsert |
| **HTTP** | 共享 `requests.Session`（连接池） | v0 每次新建连接是后期变慢的一大原因 |
| **交易日** | 跳周末 + 空数据当节假日；后续引入真交易日历表 | 不依赖外部日历即可起步 |

## 数据库 schema（约定）

### `fund_meta` —— 证券元信息（基金/股票的"当前"名称等）

| 列 | 含义 |
|----|------|
| `code` | 证券代码（主键） |
| `name` | 扩位简称 / 显示名 |
| `kind` | 类型：`etf` / `stock` / … |
| `updated_at` | 最近一次更新时间 |

采集任何数据时顺带 upsert 到这里，作为全项目唯一的 code→name 来源。

### 数据表（如 `etf_volume` / `etf_nav`）

统一形态：

| 列 | 含义 |
|----|------|
| `trade_date` | 交易日 |
| `code` | 证券代码 |
| `<指标列>` | 该数据的值（份额万份 / 单位净值 …） |

主键 `(trade_date, code)`。

## 分析与报告

- **分析层**（`analysis/`）：用 `pandas` 从库里读出 DataFrame，做计算（相关性、比率、聚合）。**只读，不碰网络**。
  - 例：`analysis/etf.py` 里 `volume_vs_nav(code)` 返回某 ETF 份额与净值的对齐序列 + 相关性。
- **报告层**（`reports/`）：消费 analysis 结果，渲染成**静态 HTML + Plotly 图表**（一个可双击打开、好分享的 html 文件），零部署。需要交互筛选时再考虑 FastAPI。
- **依赖**：新增 `pandas`（分析）、`plotly`（报告）。

## 新增一个数据源/数据域的套路

1. 若是新源：`sources/<源>.py` 加 HTTP 客户端。
2. 新数据域：`<域>/<指标>.py`，内含建表（CREATE IF NOT EXISTS）+ fetch + 编排（补历史/增量，复用 `common/` 的 upsert / last_date / 交易日逻辑）。
3. 名称走 `fund_meta`，数据表只存 code。
4. 入口：`scripts/collect/backfill_<域>_<指标>.py`。
5. 文档：`docs/data-sources/<源-指标>.md`。

## 重构清单（当前 v0 → 目标结构）

等 ETF 份额全量回溯完成后执行：

1. SSE 的 HTTP（Session + 重试 + UA/Referer）抽到 `common/http.py`。
2. `etf_volume.py` 拆到 `finan/etf/volume.py`；SSE endpoint 抽到 `sources/sse.py`。
3. 建 `fund_meta` 表，`etf_volume` 只存 code；迁移历史数据里的 name 进 `fund_meta`。
4. `stat_date` → `trade_date` 统一。
5. 通用 upsert / `get_last_trade_date` 收进 `common/db.py`（表名参数化）。
6. 加依赖 `pandas`、`plotly`；建 `analysis/`、`reports/` 空骨架。
