"use strict";
/* Forecasts that use only what one server had received. No venue stamp enters. */
function forecasts(){
  const f=E["recorder-forecast"],xs=f.shifts_ms,zero=xs.indexOf(0),names={squared:"Squared error",absolute:"Absolute error"};
  const at=ms=>f.squared.gain_pct[xs.indexOf(ms)][0];
  const days=f.scored_days,range_=days[0].slice(5).replace("10-","October ")+" to "+days.at(-1).slice(5).replace("11-0","November ");
  view.innerHTML=intro("One server · Arrival times only","What is faster Bitcoin news worth?","Forecast how Polymarket’s midpoint will change over the next 250 ms, first from past quotes and then with past Binance trades added. The trades help with large moves, and their value halves if they arrive about 150 ms later.",dl("forecastCSV","Forecast CSV"))+`
  <div class="stack read">
    <div class="split">
      <section class="panel"><div class="row"><h2 id="gainTitle"></h2>${segment("loss","Error measure",Object.entries(names),"squared")}</div>
        <p class="sub">Percent less error than quotes alone. The horizontal axis is how much later each Binance trade reaches the forecaster than it reached this server, in ms.</p>
        ${plot("gain","Forecast gain from Binance trades as the feed gets slower","tall")}
        ${legend([[green,"Gain from Binance trades, with a 95% band for the whole line"]])}</section>
      <section class="panel">${range("feedDelay","Binance feed",0,xs.length-1,1,zero)}
        <div id="gainRead" aria-live="polite"></div><div id="gainNote"></div></section>
    </div>
    <div class="grid2">
      <section class="panel"><h2>The answer depends on the error you care about</h2>
        ${table(["Average error","Squared, ¢²","Absolute, ¢"],[["Predict no change","no_change"],["Past quotes","quotes"]].map(([n,k])=>[n,fmt(f.squared.mean_loss[k],3),fmt(f.absolute.mean_loss[k],3)]).concat([["Quotes and Binance trades",fmt(f.squared.mean_loss.with_bitcoin[zero],3),fmt(f.absolute.mean_loss.with_bitcoin[zero],3)],["Days Binance helps",f.squared.days_better+" of "+days.length,f.absolute.days_better+" of "+days.length]]))}
        <p class="note">${percent(f.unchanged_share,0)} of quarter-second changes are exactly zero. Squared error rewards catching the rare large moves. Absolute error punishes every small wrong guess, so predicting no change beats both models. Choose the error that matches the cost of being wrong before choosing a model.</p></section>
      <section class="panel"><h2 id="dayTitle"></h2><p class="sub">Percent less error than quotes alone, with the feed as recorded.</p>
        ${plot("gainDays","Forecast gain on each scored day, in percent","days")}
        <p class="note">Each day is scored by a model trained on all earlier days.</p></section>
    </div>
    <section class="panel"><h2>What this does and does not show</h2><div class="grid2 spaced">
      <div class="prose"><h3>It needs no venue clock</h3><p>Every input and every target uses the server’s own arrival times. An error in either venue’s clock cannot change the result. The question is also narrower: what could a program on this server have predicted?</p></div>
      <div class="prose"><h3>It is not a trading result</h3><p>No orders, fees, queues or fills are included. The server’s location is not published, so the delays of another server would differ. A 100 ms faster Binance feed would have cut squared error by ${fmt(at(-100),1)}% where this one cut it by ${fmt(at(0),1)}%.</p></div></div></section>
    ${fold("How was future information kept out?",`<p>At each decision time, every input is a message that had already arrived. The model sees quote changes over the past ${f.lags_ms.join(", ")} ms, spread, quote age, activity, price and time left. The second model adds Binance returns over the same spans, on their own and multiplied by 4p(1 − p). That factor is largest when the price p is near 50¢, where a Bitcoin move changes the odds most.</p><p>The ridge regression and its penalty of ${f.penalty} were fixed in advance. Training starts on October 17, scoring on October 24, and each model sees earlier days only. There are ${fmt(f.forecasts)} scored forecasts from ${range_}, or ${percent(f.forecasts/f.grid,0)} of all quarter-seconds. The rest lack a fresh two-sided quote for the second before or the quarter-second after.</p><p>To make the feed slower, every Binance arrival is moved later and the model is trained again. Negative delays show what a faster feed would have added. This server did not have one. Intervals redraw whole days with the fitted models held fixed.</p>`)}
  </div>`;
  let kind="squared",i=zero,draw=()=>{},drawDays=()=>{};
  const label=v=>v===0?"As recorded":signed(v,0)+" ms "+(v>0?"later":"earlier").replace("later","");
  function paint(){
    const g=f[kind].gain_pct,r=g[i],v=xs[i];
    $("#gainTitle").textContent=names[kind]+" falls by how much?";
    $("#dayTitle").textContent=names[kind]+", day by day";
    draw=()=>series("gain",xs,[triple(g,green,"Gain")],{unit:"%",xunit:" ms",marker:i,ticks:[-100,0,150,250,500,750,1000].filter(t=>t<=xs.at(-1)),zero:true,onPick:j=>choose($("#feedDelay"),j)});
    draw();
    $("#gainRead").innerHTML=valueBlock(signed(r[0])+"%",(v===0?"This server’s feed":v>0?"Binance "+fmt(v)+" ms later":"Binance "+fmt(-v)+" ms earlier")+" · 95% band "+ci(r,2,"%"),r[1]>0?"good":r[2]<0?"warm":"neutral");
    $("#gainNote").innerHTML=leadNote(r[1]>0?"The gain is clear.":r[2]<0?"The trades make it worse.":"The band includes zero.",kind==="squared"?(v===0?"It is positive on "+f.squared.days_better+" of "+days.length+" days.":"At the recorded speed the gain is "+signed(g[zero][0])+"%."):"On absolute error the trades do not help at any speed tested.");
    drawDays=()=>dayDots("gainDays",f.scored_days.map((day,j)=>{const y=f[kind].by_day[j],color=y>0?green:orange;return {day,y,color,part:"October 24 – November 8",rows:[[color,"Gain",signed(y)+"%"]]}}),{unit:"%"});
    drawDays()
  }
  bindRange("feedDelay",v=>{i=v;paint()},v=>xs[v]===0?"As recorded":fmt(Math.abs(xs[v]))+" ms "+(xs[v]>0?"later":"earlier"));
  bindSeg("loss",v=>{kind=v;paint()});
  $("#forecastCSV").onclick=()=>csv("forecast-gains",["error","binance_shift_ms","gain_pct","lo95","hi95","mean_loss"],Object.keys(names).flatMap(k=>xs.map((v,j)=>[k,v,...f[k].gain_pct[j],f[k].mean_loss.with_bitcoin[j]])));
  redraw(()=>{draw();drawDays()})
}
