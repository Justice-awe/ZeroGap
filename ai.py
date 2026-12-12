"""ИИ-слой ZeroGap — ДЕМО-РЕЖИМ, полностью офлайн.

Никаких обращений к API и никаких ключей: тексты собираются из шаблонов, в которые
подставляются цифры из finance.build_summary() и данные клиентов.

Как позже подключить настоящий ИИ: заменить тело ОДНОЙ функции `_complete()` ниже.
Она получает название задачи и словарь с уже посчитанными фактами и возвращает текст.
Всё остальное (интерфейс, спиннер, потоковый вывод) останется как есть.
"""
from __future__ import annotations

import os
import random
import re
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Iterator, Optional

import pandas as pd

import config
import finance
from i18n import T, lang as ui_lang, plural as ui_plural, short_date

DEMO_MODE = True
FAST = os.environ.get("ZEROGAP_FAST") == "1"       # для автотестов: без пауз

LANGS = {"ru": "Русский", "uz": "O'zbekcha"}
TONE_KEYS = ("polite", "firm", "final")


def tones() -> dict:
    return {"polite": T("Вежливое"), "firm": T("Настойчивое"), "final": T("Последнее предупреждение")}


def examples() -> list:
    return [T("Почему на 6 неделе не хватает денег?"), T("Кому звонить первым?"),
            T("Что будет, если задержу аренду?"), T("Как закрыть разрыв?")]


def unknown_text() -> str:
    return T("Я пока отвечаю на вопросы о разрыве, должниках и платежах. Попробуйте один из примеров ниже.")


def fail_text() -> str:
    return T("Не получилось подготовить ответ по этим данным. Проверьте файл или создайте демо-данные заново.")


# ---------------------------------------------------------------- «единственная точка» для настоящего ИИ

def _complete(task: str, ctx: dict) -> str:
    """Сюда в будущем ставится вызов API. Сейчас — шаблоны.

    task: "reminder" | "explain_gap" | "chat";  ctx — факты для текста.
    """
    return _TEMPLATES[task](ctx)


# ---------------------------------------------------------------- оформление «как у живого ИИ»

def think(low: float = 1.0, high: float = 1.8) -> None:
    """Пауза «ИИ думает» (1–2 секунды)."""
    if not FAST:
        time.sleep(random.uniform(low, high))


def stream_text(text: str, plain: bool = False) -> Iterator[str]:
    """Отдаёт текст кусочками — для st.write_stream. plain=True сохраняет переносы строк как есть."""
    chunks = re.findall(r"\S+\s*|\s+", text)
    delay = 0 if FAST else min(0.03, 2.4 / max(len(chunks), 1))
    for ch in chunks:
        yield ch.replace("\n", "  \n") if plain else ch
        if delay:
            time.sleep(delay)


# ---------------------------------------------------------------- форматирование

def _m(x, lang: Optional[str] = None) -> str:
    """Сумма с неразрывными пробелами. lang — язык текста (по умолчанию язык интерфейса)."""
    explicit = lang is not None                   # язык задан явно — это текст сообщения клиенту (типографские кавычки)
    lang = lang or ui_lang()
    s = f"{round(float(x)):,}".replace(",", "\u00a0").replace("-", "−")
    unit = ("so‘m" if explicit else "so'm") if lang == "uz" else "сум"
    return f"{s}\u00a0{unit}"


def _plural(n, one: str, few: str, many: str) -> str:
    return ui_plural(n, one, few, many)


def _ru_plural(n, one: str, few: str, many: str) -> str:
    """Русские формы всегда (для русских текстов напоминаний, что бы ни стояло в интерфейсе)."""
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


def _days(n) -> str:
    return f"{int(n)} kun" if ui_lang() == "uz" else f"{int(n)} {_ru_plural(n, 'день', 'дня', 'дней')}"


def _weeks(n) -> str:
    return f"{int(n)} hafta" if ui_lang() == "uz" else f"{int(n)} {_ru_plural(n, 'неделя', 'недели', 'недель')}"


def _date(x) -> str:
    return pd.Timestamp(x).strftime("%d.%m.%Y")


def _short(x) -> str:
    return short_date(x)


def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:]


def _norm(q: str) -> str:
    q = q.lower().replace("ё", "е")
    for ch in "ʻʼ‘’`´‛":                 # узбекские апострофы приводим к одному виду
        q = q.replace(ch, "'")
    return q


# ---------------------------------------------------------------- 1. напоминание должнику

def _overdue_of(data: dict, client: str) -> pd.DataFrame:
    o = finance.open_invoices(data)
    return o[(o["client"] == client) & (o["days_overdue"] > 0)].sort_values("days_overdue", ascending=False)


def build_reminder(data: dict, client: str, tone: str = "polite", lang: str = "ru") -> str:
    """Короткое сообщение должнику (стиль Telegram). tone: polite|firm|final, lang: ru|uz — язык САМОГО сообщения."""
    try:
        inv = _overdue_of(data, client)
        if inv.empty:
            return T("У клиента «{client}» сейчас нет просроченных счетов — напоминание не нужно.", client=client)
        shift = {"polite": 3, "firm": 2, "final": 1}.get(tone, 3)
        numbers = [str(n) for n in inv["number"]]
        ctx = {"client": client, "tone": tone if tone in TONE_KEYS else "polite", "lang": lang if lang in LANGS else "ru",
               "amount": float(inv["amount"].sum()), "numbers": numbers,
               "due": inv["due_date"].min(), "days": int(inv["days_overdue"].max()),
               "deadline": data["today"] + timedelta(days=shift), "company": config.COMPANY_NAME}
        return _complete("reminder", ctx)
    except Exception:
        return fail_text()


def _inv_phrase(numbers: list, lang: str) -> str:
    shown, rest = numbers[:3], len(numbers) - 3
    if lang == "uz":
        if len(numbers) == 1:
            return f"{numbers[0]} raqamli hisob-faktura"
        return f"hisob-fakturalar {', '.join(shown)}" + (f" va yana {rest} ta" if rest > 0 else "")
    if len(numbers) == 1:
        return f"счёту {numbers[0]}"
    return f"счетам {', '.join(shown)}" + (f" и ещё {rest}" if rest > 0 else "")


def _tpl_reminder(c: dict) -> str:
    # Сам текст напоминания не зависит от языка интерфейса: клиенту пишем на выбранном языке сообщения.
    lang, tone = c["lang"], c["tone"]
    amount, due, deadline = _m(c["amount"], lang), _date(c["due"]), _date(c["deadline"])
    inv, name, days, co = _inv_phrase(c["numbers"], lang), c["client"], c["days"], c["company"]
    if lang == "uz":
        cap = inv[:1].upper() + inv[1:]
        texts = {
            "polite": (f"Assalomu alaykum, {name}!\n\n"
                       f"Do‘stona eslatma: {inv} bo‘yicha {amount} to‘lovining muddati {due} sanada tugagan, "
                       f"bugun {days} kun o‘tdi.\n\n"
                       f"Iltimos, to‘lovni {deadline} gacha amalga oshiring. To‘lov allaqachon o‘tkazilgan bo‘lsa, "
                       f"shu xabarga javob yozing — tekshirib chiqamiz.\n\nHamkorligingiz uchun rahmat!\n— {co}"),
            "firm": (f"{name}, assalomu alaykum.\n\n"
                     f"{cap} bo‘yicha {amount} qarz {days} kundan beri to‘lanmagan (to‘lov muddati: {due}).\n\n"
                     f"To‘lovni {deadline} gacha amalga oshirishingizni so‘raymiz. To‘lovda qiyinchilik bo‘lsa, "
                     f"bugunoq xabar bering — birgalikda qulay yechim topamiz. Aks holda keyingi yuklamalar uchun "
                     f"kechiktirish shartlarini qayta ko‘rib chiqishga to‘g‘ri keladi.\n\nJavobingizni kutamiz.\n— {co}"),
            "final": (f"{name}, bu oxirgi eslatma.\n\n"
                      f"{cap} bo‘yicha {amount} qarz {days} kundan beri to‘lanmagan (muddat: {due}).\n\n"
                      f"Agar to‘lov {deadline} gacha kelib tushmasa, qarz to‘liq to‘langunga qadar yangi yuklamalarni "
                      f"vaqtincha to‘xtatamiz. Buning oldini olish uchun bugunoq to‘lang yoki biz bilan bog‘laning.\n\n"
                      f"Hamkorlikni saqlab qolishni istaymiz.\n— {co}"),
        }
    else:
        d_ru = f"{days} {_ru_plural(days, 'день', 'дня', 'дней')}"
        texts = {
            "polite": (f"Здравствуйте, {name}!\n\n"
                       f"Дружеское напоминание: по {inv} на {amount} срок оплаты был {due}, "
                       f"сегодня просрочка — {d_ru}.\n\n"
                       f"Пожалуйста, оплатите до {deadline}. Если вы уже заплатили — ответьте на это сообщение, "
                       f"мы сверим платёж.\n\nСпасибо за сотрудничество!\n— {co}"),
            "firm": (f"{name}, добрый день.\n\n"
                     f"Долг по {inv} — {amount} — не оплачен уже {d_ru} (срок оплаты был {due}).\n\n"
                     f"Просим оплатить до {deadline}. Если есть сложности, сообщите сегодня — вместе найдём решение. "
                     f"Иначе нам придётся пересмотреть условия отсрочки для следующих отгрузок.\n\n"
                     f"Ждём вашего ответа.\n— {co}"),
            "final": (f"{name}, это последнее напоминание.\n\n"
                      f"Долг по {inv} — {amount} — просрочен на {d_ru} (срок оплаты был {due}).\n\n"
                      f"Если оплата не поступит до {deadline}, мы приостановим новые отгрузки до погашения долга. "
                      f"Чтобы этого избежать, оплатите сегодня или свяжитесь с нами.\n\n"
                      f"Мы хотим сохранить сотрудничество.\n— {co}"),
        }
    return texts[tone]


# ---------------------------------------------------------------- 2. объяснение разрыва

def explain_gap(summary: Optional[dict], scenario: str = "realistic") -> str:
    """3–4 предложения для владельца: какая неделя, какой дефицит, что его вызывает, что поможет."""
    try:
        if not summary:
            return fail_text()
        return _complete("explain_gap", {"summary": summary, "scenario": scenario})
    except Exception:
        return fail_text()


def _action(s: dict) -> str:
    """Название сценария в виде действия: «собрать долги…», «отложить платёж…»."""
    p = s.get("params") or {}
    if "clients" in p:
        return T("собрать за {days} долги топ-{n} должников", days=_days(p.get("within_days", 7)), n=len(p["clients"]))
    if "payment_id" in p and p.get("supplier"):
        return T("отложить платёж {sup} ({amt}) на {days}", sup=p["supplier"], amt=_m(p["amount"]), days=_days(p["days"]))
    if "percent" in p:
        return T("закупать меньше на {p}%", p=f"{p['percent']:g}")
    return _lower_first(s["name"])


def _helps(summary: dict) -> str:
    """Предложение «что поможет» по готовым сценариям из сводки."""
    scen = summary.get("what_if") or []
    closers = [s for s in scen if s["gap_closed"]]
    if closers:
        s = closers[0]
        return T("Поможет: {act} — разрыв закроется, а минимум денег составит {amt}.",
                 act=_action(s), amt=_m(s["min_balance_after"]))
    better = sorted((s for s in scen if s["min_balance_after"] > s["min_balance_before"] + 1),
                    key=lambda s: -s["min_balance_after"])
    if better:
        s = better[0]
        left = max(0.0, -s["min_balance_after"])
        tail = (T("дефицит сократится до {amt}", amt=_m(left)) if left
                else T("минимум денег вырастет до {amt}", amt=_m(s["min_balance_after"])))
        return T("Лучше всего сработает: {act} — {tail}. Одной меры мало — сочетайте их на вкладке «Что если».",
                 act=_action(s), tail=tail)
    return T("Одной меры мало — подберите сочетание на вкладке «Что если».")


def _tpl_explain(ctx: dict) -> str:
    s = ctx["summary"]
    gap, parts = s["cash_gap"], []
    if ctx.get("scenario") == "contract":
        cg = s["contract_scenario_gap"]
        if cg["has_gap"]:
            parts.append(T("Даже если все клиенты заплатят строго по договору, денег не хватит: в худший момент "
                           "(неделя {w}) дефицит составит {amt}.", w=cg["min_balance_week"], amt=_m(cg["max_deficit"])))
        else:
            parts.append(T("Если все клиенты заплатят строго в срок, денег хватит: минимум на счетах — "
                           "{amt} (неделя {w}).", amt=_m(cg["min_balance"]), w=cg["min_balance_week"]))
            if gap["has_gap"]:
                parts.append(T("Но на практике клиенты задерживают оплату, и реалистичный прогноз показывает другое."))
    c = gap.get("causes")
    if gap["has_gap"]:
        w, mw = gap["first_gap_week"], gap["min_balance_week"]
        if c:
            head = T("Деньги закончатся на {w}-й неделе ({a} – {b}): ", w=w, a=_short(c["week_start"]), b=_short(c["week_end"]))
        else:
            head = T("Деньги закончатся на {w}-й неделе: ", w=w)
        parts.append(head + (T("не хватит {amt}.", amt=_m(gap["max_deficit"])) if w == mw else
                             T("разрыв начнётся здесь, а в самой глубокой точке (неделя {mw}) не хватит {amt}.",
                               mw=mw, amt=_m(gap["max_deficit"]))))
        if c:
            tops = c.get("top_payments") or []
            txt = T("За эту неделю нужно заплатить {out}, а поступит только {inn}",
                    out=_m(c["outflow_total"]), inn=_m(c["inflow_total"]))
            if tops:
                names = [f"{p['counterparty'] or p['description'] or p['category']} ({_m(p['amount'])})" for p in tops[:2]]
                txt += T(": больше всего уйдёт на {names}", names=T(" и ").join(names))
            parts.append(txt + ".")
            if c.get("late_receivables_total", 0) > 0:
                parts.append(T("Ещё {amt} долгов клиентов, которые уже просрочили оплату, по прогнозу придут только позже.",
                               amt=_m(c["late_receivables_total"])))
        parts.append(_helps(s))
    elif gap["first_problem_week"]:
        parts.append(T("Разрыва нет, но на {w}-й неделе деньги опустятся до {a} — ниже минимального запаса {b}.",
                       w=gap["first_problem_week"], a=_m(gap["min_balance"]), b=_m(gap["min_cash_reserve"])))
        parts.append(T("До запаса не хватает {amt}.", amt=_m(gap["shortfall_to_reserve"])))
        parts.append(_helps(s))
    else:
        m = s["metrics"]
        parts.append(T("Разрывов не видно: минимум денег — {a} (неделя {w}), это выше минимального запаса {b}.",
                       a=_m(gap["min_balance"]), w=gap["min_balance_week"], b=_m(gap["min_cash_reserve"])))
        parts.append(T("Следите за дебиторкой: просрочено {p}% долгов клиентов.", p=f"{m['overdue_share'] * 100:.0f}"))
    return "\n\n".join(parts)        # абзацы: интерфейс показывает каждый отдельным блоком


# ---------------------------------------------------------------- 3. чат «Спроси финдиректора»

@dataclass
class Answer:
    text: str
    understood: bool = True


def answer(question: str, data: Optional[dict], summary: Optional[dict]) -> Answer:
    """Ответ на вопрос владельца: тема определяется по ключевым словам (русским и узбекским), цифры — из сводки и finance.py."""
    try:
        if not question or not question.strip():
            return Answer(unknown_text(), False)
        if not data or not summary:
            return Answer(fail_text(), True)
        text = _complete("chat", {"q": _norm(question), "data": data, "summary": summary})
        return Answer(text, text != unknown_text())
    except Exception:
        return Answer(fail_text(), True)


_INTENTS = [   # порядок важен: сначала узкие темы
    ("rent", ("аренд", "ijara")),
    ("salary", ("зарплат", "оклад", "сотрудник", "зп ", "ish haqi", "oylik", "maosh", "xodim")),
    ("supplier", ("поставщик", "закупк", "закупат", "yetkazib", "ta'minot", "taminot", "xarid")),
    ("close", ("закры", "устран", "покры", "что делать", "как быть", "поможет", "помочь", "исправ", "спас", "решени",
               "yop", "bartaraf", "nima qil", "qanday qil", "yordam", "hal qil", "chora")),
    ("debtors", ("должник", "звонит", "позвон", "дебитор", "долг", "напомн", "просроч", "клиент",
                 "qarzdor", "qo'ng'iroq", "qongiroq", "mijoz", "eslatma", "muddati o'tgan", "qarz")),
    ("runway", ("запас", "runway", "хватит", "на сколько", "сколько денег", "остаток", "продержим", "продержат",
                "zaxira", "yetadi", "qancha pul", "qoldiq", "necha hafta")),
    ("gap", ("разрыв", "не хватает", "нехватк", "дефицит", "недел", "кассов", "почему", "денег",
             "uzilish", "yetishmay", "yetmay", "hafta", "nega", "nima uchun", "pul")),
]


def _tpl_chat(c: dict) -> str:
    q = c["q"] + " "
    for name, keys in _INTENTS:
        if any(k in q for k in keys):
            return _ANSWERS[name](c)
    return unknown_text()


def _scenarios(s: dict) -> list:
    return s.get("what_if") or []


def _effect(before_min: float, after_min: float, closed: bool, gap_before: bool) -> str:
    if closed:
        return T("разрыв закрывается, минимум денег — {amt}", amt=_m(after_min))
    if after_min < 0:
        better = after_min > before_min + 1
        return (T("дефицит сократится до {amt}", amt=_m(-after_min)) if better and gap_before else
                T("дефицит останется {amt}", amt=_m(-after_min)))
    return T("минимум денег — {amt}", amt=_m(after_min))


def _a_gap(c: dict) -> str:
    q, d, s = c["q"], c["data"], c["summary"]
    m = (re.search(r"(\d+)\s*[-‑]?\s*(?:й|я|ю|ой|ая|ую|inchi|nchi)?\s*(?:недел|hafta)", q)
         or re.search(r"(?:недел\w*|hafta\w*)\s*(?:№|номер)?\s*(\d+)", q))
    if not m:
        return explain_gap(s)
    w = int(m.group(1))
    rows = {r["week"]: r for r in s["forecast_realistic"]}
    if w not in rows:
        return T("Прогноз охватывает недели с 1 по {n}. Спросите про одну из них.", n=s["forecast_weeks"])
    r = rows[w]
    head = T("**Неделя {w}** ({a} – {b}). На начало недели на счетах {o}, поступит {i}, уйдёт {u}. К концу недели останется {c}",
             w=w, a=_short(r["week_start"]), b=_short(r["week_end"]), o=_m(r["opening_balance"]),
             i=_m(r["inflow_total"]), u=_m(r["outflow_total"]), c=_m(r["closing_balance"]))
    if r["status"] == finance.STATUS_GAP:
        head += T(" — не хватает {amt}.", amt=_m(-r["closing_balance"]))
    elif r["status"] == finance.STATUS_DANGER:
        head += T(" — это ниже минимального запаса {amt}.", amt=_m(s["min_cash_reserve"]))
    else:
        head += T(" — денег хватает, разрыва на этой неделе нет.")
    pay = finance.planned_payments(d)
    pay = pay[pay["week"] == w].sort_values("amount", ascending=False).head(3)
    if len(pay) and r["status"] != finance.STATUS_OK:
        items = "; ".join(f"{p['counterparty'] or p['description']} — {_m(p['amount'])}" for _, p in pay.iterrows())
        head += "\n\n" + T("Больше всего уходит на: {items}.", items=items)
    if r["status"] != finance.STATUS_OK:
        head += "\n\n" + T("Что делать — спросите «Как закрыть разрыв?».")
    return head


def _a_close(c: dict) -> str:
    s = c["summary"]
    gap = s["cash_gap"]
    scen = _scenarios(s)
    if not gap["has_gap"] and not gap["first_problem_week"]:
        return T("Разрыва в прогнозе нет — минимум денег {a} (неделя {w}). Чтобы не получить его позже, "
                 "держите просрочку клиентов под контролем.", a=_m(gap["min_balance"]), w=gap["min_balance_week"])
    ordered = sorted(scen, key=lambda x: (not x["gap_closed"], -x["min_balance_after"]))
    lines = [f"- **{_action(x)[:1].upper() + _action(x)[1:]}**: " + _effect(x["min_balance_before"], x["min_balance_after"], x["gap_closed"], gap["has_gap"])
             for x in ordered if x["min_balance_after"] > x["min_balance_before"] + 1][:4]
    if not lines:
        return T("Ни одна из стандартных мер заметно не помогает. Подберите сочетание на вкладке «Что если».")
    intro = (T("Сейчас не хватает {amt} (неделя {w}). ", amt=_m(gap["max_deficit"]), w=gap["min_balance_week"])
             if gap["has_gap"] else T("Денег хватает впритык. ")) + T("Что можно сделать:")
    return intro + "\n\n" + "\n".join(lines) + "\n\n" + T("Надёжнее сочетать меры — попробуйте вкладку «Что если».")


def _count_invoices(n: int) -> str:
    return f"{n} ta hisob-faktura" if ui_lang() == "uz" else f"{n} {_ru_plural(n, 'счёт', 'счёта', 'счетов')}"


def _a_debtors(c: dict) -> str:
    s = c["summary"]
    top = s.get("top_debtors") or []
    if not top:
        return T("Просроченных долгов нет — звонить пока некому.")
    t = top[0]
    txt = T("Начните с **{c}**: просрочено {amt} ({n}), просрочка до {d} дн., риск задержки {p}%.",
            c=t["client"], amt=_m(t["overdue_amount"]), n=_count_invoices(t["invoices_count"]),
            d=int(t["max_days_overdue"]), p=f"{t['late_probability'] * 100:.0f}")
    if len(top) > 1:
        rest = ", ".join(f"**{x['client']}** ({_m(x['overdue_amount'])})" for x in top[1:3])
        txt += T(" Следом — {rest}.", rest=rest)
    coll = next((x for x in _scenarios(s) if "clients" in x["params"]), None)
    if coll:
        txt += ("\n\n" + T("Если собрать долги этих клиентов за неделю: ") +
                _effect(coll["min_balance_before"], coll["min_balance_after"], coll["gap_closed"], s["cash_gap"]["has_gap"]) + ".")
    return txt + "\n\n" + T("Готовый текст напоминания — на вкладке «Должники».")


def _a_runway(c: dict) -> str:
    s = c["summary"]
    m, gap = s["metrics"], s["cash_gap"]
    txt = T("На счетах сейчас {amt}.", amt=_m(m["cash_balance"]))
    if m.get("runway_weeks"):
        weeks = f"{m['runway_weeks']:.1f}".replace(".", ",")
        txt += T(" Платежи уходят в среднем {amt} в неделю, поэтому без новых поступлений денег хватит на {w} нед.",
                 amt=_m(m["avg_weekly_outflow"]), w=weeks)
    if gap["has_gap"]:
        txt += T(" С учётом ожидаемых поступлений деньги закончатся на {w}-й неделе.", w=gap["first_gap_week"])
    elif gap["first_problem_week"]:
        txt += T(" Разрыва нет, но на {w}-й неделе деньги упадут ниже минимального запаса.", w=gap["first_problem_week"])
    else:
        txt += T(" С учётом ожидаемых поступлений разрыва нет.")
    return txt


def _pick_payment(d: dict, category: str):
    pay = finance.planned_payments(d)
    pay = pay[pay["category"] == category]
    if pay.empty:
        return None
    gaps = finance.find_cash_gaps(finance.build_forecast(d, "realistic"))
    week = gaps["first_gap_week"] or gaps["first_problem_week"]
    in_week = pay[pay["week"] == week] if week else pay.iloc[0:0]
    return (in_week if not in_week.empty else pay).sort_values("date").iloc[0]


def _a_rent(c: dict) -> str:
    d, s, q = c["data"], c["summary"], c["q"]
    p = _pick_payment(d, config.CAT_RENT)
    if p is None:
        return T("В плане платежей аренды не нашлось, поэтому считать нечего.")
    n = re.search(r"(\d+)\s*(дн|день|недел|kun|hafta)", q)
    days = int(n.group(1)) * (7 if n.group(2).startswith(("недел", "hafta")) else 1) if n else 14
    days = max(1, min(days, 60))
    before = finance.build_forecast(d, "realistic")
    after = finance.scenario_delay_supplier_payment(d, days, payment_ids=[p["id"]])
    cmp_ = finance.compare_forecasts(before, after)
    gap_before = cmp_["min_balance_before"] < 0
    txt = T("Ближайшая аренда — {amt}, срок {dt}. Если сдвинуть её на {days}: ", amt=_m(p["amount"]), dt=_short(p["date"]), days=_days(days))
    if abs(cmp_["min_balance_after"] - cmp_["min_balance_before"]) < 1:
        txt += T("на самую низкую точку денег (неделя {w}) это не повлияет — платёж всё равно уйдёт до неё.",
                 w=cmp_["min_balance_week_before"])
        for longer in (21, 28, 35, 42, 56):
            if longer <= days:
                continue
            alt = finance.compare_forecasts(before, finance.scenario_delay_supplier_payment(d, longer, payment_ids=[p["id"]]))
            if alt["min_balance_after"] > alt["min_balance_before"] + 1:
                txt += T(" Эффект появится при сдвиге минимум на {days}: ", days=_days(longer)) + \
                       _effect(alt["min_balance_before"], alt["min_balance_after"], alt["gap_closed"], gap_before) + "."
                break
        else:
            txt += T(" Сдвиг аренды сам по себе проблему не решает.")
    else:
        txt += _effect(cmp_["min_balance_before"], cmp_["min_balance_after"], cmp_["gap_closed"], gap_before) + "."
    return txt + "\n\n" + T("Задержку лучше заранее согласовать с арендодателем письменно — иначе возможны штрафы.")


def _a_salary(c: dict) -> str:
    d, s = c["data"], c["summary"]
    p = _pick_payment(d, config.CAT_SALARY)
    txt = ""
    if p is not None:
        txt = T("Ближайшая зарплата — {amt}, срок {dt} (неделя {w}). ", amt=_m(p["amount"]), dt=_short(p["date"]), w=int(p["week"]))
    txt += T("Зарплату лучше не задерживать: это нарушает трудовое законодательство и бьёт по доверию команды. "
             "Сначала используйте другие меры.") + "\n\n"
    return txt + _a_close(c)


def _a_supplier(c: dict) -> str:
    d, s, q = c["data"], c["summary"], c["q"]
    gap = s["cash_gap"]["has_gap"]
    lines = []
    delay = next((x for x in _scenarios(s) if "payment_id" in x["params"] and x["params"].get("amount")), None)
    if delay:
        lines.append(f"- **{_action(delay)[:1].upper() + _action(delay)[1:]}**: " +
                     _effect(delay["min_balance_before"], delay["min_balance_after"], delay["gap_closed"], gap))
    pm = re.search(r"(\d+)\s*%", q)
    pct = min(max(int(pm.group(1)), 1), 100) if pm else 15
    before = finance.build_forecast(d, "realistic")
    cut = finance.compare_forecasts(before, finance.scenario_reduce_purchases(d, pct))
    if cut["min_balance_after"] != cut["min_balance_before"]:
        lines.append("- **" + T("Закупать меньше на {p}%", p=pct) + "**: " +
                     _effect(cut["min_balance_before"], cut["min_balance_after"], cut["gap_closed"], gap))
    if not lines:
        return T("В плане нет платежей поставщикам, которые можно сдвинуть или сократить.")
    return (T("Что можно сделать с поставщиками:") + "\n\n" + "\n".join(lines) + "\n\n" +
            T("Перед отсрочкой лучше договориться с поставщиком — так вы сохраните хорошие условия."))


_ANSWERS = {"gap": _a_gap, "close": _a_close, "debtors": _a_debtors, "runway": _a_runway,
            "rent": _a_rent, "salary": _a_salary, "supplier": _a_supplier}
_TEMPLATES = {"reminder": _tpl_reminder, "explain_gap": _tpl_explain, "chat": _tpl_chat}
