"""Проверка ИИ-слоя (офлайн): все тона, оба языка сообщений, оба языка интерфейса, вопросы чата, нестандартные данные."""
from __future__ import annotations

import os
import re
import sys

os.environ["ZEROGAP_FAST"] = "1"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import ai
import config
import finance
import i18n

CYR = re.compile("[А-Яа-яЁё]")
fails = []


def check(ok: bool, name: str) -> None:
    print(("[OK]   " if ok else "[FAIL] ") + name)
    if not ok:
        fails.append(name)


def bad_text(t: str) -> bool:
    return (not t) or "{" in t or "}" in t or "None" in t or "nan" in t.lower().split()


def run_all(data: dict, label: str, ui: str, verbose: bool = False) -> None:
    i18n.set_lang(ui)
    print(f"\n=== {label} [интерфейс: {ui}] ===")
    summary = finance.build_summary(data)
    top = finance.top_debtors(data)
    ok = True
    for client in top["client"].tolist() or []:
        for tone in ai.TONE_KEYS:
            for lang in ai.LANGS:
                t = ai.build_reminder(data, client, tone, lang)
                if bad_text(t) or client not in t or t == ai.fail_text():
                    ok = False
                    print("  плохой текст:", client, tone, lang, repr(t[:80]))
                if lang == "uz" and CYR.search(t.replace(client, "")):          # узбекское сообщение — без кириллицы
                    ok = False
                    print("  кириллица в узбекском сообщении:", client, tone)
                if verbose and client == top["client"].iloc[0]:
                    print(f"--- {tone}/{lang} ---\n{t}\n")
    check(ok, "напоминания: клиенты × 3 тона × 2 языка без пустот и подстановок")
    e, e2 = ai.explain_gap(summary), ai.explain_gap(summary, "contract")
    good = not bad_text(e) and e != ai.fail_text() and not bad_text(e2)
    if ui == "uz":
        good = good and not CYR.search(e) and not CYR.search(e2)
    check(good, "объяснение разрыва (оба сценария)" + (", без кириллицы" if ui == "uz" else ""))
    if verbose:
        print("Объяснение:", e, "\n")
    if ui == "uz":
        qs = ai.examples() + ["Qancha pul zaxirasi bor?", "Ish haqini kechiktirsam-chi?", "Yetkazib beruvchilar bilan nima qilamiz, xaridni 20% kamaytirsak?",
                              "Ijarani 3 hafta kechiktirsam nima bo'ladi?", "Nega 99-haftada pul yetishmaydi?", "Qaysi mijoz qarzdor?",
                              "Uzilish qancha?", "hazil ayt", "", "   "]
    else:
        qs = ai.examples() + ["Сколько денег хватит?", "А если задержу зарплату?", "Что с поставщиками, закупку на 20%?",
                              "Что будет, если задержу аренду на 3 недели?", "Почему на 99 неделе не хватает денег?",
                              "Как у нас с запасом?", "Какой разрыв?", "расскажи анекдот", "", "   "]
    for q in qs:
        a = ai.answer(q, data, summary)
        good = bool(a.text) and not bad_text(a.text) and a.text != ai.fail_text()
        if ui == "uz":
            good = good and not CYR.search(CYR.sub("", "") + re.sub(r"[«»]", "", a.text).replace(top["client"].iloc[0] if len(top) else "", ""))
        if q.strip() == "" or q in ("расскажи анекдот", "hazil ayt"):
            good = a.text == ai.unknown_text() and not a.understood
        check(good, f"чат: «{q.strip()[:45]}»")
        if verbose and q:
            print(f"  > {q}\n{a.text}\n")


data = finance.load_data()
for ui in ("ru", "uz"):
    run_all(data, "демо-данные", ui, verbose="-v" in sys.argv and ui == sys.argv[-1])

# --- нестандартные данные ---
rich = {k: (v.copy() if hasattr(v, "copy") else v) for k, v in data.items()}
rich["balance"]["amount"] = rich["balance"]["amount"] * 20          # денег с запасом: разрыва нет
nodebt = {k: (v.copy() if hasattr(v, "copy") else v) for k, v in data.items()}
nodebt["invoices"]["paid_date"] = nodebt["invoices"]["paid_date"].fillna(nodebt["invoices"]["ship_date"])
norent = {k: (v.copy() if hasattr(v, "copy") else v) for k, v in data.items()}
norent["expenses"] = norent["expenses"][~norent["expenses"]["category"].isin([config.CAT_RENT, config.CAT_SUPPLIERS])]
for ui in ("ru", "uz"):
    run_all(rich, "денег много (разрыва нет)", ui)
    run_all(nodebt, "все счета оплачены (должников нет)", ui)
    run_all(norent, "нет аренды и поставщиков", ui)

print("\nИтог:", "всё в порядке" if not fails else f"ошибок: {len(fails)}")
sys.exit(1 if fails else 0)
