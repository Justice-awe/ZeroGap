"""Отчёт для владельца: файл Word (.docx) на русском, без внешних библиотек (только Pillow для графика).

build_report(data) -> (байты, имя файла, mime). Если с Word-файлом что-то пошло не так, отдаст простой .txt.
Все цифры берутся из finance.py; здесь только вёрстка.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from typing import Optional
from xml.sax.saxutils import escape

import pandas as pd
from PIL import Image, ImageDraw, ImageFont

import config
import finance
from i18n import T, lang as ui_lang, long_date, plural as ui_plural

NAVY, TEAL, RED, AMBER, GREEN_TXT, MUTED = "0B1F3A", "14B8A6", "EF4444", "F59E0B", "0F766E", "64748B"
LEVEL_COLOR = {finance.RISK_RED: RED, finance.RISK_YELLOW: "B45309", finance.RISK_GREEN: GREEN_TXT}


# ---------------------------------------------------------------- тексты (их использует и интерфейс)

def risk_text(risk: dict) -> "tuple[str, str]":
    """(короткая метка, фраза простым языком) для индикатора риска."""
    level, week = risk["level"], risk["week"]
    if level == finance.RISK_RED:
        ahead = week - 1                               # неделя 1 — текущая
        if ahead <= 0:
            phrase = T("Деньги закончатся уже на этой неделе")
        else:
            phrase = T("Деньги закончатся через {n} {w} (на {week}-й неделе)", n=ahead, week=week,
                       w=ui_plural(ahead, "неделю", "недели", "недель"))
        return T("Высокий риск"), phrase
    if level == finance.RISK_YELLOW:
        return T("Внимание"), T("Разрыва нет, но на {week}-й неделе деньги упадут ниже минимального запаса", week=week)
    n = risk["weeks"]
    return T("Всё спокойно"), T("Разрыва нет в ближайшие {n} {w}", n=n, w=ui_plural(n, "неделя", "недели", "недель"))


def lever_text(lv: dict) -> "tuple[str, str]":
    """Название и пояснение рычага на языке интерфейса (по ключу и параметрам, а не по русскому названию)."""
    p, key = lv.get("params") or {}, lv.get("key")
    if key == "collect" and p:
        return T("Собрать долги топ-{n} должников за неделю", n=p["n"]), ", ".join(p["clients"])
    if key == "delay" and p:
        return (T("Отложить крупный платёж поставщику на {days} дней", days=p["days"]),
                f"{p['supplier']}, " + _money(p["amount"]))
    if key == "cut" and p:
        return T("Сократить закупку на {p}%", p=f"{p['percent']:g}"), T("предстоящие платежи поставщикам")
    return lv["name"], lv["detail"]


def _money(x) -> str:
    return f"{round(float(x)):,}".replace(",", "\u00a0").replace("-", "−") + "\u00a0" + T("сум")


def _d(ts) -> str:
    t = pd.Timestamp(ts)
    return long_date(t)


def _clean(text, limit: int = 90) -> str:
    """Текст пользователя -> безопасный для XML и не слишком длинный."""
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text if text is not None else ""))
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------- факты для отчёта

def collect_facts(data: dict) -> dict:
    fc = finance.build_forecast(data, "realistic")
    gaps = finance.find_cash_gaps(fc, data, "realistic")
    risk = finance.risk_level(fc)
    try:
        levers = finance.rank_levers(data)
    except Exception:
        levers = []
    return {"company": config.COMPANY_NAME, "today": data["today"], "forecast": fc, "gaps": gaps, "risk": risk,
            "levers": levers[:3], "reserve": config.MIN_CASH_RESERVE}


def _problem_lines(f: dict) -> list:
    g, c = f["gaps"], f["gaps"].get("causes")
    if g["has_gap"]:
        w = g["first_gap_week"]
        if c:
            first = T("Первая проблемная неделя: {w}-я ({a} – {b}).", w=w, a=_d(c["week_start"]), b=_d(c["week_end"]))
        else:
            first = T("Первая проблемная неделя: {w}-я.", w=w)
        lines = [first, T("Деньги закончатся: максимальный дефицит — {amt} (неделя {mw}).",
                          amt=_money(g["max_deficit"]), mw=g["min_balance_week"])]
    elif g["first_problem_week"]:
        lines = [T("Первая проблемная неделя: {w}-я. Разрыва нет, но остаток падает ниже минимального запаса ({r}).",
                   w=g["first_problem_week"], r=_money(g["min_cash_reserve"])),
                 T("Минимум — {a} (неделя {mw}); до запаса не хватает {b}.", a=_money(g["min_balance"]),
                   mw=g["min_balance_week"], b=_money(g["shortfall_to_reserve"]))]
    else:
        lines = [T("Проблемных недель нет: разрыва нет, остаток выше минимального запаса."),
                 T("Минимум денег — {a} (неделя {mw}).", a=_money(g["min_balance"]), mw=g["min_balance_week"])]
    return lines


def _cause_rows(f: dict) -> "tuple[list, list]":
    """(строки-пояснения, строки таблицы платежей)."""
    c = f["gaps"].get("causes")
    if not c:
        return [T("Причин для разрыва не найдено: платежи на всём горизонте покрываются поступлениями и остатком.")], []
    notes = [T("На этой неделе нужно заплатить {a}, а поступит {b}.", a=_money(c["outflow_total"]), b=_money(c["inflow_total"]))]
    if c.get("late_receivables_total", 0) > 0:
        names = list(dict.fromkeys(_clean(x["client"], 40) for x in (c.get("late_receivables") or [])))   # без повторов
        who = ", ".join(names[:3])
        note = T("Долги клиентов на {amt} уже просрочены и, по прогнозу, придут позже", amt=_money(c["late_receivables_total"]))
        notes.append(note + (T(" (больше всего: {who}).", who=who) if who else "."))
    rows = [[_d(p["date"]), _clean(p["counterparty"] or p["description"], 60), T(_clean(p["category"], 30)), _money(p["amount"])]
            for p in c["top_payments"][:5]]
    return notes, rows


# ---------------------------------------------------------------- график (Pillow, без внешних библиотек)

_FONTS = ["C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/segoeui.ttf", "/Library/Fonts/Arial.ttf",
          "/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
          "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]


def _font(size: int):
    """(шрифт, умеет ли кириллицу). Нет системного шрифта — рисуем только цифры."""
    for path in _FONTS:
        try:
            return ImageFont.truetype(path, size), True
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size), False
    except Exception:
        return ImageFont.load_default(), False


def chart_png(fc: pd.DataFrame, reserve: float) -> bytes:
    S, W, H = 2, 1500, 620                           # рисуем вдвое крупнее, потом уменьшаем — линии гладкие
    img = Image.new("RGB", (W * S, H * S), "white")
    d = ImageDraw.Draw(img)
    font, cyr = _font(24 * S)
    labels_ok = cyr or ui_lang() == "uz"           # узбекская латиница читается и стандартным шрифтом
    x_vals = [0] + fc["week"].astype(int).tolist()
    y_vals = [float(fc["opening_balance"].iloc[0])] + fc["closing_balance"].astype(float).tolist()
    ym = [v / 1e6 for v in y_vals]
    res_m = reserve / 1e6
    lo, hi = min(ym + [0]), max(ym + [res_m, 0])
    pad = (hi - lo) * 0.12 or 1
    lo, hi = lo - pad, hi + pad
    L, R, TOP, B = 120 * S, (W - 30) * S, 36 * S, (H - 70) * S

    def X(x): return L + (R - L) * x / max(x_vals[-1], 1)
    def Y(v): return B - (B - TOP) * (v - lo) / (hi - lo)

    if lo < 0:                                       # красная зона разрыва
        d.rectangle([L, Y(0), R, B], fill=(254, 226, 226))
    step = max(1, round((hi - lo) / 5 / 50) * 50) if hi - lo > 250 else max(1, round((hi - lo) / 5))
    v = (int(lo // step) + 1) * step
    while v < hi:                                    # горизонтальные линии и подписи слева
        d.line([L, Y(v), R, Y(v)], fill=(238, 242, 247), width=2 * S)
        d.text((L - 12 * S, Y(v)), f"{v:,.0f}".replace(",", " "), fill=(100, 116, 139), font=font, anchor="rm")
        v += step
    d.line([L, Y(0), R, Y(0)], fill=(148, 163, 184), width=2 * S)
    # минимальный запас — пунктир
    yr, x = Y(res_m), L
    while x < R:
        d.line([x, yr, min(x + 18 * S, R), yr], fill=(245, 158, 11), width=3 * S)
        x += 30 * S
    pts = [(X(a), Y(b)) for a, b in zip(x_vals, ym)]
    d.line(pts, fill=(20, 184, 166), width=5 * S, joint="curve")
    status = ["ок"] + fc["status"].tolist()
    color = {"ок": (20, 184, 166), "опасно": (245, 158, 11), "разрыв": (239, 68, 68)}
    for (px, py), st in zip(pts, status):
        r = 8 * S
        d.ellipse([px - r, py - r, px + r, py + r], fill=color.get(st, (20, 184, 166)), outline="white", width=2 * S)
    for xv in x_vals:                                # подписи недель
        label = (T("Сегодня") if xv == 0 and labels_ok else "0" if xv == 0 else str(xv))
        d.text((X(xv), B + 14 * S), label, fill=(100, 116, 139), font=font, anchor="mt")
    if labels_ok:
        d.text((L + 10 * S, TOP - 4 * S), T("млн сум"), fill=(100, 116, 139), font=font, anchor="lb")
        d.text((R, B + 48 * S), T("Неделя прогноза"), fill=(100, 116, 139), font=font, anchor="rt")
        d.text((L + 14 * S, B - 30 * S) if lo < 0 else (L, B), T("Зона разрыва") if lo < 0 else "", fill=(239, 68, 68), font=font, anchor="lm")
        d.text((R - 8 * S, yr - 8 * S), T("Минимальный запас"), fill=(180, 83, 9), font=font, anchor="rb")
    img = img.resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------- Word (.docx) без библиотек

def _run(text: str, bold=False, size=22, color: Optional[str] = None, italic=False) -> str:
    rpr = ('<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>' + ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "")
           + (f'<w:color w:val="{color}"/>' if color else "") + f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
    return f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{escape(_clean(text, 2000))}</w:t></w:r>'


def _p(runs, after=100, before=0, align: Optional[str] = None, keep_next=False) -> str:
    if not runs.startswith("<w:r>"):          # обычный текст -> оборачиваем в run; готовый run оставляем как есть
        runs = _run(runs)
    ppr = ("<w:keepNext/>" if keep_next else "") + f'<w:spacing w:before="{before}" w:after="{after}"/>' + (f'<w:jc w:val="{align}"/>' if align else "")
    return f"<w:p><w:pPr>{ppr}</w:pPr>{runs}</w:p>"


def _h(text: str, new_page: bool = False) -> str:
    p = _p(_run(text, bold=True, size=28, color=NAVY), after=80, before=240, keep_next=True)
    return p.replace("<w:pPr>", "<w:pPr><w:pageBreakBefore/>", 1) if new_page else p


def _cell(text: str, width: int, header=False, bold=False, color: Optional[str] = None, align: Optional[str] = None) -> str:
    shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{NAVY}"/>' if header else ""
    run = _run(text, bold=header or bold, size=20, color="FFFFFF" if header else color)
    return (f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shd}</w:tcPr>'
            f'{_p(run, after=40, before=40, align=align)}</w:tc>')


def _table(header: list, rows: list, widths: list, right_cols=(), bold_cols=(), colors: Optional[dict] = None) -> str:
    border = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
                     for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    grid = "".join('<w:gridCol w:w="%d"/>' % w for w in widths)
    xml = (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:tblBorders>{border}</w:tblBorders>'
           f'<w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr>'
           f'<w:tblGrid>{grid}</w:tblGrid>')
    xml += "<w:tr>" + "".join(_cell(h, w, header=True) for h, w in zip(header, widths)) + "</w:tr>"
    for r_i, row in enumerate(rows):
        cells = []
        for c_i, (val, w) in enumerate(zip(row, widths)):
            col = (colors or {}).get((r_i, c_i))
            cells.append(_cell(val, w, bold=c_i in bold_cols, color=col, align="right" if c_i in right_cols else None))
        xml += "<w:tr><w:trPr><w:cantSplit/></w:trPr>" + "".join(cells) + "</w:tr>"
    return xml + "</w:tbl>" + _p("", after=60)


def _image(rid: str, w_px: int, h_px: int) -> str:
    cx = 6120000                                     # 17 см — ширина текста на A4
    cy = int(cx * h_px / w_px)
    return (f'<w:p><w:pPr><w:spacing w:after="60"/><w:jc w:val="center"/></w:pPr><w:r><w:drawing>'
            f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="1" name="Chart" descr="{T("Остаток денег по неделям")}"/>'
            f'<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr><pic:cNvPr id="0" name="chart.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            f'</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')


def _body(f: dict) -> str:
    risk, levers = f["risk"], f["levers"]
    label, phrase = risk_text(risk)
    color = LEVEL_COLOR[risk["level"]]
    x = [_p(_run("ZeroGap", bold=True, size=22, color=TEAL) + _run("   Close the cash gap before it opens", size=20, color=MUTED), after=40),
         _p(_run(T("Отчёт по денежному потоку"), bold=True, size=40, color=NAVY), after=40),
         _p(_run(_clean(f["company"], 80), bold=True, size=26), after=20),
         _p(_run(T("Дата отчёта: {a}   ·   Остатки на {b}", a=f"{date.today():%d.%m.%Y}", b=f"{pd.Timestamp(f['today']):%d.%m.%Y}"), size=20, color=MUTED), after=160),
         _p(_run(label.upper() + ". ", bold=True, size=26, color=color) + _run(phrase + ".", size=26), after=120),
         _h(T("Остаток денег по неделям")),
         _image("rId2", 1500, 620),
         _p(_run(T("Прогноз реалистичный: с учётом обычных задержек клиентов. Красная зона — разрыв (денег нет), "
                 "оранжевая линия — минимальный запас, точки: бирюзовая — всё в порядке, оранжевая — опасно, красная — разрыв."),
                 size=18, color=MUTED, italic=True), after=100),
         _h(T("Первая проблемная неделя и дефицит"))]
    x += [_p(t, after=60) for t in _problem_lines(f)]
    notes, rows = _cause_rows(f)
    x.append(_h(T("Причины")))
    x += [_p(t, after=60) for t in notes]
    if rows:
        x.append(_p(_run(T("Главные платежи этой недели:"), bold=True), after=60, before=60, keep_next=True))
        x.append(_table([T("Дата"), T("Кому"), T("Категория"), T("Сумма")], rows, [1300, 4100, 2238, 2000], right_cols=(3,)))
    x.append(_h(T("Топ-3 шага"), new_page=True))
    if levers:
        week = levers[0]["week"]
        x.append(_p(_run(T("Эффект — на сколько вырастет остаток на конец {week}-й недели. От самого сильного шага к самому слабому.", week=week),
                         size=20, color=MUTED), after=80, keep_next=True))
        trows, colors = [], {}
        for i, lv in enumerate(levers):
            nm, dt = lever_text(lv)
            trows.append([str(i + 1), _clean(nm, 80), _clean(dt, 90),
                          ("+" if lv["effect"] >= 0 else "") + _money(lv["effect"]),
                          T("да") if lv["closes_gap"] else T("нет")])
            colors[(i, 3)] = GREEN_TXT if lv["effect"] > 0 else MUTED
            colors[(i, 4)] = GREEN_TXT if lv["closes_gap"] else MUTED
        x.append(_table(["№", T("Шаг"), T("Что именно"), T("Эффект"), T("Закрывает разрыв")], trows, [500, 3000, 2900, 1838, 1400],
                        right_cols=(3,), bold_cols=(1, 3), colors=colors))
    else:
        x.append(_p(T("Для этих данных не нашлось подходящих шагов: нет просроченных долгов и платежей поставщикам, которые можно сдвинуть."), after=60))
    x.append(_p(_run(T("Отчёт подготовлен ZeroGap. Тексты и подсказки формируются в демо-режиме ИИ, без подключения к облаку; "
                     "все цифры посчитаны по вашему файлу."), size=18, color=MUTED, italic=True), before=200))
    return "".join(x)


NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')


def build_docx(data: dict) -> bytes:
    f = collect_facts(data)
    body = _body(f)
    sect = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1134" w:bottom="1000" w:left="1134" '
            'w:header="500" w:footer="500" w:gutter="0"/></w:sectPr>')
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>{body}{sect}</w:body></w:document>'
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
              '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/><w:szCs w:val="22"/>'
              '<w:lang w:val="' + ("uz-Latn-UZ" if ui_lang() == "uz" else "ru-RU") + '"/></w:rPr></w:rPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style></w:styles>')
    ctypes = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
              '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
              '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/chart.png"/></Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", styles)
        z.writestr("word/_rels/document.xml.rels", doc_rels)
        z.writestr("word/media/chart.png", chart_png(f["forecast"], f["reserve"]))
    return buf.getvalue()


# ---------------------------------------------------------------- запасной вариант: простой текст

def build_txt(data: dict) -> bytes:
    f = collect_facts(data)
    label, phrase = risk_text(f["risk"])
    lines = [T("ZeroGap — отчёт по денежному потоку"), f["company"],
             T("Дата отчёта: {a}. Остатки на {b}", a=f"{date.today():%d.%m.%Y}", b=f"{pd.Timestamp(f['today']):%d.%m.%Y}"), "",
             f"{label.upper()}: {phrase}", "", T("ПЕРВАЯ ПРОБЛЕМНАЯ НЕДЕЛЯ И ДЕФИЦИТ")] + _problem_lines(f) + ["", T("ПРИЧИНЫ")]
    notes, rows = _cause_rows(f)
    lines += notes + [f"  - {r[0]}  {r[1]} ({r[2]}): {r[3]}" for r in rows] + ["", T("ТОП-3 ШАГА")]
    steps = []
    for i, lv in enumerate(f["levers"]):
        nm, dt = lever_text(lv)
        steps.append(T("{i}. {name} ({detail}): +{amt} на {w}-й неделе", i=i + 1, name=nm, detail=dt, amt=_money(lv["effect"]), w=lv["week"])
                     + (T(", закрывает разрыв") if lv["closes_gap"] else ""))
    lines += steps or [T("Подходящих шагов нет.")]
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def build_report(data: dict) -> "tuple[bytes, str, str]":
    """(содержимое, имя файла, mime). Word, а если не вышло — текст."""
    stamp = f"{pd.Timestamp(data['today']):%Y-%m-%d}"
    try:
        return (build_docx(data), f"ZeroGap_report_{stamp}.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    except Exception:
        return build_txt(data), f"ZeroGap_report_{stamp}.txt", "text/plain"
