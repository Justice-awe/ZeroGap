"""Графики plotly в фирменных цветах ZeroGap. Только рисуют то, что посчитал finance.py."""
from __future__ import annotations

from typing import Optional

import pandas as pd
import plotly.graph_objects as go

import config
from i18n import T, short_date
from styles import AMBER, MUTED, NAVY, RED, TEAL, money

STATUS_COLOR = {"ок": TEAL, "опасно": AMBER, "разрыв": RED}
CATEGORY_COLORS = {
    config.CAT_SUPPLIERS: "#0B1F3A", config.CAT_SALARY: "#14B8A6", config.CAT_TAX: "#3B82F6",
    config.CAT_RENT: "#94A3B8", config.CAT_UTILITIES: "#5EEAD4", config.CAT_FUEL: "#F59E0B",
    config.CAT_LOAN: "#6366F1", config.CAT_OTHER: "#CBD5E1",
}


def fmt_date(ts) -> str:
    return short_date(ts)


def _week_label(row) -> str:
    return T("Неделя {w}: {a} – {b}", w=int(row["week"]), a=fmt_date(row["week_start"]), b=fmt_date(row["week_end"]))


def _base_layout(fig: go.Figure, height: int = 380) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=8, r=12, t=28, b=8),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, sans-serif", color=NAVY, size=12),
        separators=", ", hovermode="x unified",
        legend=dict(orientation="h", y=1.12, x=0, bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="white", font_size=12),
    )
    # без зума и перетаскивания: график нельзя случайно «приблизить» и потерять
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="#E2E8F0", tickfont=dict(color=MUTED), fixedrange=True)
    fig.update_yaxes(showgrid=True, gridcolor="#EEF2F7", gridwidth=1, zeroline=False,
                     tickfont=dict(color=MUTED), title_text=T("млн сум"), title_font=dict(color=MUTED, size=11),
                     fixedrange=True)
    fig.update_layout(dragmode=False)
    return fig


def _weeks_axis(fig: go.Figure, weeks: int) -> None:
    fig.update_xaxes(tickmode="array", tickvals=list(range(0, weeks + 1)),
                     ticktext=[T("Сегодня")] + [str(w) for w in range(1, weeks + 1)],
                     title_text=T("Неделя прогноза"), title_font=dict(color=MUTED, size=11))


def _line_points(fc: pd.DataFrame):
    """(x, млн сум, подписи) — от сегодняшнего остатка до конца каждой недели."""
    x = [0] + fc["week"].astype(int).tolist()
    y = [fc["opening_balance"].iloc[0]] + fc["closing_balance"].tolist()
    text = [T("Сегодня")] + [_week_label(r) for _, r in fc.iterrows()]
    return x, y, text


def _risk_zone(fig: go.Figure, values_m: list, reserve: Optional[float]) -> None:
    lo, hi = min(values_m + [0]), max(values_m + [(reserve or 0) / 1e6, 0])
    pad = (hi - lo) * 0.12 or 1
    fig.add_hrect(y0=lo - pad, y1=0, fillcolor=RED, opacity=0.10, line_width=0, layer="below")
    fig.add_annotation(x=0, y=lo - pad / 2, xref="x", yref="y", text=T("Зона разрыва"), showarrow=False,
                       xanchor="left", font=dict(color=RED, size=11))
    if reserve:
        fig.add_hline(y=reserve / 1e6, line_dash="dash", line_color=AMBER, line_width=2,
                      annotation_text=T("Минимальный запас"), annotation_position="top right",
                      annotation_font=dict(color="#B45309", size=11))
    fig.update_yaxes(range=[lo - pad, hi + pad])


def balance_chart(fc: pd.DataFrame, reserve: float, height: int = 400) -> go.Figure:
    x, y, text = _line_points(fc)
    ym = [v / 1e6 for v in y]
    colors = [TEAL] + [STATUS_COLOR[s] for s in fc["status"]]
    fig = go.Figure()
    _risk_zone(fig, ym, reserve)
    fig.add_trace(go.Scatter(
        x=x, y=ym, mode="lines+markers", name=T("Остаток денег"),
        line=dict(color=TEAL, width=3), marker=dict(size=9, color=colors, line=dict(color="white", width=2)),
        customdata=[[t, money(v)] for t, v in zip(text, y)],
        hovertemplate="%{customdata[0]}<br><b>" + T("Остаток") + ": %{customdata[1]}</b><extra></extra>"))
    _weeks_axis(fig, len(fc))
    return _base_layout(fig, height)


def compare_chart(before: pd.DataFrame, after: pd.DataFrame, reserve: float) -> go.Figure:
    xb, yb, tb = _line_points(before)
    xa, ya, ta = _line_points(after)
    ymb, yma = [v / 1e6 for v in yb], [v / 1e6 for v in ya]
    fig = go.Figure()
    _risk_zone(fig, ymb + yma, reserve)
    fig.add_trace(go.Scatter(
        x=xb, y=ymb, mode="lines", name=T("Сейчас"), line=dict(color="#94A3B8", width=3, dash="dot"),
        customdata=[money(v) for v in yb], hovertemplate=T("Сейчас") + ": %{customdata}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=xa, y=yma, mode="lines+markers", name=T("После изменений"), line=dict(color=TEAL, width=3.5),
        marker=dict(size=8, color=TEAL, line=dict(color="white", width=2)),
        customdata=[[t, money(v)] for t, v in zip(ta, ya)],
        hovertemplate=T("После") + ": <b>%{customdata[1]}</b><extra></extra>"))
    _weeks_axis(fig, len(before))
    return _base_layout(fig, 400)


def expenses_chart(fc: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for cat in config.EXPENSE_CATEGORIES:
        if cat not in fc.columns or fc[cat].sum() <= 0:
            continue
        fig.add_trace(go.Bar(
            x=fc["week"], y=fc[cat] / 1e6, name=T(cat), marker_color=CATEGORY_COLORS.get(cat, "#CBD5E1"),
            customdata=[money(v) for v in fc[cat]], hovertemplate=T(cat) + ": %{customdata}<extra></extra>"))
    fig.update_layout(barmode="stack", bargap=0.3)
    fig.update_xaxes(tickmode="array", tickvals=fc["week"].tolist(), title_text=T("Неделя прогноза"),
                     title_font=dict(color=MUTED, size=11))
    return _base_layout(fig, 400)
