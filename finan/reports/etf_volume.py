"""ETF 份额报告：把 analysis 结果渲染成一个静态 HTML 文件。

输出示例图：最近交易日份额 Top 柱状图 + 几只代表 ETF 的份额时序折线。
"""

from __future__ import annotations

import os

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from finan.analysis import etf as etf_analysis


def render(out_path: str = "data/etf_volume_report.html") -> str:
    """生成 ETF 份额汇总 HTML，返回输出路径。"""
    top = etf_analysis.top_by_latest_volume(15)
    latest_date = etf_analysis.load_volume().trade_date.max()

    fig = make_subplots(
        rows=2,
        cols=1,
        subplot_titles=(
            f"最近交易日（{latest_date:%Y-%m-%d}）份额 Top 15（万份）",
            "代表 ETF 份额时序",
        ),
        vertical_spacing=0.18,
        row_heights=[0.5, 0.5],
    )

    # 1) Top 柱状图
    fig.add_trace(
        go.Bar(x=top["name"], y=top["tot_vol"], name="份额"),
        row=1,
        col=1,
    )

    # 2) 几只代表 ETF 的份额时序
    for code in ["510050", "510300", "510500"]:
        df = etf_analysis.load_volume(code)
        if df.empty:
            continue
        name = (top.loc[top.code == code, "name"].iloc[0] if not top[top.code == code].empty else code)
        fig.add_trace(
            go.Scatter(x=df["trade_date"], y=df["tot_vol"], name=str(name)),
            row=2,
            col=1,
        )

    fig.update_layout(
        title_text="ETF 份额汇总",
        height=800,
        showlegend=True,
        barmode="group",
    )

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    fig.write_html(out_path, include_plotlyjs="cdn")
    return out_path


if __name__ == "__main__":
    path = render()
    print("报告已生成：", path)
