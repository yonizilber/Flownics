"""The findings as a short scientific report (Hebrew, right to left): abstract, data, methods, results with
numbered figures, comparison with published work (with the differences in conditions), limitations.

Reads <data>/reports/{insights,model_results,fitness,recovery_drift}.json; writes
<data>/reports/run_science.html — self-contained, light and dark. Chart helpers come from insights_report.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import insights_report as IR

CSS = IR.CSS.replace("</style>", """
table.lit td,table.lit th{vertical-align:top;padding:7px 6px;font-size:13.5px;text-align:right}
table.lit td:first-child{font-weight:600}
.abstract{font-size:15.5px;line-height:1.75}
figure .fig{font-weight:700}
ol.lim li,ul.lim li{margin-bottom:6px}
</style>""")

PAGE = r"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>דופק בריצה אצל רץ אחד: מה אפשר ללמוד משנתיים של נתוני שעון</title>
<style>__CSS__</head><body><main>
<h1>דופק בריצה אצל רץ אחד: מה אפשר ללמוד משנתיים של נתוני שעון</h1>
<p class="sub">דוח מחקר · <span class="num">__RUNS__</span> ריצות, <span class="num">__FROM__</span> עד <span class="num">__TO__</span> · מחקר תצפיתי על אדם אחד (N=1)</p>

<div class="card abstract"><h3>תקציר</h3>
<p><b>רקע:</b> שעוני ספורט מודדים דופק, קצב, שינה ועומס, אבל לרוב מציגים אותם בנפרד. שאלנו כמה מהדופק בריצה אפשר לחזות מהקצב ומהידוע על היום, מה משפיע עליו, ואם אפשר להפיק ממנו מדד כושר מריצות רגילות.
<b>שיטות:</b> <span class="num">__RUNS__</span> ריצות חוץ מתועדות בשעון Garmin עם חיישן דופק בפרק כף היד, מצורפות לנתוני שינה, עומס ומזג אוויר. מודל עצי החלטה בחלוקה לפי ריצות שלמות. 20% הריצות האחרונות נשמרו לבדיקה אחת בסוף.
<b>תוצאות:</b> טעות חציונית לריצה של <b class="num">__E_PRE__</b> פעימות לפני הריצה, ו-<b class="num">__E_LIVE__</b> עם כיול תוך כדי ריצה (מחקר של Apple על 270 אלף אימונים: <span class="num">6.1</span>). חום הוא הגורם החיצוני החזק ביותר: כ-<span class="num">__HEAT_GAP__</span> פעימות בין <span class="num">15–20°</span> ל-<span class="num">30°</span> ומעלה, וסחיפת הדופק בתוך הריצה כמעט מוכפלת בחום. הקצב בדופק קבוע (<span class="num">150</span>) עוקב אחרי חיזוי ה-10 ק"מ של Garmin לפי חודשים (ρ=<span class="num">__RHO__</span>).
<b>מסקנה:</b> ריצה בודדת רועשת, אבל ממוצעים של שבועות נותנים מגמת כושר והשפעות תנאים שתואמות את הספרות בכיוון ובסדר הגודל.</p></div>

<h2>1. נתונים</h2>
<div class="card"><ul class="points">
<li><b>ריצות:</b> קובצי FIT מקוריים של Garmin Fenix 6 (חיישן אופטי בפרק כף היד), ריצות חוץ באורך <span class="num">10</span> דקות ומעלה. כל ריצה מחולקת לצעדים של <span class="num">5</span> שניות: קצב מתוקן לשיפוע, שיפוע, זמן מההתחלה, עצירות.</li>
<li><b>היום שלפני:</b> שינה (משך, שלבים, ציון), HRV בלילה, דופק מנוחה, סטרס וצעדים ביום הקודם, עומס אימונים (TRIMP) ומודל כושר-עייפות (Banister).</li>
<li><b>מזג אוויר:</b> ERA5 (Open-Meteo) לשעת הריצה, במיקום מעוגל ל-<span class="num">0.1°</span> (כ-<span class="num">10</span> ק"מ): טמפרטורה, טמפרטורה מורגשת, נקודת טל, רוח, קרינה.</li>
<li><b>חלוקה:</b> <span class="num">__DEV__</span> הריצות הראשונות לפיתוח ולכל ההחלטות; <span class="num">__HOLD__</span> האחרונות (<span class="num">__HOLD_FROM__</span> ואילך) לבדיקה אחת של המודל הסופי.</li>
</ul></div>

<h2>2. שיטות</h2>
<div class="card"><ul class="points">
<li><b>חיזוי הדופק:</b> מודל עצי החלטה (LightGBM), מוגבל כך שדופק לא יורד כשהקצב עולה. נבדק בחלוקה ל-5 לפי ריצות שלמות, כך שאף ריצה לא נמצאת גם באימון וגם בבדיקה. השוואה למודל של קצב בלבד ולניחוש הממוצע. "כיול תוך כדי ריצה": מסנן קלמן שמעדכן את הרמה של היום מהדופק שכבר נמדד.</li>
<li><b>מה משפיע:</b> (א) הזזת כל קלט מהאחוזון ה-10 ל-90 ומדידת השינוי בחיזוי. (ב) הוצאת כל קבוצת קלטים ובדיקה אם הטעות עולה. טווח 95% מ-bootstrap על ריצות.</li>
<li><b>חום:</b> לכל ריצה, הדופק הממוצע מעל או מתחת לצפוי לפי הקצב בלבד, מהדקה ה-5, מול הטמפרטורה המורגשת.</li>
<li><b>סחיפה:</b> בתוך כל ריצה, מהדקה ה-10 ולפחות 2 דקות אחרי עצירה: הדופק בניכוי הקצב והשיפוע, מול הזמן. השיפוע = פעימות ל-10 דקות.</li>
<li><b>קצב בדופק 150:</b> עקומת דופק-קצב של המודל (מישור, קצב אחיד, דקה 20). כל ריצה מוזזת לפי הסטייה שלה מהעקומה, והקצב שבו הייתה מגיעה ל-<span class="num">150</span> נקרא ממנה. מגמה: חציון 4 שבועות, מתוקן לחום.</li>
<li><b>התאוששות בעצירות:</b> השעון לא רושם בזמן עצירה, אבל הדופק הראשון אחרי ההמשך מראה כמה ירד. מודל: השהיה, ואחריה ירידה מעריכית.</li>
</ul></div>

<h2>3. תוצאות</h2>
<h3>3.1 כמה מהדופק ניתן לחיזוי</h3>
<figure class="card"><div class="chart" id="c_cmp"></div>
<figcaption><span class="fig">איור 1.</span> טעות טיפוסית בפעימות לדקה (קצר = טוב). פס דק = רבעונים, כשידועים. שתי השורות העליונות: המודל, על ריצות שלא ראה (<span class="num">__DEV__</span> ריצות). השורות התחתונות: גבולות של המדידה עצמה, מהספרות.</figcaption></figure>
<figure class="card"><div class="chart" id="c_ladder"></div>
<figcaption><span class="fig">איור 2.</span> טעות ממוצעת על <span class="num">__HOLD__</span> הריצות האחרונות, שלא שימשו לשום החלטה, לפי שכבות מידע. רוב השיפור מגיע מהקצב ומהכיול תוך כדי ריצה; הידע על היום מוסיף כ-<span class="num">__DAY_GAIN__</span> פעימות (טווח <span class="num">__DAY_CI__</span>).</figcaption></figure>

<h3>3.2 מה משפיע על הדופק</h3>
<div class="card"><table class="f"><tr><th>גורם</th><th>גודל ההשפעה</th><th>משפר חיזוי?</th></tr>__FACTORS__</table>
<p class="src">"משפר חיזוי" = הוצאת הגורם מגדילה את הטעות על ריצות שהמודל לא ראה, בטווח 95% שלא חוצה את האפס. בסוגריים: כמה פעימות הטעות עולה בלעדיו.</p></div>

<h3>3.3 חום: רמת הדופק והסחיפה</h3>
<figure class="card"><div class="chart" id="c_heat"></div>
<figcaption><span class="fig">איור 3.</span> הדופק הממוצע מעל הצפוי לפי הקצב בלבד, בקבוצות של טמפרטורה מורגשת (ממוצע ± 95%). שיפוע ליניארי: <span class="num">__HEAT__</span> פעימות למעלה (<span class="num">__HEAT_CI__</span>), אבל הקשר לא ליניארי: שטוח עד כ-<span class="num">25°</span> ותלול מעליו.</figcaption></figure>
<figure class="card"><div class="chart" id="c_drift"></div>
<figcaption><span class="fig">איור 4.</span> סחיפת דופק: כמה הדופק עולה בכל 10 דקות באותו קצב ושיפוע, לפי טמפרטורה מורגשת (ממוצע ± 95%, <span class="num">__DRIFT_RUNS__</span> ריצות של 20 דקות ומעלה). בקור כ-<span class="num">__DRIFT_COOL__</span>, מעל <span class="num">25°</span> כ-<span class="num">__DRIFT_HOT__</span>. התוצאה כמעט לא משתנה כשמנכים את הקצב במקדם גבוה יותר (בדיקת רגישות).</figcaption></figure>

<h3>3.4 מדד כושר מריצות רגילות</h3>
<figure class="card"><div class="legend" id="lg_t"></div><div class="chart" id="c_t"></div>
<figcaption><span class="fig">איור 5.</span> הקצב שבו הדופק היה מגיע ל-<span class="num">150</span> בתנאים קבועים. נקודה = ריצה; קו = חציון 4 שבועות, מתוקן לחום (כאילו <span class="num">20°</span>). למעלה = מהר יותר. ריצה בודדת: ±<span class="num">__NOISE__</span> שניות לק"מ (מתאם בין שני חצאי הריצה <span class="num">__SPLIT__</span>). לפי חודשים: מתאם <span class="num">__RHO__</span> (<span class="num">__RHO_CI__</span>) עם חיזוי ה-10 ק"מ של Garmin, ו-<span class="num">__RHO_VO2__</span> עם ה-VO2max שלו.</figcaption></figure>

<h3>3.5 התאוששות בעצירות</h3>
<figure class="card"><div class="legend" id="lg_r"></div><div class="chart" id="c_rec"></div>
<figcaption><span class="fig">איור 6.</span> כל נקודה היא עצירה בריצה (<span class="num">__STOPS__</span> עצירות ב-<span class="num">__STOP_RUNS__</span> ריצות): אורך העצירה (ציר אופקי) מול הירידה בדופק בפעימות (ציר אנכי). מוצגות עצירות עד 2 דקות. הקו: המודל, לעצירה שמתחילה בדופק <span class="num">150</span>. אחרי השהיה של כ-<span class="num">__LAG__</span> שניות (<span class="num">__LAG_CI__</span>), הדופק יורד כ-<span class="num">__D30__</span> פעימות ב-30 שניות וכ-<span class="num">__D60__</span> בדקה. חצי מהעצירות קצרות מ-<span class="num">__STOP_MED__</span> שניות.</figcaption></figure>
<div class="card"><p>המודל מנבא את הדופק אחרי עצירה של <span class="num">30–60</span> שניות בטעות של <span class="num">__R_MAE__</span> פעימות, לעומת <span class="num">__R_NAIVE__</span> בהנחה "לא ירד". אבל רק <span class="num">__LONG__</span> עצירות ארוכות מ-<span class="num">30</span> שניות: לא מספיק כדי לעקוב אחרי התאוששות כמדד כושר לאורך זמן.</p></div>

<h3>3.6 החיזוי ההפוך</h3>
<div class="card"><p>חיזוי הקצב מתוך הדופק (בלי לראות את הקצב) טועה בכ-<b class="num">__REV__%</b>, חציון <span class="num">__REV_S__</span> שניות לק"מ. חיזוי הדופק מתוך הקצב טועה ב-<span class="num">__FWD__%</span>. שימוש בדופק של 2 הדקות הבאות מוריד רק ל-<span class="num">__REV_F__%</span>, כך שהקושי הוא בעיקר הרמה היומית של הדופק, לא האיחור שלו.</p></div>

<h2>4. השוואה לספרות</h2>
<div class="card"><table class="lit">
<tr><th>ממצא</th><th>כאן</th><th>בספרות</th><th>הבדל בתנאים</th></tr>
<tr><td>טעות חיזוי לאימון</td><td><span class="num">__E_PRE__</span> (כיול: <span class="num">__E_LIVE__</span>)</td><td><span class="num">6.1</span> (רבעונים <span class="num">4.4–8.8</span>) [1]</td><td>שם: 270 אלף אימונים של אנשים רבים, המודל לומד כל משתמש מההיסטוריה שלו. כאן: אדם אחד.</td></tr>
<tr><td>רעש חיישן יד בריצה</td><td>לא נמדד</td><td>כ-<span class="num">6.5</span> מול רצועת חזה [2]</td><td>שעון Garmin אחר, אותה טכנולוגיה.</td></tr>
<tr><td>שונות יומית באותה מהירות</td><td>הטעות לפני ריצה כוללת אותה</td><td><span class="num">5±2</span> פעימות [3]</td><td>מעבדה, רצועת חזה, תנאים קבועים.</td></tr>
<tr><td>חום, רמת הדופק</td><td>כ-<span class="num">__HEAT_GAP__</span> פעימות (כ-<span class="num">__HEAT_PCT__%</span>) בין <span class="num">15–20°</span> ל-<span class="num">30°</span> ומעלה</td><td>עד כ-<span class="num">10%</span> [1]</td><td>שניהם תצפיתיים; כאן החום חופף לעונה ולשעה.</td></tr>
<tr><td>סחיפה בחום</td><td><span class="num">__DRIFT_COOL__</span> בקור, <span class="num">__DRIFT_HOT__</span> מעל <span class="num">25°</span> (ל-10 דק')</td><td>כ-<span class="num">1</span> ב-<span class="num">22°</span>, כ-<span class="num">5–6</span> ב-<span class="num">35°</span> (ל-10 דק') [4,5]</td><td>שם: אופניים במעבדה, עוצמה קבועה, <span class="num">15–45</span> דקות. כאן: ריצת חוץ עם שמש ושיפועים. הכיוון זהה; בקור הסחיפה כאן גבוהה יותר.</td></tr>
<tr><td>דופק בעומס תת-מרבי כמדד כושר</td><td>ρ=<span class="num">__RHO__</span> מול חיזוי Garmin</td><td>r=<span class="num">0.51–0.88</span> מול שינויי כושר [3]</td><td>שם: מבחן סטנדרטי וכושר שנמדד במעבדה. כאן: ריצות רגילות, והמדד להשוואה הוא הערכה של Garmin.</td></tr>
<tr><td>התאוששות דופק</td><td>כ-<span class="num">__D60__</span> פעימות בדקה מ-<span class="num">150</span></td><td>מדד מקובל למעקב אימונים [6]</td><td>שם: פרוטוקול קבוע אחרי מאמץ. כאן: עצירות אקראיות וקצרות. לא משווים מספרים.</td></tr>
</table></div>

<h2>5. מגבלות</h2>
<div class="card"><ul class="points lim">
<li><b>אדם אחד.</b> הממצאים מתארים רץ אחד ולא אוכלוסייה.</li>
<li><b>תצפיתי.</b> חום, עונה, שעה ועומס משתנים יחד. ההשפעות הן קשרים מנוקים ככל האפשר, לא ניסוי.</li>
<li><b>חיישן יד.</b> לא הייתה רצועת חזה להשוואה; חלק מהטעות הוא החיישן.</li>
<li><b>מדד הכושר להשוואה</b> הוא הערכה של Garmin, לא מבחן מעבדה. מתאם עם הערכה אחרת לא מוכיח דיוק.</li>
<li><b>עצירות קצרות:</b> מספיקות למודל ההתאוששות, לא למגמה.</li>
<li><b>סחיפה ומצב כושר:</b> לא נמצא קשר בין הסחיפה (בניכוי חום) לקצב בדופק 150 (ρ=<span class="num">__DRIFT_FIT__</span>, <span class="num">__DRIFT_FIT_CI__</span>). ייתכן שהמדידה לכל ריצה רועשת מדי.</li>
</ul></div>

<h2>6. מסקנות</h2>
<div class="card"><ol class="next">
<li>דופק בריצה ניתן לחיזוי ברמה הקרובה למחקר גדול ולרעש המדידה; רוב הטעות שנשארת היא רמה יומית שנתפסת בדקות הראשונות.</li>
<li>אחרי הקצב, החום הוא הגורם החזק ביותר. הוא מעלה גם את רמת הדופק וגם את הסחיפה, ובצורה לא ליניארית מעל כ-<span class="num">25°</span>.</li>
<li>שינה, HRV ועומס אימונים לא שיפרו חיזוי באופן מובהק, למרות שהם מוצגים בשעונים כמדדי מוכנות.</li>
<li>הקצב בדופק קבוע הוא מדד כושר שימושי ממוצעים של שבועות, לא מריצה אחת.</li>
</ol></div>

<details open><summary>מקורות</summary><ol class="points src">
<li><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC10651837">Nazaret A. et al. (2023), npj Digital Medicine</a> — מודל דופק לאימון, 270,707 אימונים.</li>
<li><a href="https://www.biorxiv.org/content/10.1101/2022.09.29.510075v1">Thomas et al. (טרום פרסום)</a> — שעוני יד מול Polar H10 בריצה.</li>
<li><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC9940993">סקירה שיטתית על דופק בעומס תת-מרבי</a> — כולל Lamberts et al. 2004.</li>
<li><a href="https://pubmed.ncbi.nlm.nih.gov/15692320">Wingo J.E. et al. (2005), Med Sci Sports Exerc</a> — סחיפה ב-<span class="num">35°</span>: <span class="num">151→169</span> פעימות בין דקה 15 ל-45.</li>
<li><a href="https://openscholar.uga.edu/record/18030/files/lafrenz_andrew_j_200405_ms.pdf">Lafrenz A.J. (2004), עבודת תזה, University of Georgia</a> — <span class="num">16</span> פעימות ב-<span class="num">35°</span> מול <span class="num">3</span> ב-<span class="num">22°</span>, דקה 15 עד 45.</li>
<li><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC3936188">Buchheit M. (2014), Frontiers in Physiology</a> — מעקב אימונים באמצעות מדדי דופק.</li>
</ol></details>
<p class="src">הקוד: tools/model במאגר Flownics. הנתונים האישיים לא במאגר.</p>
</main>
<div class="tip" id="tip"></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
__JS__
bars('c_cmp',cmpRows(D.ins),12);
bars('c_ladder',D.ladder.map((r,i)=>({n:r.n,v:r.v,c:i===D.ladder.length-1?css('--s1'):css('--s1soft'),bold:i===D.ladder.length-1,tip:`${r.n}<br>טעות ממוצעת ${r.v.toFixed(2)} פעימות`})),16);
bandChart('c_heat',heatRows(D.ins),heatTip,{signed:1});
bandChart('c_drift',D.rd.drift.bands.map(b=>({band:b.band,runs:b.runs,v:b.mean,se:b.se})),
 b=>`${b.band}° מורגש · ${b.runs} ריצות<br>סחיפה ממוצעת: <b>${b.v.toFixed(1)}</b> פעימות ל-10 דקות<br>טווח 95%: ${(b.v-1.96*b.se).toFixed(1)} עד ${(b.v+1.96*b.se).toFixed(1)}`,{step:2});
paceTrend('c_t','lg_t',D.fit.per_run);
// Recovery: stops as dots (length vs drop), the model's curve from HR 150.
(function(){ const S=D.rd.stops, P=S.points.filter(p=>p.stop_s<=120); const W=880,H=300,L=50,R=16,T=12,B=40; const s=svgIn('c_rec',W,H);
 const lo=-5, hi=Math.max(30,Math.ceil(Math.max(...P.map(p=>p.drop))/5)*5); const X=v=>L+(W-L-R)*v/120, Y=v=>T+(H-T-B)*(1-(Math.max(lo,Math.min(hi,v))-lo)/(hi-lo));
 for(let v=0;v<=hi;v+=10){ el('line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:v===0?css('--ink2'):css('--grid')},s); txt(s,L-8,Y(v)+4,v,{'text-anchor':'end'}); }
 for(let t=0;t<=120;t+=15) txt(s,X(t),H-22,t,{'text-anchor':'middle'});
 P.forEach(p=>{ const c=el('circle',{cx:X(p.stop_s),cy:Y(p.drop),r:4,fill:css('--neutral'),'fill-opacity':.45},s);
  c.addEventListener('mousemove',e=>showTip(e,`עצירה של ${Math.round(p.stop_s)} שניות<br>דופק בעצירה ${Math.round(p.hr_stop)}, ירד ב-<b>${Math.round(p.drop)}</b>`)); c.addEventListener('mouseleave',hideTip); });
 let d=''; S.curve.filter(c=>c.s<=120).forEach((c,i)=>{ d+=(i?'L':'M')+X(c.s).toFixed(1)+','+Y(c.from150).toFixed(1); }); el('path',{d,fill:'none',stroke:css('--s1'),'stroke-width':2.4},s);
 txt(s,W/2,H-4,'אורך העצירה (שניות)',{'text-anchor':'middle'});
 document.getElementById('lg_r').innerHTML=`<span><i style="background:${css('--neutral')}"></i>עצירה</span><span><i style="background:${css('--s1')}"></i>המודל, מדופק 150</span>`; })();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    rep = args.data / "reports"
    ins = json.loads((rep / "insights.json").read_text())
    res = json.loads((rep / "model_results.json").read_text())
    fit = json.loads((rep / "fitness.json").read_text())
    rd = json.loads((rep / "recovery_drift.json").read_text())
    hold = {r["model"]: r for r in res["hold"]}
    cal = [c for c in res["calibration"] if c["set"] == "hold-out" and c["from minute"] == 2][0]
    ladder = [{"n": "ניחוש: הדופק הממוצע", "v": hold["M0 average"]["MAE"]}, {"n": "מהקצב בלבד", "v": hold["M2 pace, trees"]["MAE"]},
              {"n": "קצב + מה שידוע על היום", "v": hold["M3 pace + day, trees"]["MAE"]}, {"n": "+ כיול תוך כדי ריצה", "v": cal["live"]}]
    day = hold["M3 pace + day, trees"]["MAE vs M2 (95% CI)"]  # e.g. "-1.53 [-2.56, -0.58]"
    gain = day.split(" ")[0].lstrip("-")
    ci = day[day.index("[") + 1: day.index("]")].replace("-", "").split(", ")
    heat = ins["heat"]
    hb = {b["band"]: b for b in heat["bands"]}
    gap = hb["30+"]["offset"] - hb["15–20"]["offset"]
    dr = rd["drift"]
    db = {b["band"]: b for b in dr["bands"]}
    cool = (db["<15"]["median"] + db["15–20"]["median"]) / 2
    hot = (db["25–30"]["median"] + db["30+"]["median"]) / 2
    st = rd["stops"]
    mid = [b for b in st["by_len"] if b["band"] == "30–60"][0]
    rv = {v["variant"]: v for v in ins["reverse"]["variants"]}
    g = fit["vs_garmin"]
    grp = {r["group"]: r for r in ins["groups"]}
    slope = fit["slope_bpm_per_ms"]

    def sure(name):
        r = grp[name]
        return f'{"✔ כן" if r["lo"] > 0 else "✖ לא הוכח"} <span class="num">({r["worse_without"]:+.2f})</span>'

    rows = [("קצב", f'כ-<span class="num">+{slope * (1000 / 330 - 1000 / 360):.0f}</span> פעימות לכל חצי דקה לק"מ (סביב <span class="num">6:00</span>)', "✔ כן"),
            ("חום", f'<span class="num">+{heat["bpm_per_c"]:.1f}</span> למעלה; לא ליניארי', sure("weather")),
            ("זמן בריצה (סחיפה)", f'<span class="num">+{ins["drift"]["bpm_per_10min"]:.1f}</span> ל-10 דקות (<span class="num">{ins["drift"]["lo"]:.1f}–{ins["drift"]["hi"]:.1f}</span>)', "✔ כן"),
            ("כושר-עייפות (Banister)", "קטנה", sure("fitness-fatigue (Banister)")),
            ("דופק מנוחה, סטרס, צעדים", "קטנה", sure("resting HR, stress, steps")),
            ("שינה", "קטנה", sure("sleep")), ("HRV", "כמעט אפס", sure("HRV")),
            ("עומס אימונים", "כמעט אפס", sure("training load")),
            ("כל מה שידוע על היום יחד", "", sure("all day inputs"))]
    factors = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in rows)
    data = {"ins": ins, "ladder": ladder, "fit": {"per_run": fit["per_run"]}, "rd": {"drift": {"bands": dr["bands"]}, "stops": {"points": st["points"], "curve": st["curve"]}}}
    f1 = lambda v: f"{v:.1f}"
    rep_ = {
        "__CSS__": CSS, "__JS__": IR.JS, "__RUNS__": str(res["runs"]), "__FROM__": res["dev_from"], "__TO__": res["hold_to"],
        "__DEV__": str(res["dev_runs"]), "__HOLD__": str(res["hold_runs"]), "__HOLD_FROM__": res["hold_from"],
        "__E_PRE__": f1(ins["per_run"]["median"]), "__E_LIVE__": f1(ins["per_run"]["median_live"]),
        "__DAY_GAIN__": gain, "__DAY_CI__": f"{ci[1]}–{ci[0]}" if float(ci[1]) < float(ci[0]) else f"{ci[0]}–{ci[1]}",
        "__FACTORS__": factors, "__HEAT__": f"{heat['bpm_per_c']:.2f}", "__HEAT_CI__": f"{heat['lo']:.2f}–{heat['hi']:.2f}",
        "__HEAT_GAP__": f"{gap:.0f}", "__HEAT_PCT__": f"{100 * gap / 150:.0f}",
        "__DRIFT_RUNS__": str(dr["dev_runs"]), "__DRIFT_COOL__": f1(cool), "__DRIFT_HOT__": f1(hot),
        "__DRIFT_FIT__": f"{dr['fitness_rho']:.2f}", "__DRIFT_FIT_CI__": f"{dr['fitness_rho_ci'][0]:.2f} עד {dr['fitness_rho_ci'][1]:.2f}",
        "__NOISE__": f"{fit['split_half_sd_s_km']:.0f}", "__SPLIT__": f"{fit['split_half_r']:.2f}",
        "__RHO__": f"{g['garmin_10k_speed']['rho']:.2f}", "__RHO_CI__": f"{g['garmin_10k_speed']['lo']:.2f}–{g['garmin_10k_speed']['hi']:.2f}",
        "__RHO_VO2__": f"{g['vo2max']['rho']:.2f}",
        "__STOPS__": str(st["stops"]), "__STOP_RUNS__": str(st["runs"]), "__STOP_MED__": f"{st['median_len_s']:.0f}",
        "__LAG__": f"{st['lag_s']:.0f}", "__LAG_CI__": f"{st['ci']['lag_s'][0]:.0f}–{st['ci']['lag_s'][1]:.0f}",
        "__D30__": f"{st['drop_30s_from_150']:.0f}", "__D60__": f"{st['drop_60s_from_150']:.0f}",
        "__R_MAE__": f1(mid["mae_model"]), "__R_NAIVE__": f1(mid["mae_no_drop"]), "__LONG__": str(st["long_stops_30s"]),
        "__REV__": f"{rv['past heart rate only (during a run)']['mae_pct']:.1f}", "__REV_S__": f"{rv['past heart rate only (during a run)']['median_s_km']:.0f}",
        "__REV_F__": f"{rv['past and next 2 min (after the run)']['mae_pct']:.1f}", "__FWD__": f"{ins['reverse']['forward_mae_pct']:.1f}",
        "__DATA__": json.dumps(data, ensure_ascii=False).replace("</", "<\\/"),
    }
    page = PAGE
    for a, b in rep_.items():
        page = page.replace(a, b)
    out = rep / "run_science.html"
    out.write_text(page, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
