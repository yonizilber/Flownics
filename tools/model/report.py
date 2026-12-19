"""The readable report (Hebrew, right to left): what the model does, how well, where the error comes from, what's next.

Reads <data>/reports/model_results.json (train.py) and <data>/dataset/offsets.parquet (offset_check.py);
writes <data>/reports/run_model_report.html — one self-contained file, charts drawn in the page (SVG,
hover for values), light and dark. Colours: the dataviz skill's documented palette, slots 1–2.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

NAMES = {
    "M0 average": "ניחוש: הדופק הממוצע שלך",
    "M1 pace, linear": "קצב בלבד, קו ישר",
    "M2 pace, trees": "קצב בלבד, עצי החלטה",
    "M3 pace + day, trees": "קצב + היום (המודל הנבחר)",
    "M5 pace + day offset": "שתי שכבות: קצב + היסט יומי",
    "M6 pace + recent form offset": "שתי שכבות: קצב + כושר אחרון",
}
INPUTS = {
    "form_hr_per_speed": ("כושר אחרון: דופק לקצב ב-3 השבועות שלפני", "{:.1f} פעימות למ'/ש'"),
    "form_runs": ("מספר ריצות ב-3 השבועות שלפני", "{:.1f} ריצות"),
    "apparent_temperature": ("טמפרטורה מורגשת", "{:.0f}°C"),
    "temperature_2m": ("טמפרטורה", "{:.0f}°C"),
    "dew_point_2m": ("נקודת טל (כמה הלחות מעיקה)", "{:.0f}°C"),
    "relative_humidity_2m": ("לחות יחסית", "{:.0f}%"),
    "shortwave_radiation": ("קרינת שמש", "{:.0f} W/m²"),
    "wind_speed_10m": ("רוח", "{:.0f} קמ\"ש"),
    "precipitation": ("גשם", "{:.2f} מ\"מ"),
    "outdoor": ("בחוץ (לא הליכון)", "{:.2f}"),
    "hour": ("שעה ביום", "{:.0f} שעות"),
    "vo2max_known": ("VO2max של גרמין", "{:.1f}"),
    "steps_prev": ("צעדים ביום הקודם", "{:,.0f} צעדים"),
    "stress_prev": ("סטרס ביום הקודם", "{:.0f}"),
    "rhr_prev": ("דופק מנוחה ביום הקודם", "{:.1f} פעימות"),
    "hrv_vs_base": ("HRV בלילה ביחס לטווח הרגיל שלך", "{:.0f} ms"),
    "hrv": ("HRV בלילה", "{:.0f} ms"),
    "hrv_weekly": ("HRV ממוצע שבועי", "{:.0f} ms"),
    "sleep_h": ("שעות שינה", "{:.1f} שעות"),
    "deep_h": ("שינה עמוקה", "{:.1f} שעות"),
    "rem_h": ("שינת REM", "{:.1f} שעות"),
    "sleep_score": ("ציון שינה", "{:.0f}"),
    "sleep_resp": ("נשימה בשינה", "{:.1f} לדקה"),
    "sleep_stress": ("סטרס בשינה", "{:.0f}"),
    "load_24h": ("עומס אימונים ב-24 שעות", "{:.0f} TRIMP"),
    "load_48h": ("עומס אימונים ב-48 שעות", "{:.0f} TRIMP"),
    "load_7d": ("עומס אימונים ב-7 ימים", "{:.0f} TRIMP"),
    "load_28d": ("עומס אימונים ב-28 ימים", "{:.0f} TRIMP"),
    "acwr": ("יחס עומס שבוע לחודש", "{:.2f}"),
    "hours_since_last": ("שעות מאז האימון הקודם", "{:.0f} שעות"),
}

PAGE = r"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>חיזוי דופק בריצה: איפה אנחנו עומדים</title>
<style>
:root{color-scheme:light;--page:#f9f9f9;--surface:#ffffff;--ink:#191919;--ink2:#666666;--grid:#e6e6e6;--s1:#257de0;--s1soft:#84b9f3;--s2:#f47230;--neutral:#8c8c8c;--good:#006c10}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#2c2c2c;--s1:#338ced;--s1soft:#1757ac;--s2:#e76624;--neutral:#7a7a7a;--good:#0aac23}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:16px/1.6 system-ui,"Segoe UI",Arial,sans-serif}
main{max-width:920px;margin:0 auto;padding:28px 18px 60px}
h1{font-size:28px;margin:0 0 6px} h2{font-size:21px;margin:42px 0 8px} h3{font-size:17px;margin:20px 0 6px}
.sub{color:var(--ink2);margin:0 0 22px}
.card{background:var(--surface);border-radius:12px;padding:18px 20px;margin:14px 0;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:18px 0}
.tile{background:var(--surface);border-radius:12px;padding:14px 16px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.tile .n{font-size:34px;font-weight:700;line-height:1.1;direction:ltr;text-align:right}
.tile .l{color:var(--ink2);font-size:14px}
.lead{font-size:18px}
figure{margin:0} figcaption{color:var(--ink2);font-size:14px;margin-top:8px}
.chart{position:relative;direction:ltr} svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--ink2);font-size:12px} svg .ink{fill:var(--ink)} .axis line,.axis path{stroke:var(--grid)}
.tip{position:absolute;pointer-events:none;background:var(--surface);color:var(--ink);border:1px solid var(--grid);border-radius:8px;padding:6px 9px;font-size:13px;box-shadow:0 2px 8px rgba(0,0,0,.15);display:none;white-space:nowrap;direction:rtl;z-index:2}
.legend{display:flex;gap:18px;flex-wrap:wrap;font-size:14px;color:var(--ink2);margin:6px 0 4px;direction:rtl}
.legend i{display:inline-block;width:18px;height:3px;border-radius:2px;vertical-align:middle;margin-left:6px}
ul.points{padding-inline-start:20px} ul.points li{margin:6px 0}
.research{display:grid;gap:12px}
.research .card h3{margin-top:0}
.tag{display:inline-block;font-size:12px;padding:1px 8px;border-radius:10px;border:1px solid var(--grid);color:var(--ink2);margin-inline-start:6px}
ol.next li{margin:10px 0}
details{margin:12px 0} summary{cursor:pointer;color:var(--ink2)}
table{border-collapse:collapse;font-size:13px;margin:8px 0;width:100%} td,th{border-bottom:1px solid var(--grid);padding:4px 6px;text-align:right} th{color:var(--ink2);font-weight:600}
td.num{direction:ltr;text-align:left}
a{color:var(--s1)}
.src{font-size:13px;color:var(--ink2)}
</style></head><body><main>
<h1>חיזוי הדופק בריצה: איפה אנחנו עומדים</h1>
<p class="sub">__DATE_RANGE__ · כל החישובים על המחשב, מהנתונים שלך בלבד</p>

<div class="card lead">המודל חוזה את הדופק שלך בכל 5 שניות של ריצה שהוא <b>לא ראה</b>, מתוך הקצב, השיפוע ומה שידוע לפני הריצה (שינה, HRV, עומס, מזג אוויר).
בממוצע הוא טועה ב-<b>__BEST__ פעימות</b>. רוב הטעות הזו היא <b>"היסט" קבוע לכל הריצה</b>: המודל תופס נכון את הצורה (עליות, הפסקות, האצות) אבל מפספס את הגובה של היום.</div>

<div class="tiles">
  <div class="tile"><div class="n">__BEST__</div><div class="l">טעות ממוצעת (פעימות), המודל הנבחר</div></div>
  <div class="tile"><div class="n">__PACE__</div><div class="l">טעות ממוצעת, מקצב בלבד</div></div>
  <div class="tile"><div class="n">__GUESS__</div><div class="l">טעות ממוצעת, ניחוש לפי הממוצע שלך</div></div>
  <div class="tile"><div class="n">__LIVE__</div><div class="l">טעות ממוצעת עם כיול תוך כדי ריצה (מהדקה השנייה)</div></div>
  <div class="tile"><div class="n">__RUNS__</div><div class="l">ריצות (__STEPS__ נקודות של 5 שניות)</div></div>
</div>

<h2>איך בדקתי שזה עובד</h2>
<div class="card">
<p>חילקתי את הריצות לפי תאריך: <b>80% הראשונות</b> (__DEV__ ריצות, __DEV_FROM__ עד __DEV_TO__) שימשו לבחירת המודל ולאימונו.
<b>20% האחרונות</b> (__HOLD__ ריצות, __HOLD_FROM__ עד __HOLD_TO__) נשמרו בצד, והמודל חזה אותן בסוף, כשהוא לא ראה אף אחת מהן.
החלוקה היא תמיד לפי ריצות שלמות: נקודות סמוכות באותה ריצה כמעט זהות, ופיצול אקראי של נקודות היה נותן תוצאה טובה מדי ולא אמיתית.</p>
<div id="split"></div>
</div>

<h2>כמה כל גישה טועה</h2>
<figure class="card"><div class="chart" id="c_models"></div>
<figcaption>טעות ממוצעת בפעימות לדקה (ממוצע של ההפרש המוחלט בין הדופק שנמדד לחזוי, בכל 5 שניות מהדקה הראשונה), על __HOLD__ הריצות שנשמרו בצד. קצר יותר = טוב יותר. ריחוף מעל פס מראה את טווח אי־הוודאות (95%) של ההפרש מ"קצב בלבד".</figcaption></figure>

<h2>ריצה אחת מקרוב</h2>
<figure class="card"><div class="legend" id="lg_run"></div><div class="chart" id="c_run"></div>
<figcaption>ריצה מהקבוצה שנשמרה בצד (__EX_DATE__), שהמודל לא ראה. אפור: הדופק שנמדד (כל 5 שניות). כחול: החיזוי כפי שהוא ידוע לפני הריצה. כתום: אותו חיזוי, מתוקן בכל רגע לפי ההיסט שהצטבר עד אז באותה ריצה. ריחוף מראה את הערכים בכל רגע. ההבדל הקבוע בין האפור לכחול הוא ה"היסט"; הכתום סוגר אותו תוך דקות.</figcaption></figure>

<h2>מה ביום משפיע על הדופק באותו קצב</h2>
<figure class="card"><div class="chart" id="c_effects"></div>
<figcaption>כמה פעימות זז הדופק של כל הריצה, באותו קצב, כשהגורם עולה ב"צעד טיפוסי" אחד (סטיית תקן אחת, בסוגריים). נקודה: ההערכה; קו: טווח אי־הוודאות (95%). נקודה מלאה = הטווח לא חוצה את 0, כלומר יש עדות. נקודה חלולה = לא הוכח בנתונים האלה. גורמים קשורים זה לזה (טמפרטורה, טמפ' מורגשת, נקודת טל) מתחלקים בקרדיט, אז כדאי לקרוא אותם כקבוצה. מקור: המודל בן שתי השכבות, שמאפשר לקרוא השפעה של כל גורם (דיוק דומה לנבחר).</figcaption></figure>

<h2>מאיפה ההיסט מגיע</h2>
<div class="card">
<ul class="points">
<li><b>הוא גדול:</b> בממוצע __OFF_ABS__ פעימות לכל הריצה, ולפעמים 20 ויותר.</li>
<li><b>הוא לא קשור לשום תכונה שבדקתי:</b> אורך, קצב, פיזור הקצב, עליות, עצירות, רעש GPS, טמפרטורה, חודש, נעילת דופק על הקדנס, קפיצות בחיישן, כושר, HRV, שינה ועומס. לכל אחד מהם הקשר קרוב ל-0.</li>
<li><b>הוא לא "נגרר" מריצה לריצה:</b> ההיסט של ריצה לא מנבא את של הבאה (מתאם __LAG__). כלומר זה לא כושר או עייפות שמשתנים לאט, כי אז ריצות סמוכות היו דומות.</li>
<li><b>דוגמה חזקה:</b> ב-3.11.2025 היו שתי ריצות באותו יום, עם היסט של בערך 20− ו-20+. אותו לילה, אותו מזג אוויר. מה שמשתנה הוא משהו של הריצה עצמה.</li>
<li><b>כל ההקלטות מחיישן היד</b> של ה-Fenix 6 (לא נמצאה רצועת חזה באף ריצה). חיישן יד מדויק בדרך כלל עד כ-5 פעימות, אבל משתנה לפי הישיבה על היד, קור ואינטרוולים.</li>
</ul>
<p><b>המסקנה:</b> ההיסט הוא בעיקר "של הריצה הזו". או שהחיישן קורא ביום מסוים גבוה או נמוך מהאמת, או שיש מצב רגעי שלא נמדד (שתייה, קפאין, מתח). בלי חיישן ייחוס אי אפשר להפריד ביניהם.</p>
<p><b>ומה שכן עובד:</b> ההיסט של 10 הדקות הראשונות מנבא את שאר הריצה (מתאם __CAL_R__). כשמתקנים לפיהן, טעות הגובה בהמשך הריצה יורדת מ-__CAL_BEFORE__ ל-__CAL_AFTER__ פעימות. זה שימושי בזמן ריצה, לא לפני.</p>
</div>
<figure class="card"><div class="chart" id="c_hist"></div>
<figcaption>התפלגות ההיסט של כל __RUNS__ הריצות (כל ריצה נחזתה על ידי מודל שלא ראה אותה). ציר אופקי: כמה הדופק הנמדד היה מעל (+) או מתחת (−) לחיזוי, בממוצע על כל הריצה. גובה עמודה: מספר הריצות. ריחוף מראה את הספירה.</figcaption></figure>
<figure class="card"><div class="chart" id="c_cal"></div>
<figcaption>כל נקודה היא ריצה. ציר אופקי: ההיסט ב-10 הדקות הראשונות. ציר אנכי: ההיסט בהמשך הריצה. נקודות קרובות לאלכסון = ההתחלה מנבאת את ההמשך. הקו הוא התיקון שנלמד (מכפיל __CAL_K__). ריחוף מראה תאריך וערכים.</figcaption></figure>

<h2>שתי ריצות צמודות: האימון הקודם</h2>
<div class="card">
<p>ב-3.11.2025 היו ריצה של 9 דקות, עצירה של 9.5 דקות, וריצה של 30 דקות. הריצה השנייה התחילה כשהגוף כבר חם, והמודל ציפה לחימום. מכאן ההיסט של בערך 20+.
הוספתי קלטים על הפעילות הקודמת: כמה דקות עברו מאז שהסתיימה, כמה היא הייתה קשה, האם זו הייתה ריצה, ו"חום" שנשאר מפעילות בשעות האחרונות.</p>
<p><b>התוצאה:</b> בנתונים יש רק __PREV_N__ ריצות שהתחילו פחות מחצי שעה אחרי פעילות אחרת, וההיסט בהן לא עקבי בכיוון. לכן הקלטים האלה לא שיפרו את המודל באופן כללי (וגם לא הזיקו), ונשארים בו. במקרים כאלה הכיול תוך כדי ריצה תופס את זה: ב-3.11 ההיסט בעשר הדקות הראשונות היה 19+ ובכל הריצה 20+.</p>
</div>

<h2>מודל כושר-עייפות (Banister)</h2>
<div class="card">
<p>כל אימון (מכל סוג, לפי TRIMP) מוסיף "כושר" שדועך לאט ו"עייפות" שדועכת מהר. המודל לומד מההיסטוריה שלך את קבועי הזמן, ובכמה כל אחד מהם משפיע על היעילות שלך: כמה הדופק גבוה מהצפוי לקצב. כל ריצה נחזתה רק מהריצות שלפניה, כשהמודל מתאמן מחדש בכל פעם.</p>
<ul class="points">
<li><b>מה הוא מצא:</b> קבועי זמן של כ-__TAU1__ ימים לכושר ו-__TAU2__ ימים לעייפות. העייפות היא הרכיב החזק, והכיוון שלה: אחרי עומס טרי הדופק באותו קצב <b>נמוך</b> יותר, ולא גבוה. זה מתאים למה שתואר אצל ספורטאי סבולת בעומס יתר זמני: דופק נמוך יותר במנוחה ובמאמץ (<a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC4619310">Le Meur et al.</a>). כלומר דופק נמוך מהרגיל אחרי שבוע עמוס הוא לא בהכרח כושר.</li>
<li><b>כחיזוי לבד:</b> דומה לחציון 3 השבועות האחרונים (טעות __B_BAN__ מול __B_MED__; ההבדל בתוך טווח אי־הוודאות). ההיסט של כל ריצה רועש מדי בשביל שמודל של 4 פרמטרים יבלוט.</li>
<li><b>כקלט במודל הדופק:</b> כאן הוא כן עוזר. בלעדיו הטעות עולה ב-<b>__AB_B__</b> פעימות (טווח __AB_B_LO__ עד __AB_B_HI__, לא חוצה את 0), כי עצי ההחלטה משלבים אותו עם שאר הקלטים. הקלטים של הפעילות הקודמת: __AB_P__ (אין השפעה). בהמשך הוא ישמש גם ל<b>חיזוי זמני מרוץ</b>, שם הוא הכלי המקובל.</li>
</ul>
</div>
<figure class="card"><div class="legend" id="lg_ban"></div><div class="chart" id="c_ban"></div>
<figcaption>הכושר (דעיכה של __TAU1__ ימים) והעייפות (__TAU2__ ימים) לפי המודל שהותאם לכל ההיסטוריה, ביחידות TRIMP מצטברות, ביום של כל ריצה. ריחוף מראה תאריך וערכים. בהמשך יתווסף מכאן חיזוי זמני מרוץ.</figcaption></figure>
<figure class="card"><div class="chart" id="c_banbars"></div>
<figcaption>כמה כל שיטה טועה בחיזוי ההיסט של ריצה לפני שהיא מתחילה (פעימות; ממוצע על __B_N__ ריצות, כל אחת נחזתה רק מהריצות שלפניה). קצר יותר = טוב יותר. "חציון 3 שבועות" הוא הכושר האחרון שכבר נמצא במודל.</figcaption></figure>

<h2>כיול תוך כדי ריצה</h2>
<div class="card">
<p>בכל רגע מוסיפים לחיזוי את ההיסט שהצטבר עד אז באותה ריצה. בהתחלה בזהירות, ויותר ככל שהריצה נמשכת. כמה לסמוך עליו נלמד על 80% הראשונות: אחרי כ-__N0_S__ שניות כבר חצי מההיסט נכנס.</p>
<p>על הריצות שנשמרו בצד, מהדקה השנייה ואילך, הטעות יורדת מ-<b>__CAL_HB__</b> ל-<b>__CAL_HL__</b> פעימות. כך האפליקציה תדע תוך דקה-שתיים שהיום אתה "גבוה ב-7", ומשם תוכל להראות אם המאמץ סוטה מהמצופה (סחיפה, חום, עייפות).</p>
</div>

<h2>שלושה ניסיונות שיפור</h2>
<div class="card">
<p>כל הניסיונות נבדקו רק על 80% הראשונות. הריצות שנשמרו בצד לא נפתחו.</p>
<ul class="points">
<li><b>נעילת חיישן היד על קצב הצעדים: קיימת, אבל קטנה. ניקוי לא עוזר.</b> קצב הצעדים שלך יציב (כ-__CAD__ צעדים לדקה) ונמצא בדיוק בטווח הדופק שלך. הדופק "נתקע" על קצב הצעדים של אותה ריצה קצת יותר מאשר על קצב צעדים של ריצה אחרת (יחס __LK_OWN__, מול __LK_LO__ עד __LK_HI__ ב-20 החלפות). יש כאן עדות לנעילה, אבל מדובר בכאחוז מהזמן. דקות "דבוקות" הן __LK_SHARE__% מהזמן, ורובן צירוף מקרים. אימון בלעדיהן: __LK_D__ פעימות (טווח __LK_DLO__ עד __LK_DHI__), כלומר בלי שינוי. גם הריצות עם רצפים כאלה הן לא אלה עם ההיסט הגדול.</li>
<li><b>תגובת דופק פיזיולוגית: לא שיפרה.</b> נוסף קצב שמגיב מהר בהאצה ולאט בהאטה, ו"חום × זמן" לסחיפה. התוצאות: __KIN_D__ פעימות (טווח __KIN_LO__ עד __KIN_HI__), חום __HEAT_D__, ושניהם יחד __BOTH_D__ (טווח __BOTH_LO__ עד __BOTH_HI__, כלומר <b>גרוע</b> יותר: התאמת-יתר). ממוצעי הקצב הקיימים כבר תופסים את זה.</li>
<li><b>מסנן קלמן: שיפור גדול.</b> במקום ממוצע מצטבר אחד, המסנן מחזיק שני חלקים: רמה של היום שזזה לאט, וסטייה רגעית שדועכת. הוא מתעדכן כל 5 שניות. ההגדרות נבחרו על המחצית המוקדמת של 80% הראשונות, והציון נמדד על המחצית המאוחרת (__KAL_N__ ריצות). בחיזוי דקה קדימה הטעות יורדת מ-__K1_CM__ ל-<b>__K1_K__</b> פעימות. בחיזוי 5 דקות קדימה: מ-__K5_CM__ ל-<b>__K5_K__</b>. שינוי ההגדרות כמעט לא משנה את התוצאה, כך שהיא יציבה.</li>
</ul>
<p><b>הסתייגות חשובה:</b> הכיול והמסנן <b>חוזים</b> את הדופק בהמשך הריצה (שימושי לקצב: "אם תמשיך ככה, תגיע ל-158 בעוד 5 דקות"). הם לא <b>מסבירים</b> אותו: ככל שהמסנן עוקב מקרוב, "הצפוי" מתקרב לנמדד. לכן אחרי ריצה, ההשוואה "מעל או מתחת לצפוי" נעשית מול המודל שלפני הריצה. גם טווחי ה-80% של המסנן רחבים מדי (הם מכילים __COV1__% מהמדידות בדקה קדימה), וצריך לכייל אותם לפני שמציגים אותם.</p>
</div>
<figure class="card"><div class="chart" id="c_kal"></div>
<figcaption>טעות ממוצעת (פעימות) בחיזוי הדופק דקה ו-5 דקות קדימה, מהדקה השנייה של הריצה, על __KAL_N__ ריצות שלא שימשו לבחירת ההגדרות. "בלי כיול" = המודל שלפני הריצה. "ממוצע מצטבר" = הכיול הקיים. קצר יותר = טוב יותר. ריחוף מראה טווח 95% של ההבדל מהכיול הקיים.</figcaption></figure>

<h2>מה המחקר עושה, ואיך להשתפר</h2>
<div class="research">
<div class="card"><h3>מודלים פיזיולוגיים של תגובת הדופק <span class="tag">נבדק אצלך: לא הוסיף</span></h3>
<p>משוואות דיפרנציאליות שבהן הדופק נע לעבר רמה שתלויה בעצימות, עם קבוע זמן של כדקה. אצלנו זה בקירוב: ממוצעי קצב על חלונות של 15 שניות עד 5 דקות. תגובה שונה בהאצה ובהאטה, וסחיפה בחום, לא הוסיפו על זה (ראה "שלושה ניסיונות שיפור").</p>
<p class="src"><a href="https://www.atlantis-press.com/article/1625.pdf">Stirling et al. 2008</a> · <a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC4395265">Zakynthinaki 2015</a></p></div>
<div class="card"><h3>שילוב פיזיולוגיה עם למידת מכונה, מותאם אישית <span class="tag">הכיוון המוביל</span></h3>
<p>Apple אימנו מודל משוואות דופק עם רשת שלומדת "ייצוג כושר" אישי מהאימונים האחרונים: 270,707 אימונים של 7,465 משתמשים. המודל כולל גם מזג אוויר, וחום יכול להעלות את הדופק בעד כ-10%. אצלנו יש אדם אחד, אז ה"ייצוג האישי" הוא הכושר האחרון וההיסט היומי. זה המבנה שכדאי להתקרב אליו.</p>
<p class="src"><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC10651837">Nazaret et al., npj Digital Medicine 2023</a> · <a href="https://machinelearning.apple.com/research/personalized-heartrate">Apple ML Research</a></p></div>
<div class="card"><h3>כיול מתחילת האימון <span class="tag">נבדק אצלך: עובד</span></h3>
<p>מחקר של Apple מצא שכל המודלים משתפרים אחרי שהם רואים את 2 הדקות הראשונות של האימון. אצלך: 10 דקות ראשונות מורידות את טעות הגובה מ-__CAL_BEFORE__ ל-__CAL_AFTER__. <b>שיפור:</b> באפליקציה, החיזוי מתעדכן תוך כדי ריצה.</p>
<p class="src"><a href="https://machinelearning.apple.com/research/personalized-heartrate">Apple ML Research</a></p></div>
<div class="card"><h3>מודל כושר-עייפות (Banister) ומודלי מצב <span class="tag">לשלב הבא</span></h3>
<p>כל אימון מוסיף "כושר" ו"עייפות" שדועכים בקצבים שונים. גרסאות עם מסנן קלמן מעדכנות את ההערכה מאימון לאימון. אצלך ההיסט לא נגרר מריצה לריצה, אז זה לא יסגור את רוב הפער, אבל זה הכלי הנכון ל<b>חיזוי זמני מרוץ</b>.</p>
<p class="src"><a href="https://pubmed.ncbi.nlm.nih.gov/2246166/">Banister/Morton 1990</a> · <a href="https://arxiv.org/pdf/2503.14841">Three-dimensional impulse-response 2025</a></p></div>
<div class="card"><h3>רשתות עמוקות על רצפים (LSTM) <span class="tag">לא מתאים כרגע</span></h3>
<p>FitRec אימן רשת על יותר מ-250,000 אימונים של כאלף רצים. עם 245 ריצות של אדם אחד רשת כזו תלמד בעיקר רעש. עצי החלטה ומודלים פיזיולוגיים מתאימים יותר לכמות כזו.</p>
<p class="src"><a href="https://cseweb.ucsd.edu/%7Ejmcauley/pdfs/www19.pdf">Ni, Muhlstein & McAuley 2019</a></p></div>
<div class="card"><h3>דיוק חיישן היד <span class="tag">החשוד העיקרי בהיסט</span></h3>
<p>מחקרי תיקוף מוצאים שחיישן יד קרוב לרצועת חזה ברוב הפעילויות. אבל הדיוק משתנה לפי סוג הפעילות, והחיישן מפגר במעברים חדים. <b>בדיקה פשוטה:</b> כמה ריצות עם רצועת חזה יגידו כמה מההיסט הוא מדידה.</p>
<p class="src"><a href="https://bmcsportsscimedrehabil.biomedcentral.com/track/pdf/10.1186/s13102-018-0098-0">Sartor et al. 2018</a> · <a href="https://pubmed.ncbi.nlm.nih.gov/29135785/">Horton et al. 2017</a></p></div>
</div>

<h2>הצעדים הבאים</h2>
<div class="card"><ol class="next">
<li><b>להכניס לאפליקציה:</b> המודל כקובץ, החישובים בקוד של האפליקציה, ומסנן הקלמן תוך כדי ריצה (עם טווחים מכוילים).</li>
<li><b>חיזוי זמני מרוץ:</b> מודל כושר-עייפות יחד עם הקצב שאתה מחזיק בכל רמת דופק, נבדק מול המרוצים שלך.</li>
<li><b>רצועת חזה לכמה ריצות</b> (אם תנסה): תגיד כמה מההיסט היומי הוא החיישן.</li>
<li><b>בדיקה הוגנת על ריצות חדשות:</b> המודל מוקפא, וכל ריצה מעכשיו היא בדיקה שהוא לא ראה.</li>
<li><b>אחרי ריצה באפליקציה:</b> "הדופק היה X מעל או מתחת לצפוי, בעיקר בגלל חום / HRV / עומס".</li>
</ol></div>

<details><summary>הטבלאות המלאות (לבדיקה)</summary>__TABLES__</details>
<p class="src">נבנה על ידי tools/model/report.py מתוך model_results.json ו-offsets.parquet. בחירת המודל נעשתה על 80% הראשונות בלבד. ה-20% נבדקו פעמיים: אחרי הבדיקה הראשונה תוקן הטיפול בעצירות, ומעכשיו הן לא ישמשו לשום החלטה.</p>
</main>
<div class="tip" id="tip"></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const tip = document.getElementById('tip');
const NS = 'http://www.w3.org/2000/svg';
function el(tag, attrs, parent){ const e=document.createElementNS(NS,tag); for(const k in attrs) e.setAttribute(k,attrs[k]); if(parent) parent.appendChild(e); return e; }
function txt(parent,x,y,s,attrs={}){ const t=el('text',Object.assign({x,y},attrs),parent); t.textContent=s; return t; }
function showTip(evt, html){ tip.innerHTML=html; tip.style.display='block'; const r=tip.getBoundingClientRect(); let x=evt.pageX+14, y=evt.pageY-r.height-10; if(x+r.width>window.scrollX+innerWidth-8) x=evt.pageX-r.width-14; if(y<window.scrollY+4) y=evt.pageY+16; tip.style.left=x+'px'; tip.style.top=y+'px'; }
function hideTip(){ tip.style.display='none'; }
function svgIn(id,w,h){ const s=el('svg',{viewBox:`0 0 ${w} ${h}`,role:'img'}); document.getElementById(id).appendChild(s); return s; }
function ticks(a,b,n){ const step=Math.pow(10,Math.floor(Math.log10((b-a)/n))); const m=[1,2,2.5,5,10].map(k=>k*step).find(s=>(b-a)/s<=n)||step*10; const out=[]; for(let v=Math.ceil(a/m)*m; v<=b+1e-9; v+=m) out.push(+v.toFixed(6)); return out; }
const fmt=(v,d=1)=>(v>0?'+':'')+v.toFixed(d);

// --- Split strip ---
(function(){ const s=svgIn('split',860,46); const dev=D.dev_runs, hold=D.hold_runs, W=860, wd=W*dev/(dev+hold);
 el('rect',{x:0,y:4,width:wd-2,height:22,rx:4,fill:css('--s1soft')},s); el('rect',{x:wd,y:4,width:W-wd,height:22,rx:4,fill:css('--s1')},s);
 s.setAttribute('viewBox','0 0 860 30');
 document.getElementById('split').insertAdjacentHTML('beforeend',`<div style="display:flex;flex-direction:row-reverse;justify-content:space-between;color:var(--ink2);font-size:13px;direction:rtl"><span>${dev} ריצות לבחירה ולאימון</span><span>${hold} ריצות נשמרו בצד</span></div>`); })();

// --- Models bar chart (horizontal) ---
(function(){ const rows=D.hold.filter(r=>!r.model.startsWith('M6')); const W=860,rowH=40,L=300,R=70,H=rows.length*rowH+30; const s=svgIn('c_models',W,H);
 const max=Math.ceil(Math.max(...rows.map(r=>r.MAE))+1); const x=v=>L+(W-L-R)*v/max;
 ticks(0,max,6).forEach(t=>{ el('line',{x1:x(t),x2:x(t),y1:0,y2:H-24,stroke:css('--grid')},s); txt(s,x(t),H-6,t,{'text-anchor':'middle'}); });
 rows.forEach((r,i)=>{ const y=i*rowH+6, chosen=r.model===D.chosen; const name=D.names[r.model]||r.model;
  txt(s,L-10,y+19,name,{'text-anchor':'end',class:'ink','font-size':13});
  const b=el('rect',{x:L,y,width:x(r.MAE)-L,height:24,rx:4,fill:chosen?css('--s1'):css('--s1soft')},s);
  txt(s,x(r.MAE)+6,y+17,r.MAE.toFixed(1),{class:'ink','font-weight':chosen?700:400});
  const ci=r[Object.keys(r).find(k=>k.startsWith('MAE vs'))];
  const hit=el('rect',{x:0,y:y-4,width:W,height:rowH-4,fill:'transparent'},s);
  hit.addEventListener('mousemove',e=>showTip(e,`<b>${name}</b><br>טעות ממוצעת ${r.MAE.toFixed(2)} פעימות<br>היסט ממוצע לריצה ${r.offset.toFixed(2)}<br>מול "קצב בלבד, עצים": ${ci}`)); hit.addEventListener('mouseleave',hideTip); });
 txt(s,L,H-6,'',{}); })();

// --- One run ---
(function(){ const ex=D.examples[0]; const W=860,H=320,L=44,R=12,T=10,B=34; const s=svgIn('c_run',W,H);
 const xs=ex.t, all=ex.hr.concat(ex.pace_only,ex.chosen).filter(v=>v!=null); const y0=Math.floor(Math.min(...all)/10)*10-5, y1=Math.ceil(Math.max(...all)/10)*10+5, x1=Math.max(...xs);
 const X=v=>L+(W-L-R)*v/x1, Y=v=>T+(H-T-B)*(1-(v-y0)/(y1-y0));
 ticks(y0,y1,6).forEach(t=>{ el('line',{x1:L,x2:W-R,y1:Y(t),y2:Y(t),stroke:css('--grid')},s); txt(s,L-6,Y(t)+4,t,{'text-anchor':'end'}); });
 ticks(0,x1,8).forEach(t=>txt(s,X(t),H-14,t,{'text-anchor':'middle'})); txt(s,(W)/2,H-1,'דקות מתחילת הריצה',{'text-anchor':'middle'}); txt(s,4,T+4,'דופק',{'text-anchor':'start'});
 const series=[['hr','נמדד',css('--neutral'),1.2],['chosen','המודל הנבחר, לפני הריצה',css('--s1'),2],['live','עם כיול תוך כדי ריצה',css('--s2'),2]];
 series.forEach(([k,name,c,w])=>{ let d=''; ex[k].forEach((v,i)=>{ if(v==null) return; const gap=i>0&&xs[i]-xs[i-1]>0.2; d+=(d===''||gap?'M':'L')+X(xs[i]).toFixed(1)+','+Y(v).toFixed(1); }); el('path',{d,fill:'none',stroke:c,'stroke-width':w,'stroke-linejoin':'round'},s); });
 const lg=document.getElementById('lg_run'); series.forEach(([k,name,c])=>{ lg.insertAdjacentHTML('beforeend',`<span><i style="background:${c}"></i>${name}</span>`); });
 const cross=el('line',{y1:T,y2:H-B,stroke:css('--ink2'),'stroke-dasharray':'3 3',visibility:'hidden'},s);
 const hit=el('rect',{x:L,y:T,width:W-L-R,height:H-T-B,fill:'transparent'},s);
 hit.addEventListener('mousemove',e=>{ const p=s.createSVGPoint(); p.x=e.clientX; p.y=e.clientY; const q=p.matrixTransform(s.getScreenCTM().inverse()); const tv=(q.x-L)/(W-L-R)*x1; let i=0,best=1e9; xs.forEach((v,j)=>{ if(Math.abs(v-tv)<best){best=Math.abs(v-tv);i=j;} });
  cross.setAttribute('x1',X(xs[i])); cross.setAttribute('x2',X(xs[i])); cross.setAttribute('visibility','visible');
  const pace=ex.gap[i]>0?(1000/ex.gap[i]/60):null; const ps=pace?`${Math.floor(pace)}:${String(Math.round((pace%1)*60)).padStart(2,'0')} לק"מ`:'-';
  showTip(e,`דקה ${xs[i].toFixed(1)} · קצב מותאם שיפוע ${ps}<br>נמדד <b>${ex.hr[i]}</b> · לפני הריצה ${ex.chosen[i]} · עם כיול ${ex.live[i]}`); });
 hit.addEventListener('mouseleave',()=>{hideTip(); cross.setAttribute('visibility','hidden');}); })();

// --- Effects: dot + interval ---
(function(){ const rows=D.effects.slice(0,14); const W=900,rowH=30,L=380,R=20,H=rows.length*rowH+40; const s=svgIn('c_effects',W,H);
 const lo=Math.min(-1,...rows.map(r=>r.lo)), hi=Math.max(1,...rows.map(r=>r.hi)); const a=Math.floor(lo), b=Math.ceil(hi); const x=v=>L+(W-L-R)*(v-a)/(b-a);
 ticks(a,b,8).forEach(t=>{ el('line',{x1:x(t),x2:x(t),y1:0,y2:H-30,stroke:t===0?css('--ink2'):css('--grid')},s); txt(s,x(t),H-14,t,{'text-anchor':'middle'}); });
 txt(s,(L+W)/2,H,'פעימות לדקה, לכל הריצה (+ = דופק גבוה יותר באותו קצב)',{'text-anchor':'middle'});
 rows.forEach((r,i)=>{ const y=i*rowH+14; txt(s,L-10,y+4,`${r.label} (${r.sd})`,{'text-anchor':'end',class:'ink','font-size':13});
  el('line',{x1:x(r.lo),x2:x(r.hi),y1:y,y2:y,stroke:css('--s1'),'stroke-width':2,'stroke-linecap':'round'},s);
  el('circle',{cx:x(r.est),cy:y,r:5,fill:r.clear?css('--s1'):css('--surface'),stroke:css('--s1'),'stroke-width':2},s);
  const hit=el('rect',{x:0,y:y-rowH/2,width:W,height:rowH,fill:'transparent'},s);
  hit.addEventListener('mousemove',e=>showTip(e,`<b>${r.label}</b><br>עלייה של ${r.sd}: ${fmt(r.est,2)} פעימות<br>טווח 95%: ${fmt(r.lo,2)} עד ${fmt(r.hi,2)}<br>${r.clear?'יש עדות':'לא הוכח בנתונים האלה'}`)); hit.addEventListener('mouseleave',hideTip); }); })();

// --- Histogram of offsets ---
(function(){ const v=D.offsets.map(o=>o.offset); const W=860,H=260,L=40,R=10,T=10,B=40; const s=svgIn('c_hist',W,H);
 const a=-30,b=30,w=2.5; const bins=[]; for(let k=a;k<b;k+=w) bins.push({from:k,n:0}); v.forEach(x=>{ const i=Math.min(bins.length-1,Math.max(0,Math.floor((x-a)/w))); bins[i].n++; });
 const ym=Math.max(...bins.map(b=>b.n)); const X=x=>L+(W-L-R)*(x-a)/(b-a), Y=n=>T+(H-T-B)*(1-n/ym);
 ticks(0,ym,5).forEach(t=>{ el('line',{x1:L,x2:W-R,y1:Y(t),y2:Y(t),stroke:css('--grid')},s); txt(s,L-6,Y(t)+4,t,{'text-anchor':'end'}); });
 bins.forEach(bn=>{ const x0=X(bn.from)+1, x1=X(bn.from+w)-1; if(bn.n>0) el('rect',{x:x0,y:Y(bn.n),width:x1-x0,height:Y(0)-Y(bn.n),rx:3,fill:css('--s1')},s);
  const hit=el('rect',{x:x0-1,y:T,width:x1-x0+2,height:H-T-B,fill:'transparent'},s); hit.addEventListener('mousemove',e=>showTip(e,`היסט ${fmt(bn.from,1)} עד ${fmt(bn.from+w,1)}: <b>${bn.n}</b> ריצות`)); hit.addEventListener('mouseleave',hideTip); });
 ticks(a,b,12).forEach(t=>txt(s,X(t),H-22,t,{'text-anchor':'middle'})); el('line',{x1:X(0),x2:X(0),y1:T,y2:H-B,stroke:css('--ink2'),'stroke-dasharray':'3 3'},s);
 txt(s,(W)/2,H-4,'נמדד פחות חזוי, ממוצע לריצה (פעימות)',{'text-anchor':'middle'}); })();

// --- Calibration scatter ---
(function(){ const pts=D.offsets.filter(o=>o.first10!=null&&o.after10!=null); const W=860,H=380,L=44,R=10,T=10,B=40; const s=svgIn('c_cal',W,H);
 const a=-40,b=40; const X=v=>L+(W-L-R)*(v-a)/(b-a), Y=v=>T+(H-T-B)*(1-(v-a)/(b-a));
 ticks(a,b,8).forEach(t=>{ el('line',{x1:X(t),x2:X(t),y1:T,y2:H-B,stroke:t===0?css('--ink2'):css('--grid')},s); el('line',{x1:L,x2:W-R,y1:Y(t),y2:Y(t),stroke:t===0?css('--ink2'):css('--grid')},s); txt(s,X(t),H-22,t,{'text-anchor':'middle'}); txt(s,L-6,Y(t)+4,t,{'text-anchor':'end'}); });
 el('line',{x1:X(a),y1:Y(D.cal_k*a),x2:X(b),y2:Y(D.cal_k*b),stroke:css('--s2'),'stroke-width':2},s);
 pts.forEach(p=>{ const c=el('circle',{cx:X(Math.max(a,Math.min(b,p.first10))),cy:Y(Math.max(a,Math.min(b,p.after10))),r:4.5,fill:css('--s1'),'fill-opacity':.55,stroke:css('--surface'),'stroke-width':1},s);
  c.addEventListener('mousemove',e=>showTip(e,`${p.date}<br>10 דקות ראשונות: ${fmt(p.first10,1)}<br>המשך: ${fmt(p.after10,1)}`)); c.addEventListener('mouseleave',hideTip); });
 txt(s,(W)/2,H-4,'היסט ב-10 הדקות הראשונות (פעימות)',{'text-anchor':'middle'}); txt(s,L+4,T+12,'היסט בהמשך',{'text-anchor':'start'}); })();

// --- Banister: fitness and fatigue over time ---
(function(){ const B=D.banister.full; const ts=B.start.map(s=>new Date(s).getTime()); const W=860,H=280,L=50,R=12,T=10,B0=36; const s=svgIn('c_ban',W,H);
 const t0=Math.min(...ts), t1=Math.max(...ts), ym=Math.max(...B.F,...B.G)*1.05; const X=t=>L+(W-L-R)*(t-t0)/(t1-t0), Y=v=>T+(H-T-B0)*(1-v/ym);
 ticks(0,ym,5).forEach(t=>{ el('line',{x1:L,x2:W-R,y1:Y(t),y2:Y(t),stroke:css('--grid')},s); txt(s,L-6,Y(t)+4,Math.round(t),{'text-anchor':'end'}); });
 const months=[]; const d=new Date(t0); d.setDate(1); d.setMonth(d.getMonth()+1); while(d.getTime()<=t1){ months.push(new Date(d)); d.setMonth(d.getMonth()+2); }
 months.forEach(m=>txt(s,X(m.getTime()),H-16,`${m.getMonth()+1}/${String(m.getFullYear()).slice(2)}`,{'text-anchor':'middle'}));
 [['F','כושר (דעיכה איטית)',css('--s1')],['G','עייפות (דעיכה מהירה)',css('--s2')]].forEach(([k,name,c])=>{ let p=''; B[k].forEach((v,i)=>{ p+=(i?'L':'M')+X(ts[i]).toFixed(1)+','+Y(v).toFixed(1); }); el('path',{d:p,fill:'none',stroke:c,'stroke-width':2},s);
  document.getElementById('lg_ban').insertAdjacentHTML('beforeend',`<span><i style="background:${c}"></i>${name}</span>`); });
 const cross=el('line',{y1:T,y2:H-B0,stroke:css('--ink2'),'stroke-dasharray':'3 3',visibility:'hidden'},s); const hit=el('rect',{x:L,y:T,width:W-L-R,height:H-T-B0,fill:'transparent'},s);
 hit.addEventListener('mousemove',e=>{ const p=s.createSVGPoint(); p.x=e.clientX; p.y=e.clientY; const q=p.matrixTransform(s.getScreenCTM().inverse()); const tv=t0+(q.x-L)/(W-L-R)*(t1-t0); let i=0,b=1e18; ts.forEach((v,j)=>{ if(Math.abs(v-tv)<b){b=Math.abs(v-tv);i=j;} });
  cross.setAttribute('x1',X(ts[i])); cross.setAttribute('x2',X(ts[i])); cross.setAttribute('visibility','visible'); showTip(e,`${B.start[i].slice(0,10)}<br>כושר ${Math.round(B.F[i])} · עייפות ${Math.round(B.G[i])}`); });
 hit.addEventListener('mouseleave',()=>{hideTip(); cross.setAttribute('visibility','hidden');}); })();

// --- Banister vs simple predictors ---
(function(){ const S=D.banister.scores; const rows=[['past_mean','הממוצע של כל הריצות הקודמות'],['last','הריצה הקודמת'],['banister','מודל כושר-עייפות'],['median_21d','חציון 3 השבועות האחרונים']].map(([k,n])=>({k,n,v:S[k].mae}));
 const W=860,rowH=40,L=300,R=70,H=rows.length*rowH+30; const s=svgIn('c_banbars',W,H); const max=Math.ceil(Math.max(...rows.map(r=>r.v))+1); const x=v=>L+(W-L-R)*v/max;
 ticks(0,max,6).forEach(t=>{ el('line',{x1:x(t),x2:x(t),y1:0,y2:H-24,stroke:css('--grid')},s); txt(s,x(t),H-6,t,{'text-anchor':'middle'}); });
 const best=Math.min(...rows.map(r=>r.v)); rows.forEach((r,i)=>{ const y=i*rowH+6; txt(s,L-10,y+19,r.n,{'text-anchor':'end',class:'ink','font-size':13});
  el('rect',{x:L,y,width:x(r.v)-L,height:24,rx:4,fill:r.v===best?css('--s1'):css('--s1soft')},s); txt(s,x(r.v)+6,y+17,r.v.toFixed(1),{class:'ink','font-weight':r.v===best?700:400});
  const hit=el('rect',{x:0,y:y-4,width:W,height:rowH-4,fill:'transparent'},s); hit.addEventListener('mousemove',e=>showTip(e,`<b>${r.n}</b><br>טעות ממוצעת ${r.v.toFixed(2)} פעימות על ${S[r.k].runs} ריצות`)); hit.addEventListener('mouseleave',hideTip); }); })();

// --- Kalman against the shrunk mean, by horizon ---
(function(){ const H0={'1 min':'דקה קדימה','5 min':'5 דקות קדימה'}; const rows=[]; D.kalman.filter(r=>r['from minute']===2&&H0[r.horizon]).forEach(r=>{
  [['no calibration','בלי כיול'],['shrunk mean','ממוצע מצטבר (הקיים)'],['Kalman','מסנן קלמן']].forEach(([k,n],j)=>rows.push({g:H0[r.horizon],n,v:r[k],best:k==='Kalman',r,first:j===0})); });
 const W=860,rowH=34,gapH=26,L=300,R=70; const H=rows.length*rowH+2*gapH+30; const s=svgIn('c_kal',W,H); const max=Math.ceil(Math.max(...rows.map(r=>r.v))+1); const x=v=>L+(W-L-R)*v/max;
 ticks(0,max,6).forEach(t=>{ el('line',{x1:x(t),x2:x(t),y1:0,y2:H-24,stroke:css('--grid')},s); txt(s,x(t),H-6,t,{'text-anchor':'middle'}); });
 let y=0; rows.forEach(r=>{ if(r.first){ y+=gapH; txt(s,W-R,y-8,r.g,{'text-anchor':'start',direction:'rtl',class:'ink','font-weight':700,'font-size':14}); }
  txt(s,L-10,y+17,r.n,{'text-anchor':'end',class:'ink','font-size':13});
  el('rect',{x:L,y,width:x(r.v)-L,height:22,rx:4,fill:r.best?css('--s1'):css('--s1soft')},s); txt(s,x(r.v)+6,y+16,r.v.toFixed(1),{class:'ink','font-weight':r.best?700:400});
  const hit=el('rect',{x:0,y:y-4,width:W,height:rowH-2,fill:'transparent'},s); const yy=y;
  hit.addEventListener('mousemove',e=>showTip(e,`<b>${r.g} · ${r.n}</b><br>טעות ממוצעת ${r.v.toFixed(2)} פעימות`+(r.best?`<br>מול הממוצע המצטבר: ${fmt(r.r.diff,2)} (95%: ${fmt(r.r.lo,2)} עד ${fmt(r.r.hi,2)})`:''))); hit.addEventListener('mouseleave',hideTip); y+=rowH; }); })();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    R = json.loads((args.data / "reports" / "model_results.json").read_text())
    off = pd.read_parquet(args.data / "dataset" / "offsets.parquet")
    hold = {r["model"]: r for r in R["hold"]}
    ban = json.loads((args.data / "reports" / "banister_pace_resid.json").read_text())
    cal = pd.DataFrame(R["calibration"])
    cal2 = cal[(cal["set"] == "hold-out") & (cal["from minute"] == 2)].iloc[0]
    acts = pd.read_csv(args.data / "dataset" / "activities.csv")
    feats = pd.read_parquet(args.data / "dataset" / "features.parquet", columns=["run", "since_prev_end_min"]).drop_duplicates("run")
    prev_n = int((feats["since_prev_end_min"] < 30).sum())
    ab = pd.read_csv(args.data / "reports" / "ablation_banister_prev.csv").set_index("variant")
    imp = json.loads((args.data / "reports" / "improve.json").read_text())
    lk, kin = imp["lock"], {r["variant"]: r for r in imp["kinetics"]}
    kal = {(r["horizon"], r["from minute"]): r for r in imp["kalman"]}
    pm = lambda v: f"{v:+.2f}".replace("-0.00", "0.00").replace("+0.00", "0.00")

    eff = []
    for r in R["effects"]:
        name, unit = INPUTS.get(r["input"], (r["input"], "{:.2f}"))
        eff.append({"label": name, "sd": unit.format(r["SD of input"]), "est": r["bpm per 1 SD"], "lo": r["2.5%"], "hi": r["97.5%"], "clear": r["clear"] == "yes"})

    c = off.dropna(subset=["offset_first10", "offset_after10"])
    k = float((c["offset_first10"] * c["offset_after10"]).sum() / (c["offset_first10"] ** 2).sum())
    cal_r = float(np.corrcoef(c["offset_first10"], c["offset_after10"])[0, 1])
    before = float(c["offset_after10"].abs().mean())
    after = float((c["offset_after10"] - k * c["offset_first10"]).abs().mean())
    o = off.sort_values("date")["offset"].to_numpy()
    lag = float(np.corrcoef(o[:-1], o[1:])[0, 1])

    data = {
        "dev_runs": R["dev_runs"], "hold_runs": R["hold_runs"], "dev_from": R["dev_from"], "dev_to": R["dev_to"], "chosen": R["chosen"],
        "names": NAMES, "hold": R["hold"], "examples": R["examples"], "effects": eff, "cal_k": k,
        "banister": {"full": ban["full"], "scores": ban["scores"]}, "kalman": imp["kalman"],
        "offsets": [{"date": str(pd.Timestamp(r.date).date()), "offset": r.offset, "first10": None if pd.isna(r.offset_first10) else r.offset_first10,
                     "after10": None if pd.isna(r.offset_after10) else r.offset_after10} for r in off.itertuples()],
    }

    def tbl(rows, cols):
        head = "".join(f"<th>{c}</th>" for c in cols)
        body = "".join("<tr>" + "".join(f"<td class='num'>{r[c]:.2f}</td>" if isinstance(r[c], float) else f"<td>{r[c]}</td>" for c in cols) + "</tr>" for r in rows)
        return f"<table><tr>{head}</tr>{body}</table>"

    ci_col = [c for c in R["cv"][0] if c.startswith("MAE vs")][0]
    tables = (f"<h3>80% הראשונות, חלוקה ל-5 לפי ריצות</h3>{tbl(R['cv'], ['model', 'runs', 'MAE', 'offset', ci_col])}"
              f"<h3>80% הראשונות, קדימה בזמן (כל בלוק נחזה רק מריצות קודמות)</h3>{tbl(R['walk_forward'], ['model', 'runs', 'MAE', 'offset', ci_col])}"
              f"<h3>20% האחרונות, פעם אחת</h3>{tbl(R['hold'], ['model', 'runs', 'MAE', 'offset', ci_col])}"
              f"<h3>מה כל קבוצת קלטים תורמת (המודל בן שתי השכבות)</h3>{tbl(R['ablation'], ['model', 'runs', 'MAE', 'offset', [c for c in R['ablation'][0] if c.startswith('MAE vs')][0]])}")

    rep = {
        "__DATE_RANGE__": f"{R['runs']} ריצות, {R['dev_from']} עד {R['hold_to']}",
        "__BEST__": f"{hold[R['chosen']]['MAE']:.1f}", "__PACE__": f"{hold['M2 pace, trees']['MAE']:.1f}", "__GUESS__": f"{hold['M0 average']['MAE']:.1f}",
        "__RUNS__": str(R["runs"]), "__STEPS__": f"{R['steps']:,}", "__DEV__": str(R["dev_runs"]), "__HOLD__": str(R["hold_runs"]),
        "__DEV_FROM__": R["dev_from"], "__DEV_TO__": R["dev_to"], "__HOLD_FROM__": R["hold_from"], "__HOLD_TO__": R["hold_to"],
        "__EX_DATE__": R["examples"][0]["date"], "__OFF_ABS__": f"{off['offset'].abs().mean():.1f}", "__LAG__": f"{lag:.2f}",
        "__CAL_R__": f"{cal_r:.2f}", "__CAL_BEFORE__": f"{before:.1f}", "__CAL_AFTER__": f"{after:.1f}", "__CAL_K__": f"{k:.2f}",
        "__TABLES__": tables, "__LIVE__": f"{cal2['live']:.1f}", "__CAL_HB__": f"{cal2['before']:.1f}", "__CAL_HL__": f"{cal2['live']:.1f}",
        "__AB_B__": f"{ab.loc['M3 without Banister', 'vs all']:.2f}", "__AB_B_LO__": f"{ab.loc['M3 without Banister', 'lo']:.2f}",
        "__AB_B_HI__": f"{ab.loc['M3 without Banister', 'hi']:.2f}", "__AB_P__": f"{ab.loc['M3 without previous activity', 'vs all']:+.2f}".replace('-0.00', '0.00').replace('+0.00', '0.00'),
        "__N0_S__": str(int(R["calibration_n0"]) * 5), "__PREV_N__": str(prev_n),
        "__CAD__": f"{lk['cadence_median']:.0f}", "__LK_OWN__": f"{lk['ratio_own']:.2f}", "__LK_LO__": f"{lk['ratio_perm_lo']:.2f}", "__LK_HI__": f"{lk['ratio_perm_hi']:.2f}",
        "__LK_SHARE__": f"{100 * lk['glued_share']:.1f}", "__LK_D__": pm(lk["diff"]), "__LK_DLO__": pm(lk["lo"]), "__LK_DHI__": pm(lk["hi"]),
        "__KIN_D__": pm(kin["on/off kinetics"]["diff"]), "__KIN_LO__": pm(kin["on/off kinetics"]["lo"]), "__KIN_HI__": pm(kin["on/off kinetics"]["hi"]),
        "__HEAT_D__": pm(kin["heat × time"]["diff"]), "__BOTH_D__": pm(kin["both"]["diff"]), "__BOTH_LO__": pm(kin["both"]["lo"]), "__BOTH_HI__": pm(kin["both"]["hi"]),
        "__KAL_N__": str(imp["kalman_runs"]["test"]), "__K1_CM__": f"{kal[('1 min', 2)]['shrunk mean']:.1f}", "__K1_K__": f"{kal[('1 min', 2)]['Kalman']:.1f}",
        "__K5_CM__": f"{kal[('5 min', 2)]['shrunk mean']:.1f}", "__K5_K__": f"{kal[('5 min', 2)]['Kalman']:.1f}", "__COV1__": f"{100 * kal[('1 min', 2)]['cover80']:.0f}",
        "__TAU1__": str(int(ban["full"]["tau1"])), "__TAU2__": str(int(ban["full"]["tau2"])),
        "__B_BAN__": f"{ban['scores']['banister']['mae']:.1f}", "__B_MED__": f"{ban['scores']['median_21d']['mae']:.1f}", "__B_N__": str(ban["scores"]["banister"]["runs"]), "__DATA__": json.dumps(data, ensure_ascii=False).replace("</", "<\\/"),
    }
    page = PAGE
    for a, b in rep.items():
        page = page.replace(a, b)
    out = args.data / "reports" / "run_model_report.html"
    out.write_text(page, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
