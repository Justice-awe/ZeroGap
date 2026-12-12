"""Пример Excel для владельца бизнеса: data/ZeroGap_пример.xlsx

Три листа с данными (invoices, expenses, balance) и лист «Инструкция».
Даты считаются от сегодняшнего дня, поэтому файл всегда «свежий».
Запуск:  python make_template.py
"""
from __future__ import annotations

import io
from datetime import date, timedelta
from typing import Optional

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

import config

M = 1_000_000
FILE = config.DATA_DIR / "ZeroGap_пример.xlsx"

# (номер, клиент, отгрузка N дней назад, сумма млн, отсрочка, оплата через N дней после срока | None = не оплачен)
INVOICES = [
    ("Н-001", "Магазин «Навруз»",       62, 18, 14, 1),
    ("Н-002", "Кафе «Дилором»",         56,  9,  7, 12),
    ("Н-003", "Ресторан «Самарканд»",   52, 26, 14, 3),
    ("Н-004", "Минимаркет «Ситора»",    46, 12, 14, 0),
    ("Н-005", "Магазин «Навруз»",       38, 20, 14, 2),
    ("Н-006", "Кафе «Дилором»",         32,  8,  7, 10),
    ("Н-007", "Ресторан «Самарканд»",   30, 31, 14, None),
    ("Н-008", "Минимаркет «Ситора»",    21, 14, 14, None),
    ("Н-009", "Магазин «Навруз»",       12, 22, 14, None),
    ("Н-010", "Кафе «Дилором»",          9,  9,  7, None),
    ("Н-011", "Ресторан «Самарканд»",    5, 28, 14, None),
]

HELP = [
    # лист, столбец, обязательно, что писать, пример
    ("invoices", "Номер", "нет", "Номер счёта или накладной. Если нет — мы пронумеруем сами.", "Н-007"),
    ("invoices", "Клиент", "да", "Название покупателя. Один и тот же клиент — всегда одинаково.", "Ресторан «Самарканд»"),
    ("invoices", "Дата отгрузки", "да", "Когда отгрузили товар / оказали услугу.", "25.11.2026"),
    ("invoices", "Сумма", "да", "Сумма счёта в сумах, числом, без пробелов и слов.", "31000000"),
    ("invoices", "Отсрочка, дней", "да*", "На сколько дней клиенту дали отсрочку. *Нужен этот столбец или «Срок оплаты».", "14"),
    ("invoices", "Срок оплаты", "нет", "Дата, до которой клиент должен заплатить. Если пусто — считаем: отгрузка + отсрочка.", "09.12.2026"),
    ("invoices", "Дата оплаты", "да", "Когда клиент реально заплатил. ОСТАВЬТЕ ПУСТОЙ, если ещё не оплатил.", "11.12.2026"),
    ("invoices", "Статус", "нет", "Для вас: «Оплачен», «Не оплачен» и т. п. Мы не используем.", "Не оплачен"),
    ("expenses", "ID", "нет", "Любой уникальный код строки. Если нет — присвоим сами.", "E-014"),
    ("expenses", "Дата", "да", "Дата платежа: прошлого (уже оплачен) или будущего (запланирован).", "05.01.2027"),
    ("expenses", "Категория", "да", "Одна из: " + ", ".join(config.EXPENSE_CATEGORIES) + ". Другое попадёт в «Прочее».", "Аренда"),
    ("expenses", "Контрагент", "нет", "Кому платим.", "ООО «Биржа»"),
    ("expenses", "Описание", "нет", "За что платим.", "Аренда склада за январь"),
    ("expenses", "Сумма", "да", "Сумма платежа в сумах, числом.", "6000000"),
    ("expenses", "Статус", "нет", "«оплачено» или «запланировано». Если пусто — платежи с даты остатков и позже считаем запланированными.", "запланировано"),
    ("balance", "Счёт", "нет", "Название счёта или кассы.", "Расчётный счёт"),
    ("balance", "Тип", "нет", "«банк» или «касса».", "банк"),
    ("balance", "Остаток", "да", "Сколько денег на этом счёте сегодня, в сумах.", "24000000"),
    ("balance", "Дата", "да", "Дата, на которую указан остаток — обычно сегодня. От неё строится прогноз.", "12.12.2026"),
]


def make_invoices(today: date) -> pd.DataFrame:
    rows = []
    for number, client, ago, amount_m, term, delay in INVOICES:
        ship = today - timedelta(days=ago)
        due = ship + timedelta(days=term)
        paid = due + timedelta(days=delay) if delay is not None else None
        if paid is not None and paid >= today:
            paid = None
        status = ("Оплачен с опозданием" if paid and paid > due else "Оплачен") if paid else (
            "Просрочен" if due < today else "Не оплачен")
        rows.append({"Номер": number, "Клиент": client, "Дата отгрузки": ship, "Сумма": amount_m * M,
                     "Отсрочка, дней": term, "Срок оплаты": due, "Дата оплаты": paid, "Статус": status})
    return pd.DataFrame(rows)


def make_expenses(today: date) -> pd.DataFrame:
    rows = []

    def add(offset, cat, who, what, amount_m):
        rows.append({"Дата": today + timedelta(days=offset), "Категория": cat, "Контрагент": who,
                     "Описание": what, "Сумма": int(amount_m * M)})

    for k, off in enumerate((-47, -17, 13, 43, 73)):         # раз в месяц
        add(off, config.CAT_RENT, "Бизнес-центр «Мирабад»", "Аренда склада и офиса", 6)
        add(off + 4, config.CAT_SALARY, "Сотрудники (4 чел.)", "Зарплата", 22)
        add(off + 7, config.CAT_TAX, "Налоговый комитет", "Налоги и взносы", 5)
        add(off + 9, config.CAT_UTILITIES, "Коммунальные службы", "Свет, вода, интернет", 1.2)
    for off in (-40, -26, -12, 2, 16, 30, 44, 58, 72, 86):   # закупки раз в две недели
        add(off, config.CAT_SUPPLIERS, "Agro Baraka Ta'minot", "Овощи и фрукты", 24 if off != 16 else 38)
    for off in range(-45, 91, 7):                            # топливо каждую неделю
        add(off, config.CAT_FUEL, "АЗС", "Топливо для доставки", 0.9)
    add(20, config.CAT_LOAN, "Банк", "Платёж по кредиту", 4.5)
    add(50, config.CAT_LOAN, "Банк", "Платёж по кредиту", 4.5)

    df = pd.DataFrame(rows).sort_values("Дата", kind="stable").reset_index(drop=True)
    df = df[df["Дата"] <= today + timedelta(days=7 * config.FORECAST_WEEKS)].reset_index(drop=True)
    df["Статус"] = [config.STATUS_PAID if d < today else config.STATUS_PLANNED for d in df["Дата"]]
    df.insert(0, "ID", [f"E-{i:03d}" for i in range(1, len(df) + 1)])
    return df


def make_balance(today: date, total_m: float = 27) -> pd.DataFrame:
    return pd.DataFrame([
        {"Счёт": "Расчётный счёт", "Тип": "банк", "Остаток": int(total_m * 0.8 * M), "Дата": today},
        {"Счёт": "Касса", "Тип": "касса", "Остаток": int(total_m * 0.2 * M), "Дата": today},
    ])


def build(path_or_buffer, today: Optional[date] = None) -> None:
    today = today or date.today()
    help_df = pd.DataFrame(HELP, columns=["Лист", "Столбец", "Обязательно", "Что писать", "Пример"])
    with pd.ExcelWriter(path_or_buffer, engine="openpyxl") as w:
        for name, df in (("invoices", make_invoices(today)), ("expenses", make_expenses(today)),
                         ("balance", make_balance(today))):
            df.to_excel(w, sheet_name=name, index=False)
        help_df.to_excel(w, sheet_name="Инструкция", index=False, startrow=7)
        wb = w.book
        head_fill = PatternFill("solid", fgColor="0B1F3A")
        for name in ("invoices", "expenses", "balance"):
            ws = w.sheets[name]
            ws.freeze_panes = "A2"
            for cell in ws[1]:
                cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head_fill
            for idx, cell in enumerate(ws[1], start=1):
                col = str(cell.value)
                letter = cell.column_letter
                ws.column_dimensions[letter].width = max(14, min(48, max(len(str(c.value or "")) for c in ws[letter]) + 3))
                if col in ("Сумма", "Остаток"):
                    for c in ws[letter][1:]:
                        c.number_format = "#,##0"
                if "ата" in col or col == "Срок оплаты":
                    for c in ws[letter][1:]:
                        c.number_format = "DD.MM.YYYY"
        ws = w.sheets["Инструкция"]
        lines = [
            "ZeroGap — как подготовить файл",
            "Нужны три листа с точными названиями: invoices (счета клиентам), expenses (расходы), balance (остатки денег).",
            "Лист «Инструкция» можно оставить или удалить — он не мешает.",
            "invoices: история продаж за последние 3–6 месяцев, включая неоплаченные счета.",
            "expenses: прошлые платежи за те же месяцы и все известные будущие платежи на 3 месяца вперёд.",
            "balance: сколько денег на счетах и в кассе на сегодня. Остальное мы посчитаем сами.",
            "Столбцы «Обязательно = да» нужны всегда; остальные можно не заполнять или удалить целиком.",
        ]
        for r, text in enumerate(lines, start=1):
            ws.cell(row=r, column=1, value=text).font = Font(bold=(r == 1), size=14 if r == 1 else 11)
        for cell in ws[8]:
            cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head_fill
        for letter, width in zip("ABCDE", (12, 18, 14, 85, 28)):
            ws.column_dimensions[letter].width = width
        for row in ws.iter_rows(min_row=9):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        wb.move_sheet("Инструкция", offset=-3)               # инструкция — первым листом


def template_bytes() -> bytes:
    buf = io.BytesIO()
    build(buf)
    return buf.getvalue()


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    build(FILE)
    print(f"Готово: {FILE}")
