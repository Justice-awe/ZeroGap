"""Общее оформление ZeroGap: палитра, CSS, мелкие HTML-блоки."""
from __future__ import annotations

import base64
from pathlib import Path

import streamlit as st

from i18n import T

NAVY, TEAL, RED, AMBER = "#0B1F3A", "#14B8A6", "#EF4444", "#F59E0B"
BG, MUTED = "#F6F8FB", "#64748B"
BRAND, SLOGAN = "ZeroGap", "Close the cash gap before it opens"

ASSETS = Path(__file__).parent / "assets"

CSS = f"""
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Manrope:wght@600;700;800&display=swap');

html, body, [class*="css"], .stApp, .stMarkdown, p, label, input, textarea {{
    font-family: 'Inter', 'Segoe UI', sans-serif;
}}
h1, h2, h3, h4, .zg-title, .zg-num {{ font-family: 'Manrope', 'Inter', sans-serif !important; color: {NAVY}; }}
.stApp {{ background: {BG}; }}

/* скрываем стандартное меню и футер */
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stMainMenu"],
[data-testid="stToolbarActions"], [data-testid="stStatusWidget"], .stDeployButton {{ display: none !important; visibility: hidden; }}
/* шапку НЕ прячем целиком: в ней живёт кнопка «развернуть боковую панель» */
header[data-testid="stHeader"] {{ background: transparent; height: 2.6rem; }}
[data-testid="stExpandSidebarButton"] {{ background: {NAVY}; border-radius: 10px; }}
[data-testid="stExpandSidebarButton"] * {{ color: #FFFFFF !important; fill: #FFFFFF !important; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1280px; }}

/* боковая панель */
[data-testid="stSidebar"] {{ background: {NAVY}; }}
[data-testid="stSidebar"] * {{ color: #E2E8F0; }}
[data-testid="stSidebar"] h3 {{ color: #FFFFFF !important; font-size: 0.95rem; }}
[data-testid="stSidebar"] hr {{ border-color: rgba(255,255,255,.12); }}
[data-testid="stSidebar"] [data-testid="stFileUploader"] section {{
    background: rgba(255,255,255,.06); border: 1px dashed rgba(255,255,255,.28); border-radius: 12px; }}
[data-testid="stSidebar"] [data-testid="stFileUploader"] small {{ color: #94A3B8 !important; }}
[data-testid="stSidebar"] .stButton > button {{ width: 100%; }}
.zg-side-note {{ font-size: .78rem; color: #94A3B8 !important; line-height: 1.45; }}

/* шапка */
.zg-head {{ display: flex; align-items: baseline; gap: 12px; margin-bottom: 4px; }}
.zg-head .zg-title {{ font-size: 1.05rem; font-weight: 800; }}
.zg-head .zg-slogan {{ font-size: .82rem; color: {MUTED}; }}
.zg-demo {{ margin-left: auto; padding: 2px 12px; border-radius: 999px; font-size: .74rem; font-weight: 600;
    color: #0F766E; background: rgba(20,184,166,.12); border: 1px solid rgba(20,184,166,.35); cursor: help; }}
.zg-demo::before {{ content: ""; display: inline-block; width: 7px; height: 7px; border-radius: 50%;
    background: {TEAL}; margin-right: 7px; vertical-align: 1px; }}
[data-testid="stChatMessageAvatarUser"] {{ background: {NAVY} !important; color: #fff !important; }}
[data-testid="stChatMessageAvatarAssistant"] {{ background: {NAVY} !important; }}
[data-testid="stChatInput"] {{ border-radius: 14px; }}
.zg-explain p {{ margin: 0 0 12px 0; font-size: 1.05rem; line-height: 1.7; }}
.zg-explain h4 {{ font-size: 1.15rem; margin-bottom: 14px; }}
.zg-ai-card {{ border-left: 4px solid {TEAL}; }}
.zg-company {{ font-size: .82rem; color: {MUTED}; margin-bottom: 14px; }}

/* карточки */
.zg-card {{ background: #fff; border-radius: 14px; padding: 18px 20px;
    box-shadow: 0 1px 2px rgba(11,31,58,.05), 0 6px 18px rgba(11,31,58,.06); }}
.zg-metric .zg-label {{ font-size: .78rem; color: {MUTED}; margin-bottom: 6px; }}
.zg-metric .zg-num {{ font-size: 32px; font-weight: 800; line-height: 1.1; color: {NAVY}; }}
.zg-metric .zg-unit {{ font-size: .85rem; font-weight: 500; color: {MUTED}; margin-left: 4px; }}
.zg-badge {{ display: inline-block; margin-top: 10px; padding: 2px 10px; border-radius: 999px;
    font-size: .74rem; font-weight: 600; }}
.zg-badge.ok {{ background: rgba(20,184,166,.14); color: #0F766E; }}
.zg-badge.warn {{ background: rgba(245,158,11,.16); color: #B45309; }}
.zg-badge.bad {{ background: rgba(239,68,68,.12); color: #B91C1C; }}

.zg-metric .zg-num {{ white-space: nowrap; }}

/* окно загрузки по-русски */
[data-testid="stFileUploaderDropzoneInstructions"] > div > span {{ font-size: 0 !important; }}
[data-testid="stFileUploaderDropzone"] button {{ font-size: 0 !important; }}

/* очень длинные названия не ломают вёрстку */
.zg-card, .zg-row, .zg-big, .zg-sub {{ overflow-wrap: anywhere; word-break: break-word; }}
.zg-row span:first-child {{ min-width: 0; }}
[data-testid="stMarkdownContainer"] strong {{ overflow-wrap: anywhere; }}
/* светофор риска */
.zg-risk {{ display: flex; align-items: center; gap: 14px; flex-wrap: wrap; background: #fff; border-radius: 14px; padding: 14px 20px;
    margin-bottom: 14px; box-shadow: 0 1px 2px rgba(11,31,58,.05), 0 6px 18px rgba(11,31,58,.06); border-left: 6px solid {TEAL}; }}
.zg-risk .zg-dot {{ width: 16px; height: 16px; border-radius: 50%; background: {TEAL}; box-shadow: 0 0 0 5px rgba(20,184,166,.18); }}
.zg-risk.yellow {{ border-left-color: {AMBER}; }} .zg-risk.yellow .zg-dot {{ background: {AMBER}; box-shadow: 0 0 0 5px rgba(245,158,11,.20); }}
.zg-risk.red {{ border-left-color: {RED}; }} .zg-risk.red .zg-dot {{ background: {RED}; box-shadow: 0 0 0 5px rgba(239,68,68,.18); }}
.zg-risk-label {{ font-family: 'Manrope', sans-serif; font-weight: 800; font-size: 1.05rem; color: {NAVY}; }}
.zg-risk-text {{ font-size: 1rem; color: #334155; }}
/* рейтинг рычагов */
.zg-lever {{ display: flex; align-items: center; gap: 14px; padding: 12px 0; border-top: 1px solid #EEF2F7; }}
.zg-rank {{ width: 30px; height: 30px; flex: none; border-radius: 50%; background: {NAVY}; color: #fff; display: flex; align-items: center;
    justify-content: center; font-family: 'Manrope', sans-serif; font-weight: 800; font-size: .9rem; }}
.zg-lever-main {{ flex: 1; min-width: 0; }}
.zg-lever-name {{ font-weight: 600; color: {NAVY}; }}
.zg-lever-sum {{ font-family: 'Manrope', sans-serif; font-weight: 800; font-size: 1.1rem; color: #0F766E; white-space: nowrap; }}
.zg-bar {{ height: 6px; background: #EEF2F7; border-radius: 999px; margin-top: 8px; overflow: hidden; }}
.zg-bar span {{ display: block; height: 100%; background: {TEAL}; border-radius: 999px; }}
.zg-card h4 {{ margin: 0 0 10px 0; font-size: 1rem; }}
.zg-row {{ display: flex; justify-content: space-between; gap: 12px; padding: 7px 0;
    border-top: 1px solid #EEF2F7; font-size: .88rem; }}
.zg-row:first-of-type {{ border-top: none; }}
.zg-row span:last-child {{ font-weight: 600; white-space: nowrap; }}
.zg-big {{ font-family: 'Manrope', sans-serif; font-size: 1.5rem; font-weight: 800; }}
.zg-sub {{ font-size: .82rem; color: {MUTED}; }}

/* «что если»: итог */
.zg-result {{ display: flex; align-items: center; gap: 22px; flex-wrap: wrap; }}
.zg-result .zg-part {{ flex: 1 1 220px; }}
.zg-result .zg-arrow {{ font-size: 1.8rem; color: {MUTED}; }}
.zg-result.fixed {{ border-left: 6px solid {TEAL}; }}
.zg-result.broken {{ border-left: 6px solid {RED}; }}
.zg-result.neutral {{ border-left: 6px solid {AMBER}; }}
.zg-red {{ color: {RED}; }} .zg-green {{ color: #0F766E; }} .zg-amber {{ color: #B45309; }}

/* вкладки */
.stTabs [data-baseweb="tab-list"] {{ gap: 6px; border-bottom: 1px solid #E2E8F0; }}
.stTabs [data-baseweb="tab"] {{ height: 44px; padding: 0 18px; border-radius: 10px 10px 0 0;
    font-family: 'Manrope', sans-serif; font-weight: 700; color: {MUTED}; }}
.stTabs [aria-selected="true"] {{ color: {NAVY}; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: {TEAL}; height: 3px; }}

/* разделы (вместо st.tabs: выбранный раздел не сбрасывается при смене языка и нажатии кнопок) */
.st-key-page [role="radiogroup"] {{ gap: 6px; border-bottom: 1px solid #E2E8F0; flex-wrap: wrap; row-gap: 0; }}
.st-key-page [role="radiogroup"] > label {{ height: 44px; padding: 0 18px; margin: 0; align-items: center; cursor: pointer;
    border-bottom: 3px solid transparent; border-radius: 10px 10px 0 0; }}
.st-key-page [role="radiogroup"] > label > div:first-child {{ display: none; }}
.st-key-page [role="radiogroup"] > label p {{ font-family: 'Manrope', sans-serif; font-weight: 700; color: {MUTED}; font-size: 1rem; }}
.st-key-page [role="radiogroup"] > label:hover p {{ color: {NAVY}; }}
.st-key-page [role="radiogroup"] > label:has(input:checked) {{ border-bottom-color: {TEAL}; }}
.st-key-page [role="radiogroup"] > label:has(input:checked) p {{ color: {NAVY}; }}

/* кнопки */
.stButton > button, .stDownloadButton > button {{ border-radius: 10px; font-weight: 600;
    border: 1px solid #CBD5E1; background: #fff; color: {NAVY}; transition: all .15s; }}
.stButton > button:hover {{ border-color: {TEAL}; color: #0F766E; }}
.stButton > button[kind="primary"] {{ background: {TEAL}; border-color: {TEAL}; color: #fff; }}
.stButton > button[kind="primary"]:hover {{ background: #0D9488; border-color: #0D9488; color: #fff; }}
[data-testid="stSidebar"] .stButton > button {{ background: {TEAL}; border-color: {TEAL}; color: #fff; }}
[data-testid="stSidebar"] .stButton > button:hover {{ background: #0D9488; color: #fff; }}

/* таблицы и контейнеры */
[data-testid="stDataFrame"] {{ border-radius: 12px; overflow: hidden;
    box-shadow: 0 1px 2px rgba(11,31,58,.05), 0 6px 18px rgba(11,31,58,.06); }}
.stPlotlyChart {{ background: #fff; border-radius: 14px; padding: 8px;
    box-shadow: 0 1px 2px rgba(11,31,58,.05), 0 6px 18px rgba(11,31,58,.06); }}
.stRadio [role="radiogroup"] {{ gap: 6px; }}
"""


def inject_css() -> None:
    # подписи окна загрузки зависят от языка, поэтому добавляем их отдельно
    uploader = (
        '[data-testid="stFileUploaderDropzoneInstructions"] > div > span:first-child::before {'
        f' content: "{T("Перетащите файл сюда")}"; font-size: .85rem; color: #E2E8F0; }}'
        '[data-testid="stFileUploaderDropzoneInstructions"] > div > span:last-child::before {'
        f' content: "{T("Excel (.xlsx), до 200 МБ")}"; font-size: .72rem; color: #94A3B8; }}'
        '[data-testid="stFileUploaderDropzone"] button::after {'
        f' content: "{T("Выбрать файл")}"; font-size: .85rem; }}')
    st.markdown(f"<style>{CSS}{uploader}</style>", unsafe_allow_html=True)


def logo_html() -> str:
    svg = (ASSETS / "logo.svg").read_bytes()
    b64 = base64.b64encode(svg).decode()
    return f'<img src="data:image/svg+xml;base64,{b64}" style="width:190px;margin:4px 0 14px 0;" alt="ZeroGap">'


def header(company: str) -> None:
    st.markdown(
        f'<div class="zg-head"><span class="zg-title">{BRAND}</span>'
        f'<span class="zg-slogan">{SLOGAN}</span>'
        f'<span class="zg-demo" title="{T("Ответы ИИ собираются из шаблонов по вашим цифрам, без подключения к облаку")}">'
        f'{T("Демо-режим ИИ")}</span></div>'
        f'<div class="zg-company">{company}</div>',
        unsafe_allow_html=True,
    )


def money(x, unit: bool = True) -> str:
    """12345678 -> '12 345 678 сум' (so'm по-узбекски)."""
    if x is None:
        return "—"
    s = f"{round(float(x)):,}".replace(",", "\u00a0").replace("-", "−")
    return f"{s}\u00a0{T('сум')}" if unit else s


def metric_card(label: str, value: str, unit: str = "", badge: str = "", tone: str = "ok") -> str:
    unit_html = f'<span class="zg-unit">{unit}</span>' if unit else ""
    badge_html = f'<div><span class="zg-badge {tone}">{badge}</span></div>' if badge else ""
    return (f'<div class="zg-card zg-metric"><div class="zg-label">{label}</div>'
            f'<div class="zg-num">{value}{unit_html}</div>{badge_html}</div>')
