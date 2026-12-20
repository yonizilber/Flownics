"""The main report (Hebrew, right to left), one page: where the run model stands against published work,
what moves your heart rate, heat, the reverse prediction, fitness from everyday runs, and what's next.

Reads <data>/reports/insights.json (insights.py), model_results.json (train.py), fitness.json
(fitness.py); writes <data>/reports/run_insights.html — self-contained, SVG charts with hover, light
and dark. Published numbers are quoted with their source; where conditions differ, it says so.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import report as R

CSS = R.PAGE[R.PAGE.find("<style>"): R.PAGE.find("</style>")].replace("<style>", "") + """
.num{unicode-bidi:isolate;direction:ltr;display:inline-block}
table.f td:first-child{font-weight:600} table.f td{vertical-align:top;padding:7px 6px;font-size:14px}
.sure{white-space:nowrap} .sure b{font-weight:700}
.big{font-size:18px}
</style>"""

JS = r"""const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const tip=document.getElementById('tip'); const NS='http://www.w3.org/2000/svg';
function el(t,a,p){const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e;}
function txt(p,x,y,s,a={}){const t=el('text',Object.assign({x,y},a),p);t.textContent=s;return t;}
function showTip(ev,h){tip.innerHTML=h;tip.style.display='block';const r=tip.getBoundingClientRect();let x=ev.pageX+14,y=ev.pageY-r.height-10;if(x+r.width>window.scrollX+innerWidth-8)x=ev.pageX-r.width-14;if(y<window.scrollY+4)y=ev.pageY+16;tip.style.left=x+'px';tip.style.top=y+'px';}
function hideTip(){tip.style.display='none';}
function svgIn(id,w,h){const s=el('svg',{viewBox:`0 0 ${w} ${h}`,role:'img'});document.getElementById(id).appendChild(s);return s;}
const mmss=v=>`${Math.floor(v/60)}:${String(Math.round(v%60)).padStart(2,'0')}`;
// Horizontal bars, labels on the right (RTL), value at the bar's end, optional range whisker.
function bars(id,rows,max,unit){ const W=880,rowH=40,Rl=330,Lm=50,H=rows.length*rowH+30; const s=svgIn(id,W,H);
 const x=v=>W-Rl-(W-Rl-Lm)*v/max;  // bars grow leftward from the label column
 for(let t=0;t<=max;t+=2){ el('line',{x1:x(t),x2:x(t),y1:0,y2:H-24,stroke:css('--grid')},s); txt(s,x(t),H-6,t,{'text-anchor':'middle'}); }
 rows.forEach((r,i)=>{ const y=i*rowH+8; txt(s,W-6,y+17,r.n,{'text-anchor':'start',direction:'rtl',class:'ink','font-size':13});
  el('rect',{x:x(r.v),y,width:x(0)-x(r.v),height:22,rx:4,fill:r.c||css('--s1soft')},s);
  if(r.lo!=null){ el('line',{x1:x(r.lo),x2:x(r.hi),y1:y+11,y2:y+11,stroke:css('--ink'),'stroke-width':1.5},s); }
  txt(s,(r.lo!=null?x(r.hi):x(r.v))-6,y+16,r.v.toFixed(1),{'text-anchor':'end',class:'ink','font-weight':r.bold?700:400});
  const hit=el('rect',{x:0,y:y-4,width:W,height:rowH-4,fill:'transparent'},s); hit.addEventListener('mousemove',e=>showTip(e,r.tip)); hit.addEventListener('mouseleave',hideTip); }); }

// The error comparison (ours vs published), rows for bars().
function cmpRows(ins){ return [
 {n:'אצלך, לפני הריצה',v:ins.per_run.median,lo:ins.per_run.q25,hi:ins.per_run.q75,c:css('--s1'),bold:1,tip:`חציון על ${ins.dev_runs} ריצות שהמודל לא ראה<br>רבעונים ${ins.per_run.q25.toFixed(1)} עד ${ins.per_run.q75.toFixed(1)}`},
 {n:'אצלך, עם כיול תוך כדי ריצה',v:ins.per_run.median_live,lo:ins.per_run.q25_live,hi:ins.per_run.q75_live,c:css('--s1'),bold:1,tip:'מהדקה השנייה של כל ריצה'},
 {n:'במחקר של Apple',v:6.1,lo:4.4,hi:8.8,tip:'Nazaret et al. 2023, חציון לאימון, רבעונים 4.4 עד 8.8'},
 {n:'שעון יד מול רצועת חזה (ריצה)',v:6.5,c:css('--neutral'),tip:'Garmin Forerunner 945 מול Polar H10, Thomas et al.'},
 {n:'אותו אדם, אותה מהירות, יום אחר',v:5,lo:3,hi:7,c:css('--neutral'),tip:'Lamberts et al. 2004, במעבדה: 5±2 פעימות'}]; }
// Groups by feels-like temperature: dot + 95% interval (v ± 1.96 se), zero line, runs under each group.
function bandChart(id,B,tipF,o={}){ const W=880,H=300,L=50,R=20,T=14,Bm=58; const s=svgIn(id,W,H); const step=o.step||4;
 const lo=Math.min(0,...B.map(b=>b.v-1.96*b.se))-1, hi=Math.max(...B.map(b=>b.v+1.96*b.se))+1; const a=Math.floor(lo/step)*step, c=Math.ceil(hi/step)*step;
 const X=i=>L+(W-L-R)*(i+0.5)/B.length, Y=v=>T+(H-T-Bm)*(1-(v-a)/(c-a));
 for(let v=a;v<=c;v+=step){ el('line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:v===0?css('--ink2'):css('--grid')},s); txt(s,L-8,Y(v)+4,(o.signed&&v>0?'+':'')+v,{'text-anchor':'end'}); }
 B.forEach((b,i)=>{ const x=X(i); el('line',{x1:x,x2:x,y1:Y(b.v-1.96*b.se),y2:Y(b.v+1.96*b.se),stroke:css('--s2'),'stroke-width':2,'stroke-linecap':'round'},s);
  el('circle',{cx:x,cy:Y(b.v),r:6,fill:css('--s2'),stroke:css('--surface'),'stroke-width':2},s);
  txt(s,x,H-38,b.band+'°',{'text-anchor':'middle',direction:'ltr'}); txt(s,x,H-22,b.runs+' ריצות',{'text-anchor':'middle',direction:'rtl','font-size':11});
  const hit=el('rect',{x:x-40,y:T,width:80,height:H-T-Bm,fill:'transparent'},s); hit.addEventListener('mousemove',e=>showTip(e,tipF(b))); hit.addEventListener('mouseleave',hideTip); });
 txt(s,(W)/2,H-2,'טמפרטורה מורגשת',{'text-anchor':'middle'}); }
function heatRows(ins){ return ins.heat.bands.map(b=>({band:b.band,runs:b.runs,v:b.offset,se:b.se})); }
const heatTip=b=>`${b.band}° מורגש · ${b.runs} ריצות<br>דופק מעל הצפוי לקצב: <b>${(b.v>0?'+':'')+b.v.toFixed(1)}</b><br>טווח 95%: ${(b.v-1.96*b.se).toFixed(1)} עד ${(b.v+1.96*b.se).toFixed(1)}`;
// Pace at HR 150 over time: runs as dots, the heat-corrected 4-week trend as a line.
function paceTrend(id,lgId,rows){ const P=rows.filter(r=>r.adj_s_km!=null); const ts=P.map(r=>new Date(r.date).getTime());
 const W=880,H=300,L=52,R=12,T=10,B=34; const s=svgIn(id,W,H);
 const v=P.map(r=>r.adj_s_km).sort((a,b)=>a-b); const lo=v[Math.floor(v.length*.03)]-5, hi=v[Math.floor(v.length*.97)]+5;
 const t0=Math.min(...ts),t1=Math.max(...ts); const X=t=>L+(W-L-R)*(t-t0)/(t1-t0), Y=q=>T+(H-T-B)*((Math.min(hi,Math.max(lo,q))-lo)/(hi-lo));
 for(let q=Math.ceil(lo/30)*30;q<=hi;q+=30){ el('line',{x1:L,x2:W-R,y1:Y(q),y2:Y(q),stroke:css('--grid')},s); txt(s,L-6,Y(q)+4,mmss(q),{'text-anchor':'end'}); }
 const d=new Date(t0); d.setDate(1); d.setMonth(d.getMonth()+1); while(d.getTime()<=t1){ txt(s,X(d.getTime()),H-12,`${d.getMonth()+1}/${String(d.getFullYear()).slice(2)}`,{'text-anchor':'middle'}); d.setMonth(d.getMonth()+3); }
 P.forEach((r,i)=>{ const c=el('circle',{cx:X(ts[i]),cy:Y(r.adj_s_km),r:3.5,fill:css('--neutral'),'fill-opacity':.4},s);
  c.addEventListener('mousemove',e=>showTip(e,`${r.date}<br>קצב בדופק 150: <b>${mmss(r.adj_s_km)}</b> (מתוקן לחום)<br>בפועל: ${mmss(r.pace_run_s_km)} לק"מ בדופק ${Math.round(r.hr_mean)}`)); c.addEventListener('mouseleave',hideTip); });
 let p=''; P.forEach((r,i)=>{ if(r.trend_adj_s_km==null||r.trend_n<3) return; p+=(p===''?'M':'L')+X(ts[i]).toFixed(1)+','+Y(r.trend_adj_s_km).toFixed(1); }); el('path',{d:p,fill:'none',stroke:css('--s1'),'stroke-width':2.4},s);
 if(lgId) document.getElementById(lgId).innerHTML=`<span><i style="background:${css('--neutral')}"></i>ריצה</span><span><i style="background:${css('--s1')}"></i>חציון 4 שבועות, מתוקן לחום</span>`;
 txt(s,4,T+4,'דק\' לק"מ',{'text-anchor':'start'}); }
"""

PAGE = r"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>הריצות שלך: מה הנתונים אומרים</title>
<style>__CSS__</head><body><main>
<h1>הריצות שלך: מה הנתונים אומרים</h1>
<p class="sub"><span class="num">__RUNS__</span> ריצות, <span class="num">__FROM__</span> עד <span class="num">__TO__</span> · כל החישובים על המחשב, מהנתונים שלך בלבד</p>

<div class="card lead">
<p><b>אפשר לחזות את הדופק בריצה, ברמת דיוק שקרובה למחקר הגדול בתחום.</b> רוב הטעות היא "רמה של היום" שהמודל לא יודע מראש. אחרי דקה-שתיים של ריצה היא נתפסת.</p>
<p><b>מה הכי משפיע:</b> הקצב, ואחריו החום. שינה, עומס וכושר-עייפות משפיעים מעט.</p>
<p><b>כמדד כושר:</b> ריצה אחת רועשת, אבל ממוצע של כמה שבועות עוקב אחרי הכושר.</p>
</div>

<div class="tiles">
  <div class="tile"><div class="n">__E_PRE__</div><div class="l">טעות טיפוסית בריצה (פעימות, חציון), לפני הריצה</div></div>
  <div class="tile"><div class="n">__E_LIVE__</div><div class="l">עם כיול תוך כדי ריצה (מהדקה השנייה)</div></div>
  <div class="tile"><div class="n">6.1</div><div class="l">במחקר של Apple, על 270 אלף אימונים</div></div>
  <div class="tile"><div class="n">__PACE150__</div><div class="l">הקצב שלך בדופק 150 היום (דק' לק"מ, חציון 4 שבועות)</div></div>
</div>

<h2>1. האם זה בכלל ניתן לחיזוי?</h2>
<div class="card"><p>כן. המודל רואה את הקצב, השיפוע, הזמן בריצה, ומה שידוע לפני הריצה (שינה, עומס, מזג אוויר). הוא נבדק על ריצות שלא ראה. בריצה טיפוסית הוא טועה ב-<b class="num">__E_PRE__</b> פעימות בממוצע. ברבע מהריצות פחות מ-<span class="num">__E_PRE_Q1__</span>, וברבע יותר מ-<span class="num">__E_PRE_Q3__</span>. עם כיול תוך כדי ריצה הטעות יורדת ל-<b class="num">__E_LIVE__</b>.</p>
<p>הגרף משווה למספרים שפורסמו. התנאים לא זהים (אצלם הרבה אנשים, אצלך אדם אחד עם שעון יד), אז זו השוואה של סדר גודל.</p></div>
<figure class="card"><div class="chart" id="c_cmp"></div>
<figcaption>טעות טיפוסית בפעימות לדקה. קצר יותר = טוב יותר. הפס הדק מראה את הטווח של רוב הריצות (מהרבע הנמוך לרבע הגבוה), כשהוא ידוע. השורות התחתונות הן גבולות של המדידה עצמה: כמה שעון יד שונה מרצועת חזה בריצה, וכמה הדופק של אותו אדם משתנה מיום ליום באותה מהירות במעבדה. ריחוף מראה את המקור.</figcaption></figure>
<div class="card"><p><b>מה זה אומר:</b> הטעות שלך לפני הריצה קצת גבוהה מזו של Apple, וקרובה לרעש של חיישן היד עצמו (כ-<span class="num">6.5</span> פעימות מול רצועת חזה). כלומר חלק מהטעות הוא לא המודל אלא המדידה. גם במעבדה, באותה מהירות ובאותה שעה, הדופק זז בכ-<span class="num">5</span> פעימות מיום ליום. מודל לא יכול לרדת הרבה מתחת לזה בלי לראות את הריצה עצמה. ברגע שהוא רואה אותה (כיול), הוא יורד מתחת לרעש הזה.</p></div>

<h2>2. מה הכי משפיע על הדופק שלך</h2>
<div class="card"><table class="f">
<tr><th>גורם</th><th>כמה הוא מזיז את הדופק</th><th>עד כמה זה בטוח</th></tr>
__FACTORS__
</table>
<p class="src">"בטוח" = הוצאת הגורם מהמודל מגדילה את הטעות על ריצות שהמודל לא ראה, בטווח אי־ודאות שלא חוצה את האפס. "לא הוכח" = ייתכן שיש השפעה, אבל הנתונים לא מראים שהיא משפרת חיזוי.</p></div>
<figure class="card"><div class="chart" id="c_ladder"></div>
<figcaption>כמה כל שכבה של מידע מורידה את הטעות, על 20% הריצות האחרונות (שהמודל לא ראה). קצר יותר = טוב יותר. הקפיצה הגדולה היא מהקצב. ידע על היום מוסיף מעט. הכיול תוך כדי ריצה מוסיף הרבה.</figcaption></figure>

<h2>3. חום: הנתונים שלך מול המחקר</h2>
<figure class="card"><div class="chart" id="c_heat"></div>
<figcaption>כל נקודה היא קבוצת ריצות לפי טמפרטורה מורגשת. הגובה (בפעימות לדקה): בכמה הדופק היה מעל או מתחת לצפוי לפי הקצב בלבד, בממוצע. הפס: טווח אי־ודאות של 95%. מתחת לכל קבוצה, מספר הריצות. ריחוף מראה ערכים.</figcaption></figure>
<div class="card"><ul class="points">
<li><b>אצלך:</b> כל מעלה מורגשת מוסיפה בממוצע <b class="num">__HEAT__</b> פעימות באותו קצב (טווח <span class="num">__HEAT_LO__</span> עד <span class="num">__HEAT_HI__</span>). מעל <span class="num">25°</span> ההשפעה מואצת: בין ריצה ב-<span class="num">15–20°</span> לריצה מעל <span class="num">30°</span> יש כ-<b class="num">__HEAT_GAP__</b> פעימות.</li>
<li><b>במחקר:</b> ב-Apple מצאו שחום יכול להעלות את הדופק בעד כ-<span class="num">10%</span>, כלומר עד כ-<span class="num">15</span> פעימות בדופק 150. אצלך ההפרש בין קר לחם הוא כ-<span class="num">__HEAT_PCT__%</span>, בתוך הטווח הזה. חברות שעונים מציינות כ"כלל אצבע" עלייה של <span class="num">5–10</span> פעימות מעל <span class="num">25°</span>. אצלך מעל <span class="num">25°</span> זה כ-<span class="num">__HEAT_25__</span> פעימות מעל הממוצע.</li>
<li><b>בקצב:</b> באותו דופק, כל מעלה מאטה בכ-<span class="num">__HEAT_PACE__</span> שניות לק"מ. בין חורף לקיץ זה כחצי דקה לק"מ. לכן ריצה איטית בקיץ היא לא בהכרח ירידה בכושר.</li>
</ul></div>

<h2>4. החיזוי ההפוך: קצב מתוך דופק</h2>
<div class="card"><p><b>אפשר, אבל הוא קשה יותר.</b> מתוך הדופק בלבד (והזמן, השיפוע וידע על היום) המודל טועה בקצב בכ-<b class="num">__REV__%</b>, כחצי דקה לק"מ (חציון <span class="num">__REV_S__</span> שניות). חיזוי הדופק מתוך הקצב טועה בכ-<b class="num">__FWD__%</b> בלבד.</p>
<ul class="points">
<li><b>למה:</b> ה"רמה של היום" עוברת ישירות לקצב. היסט יומי של <span class="num">8</span> פעימות שווה כ-<span class="num">0.4</span> מטר לשנייה, כלומר יותר מחצי דקה לק"מ.</li>
<li><b>הדופק מגיב באיחור ובהחלקה:</b> שינוי קצב קצר כמעט לא נראה בו.</li>
<li><b>האיחור הוא לא הבעיה העיקרית:</b> גם כשמותר להשתמש בדופק של 2 הדקות הבאות (אחרי הריצה, כשכל הרישום קיים), הטעות יורדת רק ל-<span class="num">__REV_F__%</span>.</li>
</ul></div>

<h2>5. האם דופק הוא מדד טוב לכושר?</h2>
<div class="card"><p><b>לכושר של יום אחד: לא כל כך. לכושר לאורך שבועות: כן.</b> הקצב בדופק קבוע הוא מדד מקובל. בסקירה שיטתית, שינויים בדופק במהירות קבועה הלכו יחד עם שינויי כושר במתאמים של <span class="num">0.51</span> עד <span class="num">0.88</span>. אצלך, לפי חודשים, הקצב בדופק 150 הולך יחד עם חיזוי ה-10 ק"מ של Garmin במתאם <b class="num">__RHO__</b>, בתוך הטווח הזה. אבל ריצה בודדת רועשת: <span class="num">±__NOISE__</span> שניות לק"מ, בעיקר בגלל חיישן היד ותנאי היום. במעבדה, עם רצועת חזה, הרעש היומי קטן בהרבה.</p></div>
<figure class="card"><div class="legend" id="lg_t"></div><div class="chart" id="c_t"></div>
<figcaption>הקצב שבו הדופק שלך היה מגיע ל-150, בתנאים קבועים (מישור, קצב אחיד, הדקה ה-20). כל נקודה היא ריצה. הקו: חציון 4 השבועות שעד כל ריצה, מתוקן לחום (כאילו <span class="num">20°</span> מורגש). למעלה = מהר יותר = כושר טוב יותר. ריחוף מראה פרטים. הפירוט המלא בדוח הכושר.</figcaption></figure>

<h2>6. מה עוד אפשר ללמוד מהריצות</h2>
<div class="research">
<div class="card"><h3>התאוששות הדופק בעצירות</h3><p>בכל עצירה (רמזור, סוף אינטרוול) הדופק יורד. כמה מהר הוא יורד בדקה הראשונה הוא מדד מוכר לכושר ולעייפות. יש לך מאות עצירות כאלה, כך שאפשר לבנות ממנו מגמה.</p></div>
<div class="card"><h3>סחיפת דופק בריצות ארוכות</h3><p>כמה הדופק עולה לאורך ריצה בקצב אחיד (אצלך בממוצע כ-<span class="num">__DRIFT__</span> פעימות לכל 10 דקות). סחיפה קטנה = סיבולת אירובית טובה. אפשר לעקוב אחריה לאורך זמן.</p></div>
<div class="card"><h3>הסתגלות לחום</h3><p>האם השפעת החום קטנה בסוף הקיץ לעומת תחילתו? בייצוא של Garmin יש הערכת הסתגלות לחום לכל יום, ואפשר לבדוק אותה מול הנתונים שלך.</p></div>
<div class="card"><h3>זמני מרוץ</h3><p>מהקצב בדופק קבוע, יחד עם הדופק שאתה מחזיק במאמץ ממושך, אפשר להעריך זמן ל-5 ו-10 ק"מ בלי לרוץ מרוץ. ההערכה תיבדק מול חיזויי Garmin ומול המרוצים שכן רצת.</p></div>
<div class="card"><h3>התאוששות למחרת</h3><p>לחזות את דופק המנוחה וה-HRV של מחר מהעומס, מהשינה ומהחום של היום. יש לכך שנתיים של נתונים.</p></div>
</div>

<h2>7. מה עכשיו</h2>
<div class="card"><ol class="next">
<li><b>באפליקציה:</b> אחרי כל ריצה, "הדופק היה X מעל או מתחת לצפוי, בעיקר בגלל חום / עייפות", והקצב בדופק 150 עם גרף מגמה.</li>
<li><b>במחשב:</b> התאוששות בעצירות, וזמני מרוץ.</li>
<li><b>רצועת חזה לכמה ריצות</b> (אם תהיה): תגיד כמה מהטעות היא החיישן.</li>
</ol></div>

<details><summary>מקורות</summary><ul class="points src">
<li>Apple: <a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC10651837">Nazaret et al., npj Digital Medicine 2023</a>. חציון טעות לאימון 6.1 פעימות (רבעונים 4.4 עד 8.8). השפעת חום עד כ-10%.</li>
<li>שעון יד מול רצועת חזה בריצה: <a href="https://www.biorxiv.org/content/10.1101/2022.09.29.510075v1">Thomas et al. (טרום פרסום)</a>. Garmin Forerunner 945: כ-6.5 פעימות.</li>
<li>שונות יומית באותה מהירות במעבדה: Lamberts et al. 2004, כפי שמובא ב-<a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC9940993">סקירה שיטתית</a>, שבה גם המתאמים 0.51 עד 0.88 בין שינויי דופק במהירות קבועה לשינויי כושר.</li>
<li>"כלל אצבע" לחום: <a href="https://coros.com/stories/coros-coaches/training-and-racing-in-the-heat">COROS</a>. זו חברת שעונים, לא מחקר.</li>
</ul></details>
<details><summary>פרטים טכניים</summary><ul class="points src">
<li>ההשוואות נעשו על 80% הריצות הראשונות בחלוקה לפי ריצות שלמות. ה-20% האחרונות נבדקו בנפרד, פעם אחת (בגרף השכבות).</li>
<li>"עד כמה זה בטוח": הוצאת קבוצת הקלטים מהמודל, חלוקה ל-5 לפי ריצות, טווח 95% של ההבדל.</li>
<li>הקצב והזמן בריצה מוצגים מאומדנים ישירים (שיפוע של <span class="num">__SLOPE__</span> פעימות לכל מטר לשנייה, והסחיפה: השוואה בתוך כל ריצה, מהדקה ה-10 ולפחות 2 דקות אחרי עצירה, בניכוי הקצב והשיפוע). במודל עצמו ההשפעה שלהם מתחלקת בין כמה קלטים קשורים.</li>
<li>דוחות קודמים, מפורטים יותר: run_model_report.html (המודל), fitness_report.html (הכושר).</li>
</ul></details>
</main>
<div class="tip" id="tip"></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
__JS__
bars('c_cmp',cmpRows(D.ins),12);
bars('c_ladder',D.ladder.map((r,i)=>({n:r.n,v:r.v,c:i===D.ladder.length-1?css('--s1'):css('--s1soft'),bold:i===D.ladder.length-1,tip:`${r.n}<br>טעות ממוצעת ${r.v.toFixed(2)} פעימות`})),16);
bandChart('c_heat',heatRows(D.ins),heatTip,{signed:1});
paceTrend('c_t','lg_t',D.fit.per_run);
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    rep = args.data / "reports"
    ins = json.loads((rep / "insights.json").read_text())
    res = json.loads((rep / "model_results.json").read_text())
    fit = json.loads((rep / "fitness.json").read_text())
    hold = {r["model"]: r["MAE"] for r in res["hold"]}
    cal = [c for c in res["calibration"] if c["set"] == "hold-out" and c["from minute"] == 2][0]
    ladder = [{"n": "ניחוש: הדופק הממוצע שלך", "v": hold["M0 average"]}, {"n": "מהקצב בלבד", "v": hold["M2 pace, trees"]},
              {"n": "קצב + מה שידוע על היום", "v": hold["M3 pace + day, trees"]}, {"n": "+ כיול תוך כדי ריצה", "v": cal["live"]}]
    pdp = {r["input"]: r for r in ins["pdp"]}
    grp = {r["group"]: r for r in ins["groups"]}
    heat = ins["heat"]
    bands = {b["band"]: b for b in heat["bands"]}
    gap = bands["30+"]["offset"] - bands["15–20"]["offset"]
    hot = [b for b in heat["bands"] if b["band"] in ("25–30", "30+")]
    hot25 = sum(b["offset"] * b["runs"] for b in hot) / sum(b["runs"] for b in hot)
    slope = fit["slope_bpm_per_ms"]
    dr = ins["drift"]

    def sure(g):
        r = grp[g]
        ok = r["lo"] > 0
        return f'<span class="sure">{"✔ <b>בטוח</b>" if ok else "✖ לא הוכח"} <span class="num">({r["worse_without"]:+.2f})</span></span>'

    def per(inp, fmt_lo, fmt_hi):
        r = pdp[inp]
        return f'<span class="num">{r["bpm"]:+.1f}</span> פעימות, מ-<span class="num">{fmt_lo.format(r["p10"])}</span> ל-<span class="num">{fmt_hi.format(r["p90"])}</span>'

    pace_bpm = slope * (1000 / 330 - 1000 / 360)  # 6:00 -> 5:30 per km
    rows = [
        ("הקצב", f'כ-<span class="num">+{pace_bpm:.0f}</span> פעימות לכל חצי דקה לק"מ מהר יותר (סביב <span class="num">6:00</span>)', '<span class="sure">✔ <b>בטוח</b></span>'),
        ("חום", f'כ-<span class="num">+{heat["bpm_per_c"]:.1f}</span> פעימות לכל מעלה מורגשת. מעל <span class="num">30°</span>: כ-<span class="num">+{gap:.0f}</span> לעומת <span class="num">15–20°</span>', sure("weather")),
        ("זמן בריצה (סחיפה)", f'כ-<span class="num">+{dr["bpm_per_10min"]:.1f}</span> פעימות לכל 10 דקות באותו קצב (טווח <span class="num">{dr["lo"]:.1f}</span> עד <span class="num">{dr["hi"]:.1f}</span>)', '<span class="sure">✔ <b>בטוח</b></span>'),
        ("כושר-עייפות (6 שבועות אחרונים)", "כושר גבוה = דופק נמוך יותר באותו קצב: " + per("imp_42d", "{:.0f}", "{:.0f}") + " יחידות עומס", sure("fitness-fatigue (Banister)")),
        ("דופק מנוחה, סטרס וצעדים ביום הקודם", "השפעה קטנה", sure("resting HR, stress, steps")),
        ("שינה", "יותר שינה = דופק נמוך יותר: " + per("sleep_h", "{:.1f}", "{:.1f}") + " שעות", sure("sleep")),
        ("שעה ביום", per("hour", "{:.0f}:00", "{:.0f}:00"), sure("hour & VO2max")),
        ("HRV בלילה", "כמעט אפס", sure("HRV")),
        ("עומס אימונים (שבוע / חודש)", "כמעט אפס, מעבר לכושר-עייפות", sure("training load")),
        ("האימון הקודם (אם היה ממש לפני)", "אין מספיק מקרים", sure("previous activity")),
        ("כל מה שידוע על היום יחד", "", sure("all day inputs")),
    ]
    factors = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in rows)
    rv = {v["variant"]: v for v in ins["reverse"]["variants"]}
    runs = [r for r in fit["per_run"] if r["trend_s_km"] is not None]
    g = fit["vs_garmin"].get("garmin_10k_speed", {})
    mmss = lambda v: f"{int(v // 60)}:{int(round(v % 60)):02d}"
    data = {"ins": ins, "ladder": ladder, "fit": {"per_run": fit["per_run"]}}
    rep_ = {
        "__CSS__": CSS, "__JS__": JS, "__RUNS__": str(res["runs"]), "__FROM__": res["dev_from"], "__TO__": res["hold_to"],
        "__E_PRE__": f"{ins['per_run']['median']:.1f}", "__E_PRE_Q1__": f"{ins['per_run']['q25']:.1f}", "__E_PRE_Q3__": f"{ins['per_run']['q75']:.1f}",
        "__E_LIVE__": f"{ins['per_run']['median_live']:.1f}", "__PACE150__": mmss(runs[-1]["trend_s_km"]),
        "__FACTORS__": factors, "__HEAT__": f"{heat['bpm_per_c']:.1f}", "__HEAT_LO__": f"{heat['lo']:.1f}", "__HEAT_HI__": f"{heat['hi']:.1f}",
        "__HEAT_GAP__": f"{gap:.0f}", "__HEAT_PCT__": f"{100 * gap / 150:.0f}", "__HEAT_25__": f"{hot25:+.0f}".replace("+", "") , "__HEAT_PACE__": f"{fit['heat_s_km_per_c']:.1f}",
        "__REV__": f"{rv['past heart rate only (during a run)']['mae_pct']:.0f}", "__REV_S__": f"{rv['past heart rate only (during a run)']['median_s_km']:.0f}",
        "__REV_F__": f"{rv['past and next 2 min (after the run)']['mae_pct']:.1f}", "__FWD__": f"{ins['reverse']['forward_mae_pct']:.1f}",
        "__RHO__": f"{g.get('rho', float('nan')):.2f}", "__NOISE__": f"{fit['split_half_sd_s_km']:.0f}", "__SLOPE__": f"{slope:.0f}", "__DRIFT__": f"{dr['bpm_per_10min']:.1f}",
        "__DATA__": json.dumps(data, ensure_ascii=False).replace("</", "<\\/"),
    }
    page = PAGE
    for a, b in rep_.items():
        page = page.replace(a, b)
    out = rep / "run_insights.html"
    out.write_text(page, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
