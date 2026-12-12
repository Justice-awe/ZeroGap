"""Слой данных: чтение Excel с диска, сборка расчётных данных, экспорт в тот же формат.

Здесь нет интерфейса и нет расчётов — только загрузка/проверка/сохранение таблиц.
"Таблицы" (tables) — три DataFrame с русскими заголовками листов invoices / expenses / balance,
ровно как в файле. Из них finance.complete_tables + finance.prepare_data собирают данные для расчётов.
"""
from __future__ import annotations

import io
import os
from datetime import datetime
from typing import Optional

import pandas as pd

import finance
from i18n import T

SHEETS = ("invoices", "expenses", "balance")


def read_tables(source) -> "tuple[Optional[dict], Optional[str]]":
    """Читает Excel (путь или файл) -> ({лист: DataFrame}, None) или (None, понятное сообщение)."""
    try:
        sheets = pd.read_excel(source, sheet_name=None)
    except FileNotFoundError:
        return None, T("Файл не найден. Проверьте путь или создайте демо-данные.")
    except Exception:
        return None, T("Не удалось открыть файл. Загрузите таблицу Excel в формате .xlsx.")
    for name in SHEETS:
        if name not in sheets:
            return None, T("В файле нет листа «{name}». Нужны три листа: invoices, expenses, balance.", name=name)
        if sheets[name].dropna(how="all").empty:
            return None, T("Лист «{name}» пустой. Добавьте хотя бы одну строку.", name=name)
    return {name: sheets[name].dropna(how="all").reset_index(drop=True) for name in SHEETS}, None


def _for_calc(tables: dict) -> tuple:
    """Три таблицы для расчёта. Если у всех счетов указана отсрочка, срок оплаты считаем сами (отгрузка + отсрочка):
    так правка даты или отсрочки в таблице сразу меняет срок оплаты."""
    inv = finance._canon(tables["invoices"], finance.INVOICE_COLS)
    if "Отсрочка, дней" in inv.columns and not inv["Отсрочка, дней"].isna().any():
        inv = inv.drop(columns=[c for c in ("Срок оплаты", "Статус") if c in inv.columns])
    return inv, tables["expenses"], tables["balance"]


def build_data(tables: dict) -> "tuple[Optional[dict], Optional[str]]":
    """Таблицы -> данные для расчётов. Проверяет, что по ним считается весь интерфейс."""
    try:
        inv, exp, bal = finance.complete_tables(*_for_calc(tables))
    except ValueError as err:
        return None, str(err)
    except Exception:
        return None, T("Не получилось прочитать данные. Проверьте, что суммы записаны числами, а даты — датами.")
    try:
        data = finance.prepare_data(inv, exp, bal)
        if pd.isna(data["today"]):
            return None, T("На листе «balance» не указана дата остатков.")
        fc = finance.build_forecast(data)
        finance.find_cash_gaps(fc, data)
        finance.aging_report(data)
        finance.top_debtors(data)
        finance.metrics(data)
    except Exception:
        return None, T("Не получилось прочитать данные. Проверьте, что суммы записаны числами, а даты — датами, "
                       "и что сверху таблиц стоят те же заголовки, что в демо-файле.")
    return data, None


def sort_invoices(df: pd.DataFrame) -> pd.DataFrame:
    """Счета подряд по клиентам (а внутри клиента — по дате отгрузки), чтобы клиенты не были вперемешку."""
    try:
        out = df.assign(_k=df["Клиент"].astype(str).str.strip().str.lower())
        out = out.sort_values(["_k", "Дата отгрузки"], kind="stable", na_position="last")
        return out.drop(columns="_k").reset_index(drop=True)
    except Exception:
        return df


def copy_tables(tables: dict) -> dict:
    return {k: v.copy(deep=True) for k, v in tables.items()}


def signature(tables: dict) -> tuple:
    """Отпечаток таблиц: меняется при любой правке (чтобы не пересчитывать зря)."""
    return tuple((name, len(df), int(pd.util.hash_pandas_object(df.astype(str), index=False).sum()))
                 for name, df in sorted(tables.items()))


def file_info(path: Optional[str]) -> "tuple[str, Optional[float]]":
    """(имя файла, время изменения) — для боковой панели."""
    if not path:
        return "", None
    try:
        return os.path.basename(path), os.path.getmtime(path)
    except OSError:
        return os.path.basename(path), None


def fmt_mtime(ts: Optional[float]) -> str:
    return datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M:%S") if ts else "—"


def _status(paid, due, today) -> str:
    if pd.notna(paid):
        return "Оплачен с опозданием" if paid > due else "Оплачен"
    return "Просрочен" if due < today else "Не оплачен"


def export_excel(tables: dict) -> bytes:
    """Текущие данные -> Excel того же формата (листы invoices, expenses, balance, полные наборы столбцов)."""
    inv, exp, bal = finance.complete_tables(*_for_calc(tables))
    today = pd.to_datetime(bal["Дата"]).max()
    inv = inv.copy()
    inv["Статус"] = [_status(p, d, today) for p, d in zip(inv["Дата оплаты"], inv["Срок оплаты"])]
    inv = inv[["Номер", "Клиент", "Дата отгрузки", "Сумма", "Отсрочка, дней", "Срок оплаты", "Дата оплаты", "Статус"]]
    exp = exp[["ID", "Дата", "Категория", "Контрагент", "Описание", "Сумма", "Статус"]]
    bal = bal[["Счёт", "Тип", "Остаток", "Дата"]]
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, df in (("invoices", inv), ("expenses", exp), ("balance", bal)):
            df.to_excel(w, sheet_name=name, index=False)
            ws = w.sheets[name]
            ws.freeze_panes = "A2"
            for idx, col in enumerate(df.columns, start=1):
                letter = ws.cell(row=1, column=idx).column_letter
                width = max(len(str(col)), int(df[col].astype(str).str.len().max())) + 3
                ws.column_dimensions[letter].width = min(width, 55)
                fmt = "#,##0" if col in ("Сумма", "Остаток") else "DD.MM.YYYY" if "ата" in col or col == "Срок оплаты" else None
                if fmt:
                    for row in range(2, len(df) + 2):
                        ws.cell(row=row, column=idx).number_format = fmt
    return buf.getvalue()
