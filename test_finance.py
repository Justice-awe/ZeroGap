"""Проверка расчётов на демо-данных.  Запуск:  python test_finance.py"""
import json
import sys

import config
import data_gen
import finance

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def mln(x) -> str:
    return f"{x / 1e6:,.1f}".replace(",", " ")


def title(text: str):
    print("\n" + "=" * 78 + f"\n{text}\n" + "=" * 78)


def print_forecast(fc):
    print(f"{'нед':>3} {'период':<13} {'начало':>9} {'приход':>9} {'расход':>9} {'конец':>9}  статус")
    for r in fc.itertuples():
        period = f"{r.week_start:%d.%m}-{r.week_end:%d.%m}"
        print(f"{r.week:>3} {period:<13} {mln(r.opening_balance):>9} {mln(r.inflow_total):>9} "
              f"{mln(r.outflow_total):>9} {mln(r.closing_balance):>9}  {r.status}")


checks = []


def check(name: str, ok: bool):
    checks.append(ok)
    print(("[OK]   " if ok else "[FAIL] ") + name)


if not config.DATA_FILE.exists() or "--regen" in sys.argv:
    data_gen.generate(verbose=False)
data = finance.load_data()

title(f"{config.COMPANY_NAME} — данные на {data['today']:%d.%m.%Y} (суммы в млн UZS)")
inv = data["invoices"]
print(f"Счетов: {len(inv)}, клиентов: {inv['client'].nunique()}, "
      f"неоплаченных: {int(inv['paid_date'].isna().sum())}")
print(f"Остаток денег: {mln(finance.cash_balance(data))}   Минимальный запас: {mln(config.MIN_CASH_RESERVE)}")
ns = finance.new_sales_forecast(data, "realistic")
print(f"Допущение о будущих продажах: {mln(ns['weekly_sales'])} в неделю, деньги приходят через {ns['lag_days']} дн.")

real = finance.build_forecast(data, "realistic")
contract = finance.build_forecast(data, "contract")

title("ПРОГНОЗ НА 13 НЕДЕЛЬ — реалистичный сценарий")
print_forecast(real)
title("ПРОГНОЗ НА 13 НЕДЕЛЬ — по договору")
print_forecast(contract)

title("КАССОВЫЙ РАЗРЫВ (реалистичный сценарий)")
gaps = finance.find_cash_gaps(real, data)
print(f"Недели с разрывом (остаток < 0): {gaps['gap_weeks']}")
print(f"Недели «опасно» (остаток < запаса): {gaps['danger_weeks']}")
print(f"Первая проблемная неделя: {gaps['first_problem_week']}")
print(f"Максимальный дефицит: {mln(gaps['max_deficit'])} (неделя {gaps['min_balance_week']})")
c = gaps["causes"]
if c:
    print(f"\nПочему неделя {c['week']} ({c['week_start']:%d.%m}-{c['week_end']:%d.%m}): "
          f"приход {mln(c['inflow_total'])}, расход {mln(c['outflow_total'])}")
    print("Крупнейшие платежи недели:")
    for p in c["top_payments"]:
        print(f"  {p['date']:%d.%m}  {mln(p['amount']):>7}  {p['category']}: {p['counterparty']} — {p['description']}")
    print(f"Просроченные долги, которые придут позже этой недели: {mln(c['late_receivables_total'])}")
    for r in c["late_receivables"]:
        print(f"  {r['number']}  {r['client']:<24} {mln(r['amount']):>7}  просрочка {r['days_overdue']} дн., ждём на неделе {r['week']}")

title("ВОЗРАСТНОЙ АНАЛИЗ ДЕБИТОРКИ (дни просрочки)")
aging = finance.aging_report(data)
cols = list(aging.columns)
print(f"{'клиент':<26}" + "".join(f"{c:>14}" for c in cols))
for client, row in aging.iterrows():
    print(f"{client:<26}" + "".join(f"{mln(row[c]):>14}" for c in cols))
print(f"{'ИТОГО':<26}" + "".join(f"{mln(aging[c].sum()):>14}" for c in cols))

title("ТОП-5 ДОЛЖНИКОВ (приоритет = сумма × дни просрочки × вероятность задержки)")
top = finance.top_debtors(data, 5)
print(f"{'#':<3}{'клиент':<26}{'долг':>9}{'счетов':>8}{'дней':>7}{'вероятн.':>10}{'приоритет':>11}")
for i, r in enumerate(top.itertuples(), start=1):
    print(f"{i:<3}{r.client:<26}{mln(r.overdue_amount):>9}{r.invoices_count:>8}{r.avg_days_overdue:>7.0f}"
          f"{r.late_probability:>10.0%}{r.priority:>11,.0f}")

title("СЦЕНАРИИ «ЧТО ЕСЛИ» (до -> после)")


def show(name, after):
    cmp = finance.compare_forecasts(real, after)
    print(f"{name}\n    минимальный остаток: {mln(cmp['min_balance_before'])} -> {mln(cmp['min_balance_after'])}"
          f" | недели разрыва: {cmp['gap_weeks_before']} -> {cmp['gap_weeks_after']}"
          f" | опасные: {cmp['danger_weeks_before']} -> {cmp['danger_weeks_after']}")
    return cmp


top3 = finance.scenario_collect_top_debtors(data, 3)
cmp_top3 = show(f"(б) Собрали долги топ-3 ({', '.join(top['client'].head(3))}) за неделю", top3)
first = top["client"].iloc[0]
cmp_a = show(f"(а) {first} платит ещё на 14 дней позже", finance.scenario_client_pays_later(data, first, 14))
pay_id = finance.default_payment_to_delay(data)
cmp_c = show(f"(в) Отложили платёж поставщику {pay_id} на 14 дней", finance.scenario_delay_supplier_payment(data, 14))
cmp_d = show("(г) Закупка меньше на 15%", finance.scenario_reduce_purchases(data, 15))

title("ПРОГНОЗ ПОСЛЕ СЦЕНАРИЯ «СОБРАЛИ ДОЛГИ ТОП-3»")
print_forecast(top3)

title("МЕТРИКИ")
m = finance.metrics(data)
print(f"Общая дебиторка:      {mln(m['total_receivables'])}")
print(f"Из неё просрочено:    {mln(m['overdue_receivables'])} ({m['overdue_share']:.0%})")
print(f"DSO:                  {m['dso_days']:.0f} дней (фактически клиенты платят в среднем за {m['avg_days_to_pay']:.0f} дн.)")
print(f"Runway:               {m['runway_weeks']:.1f} нед. (если поступления остановятся)")
print(f"Недель до разрыва:    {m['weeks_until_gap']}")

summary = finance.build_summary(data)
text = json.dumps(summary, ensure_ascii=False)
print(f"\nbuild_summary(): {len(summary)} разделов, {len(text)} символов JSON: {', '.join(summary)}")

title("ПРОВЕРКИ")
check("В реалистичном сценарии есть кассовый разрыв", gaps["has_gap"])
check("Разрыв только на 5-6 неделе", bool(gaps["gap_weeks"]) and set(gaps["gap_weeks"]) <= {5, 6})
check("Первая проблемная неделя — 5 или 6", gaps["first_problem_week"] in (5, 6))
check("По договору разрыва нет", not finance.find_cash_gaps(contract)["has_gap"])
check("Сценарий «собрали долги топ-3» закрывает разрыв", cmp_top3["gap_closed"])
check("После сбора топ-3 нет и «опасных» недель", not cmp_top3["danger_weeks_after"])
check("Сценарии (а)(в)(г) меняют прогноз", all(
    x["min_balance_after"] != x["min_balance_before"] for x in (cmp_a, cmp_c, cmp_d)))
check("Возрастной анализ сходится с общей дебиторкой", abs(aging["итого"].sum() - m["total_receivables"]) < 1)
check("Остаток на конец 13-й недели сходится с суммой потоков", abs(
    real["closing_balance"].iloc[-1] - (finance.cash_balance(data) + real["net"].sum())) < 1)
check("build_summary() превращается в JSON", len(text) > 100)
print(f"\nИтог: {sum(checks)} из {len(checks)} проверок пройдено")
sys.exit(0 if all(checks) else 1)
