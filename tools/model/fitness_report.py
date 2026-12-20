"""The fitness report (Hebrew, right to left): pace at a fixed heart rate over time.

Reads <data>/reports/fitness.json (fitness.py); writes <data>/reports/fitness_report.html — one
self-contained page, SVG charts with hover, light and dark (the same style as run_model_report.html).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import report as R

CSS = R.PAGE[R.PAGE.find("<style>"): R.PAGE.find("</style>") + len("</style>")]

PAGE = r"""<!DOCTYPE html>
<html lang="he" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>קצב בדופק קבוע</title>
__CSS__</head><body><main>
<h1>קצב בדופק __REF__: מדד כושר מהריצות הרגילות</h1>
<p class="sub">__N__ ריצות, __FROM__ עד __TO__ · מהנתונים שלך בלבד</p>

<div class="card lead">באיזה קצב היית רץ כשהדופק __REF__, בתנאים קבועים: מישור, קצב אחיד, הדקה ה-20. כל ריצה תורמת, גם קלה, גם אינטרוולים, בלי צורך במאמץ מרבי. <b>קצב מהיר יותר באותו דופק = כושר טוב יותר.</b></div>

<div class="tiles">
  <div class="tile"><div class="n">__NOW__</div><div class="l">עכשיו (חציון 28 הימים האחרונים), דקות לק"מ</div></div>
  <div class="tile"><div class="n">__NOW_ADJ__</div><div class="l">עכשיו, מתוקן לחום (כאילו 20° מורגש)</div></div>
  <div class="tile"><div class="n">__CHG__</div><div class="l">שינוי מול לפני חצי שנה (מתוקן לחום; מינוס = מהיר יותר)</div></div>
  <div class="tile"><div class="n">±__NOISE__</div><div class="l">שניות לק"מ: הרעש של ריצה בודדת</div></div>
  <div class="tile"><div class="n">__RHO__</div><div class="l">התאמה לחיזוי 10 ק"מ של Garmin, לפי חודשים</div></div>
</div>

<h2>לאורך הזמן</h2>
<figure class="card"><div class="legend" id="lg_t"></div><div class="chart" id="c_t"></div>
<figcaption>כל נקודה היא ריצה: הקצב שבו הדופק היה מגיע ל-__REF__ בתנאים קבועים. למעלה = מהר יותר. הקווים: חציון 28 הימים שעד כל ריצה, כמו שנמדד ומתוקן לחום (__HEAT__ שניות לק"מ לכל מעלה מורגשת מעל 20°). ריחוף על נקודה מראה תאריך, הקצב והדופק בפועל, והטמפרטורה.</figcaption></figure>

<div class="card"><ul class="points">
<li><b>ריצה בודדת רועשת:</b> החצי הראשון והשני של אותה ריצה נותנים ערכים שמתואמים ב-__SPLIT__ בלבד, כלומר ריצה אחת היא ±__NOISE__ שניות לק"מ. לכן מסתכלים על חציון של כמה שבועות. מספר בודד לא אומר הרבה.</li>
<li><b>חום:</b> בכל מעלה מורגשת הקצב באותו דופק איטי בכ-__HEAT__ שניות לק"מ (טווח __HEAT_LO__ עד __HEAT_HI__). בין חורף לקיץ זה הבדל של כחצי דקה לק"מ, ולכן הקו המתוקן הוא הנכון להשוואה בין עונות.</li>
<li><b>הסקאלה פחות בטוחה מהכיוון:</b> כמה שניות לק"מ שווה פעימה תלוי בשיפוע (כאן __SLOPE__ פעימות לכל מטר לשנייה). הערכה מתוך ריצות יציבות בלבד יצאה נמוכה יותר. כיוון המגמה, סדר הריצות וההתאמה ל-Garmin לא תלויים בשיפוע. רק גודל השינוי בשניות תלוי בו.</li>
<li><b>מה לא נכלל:</b> __SHORT__ ריצות קצרות מ-15 דקות.</li>
</ul></div>

<h2>מול ההערכות של Garmin</h2>
<figure class="card"><div class="legend" id="lg_g"></div><div class="chart" id="c_g"></div>
<figcaption>כל נקודה היא חודש (לפחות 3 ריצות). כל קו מוצג כאחוז מהממוצע של עצמו, כדי ששני המדדים יהיו על אותו ציר: למעלה = מהר יותר מהרגיל. כתום: חיזוי זמן 10 ק"מ של Garmin מהייצוא. כחול: הקצב שלנו בדופק __REF__. ריחוף מראה את הערכים.</figcaption></figure>
<div class="card"><p>לפי חודשים, המדד שלנו מתואם עם חיזוי ה-10 ק"מ של Garmin ב-<b>__RHO__</b> (טווח __RHO_LO__ עד __RHO_HI__, __MONTHS__ חודשים), ועם VO2max של Garmin ב-__VO2__. זו שיטה אחרת על אותו שעון, לא אמת מוחלטת, אבל היא מראה שהמדד עוקב אחרי שינויי כושר אמיתיים.</p></div>

<h2>איך זה מחושב</h2>
<div class="card"><p>המודל שיודע רק את הקצב (ההיסטוריה של הקצב, שיפוע, זמן בריצה, טיפוס, הפסקות) נותן לכל קצב את הדופק הצפוי בתנאים קבועים: העקומה למטה. העקומה של עצי ההחלטה בנויה ממדרגות, ובחלק מהמקומות היא כמעט שטוחה (גם סביב __REF__), ואי אפשר לקרוא ממנה קצב ביציבות. לכן קוראים מקו ישר: הוא עובר בנקודה שבה העקומה מגיעה ל-__REF__, והשיפוע שלו מותאם לעקומה בטווח הקצבים שאתה רץ בהם בדרך כלל.</p>
<p>בכל ריצה בודקים בכמה הדופק שלה היה מעל או מתחת לצפוי (מהדקה החמישית), מזיזים את הקו בהתאם, וקוראים באיזה קצב הוא מגיע ל-__REF__. הקו נלמד מכל הריצות, כך שגם ריצה איטית או אינטרוולים נותנים ערך.</p></div>
<figure class="card"><div class="chart" id="c_c"></div>
<figcaption>הדופק הצפוי בכל קצב, בתנאים קבועים (מישור, קצב אחיד, הדקה ה-20), לפי כל הריצות. אפור: המדרגות של עצי ההחלטה. כחול: הקו שמשמש לחישוב, ישר ביחס למהירות (__SLOPE__ פעימות לכל מטר לשנייה), ולכן מעט מעוקל על ציר של קצב. קו מקווקו: דופק __REF__. ריחוף מראה קצב ודופק.</figcaption></figure>

<h2>הצעדים הבאים</h2>
<div class="card"><ol class="next">
<li><b>זמני מרוץ:</b> לחבר את המדד לדופק הסף שלך (ממרוצים ומאמצים חזקים שיש בהיסטוריה), ולבדוק מול חיזויי Garmin ומרוצים אמיתיים.</li>
<li><b>באפליקציה:</b> מספר אחרי כל ריצה, וגרף מגמה.</li>
</ol></div>
<p class="src">נבנה על ידי tools/model/fitness.py ו-fitness_report.py.</p>
</main>
<div class="tip" id="tip"></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const tip = document.getElementById('tip'); const NS='http://www.w3.org/2000/svg';
function el(t,a,p){const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e;}
function txt(p,x,y,s,a={}){const t=el('text',Object.assign({x,y},a),p);t.textContent=s;return t;}
function showTip(ev,h){tip.innerHTML=h;tip.style.display='block';const r=tip.getBoundingClientRect();let x=ev.pageX+14,y=ev.pageY-r.height-10;if(x+r.width>window.scrollX+innerWidth-8)x=ev.pageX-r.width-14;if(y<window.scrollY+4)y=ev.pageY+16;tip.style.left=x+'px';tip.style.top=y+'px';}
function hideTip(){tip.style.display='none';}
function svgIn(id,w,h){const s=el('svg',{viewBox:`0 0 ${w} ${h}`,role:'img'});document.getElementById(id).appendChild(s);return s;}
const mmss=v=>`${Math.floor(v/60)}:${String(Math.round(v%60)).padStart(2,'0')}`;
function legend(id,items){const lg=document.getElementById(id);items.forEach(([n,c,dash])=>lg.insertAdjacentHTML('beforeend',`<span><i style="background:${c}${dash?';height:0;border-top:3px dashed '+c+';background:none':''}"></i>${n}</span>`));}

// --- Over time ---
(function(){ const P=D.per_run.filter(r=>r.pace_s_km!=null); const ts=P.map(r=>new Date(r.date).getTime());
 const W=880,H=340,L=52,R=12,T=10,B=34; const s=svgIn('c_t',W,H);
 const vals=P.map(r=>r.pace_s_km).sort((a,b)=>a-b); const lo=vals[Math.floor(vals.length*0.02)]-10, hi=vals[Math.floor(vals.length*0.98)]+10;
 const t0=Math.min(...ts),t1=Math.max(...ts); const X=t=>L+(W-L-R)*(t-t0)/(t1-t0), Y=v=>T+(H-T-B)*((Math.min(hi,Math.max(lo,v))-lo)/(hi-lo));
 for(let v=Math.ceil(lo/30)*30; v<=hi; v+=30){ el('line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:css('--grid')},s); txt(s,L-6,Y(v)+4,mmss(v),{'text-anchor':'end'}); }
 const d=new Date(t0); d.setDate(1); d.setMonth(d.getMonth()+1); while(d.getTime()<=t1){ txt(s,X(d.getTime()),H-12,`${d.getMonth()+1}/${String(d.getFullYear()).slice(2)}`,{'text-anchor':'middle'}); d.setMonth(d.getMonth()+3); }
 P.forEach((r,i)=>{ const c=el('circle',{cx:X(ts[i]),cy:Y(r.pace_s_km),r:4,fill:css('--neutral'),'fill-opacity':.45,stroke:css('--surface'),'stroke-width':1},s);
  c.addEventListener('mousemove',e=>showTip(e,`${r.date}<br>קצב בדופק ${D.ref_hr}: <b>${mmss(r.pace_s_km)}</b> (מתוקן לחום ${r.adj_s_km!=null?mmss(r.adj_s_km):'-'})<br>בפועל: ${mmss(r.pace_run_s_km)} לק"מ בדופק ${Math.round(r.hr_mean)}, ${Math.round(r.minutes)} דק'<br>${r.temp!=null?'מורגש '+Math.round(r.temp)+'°':'בתוך מבנה'}`)); c.addEventListener('mouseleave',hideTip); });
 [['trend_s_km','חציון 28 יום',css('--s1')],['trend_adj_s_km','חציון 28 יום, מתוקן לחום',css('--s2')]].forEach(([k,n,c])=>{ let p=''; P.forEach((r,i)=>{ if(r[k]==null||r.trend_n<3) return; p+=(p===''?'M':'L')+X(ts[i]).toFixed(1)+','+Y(r[k]).toFixed(1); }); el('path',{d:p,fill:'none',stroke:c,'stroke-width':2.2,'stroke-linejoin':'round'},s); });
 legend('lg_t',[['ריצה',css('--neutral')],['חציון 28 יום',css('--s1')],['חציון 28 יום, מתוקן לחום',css('--s2')]]);
 txt(s,4,T+4,'דק\' לק"מ',{'text-anchor':'start'}); })();

// --- vs Garmin, indexed ---
(function(){ const M=D.monthly.filter(m=>m.garmin_10k_pace_s_km!=null); const W=880,H=300,L=46,R=12,T=10,B=34; const s=svgIn('c_g',W,H);
 const mean=a=>a.reduce((x,y)=>x+y,0)/a.length; const mo=mean(M.map(m=>m.pace_s_km)), mg=mean(M.map(m=>m.garmin_10k_pace_s_km));
 const ours=M.map(m=>100*(mo/m.pace_s_km-1)), gar=M.map(m=>100*(mg/m.garmin_10k_pace_s_km-1)); const all=ours.concat(gar); const a=Math.floor(Math.min(...all))-1, b=Math.ceil(Math.max(...all))+1;
 const X=i=>L+(W-L-R)*i/(M.length-1), Y=v=>T+(H-T-B)*(1-(v-a)/(b-a));
 for(let v=Math.ceil(a/2)*2; v<=b; v+=2){ el('line',{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:v===0?css('--ink2'):css('--grid')},s); txt(s,L-6,Y(v)+4,(v>0?'+':'')+v+'%',{'text-anchor':'end'}); }
 M.forEach((m,i)=>{ if(i%2===0) txt(s,X(i),H-12,m.month.slice(5)+'/'+m.month.slice(2,4),{'text-anchor':'middle'}); });
 [[gar,css('--s2')],[ours,css('--s1')]].forEach(([v,c])=>{ let p=''; v.forEach((y,i)=>p+=(i?'L':'M')+X(i).toFixed(1)+','+Y(y).toFixed(1)); el('path',{d:p,fill:'none',stroke:c,'stroke-width':2.2},s); v.forEach((y,i)=>el('circle',{cx:X(i),cy:Y(y),r:3.5,fill:c,stroke:css('--surface'),'stroke-width':1.5},s)); });
 M.forEach((m,i)=>{ const hit=el('rect',{x:X(i)-(W-L-R)/(2*(M.length-1)),y:T,width:(W-L-R)/(M.length-1),height:H-T-B,fill:'transparent'},s);
  hit.addEventListener('mousemove',e=>showTip(e,`${m.month} (${m.runs} ריצות)<br>קצב בדופק ${D.ref_hr}: <b>${mmss(m.pace_s_km)}</b><br>Garmin, 10 ק"מ: <b>${mmss(m.garmin_10k_pace_s_km)}</b> לק"מ${m.vo2max?'<br>VO2max: '+m.vo2max:''}`)); hit.addEventListener('mouseleave',hideTip); });
 legend('lg_g',[['הקצב שלנו בדופק '+D.ref_hr,css('--s1')],['חיזוי 10 ק"מ של Garmin',css('--s2')]]); })();

// --- The reference curve ---
(function(){ const C=D.curve; const pts=C.speed.map((v,i)=>({p:1000/v,h:C.hr[i]})).filter(q=>q.p>=225&&q.p<=480); const W=880,H=290,L=46,R=12,T=10,B=44; const s=svgIn('c_c',W,H);
 const p0=480,p1=225,h0=Math.floor(Math.min(...pts.map(q=>q.h))/10)*10,h1=Math.ceil(Math.max(...pts.map(q=>q.h))/10)*10; const X=p=>L+(W-L-R)*(p0-p)/(p0-p1), Y=h=>T+(H-T-B)*(1-(h-h0)/(h1-h0));
 for(let h=h0;h<=h1;h+=10){ el('line',{x1:L,x2:W-R,y1:Y(h),y2:Y(h),stroke:css('--grid')},s); txt(s,L-6,Y(h)+4,h,{'text-anchor':'end'}); }
 for(let p=450;p>=240;p-=30) txt(s,X(p),H-24,mmss(p),{'text-anchor':'middle'});
 el('line',{x1:L,x2:W-R,y1:Y(D.ref_hr),y2:Y(D.ref_hr),stroke:css('--ink2'),'stroke-dasharray':'4 4'},s);
 let d=''; pts.forEach((q,i)=>d+=(i?'L':'M')+X(q.p).toFixed(1)+','+Y(q.h).toFixed(1)); el('path',{d,fill:'none',stroke:css('--neutral'),'stroke-width':2},s);
 const [a0,b0]=C.line, lh=p=>a0+b0*1000/p; const pAt=h=>1000/((h-a0)/b0), ps=Math.min(p0,pAt(Math.max(h0,lh(p0)))), pe=Math.max(p1,pAt(Math.min(h1,lh(p1))));
 let dl=''; for(let k=0;k<=60;k++){ const q=ps+(pe-ps)*k/60; dl+=(k?'L':'M')+X(q).toFixed(1)+','+Y(lh(q)).toFixed(1); } el('path',{d:dl,fill:'none',stroke:css('--s1'),'stroke-width':2.2},s);
 const hit=el('rect',{x:L,y:T,width:W-L-R,height:H-T-B,fill:'transparent'},s);
 hit.addEventListener('mousemove',e=>{ const pt=s.createSVGPoint(); pt.x=e.clientX; pt.y=e.clientY; const q=pt.matrixTransform(s.getScreenCTM().inverse()); const p=p0-(q.x-L)/(W-L-R)*(p0-p1); let b=pts[0]; pts.forEach(z=>{ if(Math.abs(z.p-p)<Math.abs(b.p-p)) b=z; }); showTip(e,`קצב ${mmss(b.p)} לק"מ → מדרגות ${Math.round(b.h)} · קו ${Math.round(lh(b.p))}`); }); hit.addEventListener('mouseleave',hideTip);
 txt(s,(W)/2,H-4,'קצב (דק\' לק"מ), מהיר יותר ימינה',{'text-anchor':'middle'}); })();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path.home() / "flownics-data")
    args = ap.parse_args()
    F = json.loads((args.data / "reports" / "fitness.json").read_text())
    runs = [r for r in F["per_run"] if r["pace_s_km"] is not None]
    mmss = lambda v: f"{int(v // 60)}:{int(round(v % 60)):02d}"
    last = runs[-1]
    six = [r for r in runs if r["date"] <= str((__import__("pandas").Timestamp(last["date"]) - __import__("pandas").Timedelta(days=182)).date())][-1]
    chg = last["trend_adj_s_km"] - six["trend_adj_s_km"]
    g = F["vs_garmin"].get("garmin_10k_speed", {})
    rep = {
        "__CSS__": CSS, "__REF__": str(F["ref_hr"]), "__N__": str(F["runs"]), "__FROM__": runs[0]["date"], "__TO__": last["date"],
        "__NOW__": mmss(last["trend_s_km"]), "__NOW_ADJ__": mmss(last["trend_adj_s_km"]), "__CHG__": f"{chg:+.0f} ש'",
        "__NOISE__": f"{F['split_half_sd_s_km']:.0f}", "__SPLIT__": f"{F['split_half_r']:.2f}", "__RHO__": f"{g.get('rho', float('nan')):.2f}",
        "__RHO_LO__": f"{g.get('lo', float('nan')):.2f}", "__RHO_HI__": f"{g.get('hi', float('nan')):.2f}", "__MONTHS__": str(g.get("months", 0)),
        "__VO2__": f"{F['vs_garmin'].get('vo2max', {}).get('rho', float('nan')):.2f}", "__HEAT__": f"{F['heat_s_km_per_c']:.1f}",
        "__HEAT_LO__": f"{F['heat_ci'][0]:.1f}", "__HEAT_HI__": f"{F['heat_ci'][1]:.1f}", "__SLOPE__": f"{F['slope_bpm_per_ms']:.0f}", "__SHORT__": str(F["runs_left_out_short"]),
        "__DATA__": json.dumps(F, ensure_ascii=False).replace("</", "<\\/"),
    }
    page = PAGE
    for a, b in rep.items():
        page = page.replace(a, b)
    out = args.data / "reports" / "fitness_report.html"
    out.write_text(page, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
