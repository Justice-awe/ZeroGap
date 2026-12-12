"""ZeroGap — Close the cash gap before it opens. Интерфейс (Streamlit).

Здесь нет расчётов: все цифры приходят из finance.py. Данные читает datastore.py,
тексты ИИ (демо-режим, офлайн) собирает ai.py, на двух языках (русский и узбекский) — i18n.py.
"""
from __future__ import annotations

import html
import os
from datetime import date
from typing import Optional

import pandas as pd
import streamlit as st

import ai
import charts
import config
import data_gen
import datastore
import finance
import make_template
import report
import styles
from i18n import LANGS, T, plural
from styles import money

st.set_page_config(page_title="ZeroGap — Close the cash gap before it opens",
                   page_icon=str(styles.ASSETS / "favicon.svg"),
                   layout="wide", initial_sidebar_state="expanded")
st.session_state.setdefault("lang", "ru")

# Подписи виджетов зависят от языка, а Streamlit считает виджет с новой подписью новым и сбрасывает его значение.
# Поэтому при смене языка возвращаем всё, что пользователь успел выбрать, и переносим правки таблиц в «основу».
KEEP_KEYS = ("page", "view", "wi_client", "wi_client_days", "wi_topn", "wi_collect", "wi_collect_days", "wi_pay", "wi_pay_days",
             "wi_cut", "reserve", "rem_tone", "rem_lang")
_prev_lang = st.session_state.get("_lang_prev")
_lang_changed = _prev_lang not in (None, st.session_state["lang"])
# Виджеты раздела, которого не было на экране в прошлый запуск, Streamlit забывает — возвращаем их значения
PAGE_OF = {"view": "over", "rem_tone": "debt", "rem_lang": "debt", **{k: "what" for k in KEEP_KEYS if k.startswith("wi_")}}
_last_page = st.session_state.get("_last_page")
for _k, _v in (st.session_state.get("_kept") or {}).items():
    if _lang_changed or (PAGE_OF.get(_k) is not None and PAGE_OF[_k] != _last_page):
        st.session_state[_k] = _v
if _lang_changed:
    if st.session_state.get("edited"):
        st.session_state["tables"] = {k: v.copy(deep=True) for k, v in st.session_state["edited"].items()}
        st.session_state["ed_gen"] = st.session_state.get("ed_gen", 0) + 1
        st.session_state["tables_sig"] = None
st.session_state["_lang_prev"] = st.session_state["lang"]
styles.inject_css()

NO_CLIENT = "—"
W_CLIENT, W_CLIENT_DAYS, W_TOPN, W_PAY, W_PAY_DAYS, W_CUT = "wi_client", "wi_client_days", "wi_topn", "wi_pay", "wi_pay_days", "wi_cut"
W_COLLECT, W_COLLECT_DAYS = "wi_collect", "wi_collect_days"
esc = html.escape
BOT_AVATAR = str(styles.ASSETS / "favicon.svg")
AI_KEYS = ("chat", "pending_q", "rem_client", "rem_sig", "explain_on", "explain_sig")      # ИИ-состояние сбрасывается с новым файлом
CACHE_KEYS = ("_sum_for", "_sum", "_levers", "_report", "_export")


# ------------------------------------------------------------ данные: загрузка, обновление, правки

def _notice(kind: str, text: str) -> None:
    st.session_state["notice"] = (kind, text)


def whatif_defaults(data: dict) -> dict:
    clients = sorted(finance.open_invoices(data)["client"].unique())
    top = finance.top_debtors(data, 1)
    return {
        W_CLIENT: top["client"].iloc[0] if len(top) else (clients[0] if clients else NO_CLIENT),
        W_CLIENT_DAYS: 0, W_TOPN: 0, W_COLLECT: [], W_COLLECT_DAYS: 7,
        W_PAY: finance.default_payment_to_delay(data), W_PAY_DAYS: 0, W_CUT: 0,
    }


def _sync_kept() -> None:
    """Запоминаем текущие значения настроек (их вернёт начало скрипта, если раздел с виджетами был закрыт)."""
    ss = st.session_state
    ss["_kept"] = {**(ss.get("_kept") or {}), **{k: ss[k] for k in KEEP_KEYS if k in ss}}


def reset_whatif() -> None:
    if st.session_state.get("data") is not None:
        st.session_state.update(whatif_defaults(st.session_state["data"]))
        _sync_kept()


def sanitize_whatif(data: dict) -> None:
    """После любой смены данных выбранные клиенты и платежи могли исчезнуть — тихо возвращаем допустимые значения."""
    ss, defaults = st.session_state, whatif_defaults(data)
    if W_CLIENT not in ss or (ss[W_CLIENT] not in set(finance.open_invoices(data)["client"]) and ss[W_CLIENT] != NO_CLIENT):
        ss[W_CLIENT] = defaults[W_CLIENT]
    debtors = set(finance.top_debtors(data, 100)["client"])
    ss[W_COLLECT] = [c for c in ss.get(W_COLLECT, []) if c in debtors]
    ss[W_TOPN] = min(int(ss.get(W_TOPN, 0)), min(5, len(debtors)))
    if ss.get(W_PAY) not in set(finance.supplier_payments(data)["id"]):
        ss[W_PAY] = defaults[W_PAY]
    for key in (W_CLIENT_DAYS, W_PAY_DAYS, W_CUT, W_COLLECT_DAYS):
        ss.setdefault(key, defaults[key])
    _sync_kept()


def set_data(data: dict, demo: bool = False) -> None:
    """Новый источник данных: сбрасываем настройки сценариев, чат и запас денег."""
    st.session_state["data"] = data
    # демо — свой запас; для чужого файла предлагаем запас по его расходам (можно поменять слева)
    st.session_state["reserve"] = int(config.DEFAULT_MIN_CASH_RESERVE if demo else finance.suggest_reserve(data))
    st.session_state["view"] = "realistic"
    reset_whatif()                                    # заодно запоминает «view», «reserve» и настройки сценариев
    for k in AI_KEYS + CACHE_KEYS:
        st.session_state.pop(k, None)


def _install_tables(tables: dict) -> None:
    tables = datastore.copy_tables(tables)
    tables["invoices"] = datastore.sort_invoices(tables["invoices"])       # счета подряд по клиентам
    st.session_state.update(tables=datastore.copy_tables(tables), orig_tables=datastore.copy_tables(tables),
                            tables_sig=None, edited=None, edit_err=None, ed_gen=st.session_state.get("ed_gen", 0) + 1)


def load_source(path: Optional[str] = None, upload=None) -> Optional[str]:
    """Открывает файл с диска (path) или загруженный через окно (upload). Возвращает текст ошибки или None."""
    tables, err = datastore.read_tables(path if path else upload)
    if err:
        return err
    data, err = datastore.build_data(tables)
    if err:
        return err
    _install_tables(tables)
    st.session_state["source_path"] = os.path.abspath(path) if path else None
    st.session_state["source_name"] = os.path.basename(path) if path else upload.name
    st.session_state["source_mtime"] = os.path.getmtime(path) if path else None
    st.session_state["loaded_at"] = datetime_now()
    demo = bool(path) and os.path.abspath(path) == os.path.abspath(str(config.DATA_FILE))
    set_data(data, demo=demo)
    return None


def datetime_now() -> float:
    import time
    return time.time()


def refresh_from_disk() -> None:
    """Заново читает текущий файл с диска и пересчитывает всё (в том числе сбрасывает st.cache_data)."""
    path = st.session_state.get("source_path")
    if not path:
        _notice("error", T("Этот файл загружен через окно и не привязан к диску. Загрузите его заново."))
        return
    if not os.path.exists(path):
        _notice("error", T("Файл не найден на диске: {name}. Работаем с последними данными.", name=os.path.basename(path)))
        return
    mtime = os.path.getmtime(path)
    tables, err = datastore.read_tables(path)
    data, err2 = datastore.build_data(tables) if tables else (None, None)
    st.session_state["source_mtime"] = mtime                    # чтобы не пытаться обновлять снова и снова
    if err or err2:
        _notice("error", err or err2)
        return
    st.cache_data.clear()
    for k in CACHE_KEYS:
        st.session_state.pop(k, None)
    _install_tables(tables)
    st.session_state["data"] = data                              # настройки (запас, сценарии, чат) не сбрасываем
    st.session_state["loaded_at"] = datetime_now()
    sanitize_whatif(data)
    _notice("ok", T("Данные обновлены"))
    st.session_state["toast"] = T("Данные обновлены")


def load_demo_file() -> Optional[str]:
    """Загружает demo_company.xlsx (создаёт, если его нет). Возвращает текст ошибки или None."""
    try:
        if not config.DATA_FILE.exists():
            data_gen.generate(verbose=False)
        return load_source(path=str(config.DATA_FILE))
    except Exception:
        return T("Не получилось подготовить демо-данные. Попробуйте ещё раз.")


def on_reset_demo() -> None:
    err = load_demo_file()
    st.session_state["upload_k"] = st.session_state.get("upload_k", 0) + 1   # очищаем окно загрузки
    st.session_state["upload_err"] = None
    _notice("error", err) if err else _notice("ok", T("Демо возвращено в исходное состояние."))


def on_pick_disk_file() -> None:
    pick = st.session_state.get("disk_pick")
    if pick:
        err = load_source(path=str(config.DATA_DIR / pick))
        st.session_state["upload_err"] = None
        st.session_state["upload_k"] = st.session_state.get("upload_k", 0) + 1      # окно загрузки очищаем: файл теперь из списка
        _notice("error", err) if err else _notice("ok", T("Файл открыт: {name}", name=pick))
        st.session_state["disk_pick"] = None


def _commit_tables(new: dict, ok_msg: str) -> None:
    """Добавление или удаление строк кнопками: пересчитываем данные и перерисовываем таблицы."""
    ss = st.session_state
    new = datastore.copy_tables(new)
    new["invoices"] = datastore.sort_invoices(new["invoices"])
    data, err = datastore.build_data(new)
    if err:
        ss["data_msg"] = ("error", T("Не получилось: {err}", err=err))
        return
    ss.update(tables=new, edited=None, tables_sig=None, edit_err=None, ed_gen=ss.get("ed_gen", 0) + 1, data=data)
    for k in CACHE_KEYS:
        ss.pop(k, None)
    sanitize_whatif(data)
    ss["data_msg"] = ("ok", ok_msg)


def _current_tables() -> dict:
    return datastore.copy_tables(st.session_state.get("edited") or st.session_state["tables"])


NEW_CLIENT = "__new__"


def on_add_invoice() -> None:
    ss = st.session_state
    name = (ss.get("add_client_new") or "").strip() if ss.get("add_client") == NEW_CLIENT else str(ss.get("add_client") or "").strip()
    amount, days, ship = ss.get("add_sum"), ss.get("add_days"), ss.get("add_date")
    if not name or not amount or amount <= 0 or ship is None:
        ss["data_msg"] = ("error", T("Укажите клиента, дату отгрузки и сумму больше нуля."))
        return
    paid = pd.Timestamp(ss["add_paid_date"]) if ss.get("add_paid") and ss.get("add_paid_date") else pd.NaT
    tables = _current_tables()
    inv = tables["invoices"]
    nums = pd.to_numeric(inv["Номер"].astype(str).str.extract(r"(\d+)\s*$")[0], errors="coerce") if "Номер" in inv.columns else pd.Series(dtype=float)
    prefix = str(inv["Номер"].dropna().astype(str).iloc[0]).rstrip("0123456789") if "Номер" in inv.columns and inv["Номер"].notna().any() else "INV-"
    row = {"Номер": f"{prefix}{int(nums.max() if nums.notna().any() else len(inv)) + 1:04d}", "Клиент": name,
           "Дата отгрузки": pd.Timestamp(ship), "Сумма": float(amount), "Отсрочка, дней": int(days or 0), "Дата оплаты": paid}
    tables["invoices"] = pd.concat([inv, pd.DataFrame([row])], ignore_index=True)
    _commit_tables(tables, T("Счёт добавлен: {name}", name=name))
    if ss.get("data_msg", ("",))[0] == "ok":
        ss["add_client_new"], ss["add_sum"] = "", None


def on_add_expense() -> None:
    ss = st.session_state
    amount, day = ss.get("add_exp_sum"), ss.get("add_exp_date")
    if not amount or amount <= 0 or day is None:
        ss["data_msg"] = ("error", T("Укажите дату и сумму больше нуля."))
        return
    tables = _current_tables()
    row = {"Дата": pd.Timestamp(day), "Категория": ss.get("add_exp_cat"), "Контрагент": (ss.get("add_exp_who") or "").strip(),
           "Описание": (ss.get("add_exp_what") or "").strip(), "Сумма": float(amount)}
    tables["expenses"] = pd.concat([tables["expenses"], pd.DataFrame([row])], ignore_index=True)
    _commit_tables(tables, T("Платёж добавлен."))
    if ss.get("data_msg", ("",))[0] == "ok":
        ss["add_exp_sum"] = None


def on_delete_client() -> None:
    name = st.session_state.get("del_client")
    if not name:
        return
    tables = _current_tables()
    inv = tables["invoices"]
    n = int((inv["Клиент"].astype(str) == name).sum())
    tables["invoices"] = inv[inv["Клиент"].astype(str) != name].reset_index(drop=True)
    _commit_tables(tables, T("Удалены все счета клиента «{name}»: {n} шт.", name=name, n=n))
    st.session_state["del_client"] = None


def on_delete_marked(sheet: str) -> None:
    mask = (st.session_state.get("_marks") or {}).get(sheet)
    tables = _current_tables()
    if mask is None or len(mask) != len(tables[sheet]) or not any(mask):
        return
    n = int(sum(mask))
    tables[sheet] = tables[sheet][[not m for m in mask]].reset_index(drop=True)
    _commit_tables(tables, T("Удалено строк: {n}.", n=n))


def on_reset_tables() -> None:
    """«Вернуть исходные данные»: таблицы и расчёты — как в загруженном файле."""
    orig = datastore.copy_tables(st.session_state["orig_tables"])
    data, err = datastore.build_data(orig)
    st.session_state.update(tables=orig, edited=None, tables_sig=None, edit_err=None,
                            ed_gen=st.session_state.get("ed_gen", 0) + 1)
    if data:
        st.session_state["data"] = data
        sanitize_whatif(data)
    _notice("ok", T("Правки отменены: данные как в исходном файле."))


@st.cache_data(show_spinner=False)
def template_file(day: str) -> bytes:
    """Пример Excel собираем один раз в день, а не при каждом клике."""
    return make_template.template_bytes()


def on_topn() -> None:
    """Быстрый выбор: ползунок «топ-N» заполняет список должников."""
    d, n = st.session_state["data"], st.session_state[W_TOPN]
    st.session_state[W_COLLECT] = finance.top_debtors(d, n)["client"].tolist() if n else []


def on_remind(client: str) -> None:
    st.session_state["rem_client"], st.session_state["rem_sig"] = client, None


def on_hide_reminder() -> None:
    st.session_state["rem_client"] = None


def ask(question: str) -> None:
    st.session_state["pending_q"] = question


def _cached(name: str, d: dict, make):
    """Один раз на набор данных, запас денег, язык и день: результат лежит в session_state."""
    key = (id(d), config.MIN_CASH_RESERVE, st.session_state.get("lang"), str(date.today()))
    box = st.session_state.get(name)
    if box is None or box[0] is not d or box[1] != key:
        try:
            value = make()
        except Exception:
            value = None
        box = (d, key, value)
        st.session_state[name] = box
    return box[2]


def get_summary(d: dict) -> Optional[dict]:
    """Сводка build_summary() — считаем один раз для набора данных."""
    return _cached("_sum", d, lambda: finance.build_summary(d))


def get_levers(d: dict) -> Optional[list]:
    return _cached("_levers", d, lambda: finance.rank_levers(d))


def get_report(d: dict):
    return _cached("_report", d, lambda: report.build_report(d))


def ai_think() -> None:
    with st.spinner(T("ZeroGap анализирует...")):
        ai.think()


# ------------------------------------------------------------ старт и автообновление

if "data" not in st.session_state:
    st.session_state["data"] = None
    load_demo_file()          # нет файла демо-данных — создаст сам; не вышло — покажем пустое состояние

# файл на диске изменился с прошлого раза — обновляемся сами, при первом же действии пользователя
_sp = st.session_state.get("source_path")
if _sp:
    try:
        _mt = os.path.getmtime(_sp)
    except OSError:
        _mt = None
    if _mt is not None and _mt != st.session_state.get("source_mtime"):
        refresh_from_disk()

# ------------------------------------------------------------ боковая панель

with st.sidebar:
    st.markdown(styles.logo_html(), unsafe_allow_html=True)
    st.radio("Язык / Til", list(LANGS), format_func=LANGS.get, key="lang", horizontal=True)
    st.markdown("### " + T("Данные"))

    # какой файл загружен
    if st.session_state.get("data") is not None:
        name = esc(str(st.session_state.get("source_name", "")))
        if st.session_state.get("source_path"):
            _, mt = datastore.file_info(st.session_state["source_path"])
            when = T("Изменён: {t}", t=datastore.fmt_mtime(mt)) if mt else T("Файл не найден на диске")
        else:
            when = T("Загружен через окно, на диск не привязан")
        st.markdown(f'<div class="zg-side-note" style="margin-bottom:8px"><b style="color:#fff">{T("Файл")}:</b> {name}<br>{esc(when)}</div>',
                    unsafe_allow_html=True)
        if st.session_state.get("source_path"):
            st.button(T("Обновить данные"), on_click=refresh_from_disk, width="stretch", key="refresh_btn",
                      help=T("Заново читает файл с диска и пересчитывает все разделы. Правки в таблицах «Данные» при этом сбрасываются."))
    st.markdown("---")

    files = sorted(p.name for p in config.DATA_DIR.glob("*.xlsx") if not p.name.startswith("~$")) if config.DATA_DIR.exists() else []
    st.selectbox(T("Готовый пример"), files, index=None, placeholder=T("Выберите пример"), key="disk_pick", on_change=on_pick_disk_file,
                 help=T("Примеры из папки data. Такой файл обновляется сам, когда вы сохраняете его в Excel."))

    upload = st.file_uploader(T("Или загрузите свой Excel"), type=["xlsx"], key=f"upload_{st.session_state.get('upload_k', 0)}",
                              help=T("Листы: invoices, expenses, balance — как в демо-файле."))
    if upload is not None and st.session_state.get("upload_id") != upload.file_id:
        st.session_state["upload_id"] = upload.file_id
        err = load_source(upload=upload)
        st.session_state["upload_err"] = err
        if not err:
            _notice("ok", T("Файл загружен."))
    if st.session_state.get("upload_err"):
        st.error(st.session_state["upload_err"])
    elif st.session_state.get("notice"):
        kind, msg = st.session_state.pop("notice")
        (st.error if kind == "error" else st.success)(msg)
    if st.session_state.get("toast"):
        st.toast(st.session_state.pop("toast"))
    data: Optional[dict] = st.session_state["data"]
    st.download_button(T("Скачать пример Excel"), data=template_file(str(date.today())), file_name="ZeroGap_example.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", width="stretch",
                       help=T("Файл-образец: какие листы и столбцы нужны. Покажите его бухгалтеру."))
    if data is not None:
        st.markdown("---")
        st.number_input(T("Минимальный запас денег, сум"), min_value=0, step=1_000_000, key="reserve",
                        help=T("Ниже этой суммы неделя считается «опасной». Для вашего файла мы предложили запас в 2 недели расходов."))
        config.MIN_CASH_RESERVE = int(st.session_state["reserve"])
        st.markdown(f'<div class="zg-side-note">{T("Остатки на {d}", d=data["today"].strftime("%d.%m.%Y"))}</div>',
                    unsafe_allow_html=True)

styles.header(config.COMPANY_NAME)

if data is None:
    st.markdown(f'<div class="zg-card"><h4>{T("Данных пока нет")}</h4><div class="zg-sub">'
                f'{T("Выберите готовый пример слева или загрузите свой Excel — и мы покажем, в какую неделю может не хватить денег.")}'
                f'</div></div>', unsafe_allow_html=True)
    st.stop()


# ------------------------------------------------------------ вспомогательные блоки

def tone_by(value: Optional[float], good: float, warn: float) -> str:
    """Цвет метки: до good — ок, до warn — внимание, выше — риск."""
    if value is None:
        return "ok"
    return "ok" if value <= good else "warn" if value <= warn else "bad"


def dec(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def tr_cat(c) -> str:
    """Названия категорий расходов из справочника переводим; чужие оставляем как есть."""
    return T(c) if c in config.EXPENSE_CATEGORIES else str(c)


def what_happens(gaps: dict) -> str:
    c = gaps["causes"]
    title = T("Что случится")
    if gaps["has_gap"]:
        w = gaps["first_gap_week"]
        head = (f'<div class="zg-big zg-red">{T("Неделя {w}", w=w)}</div>'
                f'<div class="zg-sub">{T("{a} – {b}: денег на счетах не хватит", a=charts.fmt_date(c["week_start"]), b=charts.fmt_date(c["week_end"]))}</div>')
        rows = [(T("Дефицит"), f'<span class="zg-red">{money(gaps["max_deficit"])}</span>'),
                (T("Самая глубокая неделя"), f'{gaps["min_balance_week"]}')]
    elif gaps["first_problem_week"]:
        w = gaps["first_problem_week"]
        head = (f'<div class="zg-big zg-amber">{T("Неделя {w}", w=w)}</div>'
                f'<div class="zg-sub">{T("Разрыва нет, но денег останется меньше минимального запаса")}</div>')
        rows = [(T("До запаса не хватит"), f'<span class="zg-amber">{money(gaps["shortfall_to_reserve"])}</span>'),
                (T("Минимальный остаток"), money(gaps["min_balance"]))]
    else:
        return (f'<div class="zg-card"><h4>{title}</h4><div class="zg-big zg-green">{T("Всё спокойно")}</div>'
                f'<div class="zg-sub">{T("На всём горизонте денег хватает. Минимальный остаток — {amt} (неделя {w}).", amt=money(gaps["min_balance"]), w=gaps["min_balance_week"])}</div></div>')
    body = head + "".join(f'<div class="zg-row"><span>{a}</span><span>{b}</span></div>' for a, b in rows)
    if c and c["top_payments"]:
        body += f'<div class="zg-sub" style="margin-top:12px">{T("Главные платежи этой недели")}</div>'
        for p in c["top_payments"][:4]:
            who = esc(str(p["counterparty"] or p["description"] or p["category"]))
            body += (f'<div class="zg-row"><span>{who}<br><span class="zg-sub">{charts.fmt_date(p["date"])} · {esc(tr_cat(p["category"]))}</span></span>'
                     f'<span>{money(p["amount"])}</span></div>')
    if c and c["late_receivables_total"] > 0:
        body += (f'<div class="zg-sub" style="margin-top:12px">{T("Долги клиентов на {amt} придут уже после этой недели.", amt=money(c["late_receivables_total"]))}</div>')
    return f'<div class="zg-card"><h4>{title}</h4>{body}</div>'


def styled(df: pd.DataFrame, money_cols=(), pct_cols=(), int_cols=()):
    fmt = {c: (lambda v: money(v, unit=False) if abs(v) >= 0.5 else "—") for c in money_cols}
    fmt.update({c: (lambda v: f"{v * 100:.0f}%") for c in pct_cols})
    fmt.update({c: (lambda v: f"{v:.0f}") for c in int_cols})
    return df.style.format(fmt, na_rep="—")


def _num_col(label: str, **kw):
    return st.column_config.NumberColumn(label, format="localized", **kw)


# ------------------------------------------------------------ вкладки

PAGES = ("over", "debt", "exp", "what", "chat", "data")
page_names = {"over": T("Обзор"), "debt": T("Должники"), "exp": T("Расходы"), "what": T("Что если"),
              "chat": T("Спроси финдиректора"), "data": T("Данные")}
if st.session_state.get("page") not in PAGES:
    st.session_state["page"] = "over"
page = st.radio(T("Раздел"), PAGES, format_func=page_names.get, key="page", horizontal=True, label_visibility="collapsed")

# ---- Данные (рисуем ПЕРВЫМИ: правки в таблицах сразу меняют данные для всех остальных разделов)
if page == "data":
    if st.session_state.get("_last_page") != "data" and st.session_state.get("edited"):
        # вернулись на этот раздел: показываем таблицы вместе с правками, сделанными раньше
        st.session_state["tables"] = datastore.copy_tables(st.session_state["edited"])
        st.session_state["ed_gen"] = st.session_state.get("ed_gen", 0) + 1
    st.markdown("#### " + T("Данные: правьте прямо здесь"))
    st.caption(T("Любая правка сразу пересчитывает все разделы. Даты — в формате 25.12.2026, суммы — числами. Категории: {cats}.",
                 cats=", ".join(T(c) for c in config.EXPENSE_CATEGORIES)))
    st.caption(T("Как удалить: отметьте галочкой «Удалить» нужные строки и нажмите «Удалить отмеченные». "
                 "Как добавить: форма «Добавить…» под таблицей или пустая строка в самом низу таблицы."))
    if st.session_state.get("data_msg"):
        kind, msg = st.session_state.pop("data_msg")
        (st.error if kind == "error" else st.success)(msg)
    base, gen = st.session_state["tables"], st.session_state["ed_gen"]
    DEL = "_del"
    cfg = {
        "invoices": {
            "Номер": st.column_config.TextColumn(T("Номер счёта")),
            "Клиент": st.column_config.TextColumn(T("Клиент")),
            "Дата отгрузки": st.column_config.DateColumn(T("Дата отгрузки"), format="DD.MM.YYYY"),
            "Сумма": _num_col(T("Сумма, сум"), min_value=0),
            "Отсрочка, дней": st.column_config.NumberColumn(T("Отсрочка, дней"), min_value=0, step=1, format="%d"),
            "Дата оплаты": st.column_config.DateColumn(T("Дата оплаты"), format="DD.MM.YYYY",
                                                       help=T("Оставьте пустой, если клиент ещё не заплатил.")),
        },
        "expenses": {
            "ID": st.column_config.TextColumn("ID", disabled=True),
            "Дата": st.column_config.DateColumn(T("Дата"), format="DD.MM.YYYY"),
            "Категория": st.column_config.TextColumn(T("Категория")),
            "Контрагент": st.column_config.TextColumn(T("Кому")),
            "Описание": st.column_config.TextColumn(T("За что")),
            "Сумма": _num_col(T("Сумма, сум"), min_value=0),
            "Статус": st.column_config.TextColumn(T("Статус"), help=T("«оплачено» или «запланировано». Пусто — определим по дате.")),
        },
        "balance": {
            "Счёт": st.column_config.TextColumn(T("Счёт")),
            "Тип": st.column_config.TextColumn(T("Тип")),
            "Остаток": _num_col(T("Остаток, сум"), min_value=None),
            "Дата": st.column_config.DateColumn(T("Дата"), format="DD.MM.YYYY"),
        },
    }
    for _sheet in cfg:
        cfg[_sheet][DEL] = st.column_config.CheckboxColumn(T("Удалить"), default=False, width="small")
    order = {"invoices": [DEL, "Номер", "Клиент", "Дата отгрузки", "Сумма", "Отсрочка, дней", "Дата оплаты"]}
    titles = {"invoices": T("Счета клиентам"), "expenses": T("Расходы и платежи"), "balance": T("Остатки денег")}
    hints = {"invoices": T("Счета идут подряд по клиентам. Оставьте «Дату оплаты» пустой, если клиент ещё должен: это и есть должник."),
             "expenses": T("Оплаченные и запланированные платежи. Запланированные влияют на прогноз."),
             "balance": T("Сколько денег на счетах и на какую дату. От этой даты строится прогноз.")}

    def _editor(sheet: str, height: int):
        view = base[sheet].copy()
        view.insert(0, DEL, False)
        raw = st.data_editor(view, key=f"ed_{sheet}_{gen}", num_rows="dynamic", hide_index=True, width="stretch",
                             height=height, column_config=cfg[sheet], column_order=order.get(sheet))
        marks = raw[DEL].fillna(False).astype(bool).tolist()
        st.session_state.setdefault("_marks", {})[sheet] = marks
        clean = raw.drop(columns=DEL).reset_index(drop=True)
        n = sum(marks)
        st.button(T("Удалить отмеченные ({n})", n=n), key=f"delmark_{sheet}", on_click=on_delete_marked, args=(sheet,),
                  disabled=n == 0)
        return clean

    cur_inv = (st.session_state.get("edited") or base)["invoices"]
    n_clients = int(cur_inv["Клиент"].dropna().astype(str).str.strip().nunique())
    edited = {}
    st.markdown("**" + titles["invoices"] + "**")
    st.caption(hints["invoices"] + " " + T("Клиентов: {c}, счетов: {n}.", c=n_clients, n=len(cur_inv)))
    edited["invoices"] = _editor("invoices", 420)
    f1, f2 = st.columns(2)
    with f1.expander(T("Добавить счёт клиенту")):
        with st.form("add_invoice_form", border=False):
            known = sorted(cur_inv["Клиент"].dropna().astype(str).str.strip().unique(), key=str.lower)
            st.selectbox(T("Клиент"), [NEW_CLIENT] + known, key="add_client",
                         format_func=lambda v: T("— новый клиент —") if v == NEW_CLIENT else v)
            st.text_input(T("Название нового клиента"), key="add_client_new", placeholder=T("Нужно только для нового клиента"))
            a1, a2 = st.columns(2)
            a1.date_input(T("Дата отгрузки"), value=st.session_state["data"]["today"].date(), key="add_date", format="DD.MM.YYYY")
            a2.number_input(T("Отсрочка, дней"), min_value=0, max_value=365, value=14, step=1, key="add_days")
            st.number_input(T("Сумма, сум"), min_value=0, step=1_000_000, value=None, key="add_sum", placeholder=T("Например, 25000000"))
            p1, p2 = st.columns(2)
            p1.checkbox(T("Уже оплачен"), key="add_paid")
            p2.date_input(T("Дата оплаты"), value=st.session_state["data"]["today"].date(), key="add_paid_date", format="DD.MM.YYYY")
            st.form_submit_button(T("Добавить счёт"), on_click=on_add_invoice, width="stretch")
    with f2.expander(T("Удалить клиента целиком")):
        st.selectbox(T("Клиент"), known, index=None, placeholder=T("Выберите клиента"), key="del_client")
        st.button(T("Удалить все его счета"), key="del_client_btn", on_click=on_delete_client, width="stretch",
                  disabled=not st.session_state.get("del_client"))

    st.markdown("**" + titles["expenses"] + "**")
    st.caption(hints["expenses"])
    edited["expenses"] = _editor("expenses", 330)
    with st.expander(T("Добавить платёж")):
        with st.form("add_expense_form", border=False):
            e1, e2 = st.columns(2)
            e1.date_input(T("Дата"), value=st.session_state["data"]["today"].date(), key="add_exp_date", format="DD.MM.YYYY")
            e2.selectbox(T("Категория"), list(config.EXPENSE_CATEGORIES), key="add_exp_cat", format_func=T)
            e3, e4 = st.columns(2)
            e3.text_input(T("Кому"), key="add_exp_who")
            e4.text_input(T("За что"), key="add_exp_what")
            st.number_input(T("Сумма, сум"), min_value=0, step=1_000_000, value=None, key="add_exp_sum", placeholder=T("Например, 25000000"))
            st.form_submit_button(T("Добавить платёж"), on_click=on_add_expense, width="stretch")

    st.markdown("**" + titles["balance"] + "**")
    st.caption(hints["balance"])
    edited["balance"] = _editor("balance", 190)

    sig = datastore.signature(edited)
    if st.session_state.get("tables_sig") is None:               # первый показ: запоминаем «как есть»
        st.session_state["tables_sig"], st.session_state["edited"] = sig, edited
    elif sig != st.session_state["tables_sig"]:                    # пользователь что-то поправил
        new_data, err = datastore.build_data(edited)
        st.session_state["tables_sig"], st.session_state["edited"] = sig, edited
        if err:
            st.session_state["edit_err"] = err
        else:
            st.session_state["edit_err"] = None
            st.session_state["data"] = new_data                   # новый объект — кэши пересчитаются
            for k in CACHE_KEYS:
                st.session_state.pop(k, None)
    if st.session_state.get("edit_err"):
        st.warning(T("Таблица пока неполная или с ошибкой: {err} Пока считаем по последним корректным данным.", err=st.session_state["edit_err"]))
    else:
        changed_now = st.session_state["tables_sig"] != datastore.signature(st.session_state["orig_tables"])
        st.caption(T("Данные изменены — все разделы пересчитаны.") if changed_now else T("Данные как в исходном файле."))
    b1, b2 = st.columns(2)
    b1.button(T("Вернуть исходные данные"), on_click=on_reset_tables, width="stretch", key="reset_tables")
    export_src = st.session_state.get("edited") or base
    box = st.session_state.get("_export")
    if box is None or box[0] != st.session_state["tables_sig"]:
        try:
            box = (st.session_state["tables_sig"], datastore.export_excel(export_src))
        except Exception:
            box = (st.session_state["tables_sig"], None)
        st.session_state["_export"] = box
    if box[1]:
        stem = os.path.splitext(str(st.session_state.get("source_name", "zerogap")))[0]
        b2.download_button(T("Скачать Excel"), data=box[1], file_name=f"{stem}_edited.xlsx", width="stretch",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           help=T("Сохраняет текущие данные (с вашими правками) в файл того же формата."))
    else:
        b2.button(T("Скачать Excel"), disabled=True, width="stretch", help=T("Сначала исправьте ошибку в таблицах."))

data = st.session_state["data"]            # после правок это уже новые данные
sanitize_whatif(data)

# ---- Обзор
if page == "over":
    m = finance.metrics(data)
    # светофор риска — по выбранному ниже сценарию (значение берём из прошлого запуска, чтобы показать его сверху)
    risk = finance.risk_level(finance.build_forecast(data, st.session_state.get("view", "realistic")))
    r_label, r_phrase = report.risk_text(risk)
    st.markdown(f'<div class="zg-risk {risk["level"]}"><span class="zg-dot"></span><span class="zg-risk-label">{esc(r_label)}</span>'
                f'<span class="zg-risk-text">{esc(r_phrase)}</span></div>', unsafe_allow_html=True)
    h1, h2, h3 = st.columns([2.4, 1, 1])
    h1.caption(T("Показатели на {d} — они не зависят от сценария ниже.", d=data["today"].strftime("%d.%m.%Y")))
    rep_data = get_report(data)
    if rep_data:
        h2.download_button(T("Скачать отчёт"), data=rep_data[0], file_name=rep_data[1], mime=rep_data[2], width="stretch",
                           help=T("Отчёт для владельца: график, проблемная неделя, причины и три лучших шага (файл Word)."))
    else:
        h2.button(T("Скачать отчёт"), disabled=True, width="stretch", help=T("Отчёт пока недоступен для этих данных."))
    h3.button(T("Сбросить демо"), on_click=on_reset_demo, width="stretch",
              help=T("Вернуть демо-данные и все настройки в исходное состояние."))
    cols = st.columns(4)
    share = m["overdue_share"] * 100
    rw = m["runway_weeks"] or 0
    cards = [
        styles.metric_card(T("Общая дебиторка"), f'{m["total_receivables"] / 1e6:,.1f}'.replace(",", " ").replace(".", ","), T("млн сум"),
                           T("просрочено {amt}", amt=money(m["overdue_receivables"])), tone_by(share, 15, 30)),
        styles.metric_card(T("Доля просрочки"), f"{share:.0f}", "%",
                           T("Высокая") if share > 30 else T("Умеренная") if share > 15 else T("Низкая"), tone_by(share, 15, 30)),
        styles.metric_card(T("Срок оборота дебиторки (DSO)"), f'{m["dso_days"]:.0f}' if m["dso_days"] is not None else "—", T("дн."),
                           (T("клиенты платят за {d} дн.", d=f'{m["avg_days_to_pay"]:.0f}') if m["avg_days_to_pay"] is not None else T("нет истории оплат")),
                           tone_by(m["dso_days"], 30, 60)),
        styles.metric_card(T("Запас денег без поступлений"), dec(m["runway_weeks"]) if m["runway_weeks"] is not None else "—", T("нед."),
                           T("Критично") if rw < 2 else T("Мало") if rw < 6 else T("Достаточно"),
                           "bad" if rw < 2 else "warn" if rw < 6 else "ok"),
    ]
    for col, card in zip(cols, cards):
        col.markdown(card, unsafe_allow_html=True)

    st.markdown("<div style='height:18px'></div>", unsafe_allow_html=True)
    st.markdown("#### " + T("Прогноз остатка денег"))
    view = st.radio(T("Когда придут деньги от клиентов"), ["contract", "realistic"], key="view", horizontal=True,
                    format_func=lambda v: T("По договору") if v == "contract" else T("Реалистичный"),
                    help=T("«По договору» — клиенты платят в срок. «Реалистичный» — с учётом их обычных задержек. "
                           "От этого зависят график и блок «Что случится»."))
    scenario = view
    fc = finance.build_forecast(data, scenario)
    gaps = finance.find_cash_gaps(fc, data, scenario)

    left, right = st.columns([2, 1])
    with left:
        st.plotly_chart(charts.balance_chart(fc, config.MIN_CASH_RESERVE, height=560), use_container_width=True,
                        config={"displayModeBar": False, "scrollZoom": False})
    with right:
        st.markdown(what_happens(gaps), unsafe_allow_html=True)
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        if st.button(T("Объяснить простыми словами"), key="explain", width="stretch"):
            st.session_state["explain_on"], st.session_state["explain_sig"] = True, None
    if st.session_state.get("explain_on"):
        st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
        text = ai.explain_gap(get_summary(data), scenario)
        slot = st.empty()
        sig_e = (id(data), scenario, st.session_state["lang"])
        if st.session_state.get("explain_sig") != sig_e:
            st.session_state["explain_sig"] = sig_e
            ai_think()
            with slot.container():
                st.write_stream(ai.stream_text(text))
        paras = "".join(f"<p>{esc(p)}</p>" for p in text.split("\n\n"))
        slot.markdown(f'<div class="zg-card zg-ai-card zg-explain"><h4>{T("Объяснение ZeroGap")}</h4>{paras}</div>',
                      unsafe_allow_html=True)

# ---- Должники
if page == "debt":
    aging = finance.aging_report(data)
    st.markdown("#### " + T("Возрастной анализ дебиторки"))
    st.caption(T("Сколько клиенты должны и насколько давно просрочили оплату (дни просрочки)."))
    if aging.empty:
        st.info(T("Неоплаченных счетов нет — должников тоже."))
    else:
        total = aging.sum(numeric_only=True).rename(T("Итого")).to_frame().T
        table = pd.concat([aging, total])
        table.index.name = T("Клиент")
        table = table.rename(columns={"0-7": T("1–7 дн."), "8-30": T("8–30 дн."), "31-60": T("31–60 дн."), "60+": T("больше 60 дн."),
                                      "не просрочено": T("Не просрочено"), "просрочено": T("Просрочено"), "итого": T("Всего")})
        st.dataframe(styled(table.reset_index(), money_cols=table.columns), hide_index=True, width="stretch",
                     height=min(36 * (len(table) + 1) + 3, 640))

    st.markdown("#### " + T("Кого напомнить в первую очередь"))
    st.caption(T("Приоритет = сумма долга × дни просрочки × привычка клиента платить с опозданием."))
    top = finance.top_debtors(data)
    if top.empty:
        st.success(T("Просроченных долгов нет — напоминать пока некому."))
    maxp = float(top["priority"].max()) if len(top) else 1.0
    for i, r in top.iterrows():
        with st.container(border=True):
            a, b, c, d, e = st.columns([2.2, 1.6, 1.5, 1.4, 1.7])
            full = str(r["client"])
            shown = full if len(full) <= 44 else full[:43].rstrip() + "…"      # длинные названия не раздувают строку
            a.markdown(f"**{i + 1}. <span title=\"{esc(full, quote=True)}\">{esc(shown)}</span>**", unsafe_allow_html=True)
            a.progress(min(float(r["priority"]) / maxp, 1.0) if maxp else 0.0)
            b.caption(T("Просрочено"))
            b.markdown(f"**{money(r['overdue_amount'])}**")
            c.caption(T("Просрочка сейчас"))
            md, ad = float(r["max_days_overdue"]), float(r["avg_delay_days"])
            c.markdown(f"**{T('{n} дн.', n=f'{md:.0f}')}**<br><span class='zg-sub'>{T('самый старый счёт')}</span>", unsafe_allow_html=True)
            worse = md > ad
            d.caption(T("Раньше платил с опозданием"))
            d.markdown(f"**{T('{n} дн.', n=f'{ad:.0f}')}**<br><span class='zg-sub' style='color:{styles.RED if worse else styles.MUTED}'>"
                       f"{T('сейчас хуже обычного') if worse else T('пока в рамках привычки')}</span>", unsafe_allow_html=True)
            client = str(r["client"])
            e.button(T("Написать напоминание"), key=f"remind_{i}", on_click=on_remind, args=(client,), width="stretch")
            if st.session_state.get("rem_client") == client:
                st.session_state.setdefault("rem_lang", st.session_state["lang"])           # язык сообщения по умолчанию = язык интерфейса
                t1, t2 = st.columns(2)
                tone = t1.radio(T("Тон сообщения"), list(ai.TONE_KEYS), format_func=ai.tones().get, key="rem_tone", horizontal=True)
                lang = t2.radio(T("Язык сообщения"), list(ai.LANGS), format_func=ai.LANGS.get, key="rem_lang", horizontal=True)
                text = ai.build_reminder(data, client, tone, lang)
                slot = st.empty()
                sig_r = (client, tone, lang, id(data))
                if st.session_state.get("rem_sig") != sig_r:
                    st.session_state["rem_sig"] = sig_r
                    ai_think()
                    with slot.container():
                        st.write_stream(ai.stream_text(text, plain=True))
                slot.code(text, language=None, wrap_lines=True)
                h1, h2 = st.columns([4, 1])
                h1.caption(T("Чтобы скопировать, нажмите на значок в правом верхнем углу блока."))
                h2.button(T("Скрыть"), key=f"hide_{i}", on_click=on_hide_reminder, width="stretch")

# ---- Расходы
if page == "exp":
    fc_real = finance.build_forecast(data, "realistic")
    st.markdown("#### " + T("Платежи по категориям и неделям"))
    st.plotly_chart(charts.expenses_chart(fc_real), use_container_width=True, config={"displayModeBar": False, "scrollZoom": False})
    st.markdown("#### " + T("Крупные предстоящие платежи"))
    pay = finance.planned_payments(data).sort_values("amount", ascending=False).head(10)
    if pay.empty:
        st.info(T("Запланированных платежей нет."))
    else:
        c_date, c_week, c_who, c_cat, c_what, c_sum = T("Дата"), T("Неделя"), T("Кому"), T("Категория"), T("За что"), T("Сумма, сум")
        view_pay = pay.assign(**{c_date: pay["date"].dt.strftime("%d.%m.%Y"), c_cat: pay["category"].map(tr_cat)})
        view_pay = view_pay.rename(columns={"week": c_week, "counterparty": c_who, "description": c_what, "amount": c_sum})[
            [c_date, c_week, c_who, c_cat, c_what, c_sum]]
        st.dataframe(styled(view_pay, money_cols=[c_sum]), hide_index=True, width="stretch")

# ---- Что если
if page == "what":
    st.markdown("#### " + T("Что если поменять ситуацию"))
    st.caption(T("Меняйте параметры — прогноз пересчитается сразу. Сценарии можно сочетать. Считаем по реалистичному сценарию."))
    levers = get_levers(data)
    if levers:
        top_effect = max(max(l["effect"] for l in levers), 1.0)
        rows = ""
        for i, l in enumerate(levers):
            width = max(3, min(100, round(max(l["effect"], 0) / top_effect * 100)))
            badge = f'<span class="zg-badge ok">{T("закрывает разрыв")}</span>' if l["closes_gap"] else ""
            lname, ldetail = report.lever_text(l)
            rows += (f'<div class="zg-lever"><div class="zg-rank">{i + 1}</div><div class="zg-lever-main">'
                     f'<div class="zg-lever-name">{esc(lname)} {badge}</div><div class="zg-sub">{esc(ldetail)}</div>'
                     f'<div class="zg-bar"><span style="width:{width}%"></span></div></div>'
                     f'<div class="zg-lever-sum">{"+" if l["effect"] >= 0 else ""}{money(l["effect"])}</div></div>')
        st.markdown(f'<div class="zg-card"><h4>{T("Что поможет лучше всего")}</h4><div class="zg-sub" style="margin-bottom:8px">'
                    f'{T("Как вырастет остаток на конец {w}-й недели — там проблема. От самого сильного шага к самому слабому.", w=levers[0]["week"])}</div>'
                    f'{rows}</div>', unsafe_allow_html=True)
        st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
    clients = sorted(finance.open_invoices(data)["client"].unique())
    sup = finance.supplier_payments(data)
    pay_labels = {r["id"]: f'{charts.fmt_date(r["date"])} · {r["counterparty"]} · {money(r["amount"])}' for _, r in sup.iterrows()}

    ctrl, res = st.columns([1, 2], gap="large")
    with ctrl:
        with st.container(border=True):
            st.markdown("**" + T("а) Клиент платит позже") + "**")
            client = st.selectbox(T("Клиент"), clients, key=W_CLIENT) if clients else None
            client_days = st.slider(T("Сдвинуть оплату, дней"), 0, 30, key=W_CLIENT_DAYS, disabled=not clients)
        with st.container(border=True):
            st.markdown("**" + T("б) Собрать долги должников") + "**")
            debtors = finance.top_debtors(data, 100)
            amounts = dict(zip(debtors["client"], debtors["overdue_amount"]))
            if debtors.empty:
                st.caption(T("Просроченных долгов нет — собирать нечего."))
                chosen = []
            else:
                st.slider(T("Быстрый выбор: топ-N по приоритету"), 0, min(5, len(debtors)), key=W_TOPN, on_change=on_topn)
                chosen = st.multiselect(T("Чьи долги соберём"), list(amounts), key=W_COLLECT, placeholder=T("Выберите клиентов"),
                                        format_func=lambda c: f"{c} — {money(amounts[c])}")
            collect_days = st.slider(T("За сколько дней соберём"), 1, 14, key=W_COLLECT_DAYS, disabled=not chosen)
        with st.container(border=True):
            st.markdown("**" + T("в) Отложить платёж поставщику") + "**")
            pay_id = st.selectbox(T("Платёж"), list(pay_labels), key=W_PAY, format_func=pay_labels.get) if pay_labels else None
            pay_days = st.slider(T("Отложить, дней"), 0, 21, key=W_PAY_DAYS, disabled=not pay_labels)
        with st.container(border=True):
            st.markdown("**" + T("г) Закупать меньше") + "**")
            cut = st.slider(T("Уменьшить закупку, %"), 0, 50, step=5, key=W_CUT)
            st.caption(T("Упрощение: продажи считаем прежними."))
        st.button(T("Сбросить"), on_click=reset_whatif, key="reset_whatif", width="stretch")

    before = finance.build_forecast(data, "realistic")
    after = finance.scenario_combined(data, client=client, client_days=client_days, collect_clients=chosen, collect_within_days=collect_days,
                                      payment_id=pay_id, payment_days=pay_days, purchase_cut_percent=cut)
    gb, ga = finance.find_cash_gaps(before), finance.find_cash_gaps(after)
    changed = bool(client_days or chosen or pay_days or cut)

    # карточка результата
    if gb["has_gap"]:
        left_html = (f'<div class="zg-sub">{T("Разрыв был")}</div><div class="zg-big zg-red">{money(gb["max_deficit"])}</div>'
                     f'<div class="zg-sub">{T("на неделе {w}", w=gb["min_balance_week"])}</div>')
    else:
        left_html = (f'<div class="zg-sub">{T("Сейчас")}</div><div class="zg-big zg-green">{T("Разрыва нет")}</div>'
                     f'<div class="zg-sub">{T("минимум остатка {amt}, неделя {w}", amt=money(gb["min_balance"]), w=gb["min_balance_week"])}</div>')
    danger_note = ""
    if not changed:
        kind = "neutral"
        right_html = (f'<div class="zg-sub">{T("Стало")}</div><div class="zg-big">{T("Без изменений")}</div>'
                      f'<div class="zg-sub">{T("Подвигайте ползунки — и увидите, как изменится прогноз.")}</div>')
    elif ga["has_gap"]:
        smaller = ga["max_deficit"] < gb["max_deficit"]
        kind, tone = ("neutral", "zg-amber") if smaller else ("broken", "zg-red")
        right_html = (f'<div class="zg-sub">{T("Стало — разрыв стал меньше") if smaller else T("Стало")}</div>'
                      f'<div class="zg-big {tone}">{money(ga["max_deficit"])}</div>'
                      f'<div class="zg-sub">{T("на неделе {w}", w=ga["min_balance_week"])}</div>')
    else:
        kind = "fixed"
        title = T("Разрыв устранён ✅") if gb["has_gap"] else T("Разрыва нет")
        right_html = (f'<div class="zg-sub">{T("Стало")}</div><div class="zg-big zg-green">{title}</div>'
                      f'<div class="zg-sub">{T("минимум остатка {amt}, неделя {w}", amt=money(ga["min_balance"]), w=ga["min_balance_week"])}</div>')
        if ga["danger_weeks"]:
            danger_note = (f'<div class="zg-sub" style="margin-top:10px">'
                           f'{T("Но на неделях {ws} остаток ниже минимального запаса.", ws=", ".join(map(str, ga["danger_weeks"])))}</div>')
    with res:
        st.markdown(f'<div class="zg-card zg-result {kind}"><div class="zg-part">{left_html}</div>'
                    f'<div class="zg-arrow">→</div><div class="zg-part">{right_html}</div></div>{danger_note}',
                    unsafe_allow_html=True)
        st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
        st.plotly_chart(charts.compare_chart(before, after, config.MIN_CASH_RESERVE), use_container_width=True,
                        config={"displayModeBar": False, "scrollZoom": False})

# ---- Спроси финдиректора
if page == "chat":
    st.markdown("#### " + T("Спросите финдиректора"))
    st.caption(T("Задайте вопрос о разрыве, должниках или платежах — ответ считается по вашим данным."))
    chat = st.session_state.setdefault("chat", [])
    hist, ex_box = st.container(), st.container()
    typed = st.chat_input(T("Например: «Кому звонить первым?»"))
    question = st.session_state.pop("pending_q", None) or typed
    with hist:
        if not chat and not question:
            with st.chat_message("assistant", avatar=BOT_AVATAR):
                st.markdown(T("Здравствуйте! Я ZeroGap. Спросите, почему не хватает денег, кому звонить первым или что будет, если сдвинуть платёж."))
        for msg in chat:
            with st.chat_message(msg["role"], avatar=BOT_AVATAR if msg["role"] == "assistant" else ":material/person:"):
                st.markdown(msg["content"])
        if question:
            chat.append({"role": "user", "content": question})
            with st.chat_message("user", avatar=":material/person:"):
                st.markdown(question)
            with st.chat_message("assistant", avatar=BOT_AVATAR):
                with st.spinner(T("ZeroGap анализирует...")):
                    ai.think()
                    reply = ai.answer(question, data, get_summary(data))
                st.write_stream(ai.stream_text(reply.text))
            chat.append({"role": "assistant", "content": reply.text})
            del chat[:-40]
    with ex_box:
        st.caption(T("Примеры вопросов:"))
        ex = ai.examples()
        cols = st.columns(len(ex))
        for k, (col, q) in enumerate(zip(cols, ex)):
            col.button(q, key=f"ex_{k}", on_click=ask, args=(q,), width="stretch")
        if chat:
            st.button(T("Очистить чат"), key="chat_clear", on_click=lambda: st.session_state.update(chat=[]))

# запоминаем выбор пользователя — на случай смены языка (см. вверху файла)
st.session_state["_kept"] = {**(st.session_state.get("_kept") or {}),
                             **{k: st.session_state[k] for k in KEEP_KEYS if k in st.session_state}}
st.session_state["_last_page"] = page
