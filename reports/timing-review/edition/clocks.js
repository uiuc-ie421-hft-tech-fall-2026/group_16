"use strict";
/* Same rule as tools/signal_lab/recorder_monitor.py: baseline is the median gap of the first 15 minutes,
   and three minutes in a row beyond the threshold on one side raise a warning at the end of the third. */
function clockAlarm(floors,rule,change=()=>[0,0]){
  const middle=a=>{const s=[...a].sort((x,y)=>x-y),n=s.length;return n%2?s[(n-1)/2]:(s[n/2-1]+s[n/2])/2};
  const gap=floors[0].map((v,i)=>{const [b,q]=change(i);return v+b-floors[1][i]-q});
  const base=middle(gap.slice(0,rule.baseline_min)),moved=gap.map(v=>v-base);
  let run=0,side=0,first=null;
  moved.forEach((v,i)=>{
    const now=i<rule.baseline_min?0:v>rule.threshold_ms?1:v<-rule.threshold_ms?-1:0;
    run=now&&now===side?run+1:now?1:0;side=now;
    if(run>=rule.streak_min&&first==null)first=i+1
  });
  return {moved,first,base}
}
function clocks(){
  const o=E.order,p=o.pairs,x=o.example,st=o.stages,months=st.months,watch=E["recorder-monitor"],pts=p.points_ms;
  const tradeIn=x.trade_delay_seen_ms,quoteSent=x.quote_stamp_gap_ms,quoteIn=quoteSent+x.quote_delay_seen_ms;
  const fast=watch.fastest_ms,jump=watch.floor_steps.quotes,planted=watch.planted_step,early=E.review.first_trade;
  const lowest=-250,longest=1000,hidden=pts.filter(([s,a])=>s<0||s>longest||a<lowest||a>longest).length;
  const august=E["print-pairs"].pooled,autumn=E["recorder-book"].fills,moved=k=>autumn.matches.find(r=>r.trades_moved_s===k);
  const paired=(gap,share)=>fmt(-gap)+" · "+fmt(share,1)+"%";
  const both=(kind,other)=>[paired(august["0"][kind].change_minus_trade_stamp_ms.p50,100*august["0"][kind].change_stamped_first),paired(moved(0)[other].gap_ms[2],moved(0)[other].quote_first_pct)];
  const day=new Date(x.trade_stamp+"Z").toLocaleDateString("en-GB",{day:"numeric",month:"long",timeZone:"UTC"});
  const blockName=b=>new Date(b.day+"T00:00Z").toLocaleDateString("en-GB",{day:"numeric",month:"long",timeZone:"UTC"})+", "+String(b.hour).padStart(2,"0")+":00–"+String(b.hour+watch.rule.block_h).padStart(2,"0")+":00 UTC";
  view.innerHTML=intro("One server · October 17 – November 8","Which market moved first?","A single recorder stamped both feeds with its own clock. The same two messages can come in one order on the venues’ stamps and in the other order on arrival. Nothing in the file can say which order is true.",dl("pairCSV","Pairs CSV"))+`
  <div class="stack read">
    <div class="split">
      <section class="panel"><div class="eyebrow">${day} · ${x.trade_stamp.slice(11,19)} UTC · One recorded pair</div>
        <h2 style="margin-top:8px">The same timestamps allow opposite orders</h2>
        <p class="sub">The quote was stamped ${fmt(quoteSent)} ms after the trade and arrived ${fmt(-x.arrival_gap_ms)} ms before it.</p>
        ${plot("twoHistories","When each message was stamped and when it arrived, for a chosen clock error","lanes")}
        ${legend([[orange,"Binance trade"],[blue,"Polymarket quote"]])}
        <p class="note spaced">Filled dots show when each message was stamped and rings when it reached the server, in ms on Polymarket’s clock. The rings never move. Only the assumed error in Binance’s clock does.</p></section>
      <section class="panel"><h2>Change one assumption</h2>
        ${range("slow","Binance’s clock runs slow by",-50,150,1,0)}
        <div class="presets" id="slowPresets">${[[0,"Clocks agree"],[quoteSent,quoteSent+" ms · Tie"],[30,"30 ms slow"]].map(([v,n])=>`<button type="button" data-ms="${v}" aria-pressed="false">${n}</button>`).join("")}</div>
        <div id="slowRead" aria-live="polite"></div></section>
    </div>
    <div class="split">
      <section class="panel"><div class="eyebrow">${fmt(p.pairs)} trade and quote pairs</div><h2 style="margin-top:8px">One pair in five changes order on arrival</h2>
        <p class="sub">Each dot is a Bitcoin shock and the first matching quote within a second. Across: quote stamp minus trade stamp. Up: quote arrival minus trade arrival. Both in ms.</p>
        ${plot("pairPlot","Gap between the same two messages on venue stamps and on arrival","deep")}
        ${legend([[blue,"Trade arrives first"],[orange,"Quote arrives first"],["#f6f6f8","Assumed clock error, from the slider above"]])}
        <p class="note spaced">The ${fmt(p.same_ms)} pairs that arrive in the same millisecond count as trade first. ${fmt(hidden)} pairs have an arrival gap below ${signed(lowest,0)} or above ${fmt(longest)} ms and fall outside this chart. Every count includes them.</p></section>
      <section class="panel"><h2>Why the order flips</h2>
        ${kpis([["Quote arrives first",percent(p.quote_first[0]/100)],["Median gap, stamps",ms(p.stamp_gap_ms[2])],["Median gap, arrivals",ms(p.arrival_gap_ms[2])]])}
        <p class="note">The fastest quotes reached this server ${fast.quotes.map(v=>fmt(v)).join(" to ")} ms after their stamps and the fastest Binance trades ${fast.bitcoin.map(v=>fmt(v)).join(" to ")} ms after theirs. Both gaps mix delivery with clock error. A quote that follows a trade by less than about 100 ms usually overtakes it.</p>
        ${table(["Gap in venue stamps","Pairs","Quote arrives first"],p.by_gap.map(r=>[r.to_ms<1000?r.from_ms+"–"+r.to_ms+" ms":r.from_ms+" ms or more",fmt(r.pairs),fmt(r.quote_first_pct,1)+"%"]))}
        <p class="note">The share of pairs where the quote arrives first has a 95% interval of ${fmt(p.quote_first[1],1)}% to ${fmt(p.quote_first[2],1)}%. Timed from the first trade that completed the move, not the last one the detector saw, it is ${fmt(early.quote_first[0],1)}% (${fmt(early.quote_first[1],1)}% to ${fmt(early.quote_first[2],1)}%). Both readings are right about their own question. Stamps describe the venues, up to the clock error. Arrivals describe what a program on this server could have known.</p></section>
    </div>
    <section class="panel"><div class="eyebrow">What a stamp marks</div><h2 style="margin-top:8px">Two stamps of one trade moved closer</h2>
      <p class="sub">When a trade uses up a quote, Polymarket sends a quote change and a trade report. This is how much later the report is stamped.</p>
      <div class="split spaced"><div>${plot("stampGap","Trade report stamp minus quote change stamp, matches per 100 trade reports")}
        ${legend([[blue,"August"],[orange,"October–November"]])}
        <p class="note spaced">Milliseconds across, matches per 100 trade reports up, in ${st.bin_ms} ms steps. Based on ${fmt(months.august.prints/1e6,2)} and ${fmt(months.fall.prints/1e6,2)} million trade reports.</p></div>
      <div>${kpis([["August",ms(months.august.median_lead_ms),"blue"],["Autumn",ms(months.fall.median_lead_ms),"warm"]])}
        <p class="note">Both stamps come from Polymarket’s own clock, so an error between venues cannot cause this. Both messages also arrive soon after their stamps, with daily medians up to ${fmt(Math.max(months.august.quote_arrives_ms[1],months.august.trade_arrives_ms[1]))} ms in August and ${fmt(Math.max(months.fall.quote_arrives_ms[1],months.fall.trade_arrives_ms[1]))} ms in autumn. The gap shrank by about ${fmt(months.august.median_lead_ms-months.fall.median_lead_ms)} ms. None of Polymarket’s change notes for the period mentions it, and the files cannot say which stamp moved.</p>
        <p class="note spaced">Anyone comparing lags across months could report that as a change in trading speed. <a class="textlink" href="#delay">See what it does to the rule-change result</a>.</p></div></div>
      <h3 class="spaced">Median gap by day, in ms</h3>
      ${plot("stampDays","Median gap between quote change and trade report on each of 37 days","days")}
      <div class="divider"></div><h3>A test that allows either order agrees</h3>
      <p class="sub">The medians above ignore size, so they count only quote changes stamped before the report. Counting later ones too, which can be just the price moving on, would give ${fmt(months.august.either_order_ms)} and ${signed(months.fall.either_order_ms,0)} ms. Here each report is paired with a quote change of the same price and exact size within a second, in either order.</p>
      ${table(["Median gap, ms · quote stamped first","August, four days","Autumn, "+autumn.contracts+" contracts"],[["Nearest match",...both("nearest","nearest")],["One-to-one matches only",...both("mutual","one_to_one")],["Control: reports moved ±5 s",["-5","5"].map(k=>signed(-august[k].nearest.change_minus_trade_stamp_ms.p50,0)).join(" and "),[-5,5].map(k=>signed(-moved(k).nearest.gap_ms[2],0)).join(" and ")]])}
      <p class="note">No shared ID links the two messages, so these pairs are likely and not proven.</p>
    </section>
    <section class="panel"><div class="eyebrow">A clock alarm</div><h2 style="margin-top:8px">It catches steps and misses constant errors</h2>
      <p class="sub">Each minute, take the fastest deliveries of each feed: arrival minus stamp, first percentile. Warn if the gap between the feeds moves more than ${watch.rule.threshold_ms} ms from its first ${watch.rule.baseline_min} minutes, ${watch.rule.streak_min} minutes in a row. Pick a recorded block and add a made-up delay to its minute values. The table below delays every single arrival instead.</p>
      <div class="split spaced"><div>${plot("alarmChart","Change in the gap between the two feeds by minute, with the warning limits")}
        <div id="alarmKey"></div></div>
      <div>${select("alarmBlock","Two-hour block",watch.examples.map((b,i)=>[i,blockName(b)]),1)}
        ${select("alarmFault","Added fault",[["step","Binance later from minute 60"],["constant","Binance later all along"],["both","Both feeds later from minute 60"]],"step")}
        ${range("alarmSize","Added delay",0,60,1,10)}
        <div id="alarmRead" aria-live="polite"></div></div></div>
      <div class="divider"></div>
      <div class="grid2"><div><h3>Blocks that warn, by day</h3>
        ${plot("alarmDays","Two-hour blocks with a warning on each day","days")}
        <p class="note">${fmt(watch.warned)} of ${fmt(watch.complete)} complete blocks warn. Quotes had moved more in ${fmt(watch.by_feed.quotes)} and Binance in ${fmt(watch.by_feed.bitcoin)}. Of the ${fmt(jump.over_5ms)} minutes when the quote floor moved by more than 5 ms, ${percent(jump.at_switch/jump.over_5ms,0)} fall on a five-minute boundary, when a new contract starts. Only ${percent(jump.switch_minutes/jump.minutes,0)} of all minutes do. A new subscription may bring its own delay, but the files do not log them. An alarm asks what changed, and the answer need not be a venue’s clock.</p></div>
      <div><h3>What it catches in the ${planted.blocks} blocks without an early warning</h3>
        ${table(["Step added at minute 60","Blocks that warn","Typical wait"],planted.ms.map((v,i)=>[v+" ms",planted.caught[i]+" of "+planted.blocks,fmt(planted.median_delay_min[i],planted.median_delay_min[i]%1?1:0)+" min"]))}
        <p class="note">A delay of 30 or 60 ms added to every Binance arrival changes none of the ${fmt(watch.planted_constant.blocks)} verdicts. The floor moves, its baseline moves with it, and the difference stays the same.</p></div></div>
    </section>
    ${fold("Why can’t more data average a clock error away?",`<p>The gap between two venues’ stamps is the real time between the events, plus the error between the two clocks, plus any difference in what the stamps mark. A constant error adds the same amount to every gap. Averaging keeps it.</p><p>Arrival times avoid the venue clocks and bring a new problem: the two messages took different routes. Finding a constant error takes a second time source, such as logged exchanges with a time server or one event that both venues record.</p>`)}
    ${fold("How were the pairs chosen?",`<p>The detector looks every 50 ms for a Bitcoin move of 1.5 basis points in 100 ms. Each pair is the last Binance trade it saw before it fired and the first full-tick quote change in the same direction within one second, both on venue stamps. The trade is therefore first on stamps in every pair. The two messages are then held fixed and read on the arrival clock. The example is the first pair whose stamp gap is under 30 ms, a rule set before scoring.</p><p>Under an assumed clock error the trade is first in every pair whose stamp gap is larger than the error. If the clocks, the stamping step and rounding could add up to 25, 50, 100 or 200 ms, the trade is surely first in ${[25,50,100,200].map(g=>percent(p.trade_first_if_clocks_differ.find(r=>r.ms===g).pct[0]/100)).join(", ").replace(/, ([^,]*)$/," and $1")} of pairs.</p>`)}
  </div>`;
  let slow=0,drawStory=()=>{},drawPairs=()=>{},drawAlarm=()=>{};
  function story(v){
    slow=v;
    const gap=quoteSent-v,after=pts.filter(q=>q[0]>v).length;
    $$("#slowPresets button").forEach(b=>b.setAttribute("aria-pressed",String(+b.dataset.ms===v)));
    $("#slowRead").innerHTML=valueBlock(gap===0?"Tie":fmt(Math.abs(gap))+" ms",gap>0?"The trade came first":gap<0?"The quote came first":"Both were stamped at the same moment",gap>0?"warm":gap<0?"blue":"neutral")+
      table(["Implied delivery time",""],[["Binance trade",ms(tradeIn-v)],["Polymarket quote",ms(quoteIn-quoteSent)]])+
      `<p class="note">If every pair shared this error, the trade would be first in ${fmt(after)} of ${fmt(p.pairs)} (${percent(after/p.pairs)}).</p>`;
    drawStory=()=>{
      const el=$("#twoHistories"),{c,w,h}=setup(el),small=w<460,left=22,right=w-22,X=t=>left+(right-left)*(t+60)/230,bottom=h-28;
      for(const t of small?[-50,0,50,100,150]:[-50,-25,0,25,50,75,100,125,150]){line(c,X(t),8,X(t),bottom,t===0?"#90909b70":"#ffffff12",1,t===0?[4,4]:[]);textAt(c,signed(t,0),X(t),bottom+16,dim,"center",12,400,true)}
      const rows=[[v,tradeIn,orange,46],[quoteSent,quoteIn,blue,132]];
      for(const [from,to,color,y] of rows){
        const fill=c.createLinearGradient(X(from),0,X(to),0);fill.addColorStop(0,color+"66");fill.addColorStop(1,color+"12");
        c.fillStyle=fill;c.fillRect(X(from),y-7,X(to)-X(from),14);line(c,X(from),y,X(to),y,color,2);
        dot(c,X(from),y,5.5,color);dot(c,X(to),y,6,color,null);dot(c,X(to),y,3.6,"#101015",null);
        textAt(c,"stamped "+signed(from,0),bounds(X(from),44,w-50),y-19,color,"center",12.5,550);
        textAt(c,"arrives "+signed(to,0),bounds(X(to),44,w-46),y+(y<90?-19:21),white,"center",12.5,500)
      }
      line(c,X(v),56,X(v),89,orange+"aa",1,[3,4]);line(c,X(quoteSent),89,X(quoteSent),122,blue+"aa",1,[3,4]);line(c,X(v),89,X(quoteSent),89,"#ccccd6",1.25);
      sticker(c,(X(v)+X(quoteSent))/2,89,gap>0?"Quote "+fmt(gap)+" ms later":gap<0?"Quote "+fmt(-gap)+" ms earlier":"Same moment",white,"center",small?12:13);
      readout(el,(px,py)=>{const [from,to,color]=rows[py<89?0:1];return {x:bounds(px,left,right),title:py<89?"Binance trade":"Polymarket quote",rows:[[color,"Stamped",signed(from,0)+" ms"],["","Arrives",signed(to,0)+" ms"],["","Delivery",ms(to-from)]]}})
    };
    drawStory();drawPairs()
  }
  drawPairs=()=>{
    const el=$("#pairPlot"),{c,w,h}=setup(el),small=w<500,left=small?46:58,right=w-16,top=12,bottom=h-30,X=t=>left+(right-left)*t/longest,Y=t=>bottom-(bottom-top)*(t-lowest)/(longest-lowest);
    for(const t of [-250,0,250,500,750,1000]){line(c,left,Y(t),right,Y(t),t===0?"#777784":"#ffffff17",1,t===0?[4,3]:[]);textAt(c,fmt(t),left-8,Y(t),dim,"right",12,400,true)}
    for(const t of [0,250,500,750,1000])textAt(c,fmt(t),X(t),bottom+17,dim,t===1000?"right":"center",12,400,true);
    c.save();c.beginPath();c.rect(left,top,right-left,bottom-top);c.clip();
    for(const color of [blue,orange]){c.fillStyle=color+(color===blue?"70":"a8");for(const [s,a] of pts)if((a<0)===(color===orange)){c.beginPath();c.arc(X(s),Y(a),1.7,0,7);c.fill()}}
    c.restore();
    if(slow>0)line(c,X(slow),top,X(slow),bottom,"#f6f6f8",1.3,[5,4]);
    readout(el,(px,py)=>{
      let best=null,near=200;for(const q of pts){const d=(X(q[0])-px)**2+(Y(q[1])-py)**2;if(d<near){near=d;best=q}}
      return best&&{x:X(best[0]),title:best[1]<0?"Quote arrives first":"Trade arrives first",rows:[["","Gap on stamps",signed(best[0],0)+" ms"],["","Gap on arrival",signed(best[1],0)+" ms"]]}
    })
  };
  const slider=bindRange("slow",story,v=>signed(v,0)+" ms");
  $$("#slowPresets button").forEach(b=>b.onclick=()=>choose(slider,b.dataset.ms));
  $("#pairCSV").onclick=()=>csv("trade-quote-pairs",["stamp_gap_ms","arrival_gap_ms"],pts);

  const keep=st.mid_ms.map((v,i)=>[v,i]).filter(([v])=>v>-300&&v<100).reverse(),edges=[...keep.map(([v])=>-(v+st.bin_ms/2)),-(keep.at(-1)[0]-st.bin_ms/2)];
  const drawGap=()=>outlines("stampGap",edges,[["August","august",blue],["October–November","fall",orange]].map(([name,k,color])=>({name,color,y:keep.map(([,i])=>Math.max(0,months[k].per_100_prints[i]))})),{ticks:[-100,0,100,200,300],digits:2});
  const drawGapDays=()=>dayDots("stampDays",st.days.map(r=>{const late=isAutumn(r.day),color=late?orange:blue;return {day:r.day,y:r.median_lead_ms,color,part:late?"October 17 – November 8":"August 8–21",rows:[[color,"Median gap",ms(r.median_lead_ms)],["","Trade reports",fmt(r.prints)],["","Quotes arrive after",fmt(r.quote_arrives_ms,1)+" ms"],["","Trades arrive after",fmt(r.trade_arrives_ms,1)+" ms"]]}}),{low:0,high:150,by:50});

  function alarm(){
    const b=watch.examples[+$("#alarmBlock").value],fault=$("#alarmFault").value,size=+$("#alarmSize").value;
    const change=i=>fault==="constant"?[size,0]:i<planted.onset_min?[0,0]:fault==="both"?[size,size]:[size,0];
    const base=clockAlarm(b.floors_ms,watch.rule),r=clockAlarm(b.floors_ms,watch.rule,change),limit=watch.rule.threshold_ms;
    const minutes=r.moved.map((_,i)=>i+1);
    drawAlarm=()=>{
      const all=[...r.moved,...base.moved,limit+1,-limit-1],by=niceStep((Math.max(...all)-Math.min(...all))/4);
      const g=series("alarmChart",minutes,[{y:r.moved,color:orange,name:"With the added fault",width:2},{y:base.moved,color:blue,name:"As recorded",width:1.5,dash:[5,4]}],{unit:" ms",by,low:Math.floor(Math.min(...all)/by)*by,high:Math.ceil(Math.max(...all)/by)*by,ticks:[1,30,60,90,120],xtick:v=>fmt(v),head:v=>"Minute "+v,digits:1});
      for(const v of [limit,-limit])line(g.c,g.left,g.y(v),g.right,g.y(v),"#ffffff66",1,[2,4]);
      if(r.first!=null){line(g.c,g.x(r.first),g.top,g.x(r.first),g.bottom,"#f6f6f8",1.3,[4,4]);sticker(g.c,g.x(r.first)+6,g.bottom-.42*(g.bottom-g.top),"Warning",white,r.first>95?"right":"left",12)}
    };
    drawAlarm();
    $("#alarmKey").innerHTML=legend([[orange,"With the added fault"],[blue,"As recorded"],["#8d8d99","Warning limits"]]);
    const text=r.first==null?"No warning":"Minute "+r.first;
    const why=fault==="constant"?"A constant delay moves the baseline by the same amount, so the verdict cannot change. A clock that has been wrong all along looks like a longer route."
      :fault==="both"?"Both floors move together, so their gap stays the same. The alarm compares feeds and cannot see a step they share."
      :base.first!=null?"This block already warns at minute "+base.first+" without any fault. Its quote feed jumps when new contracts start."
      :r.first==null?"The step stays inside the limits or does not last three minutes.":"The step began at minute "+planted.onset_min+". Three full minutes must agree before the alarm sounds.";
    $("#alarmRead").innerHTML=valueBlock(text,"First warning",r.first==null?"good":"warm")+`<p class="hint">${why}</p>`
  }
  for(const id of ["#alarmBlock","#alarmFault"])$(id).onchange=alarm;
  bindRange("alarmSize",alarm,ms);
  const drawAlarmDays=()=>dayDots("alarmDays",watch.by_day.map(r=>({day:r.day,y:r.warned,color:orange,part:"October 17 – November 8",rows:[[orange,"Blocks that warn",r.warned+" of "+r.complete]]})),{low:0,high:12,by:3});
  redraw(()=>{drawStory();drawPairs();drawGap();drawGapDays();drawAlarm();drawAlarmDays()})
}
