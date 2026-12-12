"""Генератор тестовых данных: data/demo_company.xlsx для «Silk Road Foods».

Запуск:  python data_gen.py
Все даты считаются от сегодняшнего дня. Суммы в UZS.
Остаток денег подбирается автоматически так, чтобы в реалистичном прогнозе
был один кассовый разрыв на 5-6 неделе глубиной около TARGET_DEFICIT.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

import pandas as pd

import config
import finance

M = 1_000_000
SEED = 42
HISTORY_DAYS = 120            # история за 4 месяца
TARGET_DEFICIT = 150 * M     # желаемая глубина разрыва
GAP_WEEKS = {5, 6}

# --- клиенты: (название, отсрочка дней, тип, типичная сумма счёта млн, кол-во счетов)
GOOD, CHRONIC = "good", "chronic"
CLIENTS = [
    ("Baraka Market",            14, GOOD,    110, 6),
    ("Oila Mini-Market",          7, GOOD,     55, 6),
    ("Chilonzor Gastronom",      14, GOOD,     95, 5),
    ("Yunusobod Oziq-Ovqat",     30, GOOD,    140, 4),
    ("Kafe Navvat",               7, GOOD,     45, 5),
    ("Humo Fast Food",           14, GOOD,     85, 5),
    ("Bek Catering",             30, GOOD,    120, 4),
    ("Shirin Non Novvoyxonasi",   7, GOOD,     60, 4),
    ("Choyxona Registon",        14, CHRONIC,  70, 4),
    ("Kafe Lazzat",               7, CHRONIC,  50, 4),
    ("Mirobod Savdo",            30, CHRONIC, 115, 3),
    ("Tong Kafe Tarmog'i",       14, CHRONIC,  90, 3),
]
CHRONIC_DELAY = {"Choyxona Registon": 18, "Kafe Lazzat": 14, "Mirobod Savdo": 22, "Tong Kafe Tarmog'i": 16}

# --- два клиента с крупными долгами: (клиент, отсрочка, [(отгрузка дней назад, сумма млн, задержка оплаты | None)])
# None = не оплачено до сих пор. Отгрузки им остановлены, долг висит.
BIG_DEBTORS = [
    ("Restoran Sharq Ziyosi", 30, [(119, 95, 44), (112, 110, 48), (92, 185, None), (79, 150, None)]),
    ("Sergeli Ulgurji Savdo", 14, [(118, 80, 49), (108, 90, 53), (72, 140, None), (67, 115, None)]),
]

# --- поставщики: (название, описание, первый платёж через N дней, раз в N дней, сумма млн)
SUPPLIERS = [
    ("Agro Baraka Ta'minot", "Овощи и фрукты",        2,  7,  70),
    ("Sut-Qaymoq Zavodi",    "Молочная продукция",    4,  7,  50),
    ("Don-Un Mahsulotlari",  "Мука, крупы, макароны", 1, 14, 140),
]
# крупная сезонная закупка: (через сколько дней, сумма млн). Отрицательное = уже оплачено.
IMPORT_SUPPLIER = ("Orient Import Trade", "Масло, сахар, консервы — сезонная закупка")
IMPORT_PAYMENTS = [(-75, 260), (24, 150), (30, 300), (37, 120)]


def make_invoices(today: date, rng: random.Random) -> pd.DataFrame:
    rows = []
    for name, term, kind, base, count in CLIENTS:
        for i in range(count):
            # отгрузки равномерно за 4 месяца, с небольшим разбросом
            days_ago = HISTORY_DAYS - 2 - int((i + rng.uniform(0.1, 0.9)) * (HISTORY_DAYS - 4) / count)
            amount = round(base * rng.uniform(0.75, 1.25) * 10) * 100_000
            if kind == GOOD:
                delay = rng.choice([-2, -1, 0, 0, 0, 1, 2, 3])
            else:
                delay = max(5, round(rng.gauss(CHRONIC_DELAY[name], 5)))
            rows.append((name, term, days_ago, amount, delay))
    for name, term, items in BIG_DEBTORS:
        for days_ago, amount_m, delay in items:
            rows.append((name, term, days_ago, amount_m * M, delay))

    rows.sort(key=lambda r: -r[2])           # по дате отгрузки
    out = []
    for n, (name, term, days_ago, amount, delay) in enumerate(rows, start=1):
        ship = today - timedelta(days=days_ago)
        due = ship + timedelta(days=term)
        paid = due + timedelta(days=delay) if delay is not None else None
        if paid is not None and paid >= today:
            paid = None                       # оплата ещё не наступила
        if paid is not None:
            status = "Оплачен с опозданием" if paid > due else "Оплачен"
        else:
            status = "Просрочен" if due < today else "Не оплачен"
        out.append({"Номер": f"SRF-{n:04d}", "Клиент": name, "Дата отгрузки": ship, "Сумма": amount,
                    "Отсрочка, дней": term, "Срок оплаты": due, "Дата оплаты": paid, "Статус": status})
    return pd.DataFrame(out)


def make_expenses(today: date, rng: random.Random) -> pd.DataFrame:
    rows = []

    def add(d, cat, who, what, amount):
        rows.append({"Дата": d, "Категория": cat, "Контрагент": who, "Описание": what, "Сумма": int(amount)})

    start = today - timedelta(days=HISTORY_DAYS)
    end = today + timedelta(days=7 * config.FORECAST_WEEKS)
    d = start
    while d <= end:
        month = d.strftime("%m.%Y")
        if d.day == 5:
            add(d, config.CAT_RENT, "Sergeli Logistika Markazi", f"Аренда склада за {month}", 36 * M)
            add(d, config.CAT_RENT, "Biznes Markaz Mirobod", f"Аренда офиса за {month}", 9 * M)
        if d.day == 10:
            add(d, config.CAT_SALARY, "Сотрудники (10 чел.)", f"Зарплата, расчёт за прошлый месяц ({month})", 50 * M)
        if d.day == 25:
            add(d, config.CAT_SALARY, "Сотрудники (10 чел.)", f"Зарплата, аванс за {month}", 46 * M)
        if d.day == 12:
            add(d, config.CAT_TAX, "Налоговый комитет", f"НДФЛ и социальный налог ({month})", 14 * M)
        if d.day == 20:
            add(d, config.CAT_TAX, "Налоговый комитет", f"НДС ({month})", 45 * M)
        if d.day == 15:
            add(d, config.CAT_UTILITIES, "Коммунальные службы", f"Электричество, вода, газ, интернет ({month})",
                round(7.5 * rng.uniform(0.9, 1.15), 1) * M)
        if d.day == 18:
            add(d, config.CAT_LOAN, "Лизинговая компания", f"Лизинг 2 фургонов ({month})", 21_500_000)
            add(d, config.CAT_LOAN, "Банк", f"Кредит на оборотные средства ({month})", 12 * M)
        if d.weekday() == 0:
            add(d, config.CAT_FUEL, "АЗС", "Топливо для доставки (неделя)", round(3.4 * rng.uniform(0.85, 1.15), 1) * M)
        d += timedelta(days=1)

    # регулярные платежи поставщикам: история и план
    for who, what, first, step, amount_m in SUPPLIERS:
        offset = first
        while offset - step > -HISTORY_DAYS:
            offset -= step
        while offset <= 7 * config.FORECAST_WEEKS:
            amount = amount_m * M if offset >= 0 else round(amount_m * rng.uniform(0.9, 1.1)) * M
            add(today + timedelta(days=offset), config.CAT_SUPPLIERS, who, what, amount)
            offset += step
    for offset, amount_m in IMPORT_PAYMENTS:
        add(today + timedelta(days=offset), config.CAT_SUPPLIERS, IMPORT_SUPPLIER[0], IMPORT_SUPPLIER[1], amount_m * M)

    df = pd.DataFrame(rows).sort_values("Дата", kind="stable").reset_index(drop=True)
    df["Статус"] = [config.STATUS_PAID if d < today else config.STATUS_PLANNED for d in df["Дата"]]
    df.insert(0, "ID", [f"E-{i:03d}" for i in range(1, len(df) + 1)])
    return df


def make_balance(today: date, total: int) -> pd.DataFrame:
    main = round(total * 0.70 / 100_000) * 100_000
    second = round(total * 0.22 / 100_000) * 100_000
    return pd.DataFrame([
        {"Счёт": "Расчётный счёт (основной банк)", "Тип": "банк", "Остаток": main, "Дата": today},
        {"Счёт": "Расчётный счёт (второй банк)", "Тип": "банк", "Остаток": second, "Дата": today},
        {"Счёт": "Касса", "Тип": "касса", "Остаток": total - main - second, "Дата": today},
    ])


def generate(today: date | None = None, path=None, verbose: bool = True):
    today = today or date.today()
    path = path or config.DATA_FILE
    rng = random.Random(SEED)
    invoices = make_invoices(today, rng)
    expenses = make_expenses(today, rng)

    # подбираем остаток: при нулевом остатке смотрим самую глубокую яму и поднимаем её до -TARGET_DEFICIT
    zero = finance.prepare_data(invoices, expenses, make_balance(today, 0))
    lowest = finance.build_forecast(zero, "realistic")["closing_balance"].min()
    total = int(round((-TARGET_DEFICIT - lowest) / 100_000)) * 100_000
    balance = make_balance(today, total)

    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, df in (("invoices", invoices), ("expenses", expenses), ("balance", balance)):
            df.to_excel(writer, sheet_name=name, index=False)
            ws = writer.sheets[name]
            ws.freeze_panes = "A2"
            for idx, col in enumerate(df.columns, start=1):
                letter = ws.cell(row=1, column=idx).column_letter
                width = max(len(str(col)), int(df[col].astype(str).str.len().max())) + 3
                ws.column_dimensions[letter].width = min(width, 55)
                fmt = "#,##0" if col in ("Сумма", "Остаток") else "DD.MM.YYYY" if "ата" in col or col == "Срок оплаты" else None
                if fmt:
                    for row in range(2, len(df) + 2):
                        ws.cell(row=row, column=idx).number_format = fmt

    # проверка: разрыв должен быть только на 5-6 неделе
    data = finance.load_data(path)
    gaps = finance.find_cash_gaps(finance.build_forecast(data, "realistic"))
    ok = (gaps["has_gap"] and set(gaps["gap_weeks"]) <= GAP_WEEKS
          and gaps["first_problem_week"] in GAP_WEEKS and total > 0)
    if verbose:
        print(f"Файл: {path}")
        print(f"Счетов: {len(invoices)}, клиентов: {invoices['Клиент'].nunique()}, строк расходов: {len(expenses)}")
        print(f"Остаток денег: {total:,.0f} UZS".replace(",", " "))
        print(f"Недели разрыва: {gaps['gap_weeks']}, дефицит: " + f"{gaps['max_deficit']:,.0f} UZS".replace(",", " "))
        print("OK: разрыв на 5-6 неделе" if ok else "ВНИМАНИЕ: разрыв не там, где нужно — поправьте параметры генератора")
    return ok


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    generate()
