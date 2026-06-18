# 脚本说明

每个脚本自包含、可独立运行：

```bash
uv run python scripts/<脚本名>.py
```

## `serve.py` — 一键入口（更新库 + 启动网页）

**用途**：先增量更新 ETF 份额库，再启动一个交互式网页看板（Streamlit）。日常只跑这一个脚本即可。

**步骤**：
1. 增量更新 `data/finan.db`（库为空时自动从 2016-01-01 追溯；否则只补最晚日期的次日到今天）。
2. 启动 Streamlit 网页（`http://localhost:8501`），自动打开浏览器。

```bash
uv run python scripts/serve.py              # 更新库 + 起网页（默认）
uv run python scripts/serve.py --no-update  # 跳过更新，直接起网页
uv run python scripts/serve.py --port 8502  # 指定端口
```

**网页功能**（`finan/web/app.py`）：

- **ETF 份额查询**：输入基金代码或关键词（如 `510300` / `沪深300` / `红利低波`），
  匹配到的 ETF 多选勾选，展示总份额时序（Plotly 折线，万份），默认最近 1 年，可拖动时间范围；
  附"区间变动摘要"（首日→末日、净增减、百分比）和原始数据表。

### 正则匹配（过滤更灵活）

输入框旁有「正则匹配」开关。**关闭**时是普通子串匹配（`沪深300` 直接输即可）；
**开启**后输入按 Python 正则、做 `re.search` 级部分匹配，常用写法：

| 正则 | 含义 | 例 |
|------|------|----|
| `红利.*低波` | 红利后接低波（中间可有别的字） | 红利低波ETF华泰柏瑞 |
| `沪深300\|中证500\|科创50` | 多个指数一起（`\|` = 或） | 一次圈出三组 ETF |
| `^510` | 代码以 510 开头（`^` 锚起始） | 上交所 510 系 |
| `50ETF$` | 名称以 50ETF 结尾（`$` 锚末尾） | 排除"50ETF联接" |
| `红利(100\|50\|低波)` | 分组，红利率 100/50/低波任一 | 三类红利一起看 |
| `A500` | 普通子串（正则下也成立） | 含 A500 的 ETF |

要点：

- 匹配同时作用于**名称和代码**（`name OR code`）。
- 正则里 `.` 是「任意字符」，要匹配字面的点用 `\.`。
- **锚定**用 `^`（开头）/ `$`（结尾），避免误伤（如 `红利` 会匹配所有红利系，`^红利低波` 才锁定开头）。
- 多选合并看一张图：`沪深300|中证500`，再在多选里挑要对比的。
- 输入非法正则（如 `红利(`）会提示并标红，不会崩。


> 单独起网页（不更新库）：`uv run streamlit run finan/web/app.py`
> 采集细节见 [`backfill_etf_volume.md`](backfill_etf_volume.md)。

---

## `backfill_etf_volume.py` — ETF 总份额采集（补历史/增量）

详见 [`backfill_etf_volume.md`](backfill_etf_volume.md)。

---

## `migrate_v1_to_v2.py` — v1→v2 表结构迁移（一次性）

详见 [`backfill_etf_volume.md`](backfill_etf_volume.md#迁移脚本)。

---

## `probe_etf_api.py` — ETF 规模接口探针

详见 [`backfill_etf_volume.md`](backfill_etf_volume.md#接口探针)。
