"use strict";
/* Polymarket's hold on incoming orders: one change inside August, and a third level in autumn. */
function delayPage(){
  const d=E.delay,shape=d.shape,times=shape.grid_ms,reg=E.regimes,first=d.first_quote;
  const tests=reg.placebos.dates.filter(r=>r.complete);
  const months=E.order.stages.months,moved=months.august.median_lead_ms-months.fall.median_lead_ms;
  const was=first["250_all-50_all"].raw,now=first["250_all-150"].raw;
  const medians={"250_all":[was.medians_ms[0],was.median_ci_ms[0]],"50_all":[was.medians_ms[1],was.median_ci_ms[1]],"150":[now.medians_ms[1],now.median_ci_ms[1]]};
  const span=t=>fmt(t[0])+" ms ("+fmt(t[1])+" to "+fmt(t[2])+")";
  const trades=k=>shape.periods[k].print_half_ms[0],keepTrades=Math.round(100*(1-(trades("250_all")-trades("150"))/moved));
  const predicted=[...first["250-50"].raw.medians_ms].sort((a,b)=>a-b);
  const clockMoves=E.review.moved_clock,moves=clockMoves.offsets_ms,lengths=k=>clockMoves.periods[k].from_0.width_ms;
  const changed=(name,key)=>{const r=shape.differences[name][key];return fmt(r[0])+" ("+fmt(r[1])+" to "+fmt(r[2])+")"};
  view.innerHTML=intro("Order hold · 250 → 50 → 150 ms","Did the rule change speed up quotes?","Polymarket waits a moment before it matches an order that would trade at once. It cut this hold from 250 to 50 ms on August 17 and raised it to 150 ms on September 4. Quotes sped up on the first date. In autumn they were slower than in either August period, so the hold alone does not set their speed.",dl("curveCSV","Curves CSV"))+`
  <div class="stack read">
    <div class="split">
      <section class="panel"><div class="row"><h2>How far the price moves after a Bitcoin shock</h2>${segment("curveUnit","Vertical axis",[["cents","Cents"],["share","Share of 3 s move"]],"cents")}</div>
        <p class="sub" id="curveText"></p>
        ${plot("curves","Average quote move after a Bitcoin shock under three order holds","tall")}
        ${legend(holds.map(([,name,color])=>[color,name]))}</section>
      <section class="panel">
        ${range("curveAt","Time after the shock",times[0],times.at(-1),25,250)}
        <div id="curveRead" aria-live="polite"></div>
        <div class="divider"></div><h3>Autumn’s move takes longer</h3>
        <p class="note">Going from a quarter to three quarters of the move takes ${holds.map(([k])=>fmt(shape.periods[k].width_ms[0])).join(", ").replace(/, ([^,]*)$/," and $1")} ms in these three periods. Further down, see whether clock errors could explain that.</p>
      </section>
    </div>
    <section class="panel"><h2>The prediction for autumn failed</h2>
      <p class="sub">Median time from a shock to the first matching quote, by UTC day, on venue stamps. The shaded zone is the range written down before scoring autumn: between August’s ${fmt(predicted[0])} and ${fmt(predicted[1])} ms.</p>
      ${plot("dayMedians","Median time to the first matching quote on each of 37 days, in milliseconds","days")}
      ${legend(holds.map(([,name,color])=>[color,name]))}
      ${table(["Order hold","Median first quote","Quote move, 25% to 75%","Trades, half of their response"],holds.map(([k,name])=>{const p=shape.periods[k];return [name,span([medians[k][0],...medians[k][1]]),span(p.width_ms),span(p.print_half_ms)]}))}
      <p class="note">Intervals redraw whole UTC hours. August 17 mixes both sides of the change. After matching on time left, shock size and price, autumn is still ${fmt(-first["250_all-150"].matched.drop_ms)} ms slower than August’s 250 ms period. The trades that follow a shock do fall in the predicted order, which depends on what their stamp marks. See below.</p>
    </section>
    <section class="panel"><h2>Could clock errors explain the different lengths?</h2>
      <p class="sub">Move one period’s quote clock by the amount shown and measure again how long its price takes from a quarter to three quarters of the move, in ms.</p>
      <div class="split spaced"><div>${plot("lengths","Length of the average response for each moved quote clock, in milliseconds")}
        ${legend([...holds.map(([,name,color])=>[color,name]),["#f6f6f8","Errors allowed"]])}</div>
      <div>${range("lengthMax","Largest clock error allowed",0,300,25,100)}<div id="lengthRead" aria-live="polite"></div></div></div>
      <p class="note spaced">Each period may be wrong by a different amount. Both the starting price and the end point are read again at every offset. This needs quotes from 0.8 s before to 3.3 s after each shock, so the values at zero differ by about 1 ms from the table above.</p>
    </section>
    <div class="split even">
      <section class="panel"><div class="row"><h2>Was August 17 special?</h2>${select("cutAxis","Measure",[["quotes","Time to first quote"],["shared","Shift both periods’ stamps"]],"quotes")}</div>
        <p class="sub" id="cutText"></p>
        ${plot("cutChart","Change at 11:00 UTC on each August date","")}
        <div id="cutKey"></div><p class="note spaced" id="cutNote"></p></section>
      <section class="panel"><h2>Before and after the cut</h2>
        ${table(["First quote, ms","Before → after","Faster by"],[["Aug 14–18, all shocks",reg.historical.tie_stable],["Same, matched",reg.historical.overlap],["24 h each side, matched",reg.symmetric.overlap],["All of August, matched",first["250_all-50_all"].matched]].map(([n,r])=>[n,r.medians_ms.map(v=>fmt(v)).join(" → "),fmt(r.drop_ms)+" ("+r.ci_ms.map(v=>fmt(v)).join(" to ")+")"]))}
        <div class="divider"></div><h3>The response also became shorter</h3>
        ${table(["Milliseconds","Before → after","Change"],[["Quote move, 25–75%","250_all","50_all","width_ms"],["Half of trade response","250_all","50_all","print_half_ms"],["Same, Aug 14–18 only","250","50","print_half_ms"]].map(([n,a,b,key])=>[n,[a,b].map(k=>fmt(shape.periods[k][key][0])).join(" → "),changed(a+"-"+b,key)]))}
        <p class="note">All of August unless stated, with 95% intervals. The date fits the rule, and both measures agree.</p>
      </section>
    </div>
    <section class="panel"><div class="row"><div><div class="eyebrow">An illustration</div><h2 style="margin-top:8px">Could a moved stamp rescue the prediction?</h2></div></div>
      <p class="sub">When a trade uses up a quote, Polymarket sends a quote change and a trade report. The gap between their stamps shrank from ${fmt(months.august.median_lead_ms)} ms in August to ${fmt(months.fall.median_lead_ms)} ms in autumn. The files cannot say which stamp moved, or whether it moved equally for every message. Suppose it did, divide the ${fmt(moved)} ms between the two and restate autumn on August’s terms.</p>
      <div class="split spaced"><div>${plot("splitChart","Autumn response times on August terms for a chosen split of the stamp change","lanes")}
        ${legend([[green,"August, 50 ms hold"],[blue,"August, 250 ms hold"],[orange,"Autumn, restated"],["#8d8d99","Autumn, as stamped"]])}</div>
      <div>${range("splitShare","Part of the change given to quotes",0,100,1,50)}<div id="splitRead" aria-live="polite"></div></div></div>
      <p class="note spaced">No split puts autumn’s quotes between the two August values. The order of trades survives only when quotes take about ${fmt(keepTrades)}% or more of the change. See <a class="textlink" href="#clocks">what a stamp marks</a>.</p>
    </section>
    ${fold("How were the periods compared?",`<p>A shock is a Bitcoin move of at least 1.5 basis points in 100 ms. The first matching quote is the first midpoint change of a full tick in Bitcoin’s direction. A quote that disappears or goes silent first is treated as unknown from that moment on. Medians come from survival curves that allow for such losses.</p><p>The curves average the move in Bitcoin’s direction, less the same move at quiet moments in the same contract. Heights depend on the days sampled. August 19–21 were volatile, and shocks late in a contract move the price further.</p><p>Matching uses cells of time left, shock size and prior price that both periods share. August 16 compares only 6 earlier shocks with 30 later ones, so its value is weak evidence.</p><p>Exactly half of the usable shocks after the cut had responded by 75 ms. A rounding error once read that as just under half and gave 76 ms, the figure in the December 10 paper. The counts are now compared as whole numbers.</p>`)}
    ${fold("Why is this not proof that the rule caused the change?",`<p>It is one change on one date, three days after the settlement rule also changed. A shorter hold leaves less time to replace an old quote, so faster quotes would make sense. But participants may have changed their systems for the same date, and these files have no market without the change to compare with.</p><p>Across months something else matters more than the hold. Different participants, calmer markets or a changed message system could each explain autumn’s slower quotes. These data cannot tell them apart.</p>`)}
  </div>`;
  let unit="cents",at=250,drawCurve=()=>{},drawCut=()=>{},drawSplit=()=>{},drawLengths=()=>{};
  function curve(){
    const share=unit==="share",i=times.indexOf(at);
    $("#curveText").textContent=share?"Each curve divided by its own value after three seconds. Milliseconds after the Binance trade, on venue stamps.":"Average move in Bitcoin’s direction less quiet moments, with 95% shading. Milliseconds after the Binance trade, on venue stamps.";
    drawCurve=()=>series("curves",times,holds.map(([k,name,color])=>{
      const p=shape.periods[k],f=share?100/p.final[0]:1;
      return {y:p.cents.map(v=>v*f),...(share?{}:{lo:p.cents_lo,hi:p.cents_hi}),color,name}
    }),{unit:share?"%":"¢",xunit:" ms",ticks:[-500,0,500,1000,1500,2000,2500,3000],zero:true,marker:i,onPick:j=>choose($("#curveAt"),times[j])});
    drawCurve();
    $("#curveRead").innerHTML=table(["At "+signed(at,0)+" ms","Move","Share of 3 s move"],holds.map(([k,name])=>{const p=shape.periods[k];return [name.split(" · ")[1],signed(p.cents[i])+"¢",fmt(100*p.cents[i]/p.final[0])+"%"]}))
  }
  bindRange("curveAt",v=>{at=v;curve()},v=>signed(v,0)+" ms");
  bindSeg("curveUnit",v=>{unit=v;curve()});
  $("#curveCSV").onclick=()=>csv("response-curves",["ms_after_shock",...holds.flatMap(([k])=>["cents","lo95","hi95"].map(n=>n+"_"+d.delay_ms[k]+"ms_hold"))],times.map((t,i)=>[t,...holds.flatMap(([k])=>[shape.periods[k].cents[i],shape.periods[k].cents_lo[i],shape.periods[k].cents_hi[i]])]));
  const drawDays=()=>dayDots("dayMedians",d.days.map(r=>{
    const color=isAutumn(r.day)?orange:r.day<"2026-08-17"?blue:green;
    return {day:r.day,y:r.median_ms,color,part:isAutumn(r.day)?"October 17 – November 8":"August 8–21",rows:[[color,"Median",ms(r.median_ms)],["","Usable shocks",fmt(r.eligible)]]}
  }),{low:0,high:600,by:150,band:r=>isAutumn(r.day)?predicted:null});
  bindRange("lengthMax",max=>{
    const inside=k=>lengths(k).filter((_,i)=>Math.abs(moves[i])<=max),gap=(a,b)=>Math.min(...inside(a))-Math.max(...inside(b));
    drawLengths=()=>{
      const g=series("lengths",moves,holds.map(([k,name,color])=>({y:lengths(k),color,name:name.split(" · ")[0]})),{unit:" ms",xunit:" ms",head:v=>"Clock moved by "+signed(v,0)+" ms",low:0,high:600,by:150,ticks:[-300,-200,-100,0,100,200,300],zero:true,digits:0});
      for(const v of max?[-max,max]:[0])line(g.c,g.x(v),g.top,g.x(v),g.bottom,"#f6f6f8",1.3,[5,4])
    };
    drawLengths();
    const word=v=>signed(v,0)+" ms",limit=(n,name)=>fmt(clockMoves.gaps["from_0_within_"+n][name].lower_ms);
    $("#lengthRead").innerHTML=table(["Smallest possible difference","Length"],[["Autumn less Aug 8–17",gap("150","250_all")],["Autumn less Aug 17–21",gap("150","50_all")],["Aug 8–17 less Aug 17–21",gap("250_all","50_all")]].map(([n,v])=>[n,`<span class="${v>0?"good":"warm"}">${word(v)}</span>`]))+
      leadNote("Autumn stays longer.","The 95% lower limits are "+limit(100,"autumn less 250")+" and "+limit(100,"autumn less 50")+" ms for errors up to 100 ms, and "+limit(300,"autumn less 250")+" and "+limit(300,"autumn less 50")+" ms up to 300 ms. August’s shorter move after the cut is safe only against the smaller errors: "+limit(100,"250 less 50")+" ms up to 100 ms and "+signed(clockMoves.gaps.from_0_within_300["250 less 50"].lower_ms,0)+" ms up to 300 ms.")
  },radius);
  function cut(){
    const kind=$("#cutAxis").value,old=E.challenge.regime,shifts=E.challenge.shifts_ms;
    if(kind==="quotes"){
      $("#cutText").textContent="How much the median fell at 11:00 UTC on each date, in ms: 24 hours after against 24 hours before.";
      const other="#8d8d99";
      drawCut=()=>dayDots("cutChart",tests.map(r=>{const color=r.date.endsWith("-17")?green:other;return {day:r.date,y:r.overlap.drop_ms,color,part:"Matched on time left, size and price",rows:[[color,"Faster by, matched",fmt(r.overlap.drop_ms)+" ms"],["","All shocks",fmt(r.raw.drop_ms)+" ms"],["","Matched shocks",r.overlap.support.map(v=>fmt(v)).join(" and ")]]}}),{low:-200,high:200,by:100});
      $("#cutKey").innerHTML=legend([[green,"The rule changed at this moment"],[other,"It did not"]]);
      const thin=tests.find(r=>r.date.endsWith("-16")).overlap.support;
      $("#cutNote").textContent="August 17 has the largest fall of the "+tests.length+" dates. August 16 compares only "+thin[0]+" shocks with "+thin[1]+"."
    }else{
      $("#cutText").textContent="Move Polymarket’s stamps by the same amount in both periods, in ms, and measure the medians again.";
      drawCut=()=>series("cutChart",shifts,[{y:old.before.km_ms,color:blue,name:"Before"},{y:old.after.km_ms,color:green,name:"After"},{y:old.drop_ms,color:orange,name:"Difference"}],{unit:" ms",xunit:" ms",ticks:[-100,-50,0,50,100],marker:shifts.indexOf(0),zero:true,digits:0});
      $("#cutKey").innerHTML=legend([[blue,"Before"],[green,"After"],[orange,"Difference"]]);
      $("#cutNote").textContent="A clock error shared by both periods keeps the difference between "+fmt(Math.min(...old.drop_ms))+" and "+fmt(Math.max(...old.drop_ms))+" ms. Two separate errors of up to 100 ms would allow anything from "+signed(old.independent_shift_range[0],0)+" to "+fmt(old.independent_shift_range[1])+" ms."
    }
    drawCut()
  }
  $("#cutAxis").onchange=cut;cut();
  const rowsOf=part=>[
    ["First matching quote",medians["50_all"][0],medians["250_all"][0],medians["150"][0],medians["150"][0]-moved*part],
    ["Trades, half of response",trades("50_all"),trades("250_all"),trades("150"),trades("150")+moved*(1-part)]];
  function split(v){
    const rows=rowsOf(v/100);
    drawSplit=()=>{
      const el=$("#splitChart"),{c,w,h}=setup(el),left=14,right=w-18,max=340,x=t=>left+(right-left)*t/max,bottom=h-28;
      for(let t=0;t<=300;t+=w<460?100:50){line(c,x(t),12,x(t),bottom,"#ffffff14");textAt(c,fmt(t),x(t),bottom+16,dim,"center",12,400,true)}
      textAt(c,"ms",right,bottom+16,dim,"right",12);
      rows.forEach(([name,a,b,from,to],i)=>{
        const y=64+i*76;
        textAt(c,name,x(0),y-32,white,"left",13.5,520);
        c.fillStyle="#ffffff12";c.fillRect(x(a),y-13,x(b)-x(a),26);
        line(c,x(0),y,x(max),y,"#33333b",1);
        line(c,x(from),y,x(to),y,orange+"aa",3);
        dot(c,x(a),y,5.5,green);dot(c,x(b),y,5.5,blue);dot(c,x(from),y,4.5,"#8d8d99");dot(c,x(to),y,6.5,orange);
        textAt(c,fmt(to),x(to),y+21,orange,"center",12.5,550,true)
      });
      readout(el,(px,py)=>{
        const i=py<105?0:1,[name,a,b,from,to]=rows[i];
        return {x:bounds(px,left,right),title:name,rows:[[green,"August, 50 ms hold",ms(a)],[blue,"August, 250 ms hold",ms(b)],["#8d8d99","Autumn, as stamped",ms(from)],[orange,"Autumn, restated",ms(to)]]}
      })
    };
    drawSplit();
    const inside=([,a,b,,to])=>to>a&&to<b,word=r=>inside(r)?'<span class="good">between them</span>':'<span class="warm">slower than both</span>';
    $("#splitRead").innerHTML=table(["On August’s terms","Autumn","Against August"],rows.map(r=>[r[0],ms(r[4]),word(r)]))+`<p class="hint">Quotes take ${fmt(moved*v/100)} ms of the change and trades ${fmt(Math.round(moved)-Math.round(moved*v/100))} ms.</p>`
  }
  bindRange("splitShare",split,v=>v+"%");
  redraw(()=>{drawCurve();drawDays();drawLengths();drawCut();drawSplit()})
}
