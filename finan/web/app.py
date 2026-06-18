"""Streamlit 交互式网页入口。

启动（推荐用一键脚本）::

    uv run python scripts/serve.py            # 先增量更新库，再起网页
    uv run streamlit run finan/web/app.py     # 只起网页，不更新库

当前能力
--------
- **ETF 份额查询**：输入基金代码或关键词（如 ``510300`` / ``沪深300`` / ``红利低波``），
  匹配到 ETF 后展示总份额时序；默认最近 1 年，可拖动时间范围。

后续可在此文件追加更多 Tab（净值 / 份额×净值 相关性 / 股票 …）。
"""

from __future__ import annotations

import re
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from finan.analysis import etf as etf_analysis
from finan.common import db as dbm

#: 默认回看窗口（年）。
DEFAULT_LOOKBACK_YEARS = 1


def render_volume_tab() -> None:
    """ETF 份额查询 Tab。"""
    st.subheader("ETF 份额查询")
    st.caption("输入基金代码或关键词（如 510300、沪深300、红利低波），看总份额随时间的变动。")

    min_date, max_date = etf_analysis.date_bounds(db_path=dbm.DEFAULT_DB)
    if max_date is None:
        st.warning("数据库还没有份额数据，先跑一次 `uv run python scripts/serve.py` 或 `scripts/backfill_etf_volume.py`。")
        return

    db_end = date.fromisoformat(max_date)
    db_start_window = db_end - timedelta(days=365 * DEFAULT_LOOKBACK_YEARS)
    db_min = date.fromisoformat(min_date) if min_date else db_start_window

    query = st.text_input(
        "基金代码 / 关键词",
        value="510300",
        placeholder="510300 / 沪深300 / 红利低波 / 科创50 …",
        help="代码精确匹配；中文按名称模糊匹配（仅库中已记录的 SSE ETF）。",
    )
    use_regex = st.toggle(
        "正则匹配",
        value=True,
        help=(
            "开启后把上面的输入当**正则表达式**（Python 语法，部分匹配）。\n\n"
            "常用写法：\n"
            "- `红利.*低波` —— 红利后接低波\n"
            "- `沪深300|中证500|科创50` —— 多个指数一起（`|`）\n"
            "- `^510` —— 代码以 510 开头（`^` 锚起始）\n"
            "- `50ETF$` —— 名称以 50ETF 结尾（`$` 锚末尾）\n"
            "- `红利(100|50|低波)` —— 分组，红利率 100/50/低波任一\n"
            "- `.` 在正则里是「任意字符」，要匹配字面点用 `\\.`\n\n"
            "关闭时是普通子串匹配（`沪深300` 直接输即可）。"
        ),
    )

    # 1) 解析候选（只匹配，尚未排序）
    candidates = _resolve_candidates(query, use_regex)
    if candidates is None:  # 非法正则
        st.error(f"「{query}」不是合法的正则表达式，请检查括号/转义，或关掉「正则匹配」。")
        return
    if candidates.empty:
        st.info(f"没匹配到包含「{query}」的 ETF，换个关键词试试。")
        return

    # 2) 时间范围（默认最近 1 年）——先定区间，再据此排序
    start, end = st.date_input(
        "时间范围",
        value=(db_start_window, db_end),
        min_value=db_min,
        max_value=db_end,
        help=f"库中数据范围 {min_date} ~ {max_date}",
    )
    if isinstance(start, date) and isinstance(end, date) and start > end:
        st.error("起始日期不能晚于截止日期。")
        return

    # 3) 取该区间内所有候选的份额，按「区间平均份额」从高到低排（区间即排序依据）
    df_all = etf_analysis.load_volume(
        code=candidates["code"].tolist(),
        start=start.isoformat(),
        end=end.isoformat(),
        db_path=dbm.DEFAULT_DB,
    )
    if df_all.empty:
        st.info(f"所选区间 {start} ~ {end} 内没有数据，试试拉大范围。")
        return

    avg_in_range = df_all.groupby("code")["tot_vol"].mean()
    candidates = candidates.assign(avg_vol=candidates["code"].map(avg_in_range))
    candidates = candidates.sort_values(
        "avg_vol", ascending=False, na_position="last", kind="mergesort"
    )

    # 4) 勾选要看哪几只（已按该区间平均份额降序；N 控制默认范围，≤0 全选）
    options = [f"{c}  {n}" for c, n in zip(candidates["code"], candidates["name"])]
    top_n = st.number_input(
        "显示 Top N（≤0 表示全部）",
        min_value=0,
        value=5,
        step=1,
        help="已按该区间平均份额降序，默认取前 N 只；填 0 表示全部。仍可在下面手动增删。",
    )
    default_sel = options if top_n <= 0 else options[: int(top_n)]
    selected = st.multiselect(
        f"匹配到 {len(options)} 只 · 按该区间平均份额从高到低"
        f"（默认 Top {int(top_n) if top_n > 0 else '全部'}，可增删）",
        options=options,
        default=default_sel,
    )
    codes = [s.split("  ", 1)[0] for s in selected]
    if not codes:
        st.info("至少选一只 ETF。")
        return

    df = df_all[df_all["code"].isin(codes)].copy()

    names = dict(zip(candidates["code"], candidates["name"]))
    df = df.assign(name=df["code"].map(names).fillna(df["code"]))

    # 份额增量（相对区间首日），方便看"净流入/流出"
    delta = df.sort_values("trade_date").groupby("code")["tot_vol"].transform("diff")
    df = df.assign(delta=delta)

    fig = px.line(
        df,
        x="trade_date",
        y="tot_vol",
        color="name",
        markers=False,
        title=f"总份额时序（万份）　{start} ~ {end}",
        labels={"trade_date": "交易日", "tot_vol": "总份额（万份）", "name": "ETF"},
        hover_data={"tot_vol": ":.2f"},
    )
    # 图例从上到下 = 该区间平均份额从高到低（和上面的列表顺序一致）。
    # Plotly 默认按"数据首次出现"排，早期没数据的 ETF 会错位，这里手动重排 trace。
    present = {t.name for t in fig.data}
    wanted = [n for n in candidates["name"] if n in present]
    by_name = {t.name: t for t in fig.data}
    if wanted:
        fig.data = tuple(by_name[n] for n in wanted)

    fig.update_layout(
        hovermode="x unified",
        legend_title_text="",
        legend={"traceorder": "normal"},
        height=520,
    )
    st.plotly_chart(fig, use_container_width=True)

    # 区间变动摘要
    with st.expander("区间变动摘要（首日 → 末日，万份）", expanded=True):
        summary = _summarize(df)
        st.dataframe(summary, use_container_width=True, hide_index=True)

    with st.expander("原始数据"):
        st.dataframe(
            df[["trade_date", "code", "name", "tot_vol", "delta"]].sort_values(
                ["code", "trade_date"]
            ),
            use_container_width=True,
            hide_index=True,
        )


@st.cache_data(show_spinner=False)
def _resolve_candidates(query: str, regex: bool = False) -> pd.DataFrame | None:
    """把用户输入解析成候选 ETF（code/name），**只匹配不排序**。

    - ``regex=False``：子串匹配；
    - ``regex=True``：正则匹配；非法正则返回 ``None``（上层给提示，不报错）。

    排序交给 :func:`render_volume_tab`：按用户选定时间区间内的平均份额降序，
    这样排序会随拖动的时间范围一起变。
    """
    query = (query or "").strip()
    if not query:
        return pd.DataFrame(columns=["code", "name", "kind"])
    try:
        return etf_analysis.search_meta(query, regex=regex, db_path=dbm.DEFAULT_DB)
    except re.error:
        return None


def _summarize(df: pd.DataFrame) -> pd.DataFrame:
    """每只 ETF 在所选区间的份额变动摘要。"""
    g = df.sort_values("trade_date").groupby("name")
    first = g["tot_vol"].first()
    last = g["tot_vol"].last()
    diff = last - first
    pct = (diff / first.replace(0, pd.NA) * 100).round(2)
    return pd.DataFrame(
        {
            "ETF": first.index,
            "首日": first.round(2).values,
            "末日": last.round(2).values,
            "变动": diff.round(2).values,
            "变动%": pct.values,
        }
    )


def main() -> None:
    st.set_page_config(page_title="finan 数据看板", page_icon="📊", layout="wide")
    st.title("📊 finan 数据看板")

    tab_volume, *_ = st.tabs(["ETF 份额查询", "（待补充）"])
    with tab_volume:
        render_volume_tab()


if __name__ == "__main__":
    main()
