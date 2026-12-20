"use strict";
function checks(){
  const c=E.challenge, period=[...periodNames,["perp","Aug 14–21 · Perpetual"]], low=E.episodes, rec=E.recorder;
  const everySample=[...period,["venue","Oct 17–Nov 8 · Venue stamps"],["arrival","Oct 17–Nov 8 · Arrival times"]];
  const scored=name=>rec[name]?{tests:rec[name].checks.tests,life:rec[name].last_minute,forward:rec[name].forward}:
    {tests:c.samples[name].falsification.tests,life:E.lifetime.checks[name],forward:E.followup[name].checks.forward};
  const tests={pre:"500–250 ms before the shock",minus10:"10 s before the shock",plus10:"10 s after the shock",reverse:"Quote moves, then Bitcoin"};
  const risk=x=>fmt(x.rr[0],2)+"×", pp=x=>signed(x,2)+" pp";
  const pass=x=>x?'<span class="good">Pass</span>':'<span class="warm">Fail</span>';
  const rate=x=>percent(x[1]/x[2],2);
  const trip=E.travel,tripNames=[["main","Aug 14–21",blue],["replication","Aug 8–13",green],["autumn","Oct 17–Nov 8",orange]];
  view.innerHTML=intro("August and autumn · Falsification tests","What could overturn the result?",
    "All 2,268 August settings show extra repricing. Two of the four checks fail in every sample, autumn included. Explore where the link between the two markets persists and where a claim about timing breaks down.",dl("specDownload","All 2,268 rows"))+`
    <div class="stack caseRead">
      <div class="split"><section class="panel">
      <div class="row"><h2>Extra hits under every August setting</h2>${segment("specMode","Curve axis",[["shift","Clock shift"],["rank","Ranked tests"]],"shift")}</div>
      <p class="sub" id="specIntro"></p>
      ${plot("specCurve","Excess hit rate by shift in the Polymarket timestamps, in percentage points")}
      <div id="specKey"></div><div id="specRead" aria-live="polite"></div>
      <p id="specNote" class="note"></p>
      </section><section class="panel specRight">
      ${select("specSample","August sample",period,"main")}
      <div class="grid2">
      ${select("specBP","BTC move",[[1,"1.0 bp"],[1.5,"1.5 bp"],[2,"2.0 bp"]],1.5)}
      ${select("specH","August horizon",[[100,"100 ms"],[250,"250 ms"],[500,"500 ms"]],250)}
      ${select("specAgree","Quote check",[[0,"Published"],[1,"Book agrees"]],0)}
      ${select("specQuiet","August control set",[[0,"Regular"],[1,"Quiet BTC"]],0)}</div>
      ${select("specBoth","Control timing",[[0,"Frozen control rate"],[1,"Shift controls too"]],0)}
      ${range("specShift","Add to quote stamps", -100,100,10,0)}
      <p class="note">A positive shift makes a quote appear later. Rebuild the baseline and tick at each setting. Quiet controls have a fresh 100 ms BTC return below 0.5 bp in absolute value.</p>
      </section></div>
      <section class="panel"><h2>Four attempts to disprove the timing story</h2>
      <p class="sub">Each check looks for the effect where it should not exist. Extra hits are in percentage points over matched controls.</p>
      <div id="overview"></div>
      <p class="note">A pass needs an estimate within ±5 points and a 95% interval that includes zero. The rule was written down before scoring. The last check asks if Bitcoin jumps after a quote change. Such jumps are rare, so its points are small and its risk ratio says more.</p>
      <div class="divider"></div>
      <div class="row"><h3>One sample in detail</h3>${select("testSample","Sample",everySample,"main")}</div><div id="failures"></div>
      <div id="ratios"></div>
      </section>
      <section class="panel"><div class="row"><h2>Was Bitcoin moving already?</h2>${dl("trendCSV","Prior moves")}</div>
      <div class="row"><p class="sub">Excess hit rate before the shock (−500 to −250 ms) and after it (0 to 250 ms), in percentage points.</p>${select("priorSample","Sample",[...period,autumnName],"main")}</div>
      <div class="grid2 spaced"><div id="previous"></div><div id="priorControls"></div></div>
      <p class="note">Flat means a net return below 0.5 bp in absolute value from −1,000 to −250 ms. This overlaps the test before the shock. A stale input or a reversal can hide movement.<span id="priorPerp"> The perpetual reference averages the latest prints on each side, each at most one second old when the pair formed.</span></p>
      <div id="pairedRead"></div></section>
      <section class="panel"><div class="eyebrow">A physical limit</div><h2 style="margin-top:8px">Some quotes look faster than light</h2>
      <p class="sub">Polymarket’s <a class="textlink" href="https://docs.polymarket.com/api-reference/geoblock" target="_blank" rel="noopener">documentation</a> lists its primary servers in Amazon’s London region. We found no such statement from Binance, but in a <a class="textlink" href="https://docs.ccxt.com/blog/how-far-is-your-exchange" target="_blank" rel="noopener">public timing test</a> its order book answers fastest from Tokyo. If orders are matched in those cities, news of a Tokyo trade needs at least ${fmt(trip.floor_ms,1)} ms to reach London through optical fiber. No quote in London can answer sooner.</p>
      <div class="split spaced"><div>${plot("tripPlot","Excess share of quotes that beat the fiber time, by assumed error in Polymarket’s clock, in percentage points")}
      ${legend(tripNames.map(([,n,color])=>[color,n]))}
      <p class="note spaced">Share of shocks with a matching quote within ${fmt(trip.floor_ms,1)} ms, less the share for controls, in percentage points. Time runs from the first trade in the shock’s 100 ms window. Shading is the 95% interval at each step.</p></div>
      <div>${range("behind","Polymarket’s clock runs behind by",0,200,10,0)}<div id="tripRead" aria-live="polite"></div></div></div></section>
      <section class="panel"><div class="row"><h2>Can clustered shocks or chance timing explain it?</h2>${select("rotSample","August sample",period,"main")}</div>
      <div class="grid2"><div><h3>Keep isolated shocks only</h3>
      <p class="sub">Remove shocks with another one in the same direction within 20 seconds on either side.</p><div id="isolated"></div>
      </div><div><h3>Slide the shocks within each minute</h3><div id="rotation"></div></div></div></section>
      <section class="panel"><div class="row"><h2>What went wrong inside the August archive?</h2>${select("incidentSample","Source sample",period,"main")}</div>
      <div id="lostRows"></div><p class="note">The four gaps span 301.25 minutes of recorded trade flow. End seconds are exclusive. Clock ranges include their final minute. The gap and combined exclusions use ±1 s, with overlapping flags counted once. Clock rows use the original forward second. Other messages continued during the gaps. The cause is unresolved.</p>
      <div id="lostEffects"></div></section>
      <section class="panel"><div class="row"><h2>Can the detector time a move we planted?</h2>${select("injSample","Background paths",periodNames,"main")}</div>
      <div class="split"><div>${plot("injections","Share of first hits within 25 milliseconds of the planted lag")}
      ${legend([[green,"Within 25 ms"],[orange,"Too early"],[blue,"No hit"]])}</div>
      <div>
      ${select("injMode","Injection timing",[["exact","Add a quote at the chosen time"],["next_group","Wait for the next quote group"]],"exact")}
      <div class="grid2">${select("injTicks","Magnitude",[[1,"1 tick"],[2,"2 ticks"],[4,"4 ticks"]],1)}
      ${select("injShift","Stamp error",[[-100,"−100 ms"],[0,"0 ms"],[100,"+100 ms"]],0)}</div>
      ${select("injLag","Known delay",E.injection.lags.map(x=>[x,signed(x,0)+" ms"]),100)}
      <div id="injRead"></div></div></div>
      <p class="note">A persistent signed midpoint step is added to the same complete paths. Keep space for four ticks, freeze the baseline tick and score through 750 ms. A step before the baseline may cancel out. These synthetic changes test the detector, without modeling fills.</p></section>
    </div>`;
  const val=id=>$("#"+id).value;
  const watch=(ids,fn)=>ids.forEach(id=>$("#"+id).onchange=fn);
  let axis="shift";
  const spec=()=>{
    const sample=c.samples[val("specSample")].grid, all=sample.rows, j=+val("specBoth")?18:11;
    const exact=r=>r[0]===+val("specBP")&&r[2]===+val("specH")&&r[3]===+val("specAgree")&&r[4]===+val("specQuiet");
    const rank=axis==="rank";
    const rows=rank?[...all].sort((a,b)=>a[j]-b[j]):all.filter(exact);
    const xs=rows.map((r,i)=>rank?i+1:r[1]), i=rows.findIndex(r=>exact(r)&&r[1]===+val("specShift"));
    const r=rows[i], lo=rows.map(v=>v[j+3]),hi=rows.map(v=>v[j+4]);
    $("#specIntro").textContent=rank?"756 dependent settings for this sample, ranked by excess. Select a point to load its specification.":"Quote clock adjustment in ms. Shading shows a simultaneous 95% band for both control timing rules and all 756 settings in the selected sample.";
    series("specCurve",xs,[{color:green,y:rows.map(v=>v[j]),lo,hi,width:rank?1.4:2.2,name:"Excess"}],{unit:" pp",xunit:rank?"":" ms",head:rank?v=>"Setting "+v+" of 756":v=>"Quote stamps "+signed(v,0)+" ms",marker:i,zero:!rank,ticks:rank?[1,150,300,450,600,756]:[-100,-50,0,50,100],onPick:idx=>{
      const q=rows[idx]; ["specBP","specH","specAgree","specQuiet"].forEach((key,n)=>$("#"+key).value=q[[0,2,3,4][n]]);
      choose($("#specShift"),q[1])
    }});
    $("#specCurve").setAttribute("aria-label",rank?"Ranked excess hits, percentage points":"Excess hits by quote shift in milliseconds, percentage points");
    $("#specKey").innerHTML=legend([[green,"Excess · percentage points"],[dim,"Simultaneous 95% band"]]);
    const ctl=j===11?9:16;
    $("#specRead").innerHTML=kpis([["Excess",pp(r[j]),"good"],["Shock hit",percent(r[6]/r[7])],["Control hit",percent(r[ctl]/r[ctl+1])]])+
      leadNote("Band "+signed(r[j+3])+" to "+signed(r[j+4])+" pp.",fmt(r[7])+" of "+fmt(r[5])+" shocks and "+fmt(r[ctl+1])+" of "+fmt(r[8])+" controls scored.");
    $("#specNote").textContent="Across these 756 settings, "+fmt(all.filter(y=>y[j+3]>0).length)+" lower bounds are positive. The settings reuse observations and do not count as independent replications.";
  };
  bindRange("specShift",spec,v=>signed(v,0)+" ms");
  bindSeg("specMode",v=>{axis=v;spec()});
  watch(["specSample","specBP","specH","specAgree","specQuiet","specBoth"],spec);
  $("#specDownload").onclick=()=>csv("august-specifications",["sample",...c.fields],Object.entries(c.samples).flatMap(([s,v])=>v.grid.rows.map(q=>[s,...q])));
  const trendNames={x1:"Own · ≤100 ms",own_1s:"Own · ≤1 s",own_any_age:"Own · any age",perp_100ms:"Perpetual · ≤100 ms",perp_any_age:"Perpetual · any age",both_any_age:"Both · any age"};
  const trendGroups=(name,k)=>k==="x1"?E.followup[name].groups:E.followup.x10.variants[k][name]?.groups;
  const groupNames=[["flat","Flat"],["aligned","Same direction"],["opposite","Opposite"],["unknown","Unknown"]];
  function priorMoves(){
    const name=val("priorSample"),fall=name==="autumn";
    $("#priorPerp").hidden=fall;
    if(fall){
      const g=rec.venue.flat_pretest,f=g.flat;
      $("#previous").innerHTML='<h3>Keep each shock’s own controls</h3>'+table(["Earlier Bitcoin move","Shocks","Before","After"],groupNames.filter(([k])=>k!=="unknown").map(([k,n])=>[n,fmt(g[k].pre.real[0]),signed(g[k].pre.pp[0]),signed(g[k].post.pp[0])]))+
        leadNote("Flat group.","Before "+ci(f.pre.pp)+" pp. After "+ci(f.post.pp)+" pp.");
      $("#priorControls").innerHTML='<h3>Require flat shocks and flat controls</h3>'+table(["Window","Shocks","Excess","95% interval"],[["Before the shock",f.matched_pre],["After the shock",f.matched_post]].map(([n,r])=>[n,fmt(r.real[0]),pp(r.pp[0]),ci(r.pp)]))+
        '<p class="note">Venue stamps. Unlike August’s main sample, a small excess remains before the shock even after a flat stretch. An earlier Bitcoin move is only part of the reason.</p>';
      $("#pairedRead").innerHTML="";
      return
    }
    const d=E.followup[name],own=trendGroups(name,"own_any_age"), paired=E.paired[name];
    $("#previous").innerHTML='<h3>Keep each shock’s own controls</h3>'+table(["Earlier Bitcoin move","Fresh n","Before","Any age n","Before","After"],
      groupNames.map(([k,n])=>{
        const a=d.groups[k].pre,b=own[k];
        return [n,fmt(a?.real[0]||0),signed(a?.pp?.[0]),fmt(b.pre?.real[0]||0),signed(b.pre?.pp?.[0]),signed(b.post?.pp?.[0])]
      }))+leadNote("Flat group · any age.","Before "+ci(own.flat.pre.pp)+" pp. After "+ci(own.flat.post.pp)+" pp. Fresh inputs must be at most 100 ms old at each endpoint.");
    const rows=Object.keys(trendNames).filter(k=>trendGroups(name,k)).map(k=>{
      const q=trendGroups(name,k).flat.matched_pre;
      return [trendNames[k],fmt(q?.real[0]||0),signed(q?.pp?.[0]),ci(q?.pp)]
    });
    $("#priorControls").innerHTML='<h3>Require flat shocks and flat controls</h3>'+table(["Reference","Shocks","Before","95% interval"],rows)+
      '<p class="note">Own uses the instrument that defined the shock. Each shock here has at least one flat control. The rates pool known labels in each arm. A joint match requires both spot and perpetual to be flat.</p>';
    const node=$("#pairedRead");
    if(!paired){node.innerHTML="";return}
    const r=paired.pp, longer=paired.longer["4"];
    node.innerHTML='<div class="divider"></div><h3>What survives on identical observations?</h3>'+
      '<p class="sub">'+fmt(paired.shocks)+' of '+fmt(paired.prior_drawn)+' jointly flat shocks and '+fmt(paired.controls)+' controls have both outcomes. Each shock has equal weight. Average its controls first.</p>'+
      table(["Window","Excess","1 h blocks · 95%","4 h blocks · 95%","Omit any five sets"],r.map((v,i)=>[
        ["Before","After","After − before"][i],pp(v[0]),ci(v),ci(longer.pp[i]),paired.drop_five[i].map(x=>signed(x)).join(" to ")]))+
      leadNote("The early move is fragile.","The four-hour interval includes zero. Repricing remains larger after the shock. Intervals are pointwise across 2,000 UTC block resamples. The omission range bounds the point estimate, keeping all other sets fixed.");
  }
  $("#trendCSV").onclick=()=>{
    const rows=[];
    for(const [name] of period)for(const k of Object.keys(trendNames)){
      const groups=trendGroups(name,k);if(!groups)continue;
      for(const [g,estimates] of Object.entries(groups))for(const [windowKey,r] of Object.entries(estimates)){
        if(r)rows.push([name,k,g,windowKey,...r.real,...r.control,...(r.pp||["","",""])]);
      }
    }
    for(const [g,estimates] of Object.entries(rec.venue.flat_pretest))for(const [windowKey,r] of Object.entries(estimates))
      if(r)rows.push(["autumn","own_any_age",g,windowKey,...r.real,...r.control,...(r.pp||["","",""])]);
    csv("prior-moves",["sample","reference","group","window","shocks","hits","scored","controls","control_hits","control_scored","excess_pp","lo95","hi95"],rows)
  };
  function failures(){
    const {tests:list,life,forward}=scored(val("testSample")),back=life.reverse,late=k=>percent(back.last[k][1]/back.all[k][1],0);
    $("#failures").innerHTML=table(["Check","Shock hit","Control","Excess","95% interval","Verdict","Interval inside ±5"],list.map(t=>[tests[t.name],rate(t.real),rate(t.control),pp(t.pointwise[0]),ci(t.pointwise),pass(t.screen),pass(t.inside_five)]));
    $("#ratios").innerHTML=leadNote("Forward "+risk(forward)+" · reverse "+risk(back.all)+".","Each risk ratio divides a hit rate by its own control rate. The reverse check looks for a 1.5 bp Bitcoin move after a 1¢ quote change.")+'<div style="height:8px"></div>'+
      leadNote("Without the contracts’ last minute.","The four excesses are "+Object.keys(tests).map(k=>pp(life[k].earlier.pp[0])).join(", ")+". That minute holds "+late("control")+" of scored reverse controls and "+late("real")+" of the quote moves. Before it the reverse ratio is "+risk(back.earlier)+".");
  }
  function chance(){
    const name=val("rotSample"),d=E.followup[name],q=d.checks;
    $("#isolated").innerHTML=table(["Check","Near another shock","Isolated","95% interval"],["minus10","plus10"].map(k=>[tests[k],percent(q[k].share),pp(q[k].isolated.pp[0]),ci(q[k].isolated.pp)]))+`<p class="note">${fmt(d.isolated)} isolated shocks remain. “Near” means within 2 seconds of a shock in the same direction at the displaced time.</p>`;
    const r=E.rotation.samples[name];
    $("#rotation").innerHTML=kpis([["Observed",pp(r.contrast.observed),"good"],["Rotated mean",pp(r.contrast.mean)],["Staggered",pp(r.staggered.contrast.mean)]])+`<p class="note">In 1,999 draws, the largest rotated excess was ${pp(r.contrast.max)}. Each draw slides all shocks in a minute together, so their signs and spacing stay the same. Staggering moves the minute boundaries by 30 s. Trends and contract expiry can make the draws an imperfect comparison.</p>`;
  }
  watch(["testSample"],failures);failures();
  watch(["priorSample"],priorMoves);priorMoves();
  watch(["rotSample"],chance);chance();
  $("#overview").innerHTML=table(["Check","Aug 8–13","Aug 14–21","Autumn · venue stamps","Autumn · arrival times"],Object.entries(tests).map(([k,n])=>[n,...["replication","main","venue","arrival"].map(name=>{
    const t=scored(name).tests.find(r=>r.name===k);return signed(t.pointwise[0])+" "+pass(t.screen)
  })]).concat([["After real shocks",...["replication","main","venue","arrival"].map(name=>signed(scored(name).forward.pp[0]))]]));
  function archive(){
    const sample=val("incidentSample"),d=low.samples[sample];
    const log=["second","clocks"].flatMap(k=>low.incidents[k].map(r=>{
      const m=r.samples[sample];
      return [r.start.slice(5)+" – "+r.end.slice(k==="second"?-8:-5),k==="second"?"Trade gap":"Clock excursion",k==="second"?fmt(r.seconds/60,1):r.minutes,m.shock.intersect,m.control.intersect]
    })).sort((a,b)=>a[0].localeCompare(b[0]));
    $("#lostRows").innerHTML=table(["UTC · Aug 2026","Flag","Minutes","Shocks","Controls"],log);
    $("#lostEffects").innerHTML=table(["Exclusions · ±1 s","Shocks kept","Excess","Median","Matched"],[["all","None"],["second","Trade gaps"],["clocks_two_sided","Clock excursions"],["second_and_clocks","Both flags"]].map(([k,n])=>{
      const r=d[k];return [n,fmt(r.kept.shock.drawn),pp(r.kept.excess_pp[0]),ms(r.kept.km_ms[0]),signed(r.matched.contrast_cents[0],3)+"¢"]
    }))+leadNote("Trade prints and book updates.","The trade floor exceeded the price-change floor by 2.729 ms over 19,429 paired minutes. Matching counts on four days gave 2.732 ms. The price-change floor shifted +0.0805 ms across the switch in adjacent hours. Offset and route changes can cancel.");
    const pairs=E["print-pairs"].pooled, pairing=E.provenance.pairing_check, strict=pairing.strict;
    $("#lostEffects").innerHTML+='<div class="divider"></div><h3>Do trade prints identify a fill?</h3>'+
      '<p class="sub">Compare 1,833,308 prints with size reductions at the same price within ±1 s. Move the trade stamps and receipts together for two timing controls.</p>'+
      table(["Pairing rule","Matches","Print − book · stamps","Print − book · receipts","Book stamped first"],
        [["Nearest",pairs["0"].nearest],["Unique both ways",pairs["0"].mutual],["Unique · −5 s",pairs["-5"].mutual],["Unique · +5 s",pairs["5"].mutual]]
          .map(([label,r])=>[label,fmt(r.n),signed(-r.change_minus_trade_stamp_ms.p50,1)+" ms",signed(r.trade_minus_change_receipt_ms.p50,1)+" ms",percent(r.change_stamped_first)]))+
      '<p class="note">Medians on Polymarket source stamps and PMData receipts, August 9, 12, 16 and 20. The nearest rule assigns 108,095 prints to reused reductions. Cancellations and unrelated trades can satisfy either rule. No shared identifier links a print to a fill.</p>'+
      leadNote(fmt(strict.pairs)+" unique pairs on the expected side.",
        "The expected side accounts for 99.6% of unique pairs and about 60% in shifted controls. The last column measures stamp order separately. Prints follow by a median "+fmt(-strict.stamp_gap_ms.p50)+" ms on Polymarket stamps and "+fmt(strict.receipt_gap_ms.p50,2)+" ms on receipts. The match rate falls from "+percent(strict.share_of_trades,2)+" to "+percent(pairing.shifted_share.strict,2)+" on average over eight shifts of ±2, ±3, ±5 and ±10 s. Changes in trading activity prevent interpreting this ratio as a bound on false matches.");
  }
  watch(["incidentSample"],archive);archive();
  const inj=()=>{
    const b=E.injection[val("injSample")],r=b.rows.filter(o=>o.mode===val("injMode")&&o.ticks===+val("injTicks")&&o.shift_ms===+val("injShift")),i=r.findIndex(v=>v.lag_ms===+val("injLag"));
    const q=r[i].metrics;
    series("injections",r.map(o=>o.lag_ms),[[4,green],[3,orange],[6,blue]].map(([n,color])=>({y:r.map(v=>v.metrics[n][0]),color,points:true,name:{4:"Within 25 ms",3:"Too early",6:"No hit"}[n]})),{unit:"%",high:100,low:0,by:25,zero:true,marker:i,ticks:E.injection.lags,head:v=>"Planted at "+signed(v,0)+" ms",digits:1,onPick:j=>{$("#injLag").value=r[j].lag_ms;inj()}});
    $("#injRead").innerHTML=valueBlock(fmt(q[4][0],2)+"%","Within 25 ms of the planted lag · "+fmt(b.n)+" paths","good")+leadNote(fmt(q[7][0],2)+"% attributable.","These on-time hits also occurred earlier than on the untreated path. Hit-rate gain by 750 ms was "+pp(q[2][0])+".");
  };
  watch(["injSample","injMode","injTicks","injShift","injLag"],inj);
  const drawTrip=()=>{
    const v=+val("behind"),i=trip.steps_ms.indexOf(v),one=k=>trip.samples[k];
    series("tripPlot",trip.steps_ms,tripNames.map(([k,n,color])=>triple(one(k).first.moved_pp,color,n)),{unit:" pp",low:0,high:10,by:2,marker:i,ticks:[0,50,100,150,200],head:x=>"Clock behind by "+x+" ms",onPick:j=>choose($("#behind"),trip.steps_ms[j])});
    $("#tripRead").innerHTML=table(["Sample","Excess","95% interval"],tripNames.map(([k,n])=>[n,pp(one(k).first.moved_pp[i][0]),ci(one(k).first.moved_pp[i])]))+
      (v?leadNote("Something else is wrong too.","If a clock "+v+" ms behind were the only fault, the excess would be zero here. Some quotes had already begun to move the shock’s way. Moves against it are no more common than after controls, so quotes are not simply busier.")
        :leadNote("As stamped.","In these samples "+tripNames.map(([k])=>percent(one(k).first.shocks[0]/one(k).first.shocks[1])).join(", ").replace(/, ([^,]*)$/," and $1")+" of shocks have a quote that early. So a clock, the meaning of a stamp, a location, or the idea that these quotes answer these trades is wrong. Light in a vacuum needs "+fmt(trip.vacuum_ms,1)+" ms, and "+tripNames.map(([k])=>fmt(one(k).vacuum.pp[0],1)).join(", ").replace(/, ([^,]*)$/," and $1")+" points beat even that."));
  };
  bindRange("behind",drawTrip,v=>v+" ms");
  redraw(()=>{spec();inj();drawTrip()})
}
