"""A compact LinkedIn version of the findings: one 1080×1350 image card (HTML, static SVG, no script) and
the post text. Hebrew, right to left.

Reads <data>/reports/{insights,fitness,recovery_drift}.json; writes <data>/reports/linkedin_card.html and
linkedin_post.txt. For the image: open the card in a browser at 1080×1350 and take a screenshot, or pass
--png with Playwright installed. Holds no location and no dates finer than the month.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

INK, INK2, GRID, S1, S2, NEUTRAL, SURFACE, PAGE_BG = "#191919", "#666666", "#e6e6e6", "#257de0", "#f47230", "#8c8c8c", "#ffffff", "#f4f4f4"


def heat_svg(bands, w=920, h=400):
    """Dots with 95% intervals: heart rate above what the pace alone predicts, by feels-like temperature."""
    L, R, T, B = 60, 16, 16, 70
    lo = min(0, min(b["offset"] - 1.96 * b["se"] for b in bands)) - 1
    hi = max(b["offset"] + 1.96 * b["se"] for b in bands) + 1
    a, c = int(lo // 4 * 4), int(-(-hi // 4) * 4)
    X = lambda i: L + (w - L - R) * (i + 0.5) / len(bands)
    Y = lambda v: T + (h - T - B) * (1 - (v - a) / (c - a))
    out = [f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" xmlns="http://www.w3.org/2000/svg" font-family="inherit">']
    for v in range(a, c + 1, 4):
        out.append(f'<line x1="{L}" x2="{w - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{INK2 if v == 0 else GRID}" stroke-width="{1.5 if v == 0 else 1}"/>')
        out.append(f'<text x="{L - 10}" y="{Y(v) + 6:.1f}" text-anchor="end" font-size="20" fill="{INK2}" direction="ltr">{"+" if v > 0 else ""}{v}</text>')
    for i, b in enumerate(bands):
        x, lo_, hi_ = X(i), b["offset"] - 1.96 * b["se"], b["offset"] + 1.96 * b["se"]
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{Y(lo_):.1f}" y2="{Y(hi_):.1f}" stroke="{S2}" stroke-width="3" stroke-linecap="round"/>')
        out.append(f'<circle cx="{x:.1f}" cy="{Y(b["offset"]):.1f}" r="10" fill="{S2}" stroke="{SURFACE}" stroke-width="3"/>')
        val = f'{b["offset"]:+.0f}'
        out.append(f'<text x="{x + 20:.1f}" y="{Y(b["offset"]) + 7:.1f}" font-size="22" font-weight="700" fill="{INK}" direction="ltr">{val}</text>')
        out.append(f'<text x="{x:.1f}" y="{h - 40}" text-anchor="middle" font-size="21" fill="{INK}" direction="ltr">{b["band"]}°</text>')
        out.append(f'<text x="{x:.1f}" y="{h - 14}" text-anchor="middle" font-size="16" fill="{INK2}" direction="rtl">{b["runs"]} ריצות</text>')
    out.append("</svg>")
    return "".join(out)


CARD = """<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><title>LinkedIn card</title><style>
*{box-sizing:border-box;margin:0;padding:0}
body{background:#ddd;font-family:"Segoe UI","Noto Sans Hebrew","Arial Hebrew",Arial,sans-serif;color:__INK__}
#card{width:1080px;height:1350px;background:__BG__;padding:56px 60px 40px;display:flex;flex-direction:column;gap:26px;margin:0 auto}
h1{font-size:50px;line-height:1.15;font-weight:800}
.sub{font-size:24px;color:__INK2__;margin-top:10px}
.tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:18px}
.tile{background:__SURF__;border-radius:18px;padding:22px 22px 20px}
.tile .n{font-size:58px;font-weight:800;color:__S1__;direction:ltr;text-align:right;line-height:1}
.tile .l{font-size:20px;line-height:1.4;margin-top:12px}
.tile .c{font-size:16px;color:__INK2__;margin-top:8px;line-height:1.35}
.chart{background:__SURF__;border-radius:18px;padding:22px 20px 18px}
.chart h2{font-size:28px;margin-bottom:6px}
.cap{font-size:17px;color:__INK2__;line-height:1.45;margin-top:6px}
.no{background:__SURF__;border-radius:18px;padding:18px 24px;font-size:22px;line-height:1.45}
.foot{font-size:16px;color:__INK2__;line-height:1.5;margin-top:auto}
.num{unicode-bidi:isolate;direction:ltr;display:inline-block}
</style></head><body><div id="card">
<div><h1>__RUNS__ ריצות, שנתיים, שעון אחד: מה הדופק שלי מספר</h1>
<div class="sub">מודל שחוזה דופק בריצה מקצב, שיפוע, שינה, עומס ומזג אוויר, נבדק על ריצות שלא ראה</div></div>
<div class="tiles">
 <div class="tile"><div class="n">__E_PRE__</div><div class="l">פעימות טעות בחיזוי הדופק בריצה (חציון)</div><div class="c">מחקר של Apple על 270 אלף אימונים: <span class="num">6.1</span></div></div>
 <div class="tile"><div class="n">×__DRIFT_X__</div><div class="l">סחיפת הדופק בתוך הריצה מעל <span class="num">25°</span>, לעומת קור</div><div class="c"><span class="num">__DRIFT_HOT__</span> מול <span class="num">__DRIFT_COOL__</span> פעימות ל-10 דקות, באותו קצב</div></div>
 <div class="tile"><div class="n">__RHO__</div><div class="l">מתאם בין "הקצב בדופק 150" לחיזוי 10 ק"מ של Garmin</div><div class="c">לפי חודשים, מריצות רגילות</div></div>
</div>
<div class="chart"><h2>חום מעלה את הדופק, בעיקר מעל <span class="num">25°</span></h2>__SVG__
<div class="cap">הדופק הממוצע בריצה מעל (+) או מתחת (−) למה שהקצב לבדו מנבא, בפעימות לדקה, לפי טמפרטורה מורגשת. נקודה = ממוצע הקבוצה, קו = טווח 95%.</div></div>
<div class="no">✔ <b>כושר מריצות רגילות:</b> ריצה בודדת רועשת (<span class="num">±__NOISE__</span> שניות לק"מ), אבל ממוצע של כמה שבועות עוקב אחרי הכושר.<br>✖ <b>שינה, HRV ועומס אימונים</b> לא שיפרו את החיזוי באופן מובהק.</div>
<div class="foot">מחקר על אדם אחד (N=1), תצפיתי, חיישן דופק בפרק כף היד · Garmin Fenix 6 · מזג אוויר ERA5 · Python, LightGBM, מסנן קלמן · Flownics</div>
</div></body></html>"""

POST = """שנתיים, {runs} ריצות ושעון Garmin אחד: מה הדופק שלי מספר?

בניתי מודל שחוזה את הדופק שלי בריצה מתוך הקצב, השיפוע, השינה, העומס ומזג האוויר, ובדקתי אותו על ריצות שהוא לא ראה.

מה יצא:
• הדופק ניתן לחיזוי: טעות חציונית של {e_pre} פעימות לפני הריצה, ו-{e_live} עם כיול בדקות הראשונות. מחקר של Apple על 270 אלף אימונים הגיע ל-6.1.
• החום הוא הגורם החיצוני החזק ביותר: כ-{gap} פעימות יותר מעל 30° מאשר ב-15–20°. גם הסחיפה בתוך הריצה גדלה, מ-{cool} ל-{hot} פעימות לכל 10 דקות.
• שינה, HRV ועומס אימונים, שהשעונים מציגים כמדדי "מוכנות", לא שיפרו את החיזוי באופן מובהק.
• "הקצב בדופק 150" מתוך הריצות הרגילות עוקב אחרי הכושר לאורך שבועות (מתאם {rho} עם חיזוי ה-10 ק"מ של Garmin). ריצה בודדת רועשת מדי.

זה מחקר על אדם אחד, תצפיתי, עם חיישן יד. הכיוונים תואמים את הספרות, אבל המספרים שלי, לא כלל אצבע.

הכלים: Python (LightGBM, מסנן קלמן), נתוני מזג אוויר ERA5, ו-Flownics, אפליקציית האימונים שאני בונה.

#ריצה #DataScience #RunningData #Garmin
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    ap.add_argument("--png", action="store_true", help="also render linkedin_card.png (needs Playwright)")
    args = ap.parse_args()
    rep = args.data / "reports"
    ins = json.loads((rep / "insights.json").read_text())
    fit = json.loads((rep / "fitness.json").read_text())
    rd = json.loads((rep / "recovery_drift.json").read_text())
    res = json.loads((rep / "model_results.json").read_text())
    hb = {b["band"]: b for b in ins["heat"]["bands"]}
    db = {b["band"]: b for b in rd["drift"]["bands"]}
    v = {"runs": res["runs"], "e_pre": f"{ins['per_run']['median']:.1f}", "e_live": f"{ins['per_run']['median_live']:.1f}",
         "gap": f"{hb['30+']['offset'] - hb['15–20']['offset']:.0f}",
         "cool": f"{(db['<15']['median'] + db['15–20']['median']) / 2:.1f}", "hot": f"{(db['25–30']['median'] + db['30+']['median']) / 2:.1f}",
         "rho": f"{fit['vs_garmin']['garmin_10k_speed']['rho']:.2f}"}
    card = CARD
    for k, val in {"__INK__": INK, "__INK2__": INK2, "__BG__": PAGE_BG, "__SURF__": SURFACE, "__S1__": S1, "__RUNS__": str(v["runs"]),
                   "__E_PRE__": v["e_pre"], "__DRIFT_COOL__": v["cool"], "__DRIFT_HOT__": v["hot"], "__RHO__": v["rho"], "__DRIFT_X__": f"{float(v['hot']) / float(v['cool']):.1f}", "__NOISE__": f"{fit['split_half_sd_s_km']:.0f}",
                   "__SVG__": heat_svg(ins["heat"]["bands"])}.items():
        card = card.replace(k, val)
    (rep / "linkedin_card.html").write_text(card, encoding="utf-8")
    (rep / "linkedin_post.txt").write_text(POST.format(**v), encoding="utf-8")
    print(rep / "linkedin_card.html", rep / "linkedin_post.txt", sep="\n")
    if args.png:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1080, "height": 1350})
            pg.goto((rep / "linkedin_card.html").resolve().as_uri())
            pg.locator("#card").screenshot(path=str(rep / "linkedin_card.png"))
            b.close()
        print(rep / "linkedin_card.png")


if __name__ == "__main__":
    main()
