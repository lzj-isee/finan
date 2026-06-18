# 脚本说明

每个脚本自包含、可独立运行：

```bash
uv run python scripts/<脚本名>.py
```

## `migrate_v1_to_v2.py` — v1→v2 表结构迁移（一次性）

把旧的 `sse_etf_volume(stat_date, sec_code, sec_name, ...)` 迁到 v2 结构：
`etf_volume(trade_date, code, etf_type, tot_vol)` + `fund_meta(code, name, ...)`。
迁移前自动备份 `data/finan.db`，全程一个事务、失败回滚、迁移后校验行数。已迁移过则跳过。

```bash
uv run python scripts/migrate_v1_to_v2.py
```

## `probe_etf_api.py` — ETF 规模接口探针

**用途**：用无头浏览器打开 SSE ETF 规模页面，监听网络请求，抓出页面背后真正加载数据的 JSON 接口（URL、参数、返回体）。

**为什么需要它**：SSE 官网的表格是 JS 动态渲染的，HTML 里没有数据，`sqlId` 等关键参数是动态拼接的、静态分析很难挖出来。跑一次这个探针，就能从真实网络流量里拿到完整接口定义。

**运行方式**：

```bash
uv run python scripts/probe_etf_api.py
```

**依赖**：`playwright` + 系统 Microsoft Edge（用 `channel="msedge"` 直接驱动，无需下载 Chromium 内核）。

**运行结果**：抓到了核心接口 `query.sse.com.cn/commonQuery.do`，`sqlId=COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L`，以及补全简称的 `queryExpandName.do`。接口详情见 [`docs/data-sources/sse-etf-volume.md`](../data-sources/sse-etf-volume.md)。

**后续定位**：接口已摸清，**正式采集不再需要 Playwright**，改用轻量的 `requests` 直调 JSON。本脚本作为接口发现的记录保留，平时不参与日常采集。

---

## `backfill_etf_volume.py` — ETF 总份额采集（补历史/增量）

**用途**：把上交所每个交易日的 ETF 总份额采集并落库到 SQLite。支持首次全量追溯（回溯到 2016-01-01）和日常增量补齐。

**核心逻辑**（实现在 `finan/` 包）：

- 按自然日推进，自动跳过周末；节假日接口返回空，自动跳过（无需交易日历）。
- **增量**：从库里最晚日期的次日补到今天；库为空才追溯到 2016-01-01。一周忘了跑，只补这一周。
- 只保留查到「扩位简称」的行，缺简称的忽略。
- 写库幂等（按 `日期+代码` upsert），反复跑同一天不会产生脏数据。
- 用 `logging` 输出进度，方便人工执行时排查。

**运行方式**：

```bash
# 日常增量（推荐加到定时任务）：库为空时自动从 2016-01-01 追溯
uv run python scripts/backfill_etf_volume.py

# 强制从某日起补（覆盖式 upsert）
uv run python scripts/backfill_etf_volume.py --since 2024-01-01

# 指定数据库路径
uv run python scripts/backfill_etf_volume.py --db /path/to/finan.db

# 打开 DEBUG 日志
uv run python scripts/backfill_etf_volume.py -v
```

**数据落库**：`data/finan.db`，表 `etf_volume`：

| 列 | 含义 |
|----|------|
| `trade_date` | 交易日 YYYY-MM-DD |
| `code` | 证券代码 |
| `etf_type` | 类型（单市/跨市） |
| `tot_vol` | 总份额（万份） |

主键 `(trade_date, code)`。基金名称不进此表，走 `fund_meta(code, name, kind, updated_at)` 元信息表（采集时自动 upsert，跨天复用）。

**首次全量追溯耗时**：约 2500+ 个交易日，对源站有礼貌的间隔，预计 20~40 分钟。日常增量通常只需补几天，秒级完成。

**容错与重试**：网络层用 `tenacity` 对瞬时错误（超时 / 连接错误 / 5xx / 429 限流）自动重试，指数退避（1s→2s→4s，上限 10s），最多 4 次；重试过程打 WARNING 日志，可在终端看到。

**错误中止而非静默跳过**：瞬时错误已被重试兜住，若重试耗尽仍失败（接口变更、解析异常等真实问题），**整批采集会抛出异常并中止**——不会留下"看不见的数据洞"。之前已成功的天都已 `commit` 入库，不会丢；排查/恢复后重新跑增量（`uv run python scripts/backfill_etf_volume.py`），会从库中最晚日期的次日继续，无需从头追溯。事后也可对该日 `--since <日期>` 单独验证补齐。

> 注："无数据"（节假日 / 周末 / 当天尚未更新）不是错误，会正常跳过并继续；只有抛异常才中止。

