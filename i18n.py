"""Два языка интерфейса: русский (исходный) и узбекский (латиница).

Использование: T("Русский текст {x}", x=5). Русская строка — ключ; для узбекского перевод лежит в i18n_uz.UZ.
Нет перевода — показываем русский и запоминаем строку в MISSING (проверяют автотесты).
Язык берётся из st.session_state["lang"]; вне Streamlit (тесты, скрипты) — из set_lang().
"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Set

LANGS = {"ru": "Русский", "uz": "O'zbekcha"}
MISSING: Set[str] = set()
_LANG: ContextVar = ContextVar("zg_lang", default="ru")


def set_lang(code: str) -> None:
    """Для кода вне Streamlit (тесты). В приложении язык хранится в session_state['lang']."""
    _LANG.set(code if code in LANGS else "ru")


def lang() -> str:
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        if get_script_run_ctx(suppress_warning=True) is not None:
            import streamlit as st
            code = st.session_state.get("lang", "ru")
            return code if code in LANGS else "ru"
    except Exception:
        pass
    return _LANG.get()


def T(ru: str, **kw) -> str:
    """Перевод строки по её русскому тексту; **kw подставляются в {поля}."""
    s = ru
    if lang() == "uz":
        from i18n_uz import UZ
        s = UZ.get(ru)
        if s is None:
            MISSING.add(ru)
            s = ru
    return s.format(**kw) if kw else s


def plural(n, one: str, few: str, many: str) -> str:
    """Русские формы числа: 1 день, 2 дня, 5 дней. Для узбекского форма всегда одна (берём `one`)."""
    if lang() == "uz":
        return one
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


MONTHS_RU = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
MONTHS_UZ = ["yan", "fev", "mar", "apr", "may", "iyn", "iyl", "avg", "sen", "okt", "noy", "dek"]
MONTHS_FULL_RU = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
MONTHS_FULL_UZ = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]


def short_date(ts) -> str:
    """«9 янв» / «9 yan»."""
    import pandas as pd
    t = pd.Timestamp(ts)
    return f"{t.day} {(MONTHS_UZ if lang() == 'uz' else MONTHS_RU)[t.month - 1]}"


def long_date(ts) -> str:
    """«9 января» / «9 yanvar»."""
    import pandas as pd
    t = pd.Timestamp(ts)
    return f"{t.day} {(MONTHS_FULL_UZ if lang() == 'uz' else MONTHS_FULL_RU)[t.month - 1]}"
