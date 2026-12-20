"use strict";
const ci=(t,d=2,suffix="")=>t?`${signed(t[1],d)} to ${signed(t[2],d)}${suffix}`:"Unavailable";
const periodNames=[["main","Aug 14–21 · Main sample"],["replication","Aug 8–13 · Earlier sample"]];
const autumnName=["autumn","Oct 17–Nov 8 · Autumn recording"];
const holds=[["250_all","Aug 8–17 · 250 ms hold",blue],["50_all","Aug 17–21 · 50 ms hold",green],["150","Oct 17–Nov 8 · 150 ms hold",orange]];
const isAutumn=day=>day>="2026-10";
const shortDay=day=>(+day.slice(5,7))+"/"+(+day.slice(8));
const ms=v=>fmt(v)+" ms", radius=v=>"±"+fmt(v)+" ms";
const valueBlock=(n,desc,cls="")=>`<div class="value"><div class="number ${cls}">${n}</div><p class="sub">${desc}</p></div>`;
const leadNote=(a,b)=>`<div class="hint"><strong>${a}</strong> ${b}</div>`;

/* One readout per plot. Every chart calls this, so no value is reachable by eye alone. */
function readout(el,find){
  const box=el.parentElement;
  let tip=box.querySelector(".tip"),rule=box.querySelector(".cross");
  if(!tip){
    tip=document.createElement("div");tip.className="tip";tip.setAttribute("aria-hidden","true");
    rule=document.createElement("div");rule.className="cross";box.append(rule,tip)
  }
  const hide=()=>{tip.hidden=rule.hidden=true};hide();
  el.onpointerleave=hide;
  el.onpointermove=e=>{
    const r=el.getBoundingClientRect(),hit=find(e.clientX-r.left,e.clientY-r.top);
    if(!hit){hide();return}
    tip.innerHTML=`<strong>${hit.title}</strong>`+hit.rows.map(([color,name,value])=>`<div><span>${color?`<i style="--color:${color}"></i>`:""}${name}</span><b>${value}</b></div>`).join("");
    tip.hidden=false;rule.hidden=hit.top==null;
    if(hit.top!=null){rule.style.left=hit.x+"px";rule.style.top=hit.top+"px";rule.style.height=(hit.bottom-hit.top)+"px"}
    const w=tip.offsetWidth,h=tip.offsetHeight,left=hit.x+14+w>r.width?hit.x-14-w:hit.x+14;
    tip.style.left=bounds(left,4,Math.max(4,r.width-w-4))+"px";
    tip.style.top=bounds(e.clientY-r.top-h-12,4,Math.max(4,r.height-h-4))+"px"
  }
}
const niceStep=raw=>{const pow=10**Math.floor(Math.log10(raw));return [1,1.5,2,2.5,3,4,5,6,8,10].find(v=>v*pow>=raw-1e-12)*pow};
function grid(c,left,right,y,min,max,by,unit=""){
  const dec=by>=1&&Number.isInteger(by)?0:by>=.1?1:2;
  for(let v=min;v<=max+1e-6;v+=by){
    const zero=Math.abs(v)<1e-7;
    line(c,left,y(v),right,y(v),zero?"#777784":"#ffffff17",1,zero?[4,3]:[]);
    textAt(c,fmt(zero?0:v,dec)+unit,left-8,y(v),dim,"right",12,400,true)
  }
}
function series(id,xs,lines,opt={}){
  const el=$("#"+id),{c,w,h}=setup(el);
  const small=w<500, left=small?49:61, right=w-20,top=15,bottom=h-31;
  const values=lines.flatMap(l=>[...l.y,...(l.lo||[]),...(l.hi||[])]).filter(v=>v!=null&&Number.isFinite(v));
  const low=opt.low??Math.min(...values,0),high=opt.high??Math.max(...values,0);
  const by=opt.by??niceStep((high-low||1)/4);
  const min=opt.low??Math.floor(low/by)*by,max=opt.high??Math.ceil(high/by)*by;
  const x=v=>left+(right-left)*(v-xs[0])/(xs.at(-1)-xs[0]||1);
  const y=v=>bottom-(bottom-top)*(v-min)/(max-min||1);
  grid(c,left,right,y,min,max,by,opt.unit||"");
  const xticks=opt.ticks||Array.from({length:small?4:6},(_,i)=>xs[Math.round(i*(xs.length-1)/(small?3:5))]);
  let final=-100;
  for(const v of xticks){
    const X=x(v);if(X-final<43&&v!==xs.at(-1))continue;
    if(v!==xs.at(-1)&&right-X<43)continue;
    textAt(c,opt.xtick?opt.xtick(v):fmt(v),X,bottom+19,dim,v===xs.at(-1)?"right":"center",12,400,true);final=X
  }
  c.save();c.beginPath();c.rect(left-4,top-6,right-left+10,bottom-top+13);c.clip();
  for(const l of lines){
    if(l.lo&&l.hi){
      const path=xs.map((t,i)=>[x(t),y(l.hi[i])]).concat(xs.map((t,i)=>[x(t),y(l.lo[i])]).reverse());
      c.fillStyle=l.color+"21";c.beginPath();path.forEach(([a,b],i)=>i?c.lineTo(a,b):c.moveTo(a,b));c.closePath();c.fill()
    }
    ribbon(c,l.y.map((v,i)=>v==null?null:[x(xs[i]),y(v)]),l.color,l.width??2,l.dash||[]);
    if(l.points||xs.length<=17)l.y.forEach((v,i)=>{if(v!=null)dot(c,x(xs[i]),y(v),3,l.color)})
  }
  if(opt.marker!=null){
    const i=opt.marker;
    line(c,x(xs[i]),top,x(xs[i]),bottom,"#efeff686",1,[4,4]);
    for(const l of lines)if(l.y[i]!=null)dot(c,x(xs[i]),y(l.y[i]),4.5,l.color);
  }
  if(opt.zero&&xs[0]<0&&xs.at(-1)>0)line(c,x(0),top,x(0),bottom,"#ffffff50",1,[5,4]);
  c.restore();
  const nearestIndex=px=>{let j=0;xs.forEach((v,i)=>{if(Math.abs(x(v)-px)<Math.abs(x(xs[j])-px))j=i});return j};
  const digits=opt.digits??(max-min>=20?1:max-min>=2?2:3);
  readout(el,px=>{
    if(px<left-12||px>right+12)return null;
    const j=nearestIndex(px);
    return {x:x(xs[j]),top,bottom,title:opt.head?opt.head(xs[j]):(opt.xtick?opt.xtick(xs[j]):fmt(xs[j]))+(opt.xunit||""),
      rows:lines.filter(l=>l.y[j]!=null&&l.name!==null).flatMap(l=>[[l.color,l.name||"Estimate",signed(l.y[j],digits)+(opt.unit||"")],...(l.lo&&l.lo[j]!=null?[["","95% band",signed(l.lo[j],digits)+" to "+signed(l.hi[j],digits)]]:[])])}
  });
  if(opt.onPick){
    el.parentElement.classList.add("interactive");
    el.onpointerdown=e=>opt.onPick(nearestIndex(e.clientX-el.getBoundingClientRect().left))
  }
  return {x,y,left,right,top,bottom,c,w,h}
}
/* One dot per day. August and autumn sit in separate panels because ten weeks lie between them. */
function dayDots(id,rows,opt={}){
  const el=$("#"+id),{c,w,h}=setup(el),small=w<520,left=small?44:58,right=w-12,top=28,bottom=h-31,gap=small?20:40;
  const parts=[...new Set(rows.map(r=>r.part))].map(k=>rows.filter(r=>r.part===k));
  const values=rows.flatMap(r=>[r.y,...(r.range||[])]).filter(Number.isFinite),low=opt.low??Math.min(0,...values),high=opt.high??Math.max(0,...values);
  const by=opt.by??niceStep((high-low||1)/4),min=opt.low??Math.floor(low/by)*by,max=opt.high??Math.ceil(high/by)*by;
  const y=v=>bottom-(bottom-top)*(v-min)/(max-min||1),step=(right-left-gap*(parts.length-1))/rows.length,spots=[];
  let at=left;
  parts.forEach((part,i)=>{
    const end=at+step*part.length;
    if(i===0)grid(c,at,end,y,min,max,by,opt.unit||"");
    else for(let v=min;v<=max+1e-6;v+=by)line(c,at,y(v),end,y(v),Math.abs(v)<1e-7?"#777784":"#ffffff17",1,Math.abs(v)<1e-7?[4,3]:[]);
    textAt(c,part[0].part,at,11,white,"left",12.5,520);
    const band=opt.band?.(part[0]);
    if(band){c.fillStyle="#ffffff12";c.fillRect(at,y(band[1]),end-at,y(band[0])-y(band[1]))}
    const every=Math.max(1,Math.ceil((small?46:39)/step));
    part.forEach((r,j)=>{
      const X=at+step*(j+.5);spots.push([X,r]);
      if(j%every===0)textAt(c,shortDay(r.day),X,bottom+18,dim,"center",11.5,400,true);
      if(!Number.isFinite(r.y))return;
      line(c,X,y(0<min?min:0),X,y(r.y),r.color+"55",Math.min(7,step*.42));
      dot(c,X,y(r.y),small?3.4:4.4,r.color)
    });
    at=end+gap
  });
  readout(el,px=>{
    const near=spots.reduce((a,b)=>Math.abs(b[0]-px)<Math.abs(a[0]-px)?b:a);
    if(Math.abs(near[0]-px)>Math.max(16,step))return null;
    const r=near[1];
    return {x:near[0],top,bottom,title:r.title||new Date(r.day+"T00:00Z").toLocaleDateString("en-GB",{day:"numeric",month:"long",timeZone:"UTC"}),rows:r.rows}
  });
  return {y,spots}
}
/* Outlined histograms that share their bins. */
function outlines(id,edges,lines,opt={}){
  const el=$("#"+id),{c,w,h}=setup(el),small=w<500,left=small?44:58,right=w-18,top=14,bottom=h-31;
  const high=Math.max(...lines.flatMap(l=>l.y)),by=niceStep(high/4),max=Math.ceil(high/by)*by;
  const x=v=>left+(right-left)*(v-edges[0])/(edges.at(-1)-edges[0]),y=v=>bottom-(bottom-top)*v/max;
  grid(c,left,right,y,0,max,by,opt.unit||"");
  for(const v of opt.ticks)textAt(c,fmt(v),x(v),bottom+18,dim,v===edges.at(-1)?"right":"center",12,400,true);
  if(edges[0]<0)line(c,x(0),top,x(0),bottom,"#ffffff50",1,[5,4]);
  for(const l of lines){
    const path=[[x(edges[0]),y(0)]];
    l.y.forEach((v,i)=>path.push([x(edges[i]),y(v)],[x(edges[i+1]),y(v)]));path.push([x(edges.at(-1)),y(0)]);
    c.beginPath();path.forEach(([a,b],i)=>i?c.lineTo(a,b):c.moveTo(a,b));c.closePath();c.fillStyle=l.color+"1c";c.fill();
    ribbon(c,path,l.color,2)
  }
  readout(el,px=>{
    if(px<left||px>right)return null;
    const i=Math.min(edges.length-2,Math.floor((px-left)/(right-left)*(edges.length-1)));
    return {x:(x(edges[i])+x(edges[i+1]))/2,top,bottom,title:fmt(edges[i])+" to "+fmt(edges[i+1])+" ms",rows:lines.map(l=>[l.color,l.name,fmt(l.y[i],opt.digits??0)])}
  })
}
function triple(rows,color=green,name="Estimate"){return {y:rows.map(r=>r[0]),lo:rows.map(r=>r[1]),hi:rows.map(r=>r[2]),color,name}}
function choose(el,v){el.value=v;el.oninput()}
function stress(){
  const limit=r=>r.breaks.adverse.no_positive_lower-5,gap=E.recorder.venue.missing,live=E.review.quoted,map=E["missing-map"];
  const three=[["main",E.bounds.main.lower.zero],["replication",E.bounds.replication.lower.zero],["autumn",gap.lower]];
  const worst=t=>signed(t[0],1)+" ("+signed(t[1],1)+" to "+signed(t[2],1)+")",autumnLeft=live.autumn.by_time_left;
  view.innerHTML=intro("August and autumn · Clock errors and missing data","When does the signal disappear?","Shift the quote paths, keep the Bitcoin shocks and watch the estimate fall. August’s main sample keeps a clearly positive effect under any pattern of clock errors up to "+limit(E.stress.main.paired_stress)+" ms. Autumn keeps one up to "+limit(E.recorder.venue.timing)+" ms.",dl("stressCSV","Sweep CSV"))+`
   <div class="stack">
    <div class="split">
      <section class="panel"><h2 id="sTitle">Signed excess midpoint move</h2><p class="sub" id="sSubtitle"></p><div class="spaced" id="sKey"></div>
       ${plot("stressChart","Excess response under timing uncertainty. Use the range control to read the effect and uncertainty.")}
       <p class="note" id="sNote"></p></section>
      <section class="panel">
       ${select("period","Observation period",[...periodNames,autumnName],"main")}
       ${select("metric","Outcome",[["paired_stress","Paired change, prior move removed"],["cents","Endpoint change · unpaired"],["pp","Any tick hit · unpaired"]],"paired_stress")}
       ${select("profile","Clock error",[["adverse","Least favorable within each set"],["uniform","Uniform timing jitter"],["global_lower","One worst offset for all rows"],["hour_lower","One worst offset per hour"],["fixed","One specified offset"],["continuous","All offsets · endpoint bound"]],"adverse")}
       <div id="sRange"></div><div id="sValue" aria-live="polite"></div><div id="sDecision"></div>
      </section>
    </div>
    <div class="grid2"><section class="panel"><h2>Four ways to lose the result</h2><p class="sub">First limit, in 5 ms steps, that satisfies each rule.</p><div id="breaks"></div></section>
    <section class="panel"><h2>Do a few large moves make the result?</h2><div id="attrition"></div>${range("remove","Discard the largest paired moves",0,50,1,10)}<div id="selection"></div></section></div>
    <section class="panel"><div class="eyebrow">Missing outcomes</div><h2 style="margin-top:8px">What if every missing outcome went against us?</h2>
      <p class="sub">Count every unknown shock as a miss and every unknown control as a hit. Excess hits in percentage points, with 95% intervals.</p>
      ${table(["","Aug 14–21","Aug 8–13","Oct 17–Nov 8"],[
        ["All shocks",...three.map(([k])=>fmt(live[k].shocks))],
        ["Unknown outcomes",...three.map(([k])=>fmt(live[k].unknown))],
        ["Worst case, all shocks",...three.map(([,t])=>`<span class="${t[1]>0?"good":"warm"}">${worst(t)}</span>`)],
        ["Bid and ask both quoted just before",...three.map(([k])=>fmt(live[k].at_0_ms.shocks))],
        ["Unknown outcomes among them",...three.map(([k])=>fmt(live[k].at_0_ms.lost_shocks))],
        ["Worst case, quoted just before",...three.map(([k])=>`<span class="good">${worst(live[k].at_0_ms.worst_pp)}</span>`)],
        ["Worst case, quoted 5 s before",...three.map(([k])=>`<span class="good">${worst(live[k].at_5000_ms.worst_pp)}</span>`)]])}
      <p class="note">Over all shocks, August stays above zero and autumn does not. But in ${percent(live.autumn.no_quote_before/live.autumn.unknown,0)} of autumn’s unknown cases there was no bid or no ask just before the shock, so no midpoint could follow. Asking for both looks only at the past and loses hardly any outcome. The result therefore describes moments with a two-sided quote. In autumn that covers ${percent(autumnLeft[2].quoted/autumnLeft[2].shocks,0)} of shocks with over two minutes left and ${percent(autumnLeft[0].quoted/autumnLeft[0].shocks,0)} in the last minute.</p></section>
    <section class="panel"><div class="row"><div><div class="eyebrow">Autumn · all ${fmt(gap.shocks)} shocks</div><h2 style="margin-top:8px">How bad would the missing outcomes have to be?</h2></div>${dl("mapCSV","Map CSV")}</div>
      <p class="sub">Across: ms added to every Polymarket stamp. Up: how badly the missing outcomes turn out. At 0% they behave like the observed ones with the same time left. At 100% all of them go against the result.</p>
      <div class="split spaced"><div>${plot("missMap","Autumn excess hit rate by quote shift and by how badly missing outcomes turn out","tall")}
        ${legend([[green,"95% band above zero"],["#73737c","Band includes zero"],[orange,"Band below zero"],["#f6f6f8","Estimate is zero"]])}</div>
      <div>${range("missShift","Added to Polymarket stamps",-300,300,5,0)}${range("missPart","How badly missing outcomes turn out",0,100,5,50)}
        <div class="row"><span class="slidername">Resample whole</span>${segment("missUnit","Resampling block",[["hours","Hours"],["days","Days"]],"hours")}</div>
        <div id="missRead" aria-live="polite"></div></div></div>
      <p class="note spaced">Added after seeing the results. One band covers all ${fmt(map.offsets_ms.length*map.severity_pct.length)} settings, so it is slightly wider than the interval in the table. The percentage is an assumption about unseen outcomes and says nothing about how likely it is.</p></section>
    <section class="panel"><div class="row"><div><div class="eyebrow">August · all detected shocks</div><h2 style="margin-top:8px">Add clock errors to the worst case</h2></div><div class="inline">${segment("boundPeriod","Sample for the missing-outcome bound",[["main","Aug 14–21"],["replication","Aug 8–13"]],"main")}${dl("boundsCSV","Bounds CSV")}</div></div>
    <div class="split spaced"><div>
      <p class="sub" id="boundText"></p>
      ${plot("boundPlot","Pessimistic completion of all missing tick outcomes versus time uncertainty, in percentage points")}
      ${legend([[orange,"Worst shift per set"],[blue,"Uniform mean"],[green,"Worst common shift"]])}
    </div><div>
      ${range("rBound","Clock uncertainty",0,300,5,100)}
      <div id="boundRead" aria-live="polite"></div>
    </div></div>
    <div class="divider"></div><p class="note">This assigns every uncertain shock a miss and every uncertain or undrawn control a hit. A shifted, aligned tick counts if it occurs before any gap. Each source shock and its three control slots share the same shift. The lines are lower bounds on the excess hit rate under different clock assumptions. The orange band covers sampling uncertainty. A missing side may make a quote economically undefined, so these assignments are a stress test only.</p></section>
    <section class="panel"><div class="row"><div><div class="eyebrow">Known ground truth</div><h2 style="margin-top:8px">Can the estimator recover a planted lead?</h2></div>${dl("simCSV","Simulation CSV")}</div><p class="sub">512 independent test paths per setting. Compare three estimators on the same asynchronous observations, then change just the delivery or measurement process.</p>
    <div class="split spaced"><div>
    <div class="toolbar">${segment("simMeasure","Recovery metric",[["within_25","Within 25 ms"],["positive","Calls BTC first"],["abstain","Abstains"]],"within_25")}</div>
    ${plot("simChart","Estimator recovery rate on simulated data, by error severity")}
    ${legend([[green,"Asynchronous HY"],[blue,"100 ms returns"],[orange,"5 ms returns"]])}
    </div><div>
    ${select("damage","Noise added to the second stream",[["fifo","FIFO delivery lag"],["batch","Batch interval"],["drop","Random message loss"],["noise","Quote noise multiplier"]],"fifo")}
    <div id="simRange"></div><div id="simRead"></div></div></div>
    <div class="divider"></div><h3>The same tape can tell two stories</h3><p class="sub">These controls use the asynchronous estimator. Detection tests whether any positive association survives a scan of 201 lags. Calling a direction also requires clearing the simultaneous-market buffer.</p>
    <div id="simNull"></div><p class="note">A 100 ms clock shift can reproduce a genuine 100 ms lead exactly. No estimator can distinguish the pair using those observations alone. A negative lag puts the second market first.</p></section>
    <section class="panel"><h2>Test the calibration against the same failure mode</h2><div id="calibrator"></div></section>
    ${fold("What are the controls, bands and limits?",`<p>Each signed contrast compares the Up midpoint at +250 ms with the quote strictly before the shock. Subtract the same move during [−500, −250] ms, then subtract the average of the source shock’s surviving same-contract placebo contrasts. Each matched set gets one vote. At each offset all legs of the set move together.</p><p>The unpaired alternatives compare all complete shocks with all complete controls. The tick hit counts a full directional tick reached at any point, even if it reversed. It uses the original tick size. For this comparison the pessimistic bound selects a minimum per shock and maximum per control, in 5 ms steps. The worst case per matched set and the continuous endpoint bound check every shift, including fractions of a millisecond.</p><p>Each full profile uses its own 2,000-draw UTC-hour bootstrap. Fixed, uniform and unfavorable shifts share one simultaneous 95% band family per outcome and sample. The separate continuous family has a different critical value. The global and hourly minima are descriptive. No common physical clock need realize the set-by-set minimum. The experimental ±0.5¢ and ±5 percentage point margins are illustrative.</p>`)}
    ${fold("What did the simulation assume?",`<p>Each synthetic tape spans 40.96 seconds in 5 ms steps. A common random walk with time-varying volatility and jumps is sampled independently. Price errors, rounding and a known shift enter before delivery. We score the central 36.96 seconds, scanning −500 to +500 ms. Every simulation uses arbitrary price units.</p><p>Detection requires a positive covariance peak above an estimator-specific threshold fitted on 999 independent null paths. Direction requires an absolute lag above the greater of 25 ms and the 95th percentile under a simultaneous control. The within-25-ms rate counts all trials, including misses. The intervals describe Monte Carlo uncertainty conditional on calibration. These examples do not estimate real-world delays.</p>`)}
   </div>`;
  let drawStress=()=>{},drawSim=()=>{},drawBound=()=>{},deletion;
  function completion(v){
    const key=$("#boundPeriod [aria-pressed=true]").dataset.val,d=E.bounds[key],j=v/5,lo=d.lower,hi=d.upper;
    const xs=E.bounds.shifts_ms.filter(v=>v>=0);
    const ts=lo.adverse[j];
    drawBound=()=>series("boundPlot",xs,[triple(lo.adverse,orange,"Worst shift per set"),{y:lo.uniform.map(r=>r[0]),color:blue,name:"Uniform mean"},{y:d.worst_global,color:green,dash:[5,4],name:"Worst common shift"}],{unit:" pp",xunit:" ms",marker:j,onPick:i=>choose($("#rBound"),xs[i])});
    drawBound();
    $("#boundText").textContent=fmt(d.shocks)+" shocks and "+fmt(d.slots)+" planned control slots. At zero shift, "+fmt(d.unknown_shocks)+" shocks and "+fmt(d.unknown_drawn)+" drawn controls are unresolved. "+fmt(d.undrawn)+" control slots lack an eligible draw.";
    $("#boundRead").innerHTML=valueBlock(signed(ts[0])+" pp","Worst set shift · 95% band "+ci(ts,2," pp"),numColor(ts[0]))+
      table(["Lower bound at ±"+v+" ms","Excess"],[["Uniform mean",signed(lo.uniform[j][0])+" pp"],["Worst common offset",signed(d.worst_global[j])+" pp"],["Worst per hour",signed(d.worst_hour[j])+" pp"]])+
      '<p class="hint">At zero shift all possible completions span '+signed(lo.zero[0])+' to '+signed(hi.zero[0])+' pp. The lower band first reaches zero at <b>±'+d.first_uncertain_ms.adverse+' ms</b> with a different unfavorable shift for each set.</p>';
    $("#boundsCSV").onclick=()=>csv("missing-outcomes-"+key,["radius_ms","pessimistic_pp","lo95","hi95","optimistic_pp","lo95_upper","hi95_upper","uniform_pessimistic_pp","common_pessimistic_pp","hour_pessimistic_pp"],xs.map((x,i)=>[x,...lo.adverse[i],...hi.adverse[i],lo.uniform[i][0],d.worst_global[i],d.worst_hour[i]]));
  }
  bindRange("rBound",completion,radius);
  bindSeg("boundPeriod",()=>completion(+$("#rBound").value));
  const shifts=map.offsets_ms,parts=map.severity_pct;
  let drawMap=()=>{},unit="hours",atShift=0,atPart=50;
  function missing(){
    const i=shifts.indexOf(atShift),j=parts.indexOf(atPart),bands=map[unit],[lo,hi]=bands[i][j],v=map.pp[i][j];
    drawMap=()=>{
      const el=$("#missMap"),{c,w,h}=setup(el),small=w<500,left=small?46:58,right=w-14,top=12,bottom=h-31;
      const cw=(right-left)/shifts.length,ch=(bottom-top)/parts.length,X=a=>left+cw*(a+.5),Y=b=>bottom-ch*(b+.5);
      const px=v=>Math.round(v);
      bands.forEach((row,a)=>row.forEach(([l,u],b)=>{
        const x=px(left+cw*a),y=px(bottom-ch*(b+1));
        c.fillStyle=l>0?green+"5c":u<0?orange+"70":"#73737c66";c.fillRect(x,y,px(left+cw*(a+1))-x,px(bottom-ch*b)-y)
      }));
      for(const s of small?[-300,-150,0,150,300]:[-300,-200,-100,0,100,200,300])textAt(c,signed(s,0),X(shifts.indexOf(s)),bottom+18,dim,s===300?"right":"center",12,400,true);
      for(const p of [0,25,50,75,100])textAt(c,p+"%",left-8,Y(parts.indexOf(p)),dim,"right",12,400,true);
      /* The estimate falls in a straight line between the two ends, so its zero is exact. */
      ribbon(c,map.pp.map((row,a)=>{const z=row[0]/(row[0]-row.at(-1));return z<=1?[X(a),Y(z*(parts.length-1))]:null}),"#f6f6f8",1.6);
      textAt(c,"Above zero",X(shifts.indexOf(small?-190:-160)),Y(9),white,"center",small?12.5:14,550);
      textAt(c,"Below zero",X(shifts.indexOf(small?225:230)),Y(16),white,"center",small?12.5:14,550);
      line(c,X(i),top,X(i),bottom,"#efeff6a0",1,[4,4]);line(c,left,Y(j),right,Y(j),"#efeff6a0",1,[4,4]);dot(c,X(i),Y(j),5.5,white);
      const cell=(px,py)=>[bounds(Math.floor((px-left)/cw),0,shifts.length-1),bounds(Math.floor((bottom-py)/ch),0,parts.length-1)];
      readout(el,(px,py)=>{
        if(px<left||px>right||py<top||py>bottom)return null;
        const [a,b]=cell(px,py),[l,u]=bands[a][b];
        return {x:X(a),title:signed(shifts[a],0)+" ms · "+parts[b]+"%",rows:[[l>0?green:u<0?orange:"#9a9aa4","Excess",signed(map.pp[a][b])+" pp"],["","95% band",signed(l)+" to "+signed(u)]]}
      });
      el.parentElement.classList.add("interactive");
      el.onpointerdown=e=>{const r=el.getBoundingClientRect(),[a,b]=cell(e.clientX-r.left,e.clientY-r.top);choose($("#missShift"),shifts[a]);choose($("#missPart"),parts[b])}
    };
    drawMap();
    const first=test=>{const k=parts.findIndex((_,b)=>test(b));return k<0?"never reaches zero":"reaches zero at "+parts[k]+"%"};
    $("#missRead").innerHTML=valueBlock(signed(v)+" pp","95% band "+signed(lo)+" to "+signed(hi)+" pp",lo>0?"good":hi<0?"warm":"neutral")+
      leadNote(lo>0?"Still above zero.":hi<0?"Below zero.":"The band includes zero.","With "+signed(atShift,0)+" ms on the stamps, the band "+first(b=>bands[i][b][0]<=0)+" and the estimate "+first(b=>map.pp[i][b]<=0)+".")
  }
  bindRange("missShift",v=>{atShift=v;missing()},v=>signed(v,0)+" ms");
  bindRange("missPart",v=>{atPart=v;missing()},v=>v+"%");
  bindSeg("missUnit",v=>{unit=v;missing()});
  $("#mapCSV").onclick=()=>csv("missing-outcome-map",["added_to_quote_stamps_ms","severity_pct","excess_pp","lo95_hours","hi95_hours","lo95_days","hi95_days"],shifts.flatMap((s,a)=>parts.map((p,b)=>[s,p,map.pp[a][b],...map.hours[a][b],...map.days[a][b]])));
  function update(){
    const key=$("#period").value,fall=key==="autumn",selectMetric=$("#metric");
    for(const o of selectMetric.options)o.disabled=fall&&o.value!=="paired_stress";
    if(fall)selectMetric.value="paired_stress";
    const metric=selectMetric.value;
    const selectProfile=$("#profile"),paired=metric==="paired_stress",hit=metric==="pp";
    selectProfile.options[0].textContent=paired?"Least favorable per matched set":"Least favorable per observation";
    selectProfile.options[5].disabled=metric!=="cents";
    if(selectProfile.options[5].disabled&&selectProfile.value==="continuous")selectProfile.value="adverse";
    const profile=selectProfile.value,rec=E.recorder.venue;
    const d=fall?{n:rec.complete,paired_stress:rec.timing}:E.stress[key],study=d[metric],total=fall?rec.shocks:E.baseline[key].n,unit=hit?" pp":"¢";
    const fixed=profile==="fixed",desc=profile.endsWith("_lower"),z=paired?60:160;
    const all=paired?study.shifts:E.stress.grid_ms;
    const xs=fixed?all:all.slice(z), rows=desc?study[profile].map(v=>[v,null,null]):study[profile];
    const profileName=selectProfile.selectedOptions[0].textContent;
    $("#sTitle").textContent=hit?"Excess probability of an aligned tick":"Signed excess midpoint change";
    $("#sSubtitle").textContent=(paired?fmt(study.n)+" equally weighted matched shocks":fmt(d.n[0])+" shocks and "+fmt(d.n[1])+" controls")+" · "+(fixed?"Polymarket shift, ms":"Absolute timing budget, ms");
    const displayLines=desc?[{y:rows.map(r=>r[0]),color:orange,name:"Sample minimum"}]:[triple(rows,profile==="adverse"||profile==="continuous"?orange:green,"Excess")];
    const keys=[[displayLines[0].color,profileName]];
    if(!fixed&&profile!=="uniform"){
      displayLines.push({y:study.uniform.map(r=>r[0]),color:blue,dash:[5,3],name:"Uniform mean"});keys.push([blue,"Uniform mean"])
    }
    $("#sKey").innerHTML=legend(keys);
    $("#sNote").textContent=({fixed:"Positive shifts place Polymarket later. Each shift recomputes the baseline and endpoint.",uniform:"Average over equally likely 5 ms offsets from −r to +r. This is an expectation, not an empirical distribution.",global_lower:"A common fixed shift is chosen to minimize the sample average over all offsets inside the budget.",hour_lower:"One shared offset per occupied UTC hour can represent slow drift. Each hour chooses its least favorable shift.",adverse:paired?"Each matched set takes its weakest contrast at any allowed offset, fractions of a millisecond included. A single offset applies to both windows and all its controls.":"Separate unfavorable offsets for each shock and each control give an intentionally conservative bound.",continuous:"The minimum covers every real shift for each path, including fractional milliseconds between recorded stamps."})[profile]+(desc?" This sample bound has no confidence band.":" Shading is a simultaneous 95% band.");
    $("#sRange").innerHTML=range("budget",fixed?"Polymarket shift":"Timing budget",xs[0],xs.at(-1),5,fixed?0:150);
    const s=bindRange("budget",v=>{
      const i=xs.indexOf(v),[a,l,h]=rows[i];
      drawStress=()=>series("stressChart",xs,displayLines,{unit,xunit:" ms",marker:i,zero:true,onPick:j=>choose($("#budget"),xs[j])});
      drawStress();
      $("#sValue").innerHTML=valueBlock(signed(a)+unit,desc?"Sample minimum":`Simultaneous 95% band · ${ci(rows[i],2,unit)}`,numColor(a));
      const r=desc?a:l, worst=profile==="adverse"||profile==="continuous"||desc;
      const note=r>0?(desc?"The sample stays positive under this restriction.":"The lower band remains positive."):(worst?"A positive effect is no longer guaranteed. This does not show the actual signal is zero.":h<0?"The band is below zero.":"The estimate is inconclusive about a strictly positive effect.");
      $("#sDecision").innerHTML=`<div class="hint">${note}</div>`;
      const br=study.breaks[fixed?(v<0?"earlier":"later"):profile];
      const find=pred=>{const row=rows.findIndex(pred);return row===-1?null:xs[row]};
      const threshold=n=>n==null?"Beyond grid":(fixed&&v<0?"−":fixed?"+":"±")+n+" ms";
      const half=desc?find(q=>q[0]<=rows[0][0]/2):br.half;
      const zero=desc?find(q=>q[0]<=0):br.nonpositive;
      const caption=fixed?(v<0?"Earlier shifts":"Later shifts"):"Up to ±"+xs.at(-1)+" ms";
      $("#breaks").innerHTML=table(["Criterion",caption],[["Half the initial estimate",threshold(half)],["Lower band reaches zero",desc?"No band":threshold(br.no_positive_lower)],["Estimate reaches zero",threshold(zero)],["Entire band within "+(hit?"±5 pp":"±0.5¢"),worst?"Not applicable":threshold(br.inside_margin)]])+`<p class="note">Crossings need not be permanent. The margin test asks whether even the upper and lower limits are small. A worst-case minimum alone cannot establish that.</p>`;
    },fixed?v=>signed(v,0)+" ms":radius);
    $("#stressCSV").onclick=()=>csv("timing-"+key+"-"+metric+"-"+profile,["shift_or_radius_ms","estimate"+(hit?"_pp":"_cents"),"lower_95","upper_95"],xs.map((v,i)=>[v,...rows[i]]));
    const n=d.paired_stress.n;
    $("#attrition").innerHTML=`<p class="sub">${fmt(total)} detected · ${fmt(d.n[0])} continuous · ${fmt(n)} with controls. The unobserved outcomes are unknown. This separate test removes the strongest observed results first.</p>`;
    deletion=d.paired_stress.deletion;
    $("#remove").oninput?.()
  }
  for(const el of ["#period","#metric","#profile"])$(el).onchange=update;
  update();
  bindRange("remove",v=>{
    $("#selection").innerHTML=`<div class="hint">Discard ${fmt(deletion.removed[v])} sets and the mean becomes <strong>${signed(deletion.lowest_mean[v])}¢</strong>. Erasing the sample mean takes ${fmt(deletion.erase_count)} targeted deletions (${percent(deletion.erase_share)}). Missing outcomes could behave differently.</div>`
  },v=>v+"%");
  const sim=E.recovery,simRows=Object.fromEntries(sim.scores.map(r=>[r.name,r]));
  let measureKey="within_25";
  function simulation(){
    const k=$("#damage").value,base=simRows.clean;
    const trials=[base,...sim.scores.filter(t=>t.perturbation===k&&t.true_lag_ms===100)];
    const xs=trials.map((t,i)=>!i&&k==="noise"?1:t.severity);
    const curves=["hy","smoothed","raw"].map((name,j)=>({y:trials.map(t=>100*t.methods[name][measureKey][0]),color:[green,blue,orange][j],name:["Asynchronous HY","100 ms returns","5 ms returns"][j]}));
    const show=v=>xs[v]+(k==="noise"?"×":k==="drop"?"%":" ms");
    $("#simRange").innerHTML=range("simLimit","Severity",0,xs.length-1,1,Math.min(3,xs.length-1));
    bindRange("simLimit",i=>{
      drawSim=()=>series("simChart",xs,curves,{low:0,high:100,by:25,unit:"%",marker:i,ticks:xs,xtick:n=>show(xs.indexOf(n)),onPick:j=>choose($("#simLimit"),j)});
      drawSim();
      const hy=trials[i].methods.hy, r=hy[measureKey];
      $("#simRead").innerHTML=valueBlock(percent(r[0]),"HY · 95% simulation interval "+percent(r[1])+" to "+percent(r[2]))+`<p class="hint">Planted lead <b>100 ms</b>. The median raw HY peak is <b>${signed(hy.raw_lag_ms[1],0)} ms</b>. ${({fifo:"Each incoming update waits between zero and this bound. Later updates queue behind it.",drop:"Each update is removed independently with this probability.",batch:"Delivery waits for the next batch boundary.",noise:"This multiplies the standard deviation of the second price error."})[k]}</p>`;
    },show)
  }
  $("#damage").onchange=simulation;bindSeg("simMeasure",v=>{measureKey=v;simulation()});simulation();
  const examples=[["independent","Independent series"],["same_time","Simultaneous"],["reverse","Second venue leads"],["clean","First venue leads"],["same_plus_clock","Simultaneous, +100 ms stamp"],["cancel","Lead, −100 ms stamp"],["reverse_clock","Lead, −200 ms stamp"],["step","Midway clock step of −200 ms"],["ramp","Drift from −100 to +100 ms"],["stalls","One-second stalls every 4 s"],["active_loss","80% loss on large updates"]];
  $("#simNull").innerHTML=table(["Synthetic case","Truth","Median peak","First leads","Second leads","Abstain"],examples.map(([key,label])=>{
    const d=simRows[key],z=d.methods.hy;return [label,d.true_lag_ms==null?"None":signed(d.true_lag_ms,0)+" ms",signed(z.raw_lag_ms[1],0)+" ms",percent(z.positive[0]),percent(z.negative[0]),percent(z.abstain[0])]
  }));
  $("#calibrator").innerHTML=`<p class="sub">The mixed feed queues updates for 0–100 ms, batches every 50 ms and drops 25%. The sparse feed discards 99%. A second calibration uses separate null and simultaneous paths with the same impairment. None of these adjustments are applied to market data.</p>`+table(["HY decision","Clean rule","Matched rule"],Object.entries(sim.recalibrated).flatMap(([name,v])=>v.scores.map((r,i)=>{
    const metric=i===2?"within_25":"any_direction";
    return [(name==="mixture"?"Mixed":"Sparse")+" · "+["false lead on independent","false lead on simultaneous","100 ms recovered within 25 ms"][i],percent(simRows[r.name].methods.hy[metric][0]),percent(r.methods.hy[metric][0])]
  })))+`<p class="note">The recalibrated sparse detector often abstains. Low false-positive rates alone can hide a lack of power.</p>`;
  $("#simCSV").onclick=()=>csv("lag-recovery",["scenario","true_lag_ms","method","median_peak_ms","detected","first_leads","second_leads","abstain","within_25_ms"],sim.scores.flatMap(r=>Object.entries(r.methods).map(([n,m])=>[r.name,r.true_lag_ms,n,m.raw_lag_ms[1],m.detect[0],m.positive[0],m.negative[0],m.abstain[0],m.within_25?.[0]])));
  redraw(()=>{drawStress();drawSim();drawBound();drawMap()})
}

function research(){
  const s=E.stress,v=E.recorder.venue,life=E.lifetime.matched;
  const readings=[
    ["PMData · BTC 5-minute order books","August 2026 quotes, trades and contract references · CC BY 4.0","https://huggingface.co/datasets/mileswangs/polymarket-btc-updown-5m-orderbook-tick-data"],
    ["Fahri-5 · updown-5m-polymarket-raw","October–November 2026, both feeds logged by one server · CC0 1.0","https://huggingface.co/datasets/Fahri-5/updown-5m-polymarket-raw"],
    ["Binance public data","Spot and futures trades for August","https://github.com/binance/binance-public-data"],
    ["Polymarket · changelog","Dates of the settlement and taker-delay changes","https://docs.polymarket.com/changelog/predictions"],
    ["Hoffmann, Rosenbaum & Yoshida","Lag estimation with irregular observations","https://arxiv.org/abs/1303.4871"],
    ["Dai, Jia & Yu · Settlement manipulation","The same change of settlement rule, in the same contracts","https://arxiv.org/abs/2606.31675"],
    ["Young · OpenMarket","A related Polymarket and Binance study","https://arxiv.org/abs/2607.26245"],
    ["IETF · RFC 7679","Sources of error in one-way delay measurement","https://www.rfc-editor.org/rfc/rfc7679.html#section-3.7"],
    ["Polymarket · Server infrastructure","Names Amazon’s London region for its primary servers","https://docs.polymarket.com/api-reference/geoblock"],
    ["CCXT · How far is your exchange?","Response times from eight cities, July 2026","https://docs.ccxt.com/blog/how-far-is-your-exchange"]];
  const samples=[["Aug 8–13",s.replication.checks,life.replication,E.baseline.replication],["Aug 14–21",s.main.checks,life.main,E.baseline.main],["Oct 17–Nov 8",v.matched,v.split_move,null]];
  const cell=(a,d=2)=>signed(a[0],d)+"¢";
  const coverage=E["recorder-book"].coverage,[rule30,rule60]=E.settlement.periods;
  const days=[...s.replication.checks.by_day,...s.main.checks.by_day,...v.matched.by_day];
  const [quietUp,quietDays]=["positive","days"].map(k=>Object.values(E.review.days).reduce((n,r)=>n+r.quiet[k],0));
  view.innerHTML=intro("IE 421 · High-frequency trading technology","What survives clock ambiguity?","When Bitcoin jumps on Binance, Polymarket’s quotes tend to move the same way within a second. That link holds in August and again in autumn. How fast they follow, and sometimes which moved first, depends on whose clock you read.",'<a class="paper" href="signal-and-delay.pdf" target="_blank" rel="noopener">Read the paper</a>')+`
  <div class="stack">
    <section class="panel"><div class="row"><div><div class="eyebrow">Main result</div><h2 style="margin-top:8px">Quotes follow Bitcoin on all ${days.length} days</h2></div>${dl("downloadDaily","Daily CSV")}</div>
      <p class="sub">Average extra move within 250 ms of a shock, in cents. Each shock is compared with moments in the same contract that are at least five seconds from any shock.</p>
      ${plot("dailyChart","Average matched move by UTC day for August and autumn, in cents","days")}
      ${table(["Within 250 ms",...samples.map(r=>r[0])],[
        ["Matched move",...samples.map(r=>cell(r[1].paired.zero))],
        ["95% band",...samples.map(r=>ci(r[1].paired.zero,2,"¢"))],
        ["Matched sets",...samples.map(r=>fmt(r[1].paired.n))],
        ["Every day weighted equally",...samples.map(r=>signed(r[1].equal_day_effect)+"¢")],
        ["Controls with similar recent activity",...samples.map(r=>cell(r[1].activity_match.zero))],
        ["Only controls with Bitcoin still",...["replication","main","autumn"].map(k=>signed(E.review.days[k].quiet.cents)+"¢")],
        ["Before the contract’s last minute",...samples.map(r=>cell(r[2].earlier.cents||r[2].earlier))],
        ["Extra hits, percentage points",...samples.map(r=>signed(r[3]?100*r[3].response.excess:v.forward.pp[0],1))]])}
      <p class="note">The band covers 41 clock shifts within ±100 ms at once. Subtract the move that ended 250 ms before the shock, then subtract the average of the shock’s own controls. “Still” means that Bitcoin moved less than 0.5 bp in 100 ms. Fewer sets remain then, and ${quietUp} of ${quietDays} days stay positive. A hit is a full price tick in Bitcoin’s direction. August 19–21 were volatile and supply most of the main sample.</p>
    </section>
    <div class="grid2">
      <section class="panel"><h2>Two public records</h2>
        <div class="wraptable">${table(["","August 8–21","October 17 – November 8"],[
          ["Polymarket","PMData archive, every book change","One server’s recording, every change with its best prices"],
          ["Binance","Its own daily trade files","Logged by the same server"],
          ["Clocks","Each venue’s own stamps","Venue stamps plus one arrival clock for both"],
          ["Good for","The August 17 rule change, a long list of checks","Repeating the result, arrival order, forecasts"],
          ["Cannot show","Which message anyone received first","Where the server was, or the effect of a rule change"],
          ["Shocks",fmt(E.baseline.main.n+E.baseline.replication.n),fmt(v.shocks)]])}</div>
      </section>
      <section class="panel"><h2>Rules that changed along the way</h2>
        <div class="wraptable">${table(["UTC date","Change"],[["Aug 7","Contracts settle on a 30-second average"],["Aug 14, 00:00","Contracts settle on a 60-second average"],["Aug 17, 11:00","Order hold cut from 250 to 50 ms"],["Sep 4, 14:00","Order hold raised to 150 ms"]])}</div>
        <div class="divider"></div><h3>The settlement rule shows up in the prices</h3>
        <p class="sub">How often Binance’s direction disagrees with the recorded winner.</p>
        ${table(["Binance price used","Aug 8–13","Aug 14–21"],[["0","Last trade"],["30","30-second average"],["60","60-second average"]].map(([k,n])=>[n,...[rule30,rule60].map(r=>fmt(r.disagree[k])+" of "+fmt(r.contracts))]))}
        <p class="note">The window the rule names gives the fewest mismatches in both periods.</p>
      </section>
    </div>
    <section class="panel"><h2>Which autumn hours are missing?</h2>
      <p class="sub">The public files stop at 23:00 UTC on ${coverage.days_without_last_hour} of ${coverage.by_day.length} days. Another ${coverage.other_thin_hours} hours are nearly empty in at least one feed.</p>
      ${plot("coverage","Recorded hours by day for the autumn files","grid24")}
      ${legend([["#27463f","Both feeds recorded"],[orange,"Bitcoin nearly empty"],[blue,"Quotes nearly empty"],["#8d8d99","Both nearly empty"]])}
      <p class="note spaced">A missing hour removes shocks and controls together. ${fmt(v.outside_contract)} shocks without a recorded contract are dropped, and a quote more than two seconds old counts as unknown. Rebuilding the full order book of ${E["recorder-book"].contracts} contracts from the raw messages gives the same best prices in ${fmt(E["recorder-book"].agree)} of ${fmt(E["recorder-book"].states)} cases.</p>
    </section>
    <section class="panel"><h2>How to read the replay</h2><div class="grid2 spaced">
      <div class="prose"><h3>Depth and heatmap</h3><p>Time moves left to right. The white line is the two-sided midpoint. Each colored strip is one cent outward from the best bid or ask. The depth view spreads strips vertically and shades them by quantity, and its perspective exaggerates the distance from the best price. Use the heatmap for price coordinates and the table for exact sizes.</p><p>Hover, scrub or play to see recorded samples. The BTC line has its own scale. A missing side leaves the midpoint blank. These four illustrations were chosen after inspection.</p></div>
      <div class="prose"><h3>Event timing</h3><p>Event zoom reads every available book change near the shock. Move its slider to shift Polymarket’s timestamps and measure the last earlier quote and first aligned tick again. The recorded response may then fall before the shock. A shifted window can extend beyond the supplied data.</p></div>
    </div></section>
    <section class="panel"><h2>Questions for a research review</h2>
    <p class="sub">All 2,268 August settings are positive, and two of the four falsification checks fail in every sample. <a class="textlink" href="#checks">Inspect the controls</a></p><div class="spaced">
    ${fold("What would overturn the central claim?","A lower band at or below zero would withdraw support for a positive effect under that timing model. Failing to exclude zero is inconclusive on its own. A narrow band entirely within a small stated margin is stronger evidence that nothing is there.")}
    ${fold("Could a third feed be leading both venues?","Yes. Binance is an event marker here. Shared news, another exchange, different stamping points and network delay all remain plausible. Repeating August with futures trades checks the choice of marker. It cannot establish cause.")}
    ${fold("Why report a model that loses on absolute error?","Squared error emphasizes rare large changes. Absolute error rewards staying near zero in a quiet market. Both are reported against quotes alone and against no change, because the choice decides the answer.")}
    ${fold("What would a stronger replication need?","Two receivers in known places, each logging its exchanges with a time server, sequence numbers, reconnection times and several market regimes. The detector, loss, gap rule and comparisons would be fixed before recording, and each new day treated as one block.")}
    </div></section>
    <section class="panel"><h2>Evidence and sources</h2><p class="sub">August was studied before these tests were designed, so its results are exploratory. The autumn rules were fixed before scoring, and later additions are listed in the plan.</p>
      <div class="links"><button id="downloadAll">Study estimates · JSON<small>Curves, bands, metrics and timing audits</small></button><button id="downloadManifest">Input verification · JSON<small>Archive fingerprints and output hashes</small></button></div>
      <div class="links sources">${readings.map(([a,b,url])=>`<a href="${url}" target="_blank" rel="noopener">${a}<small>${b}</small></a>`).join("")}</div>
      <p class="note spaced">Charts derive from PMData by mileswangs, the Fahri-5 recording and Binance Public Data, filtered, rebuilt and aggregated here. Raw archives stay local. No orders were placed.</p>
    </section>
  </div>`;
  const dump=(n,data)=>saveFile(n+".json",JSON.stringify(data,null,2),"application/json");
  $("#downloadAll").onclick=()=>{const {depth,...results}=E;dump("signal-and-delay-estimates",results)};
  $("#downloadManifest").onclick=()=>dump("signal-and-delay-manifest",E.provenance);
  $("#downloadDaily").onclick=()=>csv("matched-days",["date_utc","matched_sets","mean_cents","mean_without_this_day"],days.map(r=>[r.day,r.n,r.effect,r.leave_out]));
  redraw(()=>{
    dayDots("dailyChart",days.map(r=>{
      const color=isAutumn(r.day)?orange:r.day<"2026-08-14"?green:blue;
      return {day:r.day,y:r.effect,color,part:isAutumn(r.day)?"October 17 – November 8":"August 8–21",rows:[[color,"Extra move",signed(r.effect)+"¢"],["","Matched sets",fmt(r.n)]]}
    }),{unit:"¢",low:0,high:10,by:2});
    coverageGrid("coverage",coverage.by_day)
  })
}
function coverageGrid(id,days){
  const el=$("#"+id),{c,w,h}=setup(el),left=w<520?46:58,top=8,bottom=h-30,cw=(w-left-8)/24,ch=(bottom-top)/days.length;
  days.forEach((d,i)=>{
    if(i%(ch<13?2:1)===0)textAt(c,shortDay(d.day),left-9,top+ch*(i+.5),dim,"right",11.5,400,true);
    for(let k=0;k<24;k++){
      const b=d.bitcoin.includes(k),q=d.quotes.includes(k);
      c.fillStyle=b&&q?"#8d8d99":b?orange:q?blue:"#27463f";
      c.fillRect(left+cw*k+1,top+ch*i+1,cw-2,ch-2)
    }
  });
  for(const k of w<520?[0,6,12,18,23]:[0,3,6,9,12,15,18,21,23])textAt(c,String(k).padStart(2,"0")+":00",left+cw*(k+.5),bottom+15,dim,"center",11.5,400,true);
  readout(el,(px,py)=>{
    const k=Math.floor((px-left)/cw),i=Math.floor((py-top)/ch);
    if(k<0||k>23||i<0||i>=days.length)return null;
    const d=days[i],state=list=>list.includes(k)?"nearly empty":"recorded";
    return {x:left+cw*(k+.5),title:shortDay(d.day)+" · "+String(k).padStart(2,"0")+":00 UTC",rows:[["","Bitcoin",state(d.bitcoin)],["","Quotes",state(d.quotes)]]}
  })
}
