"""Все финансовые расчёты. Чистые функции, без ИИ и без интерфейса.

Основной объект — словарь data:
    data["invoices"]  — счета клиентам (DataFrame)
    data["expenses"]  — расходы: прошлые и запланированные (DataFrame)
    data["balance"]   — остатки денег по счетам (DataFrame)
    data["today"]     — дата, на которую считаем (дата остатков)
"""
from __future__ import annotations

import pandas as pd

import config
from i18n import T

# Названия колонок в Excel -> внутренние названия
INVOICE_COLS = {
    "Номер": "number", "Клиент": "client", "Дата отгрузки": "ship_date",
    "Сумма": "amount", "Отсрочка, дней": "term_days", "Срок оплаты": "due_date",
    "Дата оплаты": "paid_date", "Статус": "status",
}
EXPENSE_COLS = {
    "ID": "id", "Дата": "date", "Категория": "category", "Контрагент": "counterparty",
    "Описание": "description", "Сумма": "amount", "Статус": "status",
}
BALANCE_COLS = {"Счёт": "account", "Тип": "type", "Остаток": "amount", "Дата": "date"}

AGING_BUCKETS = ["0-7", "8-30", "31-60", "60+"]
NOT_DUE = "не просрочено"

STATUS_OK, STATUS_DANGER, STATUS_GAP = "ок", "опасно", "разрыв"


# ---------------------------------------------------------------- загрузка

def prepare_data(invoices: pd.DataFrame, expenses: pd.DataFrame, balance: pd.DataFrame) -> dict:
    """Приводит таблицы из Excel к внутреннему виду."""
    inv = invoices.rename(columns=INVOICE_COLS).copy()
    exp = expenses.rename(columns=EXPENSE_COLS).copy()
    bal = balance.rename(columns=BALANCE_COLS).copy()
    for col in ("ship_date", "due_date", "paid_date"):
        inv[col] = pd.to_datetime(inv[col], errors="coerce").dt.normalize()
    exp["date"] = pd.to_datetime(exp["date"], errors="coerce").dt.normalize()
    bal["date"] = pd.to_datetime(bal["date"], errors="coerce").dt.normalize()
    inv["amount"] = inv["amount"].astype(float)
    exp["amount"] = exp["amount"].astype(float)
    bal["amount"] = bal["amount"].astype(float)
    exp.loc[~exp["category"].isin(config.EXPENSE_CATEGORIES), "category"] = config.CAT_OTHER
    return {"invoices": inv, "expenses": exp, "balance": bal, "today": bal["date"].max()}


def _canon(df: pd.DataFrame, names) -> pd.DataFrame:
    """Лишние пробелы и регистр в заголовках не мешают: «  сумма » -> «Сумма»."""
    low = {n.lower(): n for n in names}
    df = df.copy()
    df.columns = [low.get(str(c).strip().lower(), str(c).strip()) for c in df.columns]
    return df


def _clean_numbers(df: pd.DataFrame, sheet: str, cols) -> None:
    """Суммы «1 500 000» или «1500000,50» (текстом) превращаем в числа; не число -> понятная ошибка."""
    for c in cols:
        if c not in df.columns:
            continue
        raw = df[c]
        num = pd.to_numeric(raw.astype(str).str.replace(r"[\s\u00a0]", "", regex=True).str.replace(",", ".", regex=False),
                            errors="coerce") if raw.dtype == object else pd.to_numeric(raw, errors="coerce")
        if (num.isna() & raw.notna()).any():
            raise ValueError(T("На листе «{sheet}» в столбце «{col}» есть не числа (например, текст). Нужны только числа.", sheet=sheet, col=c))
        df[c] = num


def _check_dates(df: pd.DataFrame, sheet: str, cols) -> None:
    for c in cols:
        if c in df.columns:
            parsed = pd.to_datetime(df[c], errors="coerce", dayfirst=True)
            if parsed.isna().any():
                raise ValueError(T("На листе «{sheet}» в столбце «{col}» есть значения, которые не похожи на даты. "
                                   "Запишите даты как 25.12.2026.", sheet=sheet, col=c))
            df[c] = parsed


def complete_tables(invoices: pd.DataFrame, expenses: pd.DataFrame, balance: pd.DataFrame):
    """Принимает таблицы владельца: чистит, добавляет необязательные столбцы, проверяет обязательные.

    Обязательно — invoices: Клиент, Дата отгрузки, Сумма, Дата оплаты (пусто = не оплачен), «Отсрочка, дней» или «Срок оплаты»;
    expenses: Дата, Категория, Сумма; balance: Остаток, Дата. Остальное (номера, ID, статусы, описания) допишем сами.
    Бросает ValueError с понятным текстом.
    """
    inv = _canon(invoices, INVOICE_COLS)
    exp = _canon(expenses, EXPENSE_COLS)
    bal = _canon(balance, BALANCE_COLS)
    inv, exp, bal = (t.dropna(how="all").copy() for t in (inv, exp, bal))
    for t in (inv, exp, bal):                              # пустые строки из пробелов = пусто
        for c in t.columns:
            if t[c].dtype == object:
                t[c] = t[c].map(lambda v: None if isinstance(v, str) and not v.strip() else (v.strip() if isinstance(v, str) else v))

    def need(df, sheet, cols):
        missing = [c for c in cols if c not in df.columns]
        if missing:
            raise ValueError(T("На листе «{sheet}» не хватает столбцов: {cols}.", sheet=sheet, cols=", ".join(missing)))
        for c in cols:
            if c != "Дата оплаты" and df[c].isna().any():
                raise ValueError(T("На листе «{sheet}» в столбце «{col}» есть пустые ячейки — заполните их или удалите строки.", sheet=sheet, col=c))

    need(inv, "invoices", ["Клиент", "Дата отгрузки", "Сумма", "Дата оплаты"])
    need(exp, "expenses", ["Дата", "Категория", "Сумма"])
    need(bal, "balance", ["Остаток", "Дата"])
    if "Срок оплаты" not in inv.columns and "Отсрочка, дней" not in inv.columns:
        raise ValueError(T("На листе «invoices» нужен столбец «Отсрочка, дней» или «Срок оплаты»."))
    _clean_numbers(inv, "invoices", ["Сумма", "Отсрочка, дней"])
    _clean_numbers(exp, "expenses", ["Сумма"])
    _clean_numbers(bal, "balance", ["Остаток"])
    _check_dates(inv, "invoices", ["Дата отгрузки", "Срок оплаты"])
    _check_dates(exp, "expenses", ["Дата"])
    _check_dates(bal, "balance", ["Дата"])
    if "Дата оплаты" in inv.columns:                       # непонятное в «Дата оплаты» (например, «нет») = не оплачен
        inv["Дата оплаты"] = pd.to_datetime(inv["Дата оплаты"], errors="coerce", dayfirst=True)
    inv["Клиент"] = inv["Клиент"].astype(str)

    if "Срок оплаты" not in inv.columns:
        inv["Срок оплаты"] = inv["Дата отгрузки"] + pd.to_timedelta(inv["Отсрочка, дней"].fillna(0), unit="D")
    if "Отсрочка, дней" not in inv.columns:
        inv["Отсрочка, дней"] = (inv["Срок оплаты"] - inv["Дата отгрузки"]).dt.days
    inv["Отсрочка, дней"] = inv["Отсрочка, дней"].fillna(0)
    if "Номер" not in inv.columns:
        inv["Номер"] = [f"INV-{i:04d}" for i in range(1, len(inv) + 1)]
    if "Статус" not in inv.columns:
        inv["Статус"] = ""
    for col in ("Контрагент", "Описание"):
        if col not in exp.columns:
            exp[col] = ""
        exp[col] = exp[col].fillna("").astype(str)
    if "ID" not in exp.columns:
        exp["ID"] = None
    ids, used, n = [], set(), 0
    for v in exp["ID"]:
        key = None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip()
        if not key or key in used:                      # пусто или повтор -> новый свободный ID
            while True:
                n += 1
                key = f"E-{n:03d}"
                if key not in used and key not in set(map(str, exp["ID"])):
                    break
        used.add(key)
        ids.append(key)
    exp["ID"] = ids
    cats = {c.lower(): c for c in config.EXPENSE_CATEGORIES}
    try:                                                   # узбекские названия категорий тоже понимаем
        from i18n_uz import UZ
        cats.update({UZ[c].lower(): c for c in config.EXPENSE_CATEGORIES if c in UZ})
    except Exception:
        pass
    exp["Категория"] = exp["Категория"].astype(str).map(lambda v: cats.get(v.strip().lower(), v.strip()))
    today = bal["Дата"].max()

    def status(raw, date):                                 # «Оплачено», «план», пусто... -> два наших значения
        t = str(raw).strip().lower() if pd.notna(raw) else ""
        if t.startswith("план") or "предст" in t or t.startswith(("rejalash", "reja")):
            return config.STATUS_PLANNED
        if t.startswith("оплач") or t.startswith("paid") or t.startswith(("to'lan", "to‘lan", "to’lan")):
            return config.STATUS_PAID
        return config.STATUS_PLANNED if date >= today else config.STATUS_PAID

    exp["Статус"] = [status(r, d) for r, d in zip(exp["Статус"] if "Статус" in exp.columns else [None] * len(exp), exp["Дата"])]
    for col, default in (("Счёт", "Счёт"), ("Тип", "")):
        if col not in bal.columns:
            bal[col] = default
    return inv.reset_index(drop=True), exp.reset_index(drop=True), bal.reset_index(drop=True)


def load_data(path=None) -> dict:
    """Читает Excel с листами invoices / expenses / balance."""
    sheets = pd.read_excel(path or config.DATA_FILE, sheet_name=None)
    return prepare_data(*complete_tables(sheets["invoices"], sheets["expenses"], sheets["balance"]))


def suggest_reserve(data: dict, weeks_of_costs: int = 2) -> float:
    """Разумный минимальный запас для чужой компании: платежи за 2 недели (в среднем), округлённо до миллиона."""
    exp = data["expenses"]
    planned = exp[exp["status"] == config.STATUS_PLANNED]
    weekly = float(planned["amount"].sum()) / max(config.FORECAST_WEEKS, 1)
    return float(max(1_000_000, round(weekly * weeks_of_costs / 1_000_000) * 1_000_000))


def _copy(data: dict) -> dict:
    return {k: (v.copy() if isinstance(v, pd.DataFrame) else v) for k, v in data.items()}


def cash_balance(data: dict) -> float:
    return float(data["balance"]["amount"].sum())


# ---------------------------------------------------------------- клиенты

def client_stats(data: dict) -> pd.DataFrame:
    """История оплат по каждому клиенту: средняя задержка и вероятность задержки."""
    inv, today = data["invoices"], data["today"]
    rows = []
    for client, g in inv.groupby("client"):
        paid = g[g["paid_date"].notna()]
        open_overdue = g[g["paid_date"].isna() & (g["due_date"] < today)]
        delays = (paid["paid_date"] - paid["due_date"]).dt.days.clip(lower=0)
        late_paid = int((delays > config.LATE_GRACE_DAYS).sum())
        matured = len(paid) + len(open_overdue)          # счета, срок по которым уже наступал
        if matured:
            prob = (late_paid + len(open_overdue)) / matured
        else:
            prob = config.DEFAULT_LATE_PROBABILITY
        rows.append({
            "client": client,
            "invoices_total": len(g),
            "paid_count": len(paid),
            "avg_delay_days": float(delays.mean()) if len(paid) else None,
            "avg_days_to_pay": float((paid["paid_date"] - paid["ship_date"]).dt.days.mean()) if len(paid) else None,
            "late_probability": max(prob, config.MIN_LATE_PROBABILITY),
        })
    stats = pd.DataFrame(rows).set_index("client")
    # нет истории оплат -> берём среднюю задержку по всем клиентам
    overall = stats["avg_delay_days"].mean()
    stats["avg_delay_days"] = stats["avg_delay_days"].fillna(overall if pd.notna(overall) else 0.0)
    return stats


def open_invoices(data: dict) -> pd.DataFrame:
    """Неоплаченные счета + сколько дней просрочены."""
    inv, today = data["invoices"], data["today"]
    o = inv[inv["paid_date"].isna()].copy()
    o["days_overdue"] = (today - o["due_date"]).dt.days.clip(lower=0)
    return o


# ---------------------------------------------------------------- поступления

def expected_receipts(data: dict, scenario: str = "realistic", *,
                      extra_delay_by_client: dict | None = None,
                      collect_numbers=None, collect_within_days: int = 7) -> pd.DataFrame:
    """Когда ждём деньги по каждому неоплаченному счёту.

    scenario="contract"  — по договору: в срок оплаты (просроченные — на этой неделе).
    scenario="realistic" — срок + обычная задержка этого клиента.
    extra_delay_by_client — «что если»: {клиент: ещё +N дней}.
    collect_numbers — «что если»: эти счета собрали за collect_within_days дней.
    """
    today = data["today"]
    o = open_invoices(data)
    if scenario == "contract":
        o["expected_date"] = o["due_date"].where(o["due_date"] >= today, today)
    elif scenario == "realistic":
        n = o["client"].map(client_stats(data)["avg_delay_days"]).round().astype(int)
        usual = o["due_date"] + pd.to_timedelta(n, unit="D")
        fallback = today + pd.to_timedelta(n.clip(lower=config.OVERDUE_MIN_WAIT_DAYS), unit="D")
        o["expected_date"] = usual.where(usual >= today, fallback)
    else:
        raise ValueError("scenario должен быть 'contract' или 'realistic'")

    for client, days in (extra_delay_by_client or {}).items():
        mask = o["client"] == client
        o.loc[mask, "expected_date"] = o.loc[mask, "expected_date"] + pd.Timedelta(days=int(days))
    if collect_numbers is not None:
        mask = o["number"].isin(list(collect_numbers))
        o.loc[mask, "expected_date"] = today + pd.Timedelta(days=max(collect_within_days - 1, 0))

    o["week"] = _week_of(o["expected_date"], today)
    return o.sort_values("expected_date")


def new_sales_forecast(data: dict, scenario: str = "realistic", weeks: int | None = None) -> dict:
    """Оплаты по будущим продажам (которых ещё нет в счетах).

    Продажи в неделю = среднее за последние SALES_LOOKBACK_DAYS дней.
    Деньги приходят через среднюю отсрочку (+ среднюю задержку в реалистичном сценарии).
    """
    weeks = weeks or config.FORECAST_WEEKS
    inv, today = data["invoices"], data["today"]
    recent = inv[inv["ship_date"] > today - pd.Timedelta(days=config.SALES_LOOKBACK_DAYS)]
    result = {"weekly_sales": 0.0, "lag_days": 0, "by_week": {w: 0.0 for w in range(1, weeks + 1)}}
    if not config.INCLUDE_NEW_SALES or recent.empty:
        return result
    total = recent["amount"].sum()
    weekly = total / (config.SALES_LOOKBACK_DAYS / 7)
    lag = (recent["term_days"] * recent["amount"]).sum() / total
    if scenario == "realistic":
        delay = recent["client"].map(client_stats(data)["avg_delay_days"])
        lag += (delay * recent["amount"]).sum() / total
    lag = int(round(lag))
    for k in range(1, weeks + 1):
        pay_week = (7 * (k - 1) + 3 + lag) // 7 + 1      # отгрузка в середине недели k
        if pay_week <= weeks:
            result["by_week"][pay_week] += weekly
    result["weekly_sales"], result["lag_days"] = float(weekly), lag
    return result


# ---------------------------------------------------------------- платежи

def planned_payments(data: dict) -> pd.DataFrame:
    """Предстоящие платежи с номером недели прогноза."""
    exp, today = data["expenses"], data["today"]
    p = exp[exp["status"] == config.STATUS_PLANNED].copy()
    p["week"] = _week_of(p["date"], today)      # просроченные платежи попадают в неделю 1
    return p.sort_values("date")


def _week_of(dates: pd.Series, today) -> pd.Series:
    return ((dates - today).dt.days // 7 + 1).clip(lower=1)


# ---------------------------------------------------------------- прогноз

def build_forecast(data: dict, scenario: str = "realistic", weeks: int | None = None, **adjust) -> pd.DataFrame:
    """Прогноз денежного потока по неделям.

    Остаток на начало + поступления − платежи = остаток на конец недели.
    adjust — параметры expected_receipts для сценариев «что если».
    """
    weeks = weeks or config.FORECAST_WEEKS
    today = data["today"]
    rec = expected_receipts(data, scenario, **adjust)
    inflow_inv = rec.groupby("week")["amount"].sum()
    inflow_new = new_sales_forecast(data, scenario, weeks)["by_week"]
    pay = planned_payments(data)
    out = pay.groupby(["week", "category"])["amount"].sum()

    rows, balance = [], cash_balance(data)
    for w in range(1, weeks + 1):
        start = today + pd.Timedelta(days=7 * (w - 1))
        row = {"week": w, "week_start": start, "week_end": start + pd.Timedelta(days=6),
               "opening_balance": balance,
               "inflow_invoices": float(inflow_inv.get(w, 0.0)),
               "inflow_new_sales": float(inflow_new.get(w, 0.0))}
        row["inflow_total"] = row["inflow_invoices"] + row["inflow_new_sales"]
        for cat in config.EXPENSE_CATEGORIES:
            row[cat] = float(out.get((w, cat), 0.0))
        row["outflow_total"] = sum(row[c] for c in config.EXPENSE_CATEGORIES)
        row["net"] = row["inflow_total"] - row["outflow_total"]
        balance = balance + row["net"]
        row["closing_balance"] = balance
        row["status"] = (STATUS_GAP if balance < 0 else
                         STATUS_DANGER if balance < config.MIN_CASH_RESERVE else STATUS_OK)
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- кассовые разрывы

def find_cash_gaps(forecast: pd.DataFrame, data: dict | None = None, scenario: str = "realistic") -> dict:
    """Недели с разрывом (остаток < 0) и «опасные» (остаток < минимального запаса).

    Если передать data — добавит причины: крупные платежи первой проблемной недели
    и просроченные долги, которые по прогнозу придут слишком поздно.
    """
    gap = forecast[forecast["status"] == STATUS_GAP]
    danger = forecast[forecast["status"] == STATUS_DANGER]
    problem = forecast[forecast["status"] != STATUS_OK]
    worst = forecast.loc[forecast["closing_balance"].idxmin()]
    res = {
        "has_gap": not gap.empty,
        "gap_weeks": gap["week"].tolist(),
        "danger_weeks": danger["week"].tolist(),
        "first_problem_week": int(problem["week"].iloc[0]) if not problem.empty else None,
        "first_gap_week": int(gap["week"].iloc[0]) if not gap.empty else None,
        "min_balance": float(worst["closing_balance"]),
        "min_balance_week": int(worst["week"]),
        "max_deficit": float(max(0.0, -worst["closing_balance"])),
        "shortfall_to_reserve": float(max(0.0, config.MIN_CASH_RESERVE - worst["closing_balance"])),
        "min_cash_reserve": config.MIN_CASH_RESERVE,
        "causes": None,
    }
    week = res["first_gap_week"] or res["first_problem_week"]
    if data is not None and week is not None:
        row = forecast[forecast["week"] == week].iloc[0]
        pay = planned_payments(data)
        top = pay[pay["week"] == week].sort_values("amount", ascending=False).head(5)
        rec = expected_receipts(data, scenario)
        late = rec[(rec["days_overdue"] > 0) & (rec["week"] > week)].sort_values("amount", ascending=False)
        res["causes"] = {
            "week": int(week),
            "week_start": row["week_start"], "week_end": row["week_end"],
            "inflow_total": float(row["inflow_total"]),
            "outflow_total": float(row["outflow_total"]),
            "outflow_by_category": {c: float(row[c]) for c in config.EXPENSE_CATEGORIES if row[c] > 0},
            "top_payments": top[["id", "date", "category", "counterparty", "description", "amount"]].to_dict("records"),
            "late_receivables_total": float(late["amount"].sum()),
            "late_receivables": late[["number", "client", "amount", "days_overdue", "expected_date", "week"]]
                                .head(5).to_dict("records"),
        }
    return res


# ---------------------------------------------------------------- дебиторка

def aging_report(data: dict) -> pd.DataFrame:
    """Возрастной анализ дебиторки по клиентам (дни просрочки)."""
    o = open_invoices(data)
    d = o["days_overdue"]
    o["bucket"] = NOT_DUE
    o.loc[(d >= 1) & (d <= 7), "bucket"] = "0-7"
    o.loc[(d >= 8) & (d <= 30), "bucket"] = "8-30"
    o.loc[(d >= 31) & (d <= 60), "bucket"] = "31-60"
    o.loc[d > 60, "bucket"] = "60+"
    table = o.pivot_table(index="client", columns="bucket", values="amount", aggfunc="sum", fill_value=0.0)
    table = table.reindex(columns=[NOT_DUE] + AGING_BUCKETS, fill_value=0.0)
    table["просрочено"] = table[AGING_BUCKETS].sum(axis=1)
    table["итого"] = table[NOT_DUE] + table["просрочено"]
    return table.sort_values(["просрочено", "итого"], ascending=False)


def top_debtors(data: dict, n: int | None = None) -> pd.DataFrame:
    """Рейтинг должников: приоритет = сумма × дни просрочки × вероятность задержки.

    Приоритет считается в «млн сум × дни» (чтобы числа были читаемыми).
    """
    n = n or config.TOP_DEBTORS
    o = open_invoices(data)
    o = o[o["days_overdue"] > 0].copy()
    cols = ["client", "overdue_amount", "invoices_count", "max_days_overdue",
            "avg_days_overdue", "late_probability", "avg_delay_days", "priority"]
    if o.empty:
        return pd.DataFrame(columns=cols)
    o["weighted"] = o["amount"] * o["days_overdue"]
    g = o.groupby("client").agg(overdue_amount=("amount", "sum"), invoices_count=("number", "count"),
                                max_days_overdue=("days_overdue", "max"), weighted=("weighted", "sum"))
    g["avg_days_overdue"] = g["weighted"] / g["overdue_amount"]
    stats = client_stats(data)
    g["late_probability"] = stats["late_probability"].reindex(g.index)
    g["avg_delay_days"] = stats["avg_delay_days"].reindex(g.index)       # обычная задержка по истории оплат
    g["priority"] = g["weighted"] * g["late_probability"] / 1e6
    g = g.sort_values("priority", ascending=False).head(n).reset_index()
    return g[cols]


# ---------------------------------------------------------------- сценарии «что если»

def scenario_client_pays_later(data: dict, client: str, days: int, scenario: str = "realistic") -> pd.DataFrame:
    """(а) Клиент платит ещё на N дней позже."""
    return build_forecast(data, scenario, extra_delay_by_client={client: days})


def scenario_collect_top_debtors(data: dict, n: int = 3, within_days: int = 7,
                                 scenario: str = "realistic") -> pd.DataFrame:
    """(б) Собрали просроченные долги топ-N должников за within_days дней."""
    clients = top_debtors(data, n)["client"].tolist()
    o = open_invoices(data)
    numbers = o[(o["days_overdue"] > 0) & o["client"].isin(clients)]["number"].tolist()
    return build_forecast(data, scenario, collect_numbers=numbers, collect_within_days=within_days)


def scenario_delay_supplier_payment(data: dict, days: int, payment_ids=None, supplier: str | None = None,
                                    scenario: str = "realistic") -> pd.DataFrame:
    """(в) Отложили платёж поставщику на N дней.

    payment_ids — конкретные платежи (ID из листа expenses);
    supplier — все предстоящие платежи этого поставщика;
    ничего не указано — самый крупный платёж поставщику в первой проблемной неделе.
    """
    d = _copy(data)
    exp = d["expenses"]
    planned = (exp["status"] == config.STATUS_PLANNED) & (exp["category"] == config.CAT_SUPPLIERS)
    if payment_ids is not None:
        mask = exp["id"].isin(list(payment_ids))
    elif supplier is not None:
        mask = planned & (exp["counterparty"] == supplier)
    else:
        mask = exp["id"].isin([default_payment_to_delay(data, scenario)])
    exp.loc[mask, "date"] = exp.loc[mask, "date"] + pd.Timedelta(days=int(days))
    return build_forecast(d, scenario)


def default_payment_to_delay(data: dict, scenario: str = "realistic"):
    """ID самого крупного платежа поставщику в первой проблемной неделе (или вообще самого крупного)."""
    pay = planned_payments(data)
    pay = pay[pay["category"] == config.CAT_SUPPLIERS]
    if pay.empty:
        return None
    gaps = find_cash_gaps(build_forecast(data, scenario))
    week = gaps["first_gap_week"] or gaps["first_problem_week"]
    in_week = pay[pay["week"] == week] if week else pay.iloc[0:0]
    pool = in_week if not in_week.empty else pay
    return pool.sort_values("amount", ascending=False)["id"].iloc[0]


def scenario_reduce_purchases(data: dict, percent: float, from_week: int = 1,
                              scenario: str = "realistic") -> pd.DataFrame:
    """(г) Закупка меньше на N%: уменьшаем предстоящие платежи поставщикам начиная с недели from_week.

    Упрощение: продажи при этом считаем прежними.
    """
    d = _copy(data)
    exp, today = d["expenses"], d["today"]
    mask = ((exp["status"] == config.STATUS_PLANNED) & (exp["category"] == config.CAT_SUPPLIERS)
            & (_week_of(exp["date"], today) >= from_week))
    exp.loc[mask, "amount"] = exp.loc[mask, "amount"] * (1 - percent / 100.0)
    return build_forecast(d, scenario)


def supplier_payments(data: dict) -> pd.DataFrame:
    """Предстоящие платежи поставщикам (для выбора в «что если»)."""
    p = planned_payments(data)
    return p[p["category"] == config.CAT_SUPPLIERS]


def scenario_combined(data: dict, *, client: str | None = None, client_days: int = 0,
                      collect_top_n: int = 0, collect_clients=None, collect_within_days: int = 7,
                      payment_id=None, payment_days: int = 0,
                      purchase_cut_percent: float = 0.0, scenario: str = "realistic") -> pd.DataFrame:
    """Все четыре сценария «что если» разом (любые можно оставить нулевыми).

    client + client_days — клиент платит позже; collect_clients — собрали долги этих клиентов
    (или collect_top_n — долги топ-N должников);
    payment_id + payment_days — отложили платёж поставщику; purchase_cut_percent — закупка меньше на N%.
    """
    d = _copy(data)
    exp, today = d["expenses"], d["today"]
    if purchase_cut_percent:
        mask = ((exp["status"] == config.STATUS_PLANNED) & (exp["category"] == config.CAT_SUPPLIERS))
        exp.loc[mask, "amount"] = exp.loc[mask, "amount"] * (1 - purchase_cut_percent / 100.0)
    if payment_id is not None and payment_days:
        mask = exp["id"] == payment_id
        exp.loc[mask, "date"] = exp.loc[mask, "date"] + pd.Timedelta(days=int(payment_days))
    adjust = {}
    if client and client_days:
        adjust["extra_delay_by_client"] = {client: client_days}
    clients = list(collect_clients) if collect_clients else (
        top_debtors(data, collect_top_n)["client"].tolist() if collect_top_n else [])
    if clients:
        o = open_invoices(data)
        adjust["collect_numbers"] = o[(o["days_overdue"] > 0) & o["client"].isin(clients)]["number"].tolist()
        adjust["collect_within_days"] = collect_within_days
    return build_forecast(d, scenario, **adjust)


def compare_forecasts(before: pd.DataFrame, after: pd.DataFrame) -> dict:
    """Сравнение «до/после» для сценария."""
    gb, ga = find_cash_gaps(before), find_cash_gaps(after)
    return {
        "min_balance_before": gb["min_balance"], "min_balance_after": ga["min_balance"],
        "min_balance_week_before": gb["min_balance_week"], "min_balance_week_after": ga["min_balance_week"],
        "gap_weeks_before": gb["gap_weeks"], "gap_weeks_after": ga["gap_weeks"],
        "danger_weeks_before": gb["danger_weeks"], "danger_weeks_after": ga["danger_weeks"],
        "gap_closed": gb["has_gap"] and not ga["has_gap"],
        "final_balance_before": float(before["closing_balance"].iloc[-1]),
        "final_balance_after": float(after["closing_balance"].iloc[-1]),
    }


# ---------------------------------------------------------------- метрики

def metrics(data: dict, scenario: str = "realistic") -> dict:
    inv, today = data["invoices"], data["today"]
    o = open_invoices(data)
    total = float(o["amount"].sum())
    overdue = float(o.loc[o["days_overdue"] > 0, "amount"].sum())
    period = config.DSO_PERIOD_DAYS
    sales = float(inv.loc[inv["ship_date"] > today - pd.Timedelta(days=period), "amount"].sum())
    paid = inv[inv["paid_date"].notna()]
    fc = build_forecast(data, scenario)
    gaps = find_cash_gaps(fc)
    cash = cash_balance(data)
    weekly_out = float(fc["outflow_total"].mean())
    return {
        "cash_balance": cash,
        "total_receivables": total,
        "overdue_receivables": overdue,
        "overdue_share": overdue / total if total else 0.0,
        # DSO: за сколько дней в среднем дебиторка превращается в деньги
        "dso_days": total / sales * period if sales else None,
        "avg_days_to_pay": float((paid["paid_date"] - paid["ship_date"]).dt.days.mean()) if len(paid) else None,
        "avg_weekly_outflow": weekly_out,
        # runway: на сколько недель хватит денег, если поступления остановятся
        "runway_weeks": cash / weekly_out if weekly_out else None,
        # через сколько недель по прогнозу деньги закончатся (None — разрыва нет)
        "weeks_until_gap": gaps["first_gap_week"],
    }


# ---------------------------------------------------------------- индикатор риска и рейтинг рычагов

RISK_GREEN, RISK_YELLOW, RISK_RED = "green", "yellow", "red"


def risk_level(forecast: pd.DataFrame) -> dict:
    """Светофор: красный — есть разрыв, жёлтый — остаток ниже минимального запаса, зелёный — всё в порядке."""
    gaps = find_cash_gaps(forecast)
    if gaps["has_gap"]:
        level, week = RISK_RED, gaps["first_gap_week"]
    elif gaps["first_problem_week"]:
        level, week = RISK_YELLOW, gaps["first_problem_week"]
    else:
        level, week = RISK_GREEN, None
    return {"level": level, "week": week, "weeks": int(len(forecast)),
            "min_balance": gaps["min_balance"], "min_balance_week": gaps["min_balance_week"],
            "max_deficit": gaps["max_deficit"], "shortfall_to_reserve": gaps["shortfall_to_reserve"]}


def rank_levers(data: dict, scenario: str = "realistic", top_debtors_n: int = 3,
                delay_days: int = 14, cut_percent: float = 15) -> list:
    """Что поможет лучше всего: эффект каждого рычага на остаток в проблемной неделе, от сильного к слабому.

    Проблемная неделя — первый разрыв, а если его нет — первая «опасная», а если и её нет — самая низкая точка.
    effect — на сколько сумов вырастет остаток на конец этой недели.
    """
    before = build_forecast(data, scenario)
    gb = find_cash_gaps(before)
    week = gb["first_gap_week"] or gb["first_problem_week"] or gb["min_balance_week"]

    def at_week(fc: pd.DataFrame) -> float:
        return float(fc.loc[fc["week"] == week, "closing_balance"].iloc[0])

    base = at_week(before)
    options = []                                   # (ключ, название, пояснение, прогноз после)
    try:
        top = top_debtors(data, top_debtors_n)
        if not top.empty:
            options.append(("collect", f"Собрать долги топ-{len(top)} должников за неделю", ", ".join(top["client"]),
                            scenario_collect_top_debtors(data, top_debtors_n, scenario=scenario),
                            {"n": len(top), "clients": top["client"].tolist()}))
    except Exception:
        pass
    try:
        pay_id = default_payment_to_delay(data, scenario)
        if pay_id is not None:
            row = data["expenses"][data["expenses"]["id"] == pay_id].iloc[0]
            options.append(("delay", f"Отложить крупный платёж поставщику на {delay_days} дней",
                            f"{row['counterparty']}, " + f"{row['amount']:,.0f}".replace(",", " ") + " сум",
                            scenario_delay_supplier_payment(data, delay_days, scenario=scenario),
                            {"days": delay_days, "supplier": str(row["counterparty"]), "amount": float(row["amount"])}))
    except Exception:
        pass
    try:
        if not supplier_payments(data).empty:
            options.append(("cut", f"Сократить закупку на {cut_percent:g}%", "предстоящие платежи поставщикам",
                            scenario_reduce_purchases(data, cut_percent, scenario=scenario), {"percent": cut_percent}))
    except Exception:
        pass

    levers = []
    for key, name, detail, after, params in options:
        ga = find_cash_gaps(after)
        levers.append({"key": key, "name": name, "detail": detail, "params": params, "week": int(week),
                       "balance_before": base, "balance_after": at_week(after), "effect": at_week(after) - base,
                       "closes_gap": bool(gb["has_gap"] and not ga["has_gap"]),
                       "min_balance_after": ga["min_balance"]})
    return sorted(levers, key=lambda x: -x["effect"])


# ---------------------------------------------------------------- сводка для ИИ

def _clean(v):
    """Значения -> простые типы (для JSON)."""
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d")
    if v is None or isinstance(v, (str, bool)):
        return v
    if pd.isna(v):
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float):
        return int(round(v)) if abs(v) >= 1000 else round(v, 3)
    return v


def _weekly(fc: pd.DataFrame) -> list:
    cols = ["week", "week_start", "week_end", "opening_balance", "inflow_total",
            "outflow_total", "closing_balance", "status"]
    return fc[cols].to_dict("records")


def _scenario_block(name: str, params: dict, before: pd.DataFrame, after: pd.DataFrame) -> dict:
    return {"name": name, "params": params, **compare_forecasts(before, after)}


def build_summary(data: dict) -> dict:
    """Все ключевые цифры одним словарём (его потом отдадим ИИ для объяснений)."""
    real = build_forecast(data, "realistic")
    contract = build_forecast(data, "contract")
    gaps = find_cash_gaps(real, data, "realistic")
    aging = aging_report(data)
    top = top_debtors(data)
    top3 = top["client"].head(3).tolist()
    pay_id = default_payment_to_delay(data)
    pay_row = data["expenses"][data["expenses"]["id"] == pay_id]

    scenarios = [
        _scenario_block("Собрали долги топ-3 должников за неделю", {"clients": top3, "within_days": 7},
                        real, scenario_collect_top_debtors(data, 3)),
        _scenario_block("Отложили крупный платёж поставщику на 14 дней",
                        {"payment_id": pay_id, "days": 14,
                         "supplier": pay_row["counterparty"].iloc[0] if len(pay_row) else None,
                         "amount": pay_row["amount"].iloc[0] if len(pay_row) else None},
                        real, scenario_delay_supplier_payment(data, 14)),
        _scenario_block("Закупка меньше на 15%", {"percent": 15}, real, scenario_reduce_purchases(data, 15)),
    ]
    if top3:
        scenarios.append(_scenario_block(f"{top3[0]} платит ещё на 14 дней позже",
                                         {"client": top3[0], "days": 14},
                                         real, scenario_client_pays_later(data, top3[0], 14)))
    summary = {
        "company": config.COMPANY_NAME,
        "currency": config.CURRENCY,
        "as_of": data["today"],
        "forecast_weeks": config.FORECAST_WEEKS,
        "min_cash_reserve": config.MIN_CASH_RESERVE,
        "metrics": metrics(data),
        "cash_gap": gaps,
        "forecast_realistic": _weekly(real),
        "forecast_contract": _weekly(contract),
        "contract_scenario_gap": find_cash_gaps(contract),
        "new_sales_assumption": {k: v for k, v in new_sales_forecast(data, "realistic").items() if k != "by_week"},
        "aging_totals": aging[[NOT_DUE] + AGING_BUCKETS + ["просрочено", "итого"]].sum().to_dict(),
        "aging_by_client": aging.reset_index().to_dict("records"),
        "top_debtors": top.to_dict("records"),
        "what_if": scenarios,
    }
    return _clean(summary)
