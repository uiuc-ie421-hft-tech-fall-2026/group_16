"use strict";
const stat=(label,value,note,link)=>`<a class="stat" href="#${link}"><span class="label">${label}</span><strong>${value}</strong><small>${note}</small></a>`;
function headline(){
  const a=E.stress.main,b=E.recorder.venue,p=E.order.pairs;
  const survives=r=>"±"+(r.breaks.adverse.no_positive_lower-5)+" ms";
  return `<h1 class="sr">Bitcoin shocks, Polymarket quotes and the clocks between them</h1><div class="stats">
    ${stat("Bitcoin shocks",fmt(E.baseline.main.n+E.baseline.replication.n+b.shocks),"37 days · August and autumn 2026","research")}
    ${stat("Extra move · 250 ms",signed(a.checks.paired.zero[0])+"¢","Aug 14–21 · "+signed(b.matched.paired.zero[0])+"¢ in autumn","research")}
    ${stat("Clock error it survives",survives(a.paired_stress),"Aug 14–21 · "+survives(b.timing)+" in autumn","stress")}
    ${stat("Order flips on arrival",percent(p.quote_first[0]/100,0),"of "+fmt(p.pairs)+" trade and quote pairs","clocks")}</div>`
}
function replay(){
  const m=markets[current], unit="Up", story=E.order.example;
  view.innerHTML=headline()+`
  <section class="hero" aria-label="Order book replay">
    <div class="chartbar"><div class="caseTitle">
    <select id="marketSelect" aria-label="Choose a market">${options(markets.map((v,i)=>[i,listLabel(v)]),current)}</select>
    <span class="date">${marketDate(m)} · ${interval(m)}</span></div>
    ${segment("modes","Display type",[["depth","Depth"],["heat","Heatmap"],["event","Event zoom"]],mode)}</div>
    <div class="stage" id="stage">
      <canvas id="terrain" role="img" aria-label="Bitcoin reference and historical ${unit} order-book depth over time"></canvas>
      <canvas id="cursor" aria-hidden="true"></canvas>
      <div class="hud" id="hud"></div>
      ${legend([[green,"Bids"],[orange,"Asks"],[white,"Mid"],[blue,"BTC/USDT"]])}
    </div>
    <div class="playbar">
      <button id="play" class="round" aria-label="Play replay"></button><time id="playTime"></time>
      <input id="scrub" type="range" aria-label="Inspect replay time">
      <select id="speed" aria-label="Replay speed"></select>
      <button class="tool" id="jump" title="Inspect the trigger in the event window">At trigger</button>
    </div>
    <div class="eventcontrols" id="eventInfo"></div>
    <div class="caption"><span id="marketNote"></span><a href="#research" class="textlink">How to read it</a></div>
  </section><div class="cases" id="cases"></div>
  <section class="lead panel">
    <div class="eyebrow">The research question</div><h2>What survives clock ambiguity?</h2>
    <p>One October quote was stamped ${fmt(story.quote_stamp_gap_ms)} ms after a Bitcoin trade and reached the recording server ${fmt(-story.arrival_gap_ms)} ms before it. If the venues’ clocks agree, the trade came first. If Binance’s clock runs ${fmt(-story.histories[1].binance_ahead_ms)} ms slow, the quote did. Both stories fit the file. The link between the two markets survives such errors much better than any claim about the lag.</p>
    <div class="inline"><a class="tool" href="#clocks">Compare the two timelines</a><a class="tool" href="#delay">See the rule change</a><a class="tool" href="#stress">Test the noise limit</a><a class="tool" href="#checks">Inspect failed controls</a></div>
  </section>
  <div class="grid2 spaced"><section class="panel"><div class="row"><h2>Depth at the cursor</h2><span class="date" id="bookTime"></span></div>
    <p class="sub">Quantities in shares, grouped in 1¢ bands outward from each best price. A dash marks an unknown side.</p><div id="ladder"></div></section>
    <section class="panel"><div class="eyebrow">Historical contract</div><h2 style="margin-top:10px">Polymarket · Bitcoin Up or Down</h2>
    <p class="sub">${marketDate(m)} · ${interval(m)}</p><div class="code" style="margin-top:8px">${m.slug}</div>
    ${kpis([["L2 rows",fmt(m.l2_rows)],["Prints",fmt(m.print_count)],["Result",m.winner]])}
    <div class="divider"></div><p>${m.note}</p>
    ${table(["Reference","USD"],[["Opening reference",price(m.opening_reference_usd)],["Closing reference",price(m.closing_reference_usd)]])}
    <p class="note">PMData, August 20. The BTC line uses Binance BTC/USDT aggregate trades. The separate Chainlink references determine the outcome.</p>
    <div class="inline spaced">${dl("downloadReplay","Chart CSV")}<a class="tool" href="#clocks">Timing evidence</a></div>
    </section></div>`;
  $("#marketSelect").onchange=e=>navigateReplay(+e.target.value,mode);
  bindSeg("modes",v=>{if(v!==mode)navigateReplay(current,v)});
  $("#jump").onclick=()=>{if(mode!=="event")navigateReplay(current,"event");else setIndex(triggerIndex)};
  const icons=["M3 5h18M5 9h14M7 13h10M9 17h6M11 21h2","M3 16l5-6 4 4 7-10M14 4h5v5","M2 7h5l4 11 4-13 3 9h4","M12 4v8l5 3M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0"];
  const notes=["72 ms to the first aligned quote, 200 ms to the aligned print.","A 2.65 bp jump and a 123 ms quote response.","A contrary tick at 28 ms. Alignment took 266 ms.","A missing ask makes the response unscorable."];
  $("#cases").innerHTML=markets.map((v,i)=>[v,i]).filter(([v,i])=>i!==current).map(([v,i])=>`<a class="case" href="#replay/${i}/event"><h3>${svg(icons[i])}${v.label}</h3><p>${notes[i]}</p></a>`).join("");
  let geometry, index=0, offset=0, hovered=false, play=false, raf=0;
  const zoom=mode==="event", frames=m.frames;
  const triggerIndex=zoom?1000:nearest(frames,m.trigger_ms);
  const slider=$("#scrub"),cursor=$("#cursor"),speed=$("#speed");
  slider.min=0;slider.max=zoom?2500:frames.length-1;slider.step=1;
  speed.innerHTML=options((zoom?[.1,.25,.5,1]:[1,5,10,20,30,60]).map(v=>[v,v+"×"]),zoom?.25:10);
  let probe=null;
  function display(){
    const area=$("#terrain");
    if(!area?.clientWidth||!area?.clientHeight)return;
    if(zoom)geometry=eventDrawing(m,offset,probe);
    else geometry=overview(m,mode);
    inspect(index);
  }
  function setIndex(next){index=bounds(Math.round(next/(+slider.step))*(+slider.step),0,+slider.max);inspect(index)}
  function inspect(i){
    if(!geometry)return;
    index=i;
    const local=zoom?i-1000:frames[i][0];
    const frame=zoom?zoomState(m,local,offset):frames[i];
    const [t,bid,ask,btc]=frame;
    const time=clock(m.start_ms+t);
    slider.value=String(i);fillRange(slider);
    slider.setAttribute("aria-valuetext",time+" UTC");
    $("#playTime").textContent=zoom?signed(local,0)+" ms":time;
    const {c,w,h}=setup(cursor), x=geometry.x(local), both=bid!=null&&ask!=null&&bid<ask;
    const y=both?geometry.y((bid+ask)/2):null;
    const color=both?white:"#a6a6ae";
    if(w>0&&h>0){
      line(c,x,12,x,h-30,hovered||play?"#ffffff60":"#ffffff3b",1,[4,4]);
      if(y!==null)dot(c,x,y,4.1,color);
      if(btc!=null)dot(c,x,geometry.b(btc),3.6,blue);
    }
    const p=cents(bid)+" / "+cents(ask);
    const right=frame[11]==="ok"?cents((bid+ask)/2):"Unavailable";
    $("#hud").innerHTML=`<div class="eyebrow">Polymarket · ${zoom?signed(local,0)+" ms":unit+" book"}</div><time>${time}</time><dl>
      <dt>${unit} bid / ask</dt><dd data-label="B/A">${p}</dd>
      <dt>BTC/USDT</dt><dd data-label="BTC">${price(btc)}</dd>
      <dt>Midpoint</dt><dd data-label="Mid">${right}</dd></dl>`;
    $("#hud").style.opacity=1;
    $("#hud").style.left=hovered&&x<Math.min(w*.31,345)&&w>630?"auto":"";
    $("#hud").style.right=hovered&&x<Math.min(w*.31,345)&&w>630?"2%":"";
    $("#bookTime").textContent=time+" UTC";
    const v=(a,i)=>a&&a[i]!=null?fmt(a[i],2):"—";
    $("#ladder").innerHTML=table(["From touch","Bid depth","Ask depth"],Array.from({length:10},(_,i)=>[i+"–"+(i+1)+"¢",bid==null?"—":v(frame[4],i),ask==null?"—":v(frame[5],i)]));
  }
  const playIcon=()=>{$("#play").innerHTML=svg(play?"M5 4h5v16H5zM14 4h5v16h-5z":"M6 3.5 20 12 6 20.5z");$("#play").setAttribute("aria-label",play?"Pause replay":"Play replay")};
  function stop(){play=false;cancelAnimationFrame(raf);playIcon()}
  function start(){
    if(play){stop();return}
    play=true;playIcon();hovered=false;
    if(index>=+slider.max)setIndex(0);
    let last=performance.now(),progress=zoom?index:frames[index][0];
    function tick(now){
      if(!play)return;
      progress+=Math.min(100,now-last)*+speed.value;last=now;
      const v=zoom?Math.floor(progress/(+slider.step))*(+slider.step):asof(frames,progress);
      if(v!==index)setIndex(v);
      if(index>=+slider.max){stop();return}
      raf=requestAnimationFrame(tick)
    }
    raf=requestAnimationFrame(tick)
  }
  slider.oninput=()=>{stop();hovered=false;setIndex(+slider.value)};
  $("#play").onclick=start;playIcon();
  cursor.onpointermove=e=>{
    if(play||!geometry)return;
    const box=cursor.getBoundingClientRect();hovered=true;
    const frac=bounds((e.clientX-box.left-geometry.left)/(geometry.right-geometry.left),0,1);
    const next=zoom?frac*2500:nearest(frames,frac*m.duration_ms);
    if(next!==index)setIndex(next);
  };
  cursor.onpointerleave=()=>{hovered=false;$("#hud").style.left=$("#hud").style.right=""};
  cursor.onclick=e=>{stop();cursor.onpointermove(e);hovered=false;$("#hud").style.left=$("#hud").style.right=""};
  $("#downloadReplay").onclick=()=>{
    const times=zoom?Array.from({length:2501},(_,j)=>j-1000):[];
    const rows=zoom?times.map(t=>zoomState(m,t,offset)):frames;
    const names=["utc","up_bid_cents","up_ask_cents","btc_usdt","status","shift_ms",...["bid","ask"].flatMap(s=>Array.from({length:10},(_,i)=>s+"_depth_"+i+"c"))];
    csv("replay-"+m.slug+"-"+mode,names,rows.map(r=>[new Date(m.start_ms+r[0]).toISOString(),r[1],r[2],r[3],r[11],offset,...[4,5].flatMap(j=>r[j-3]==null?Array(10).fill(null):r[j])]));
  };
  const note=$("#marketNote");
  if(zoom){
      $("#eventInfo").innerHTML=`<div class="row">${range("shift","Add to Polymarket timestamps", -250,250,1,0)}<div class="inline"><button class="tool" id="minus100">−100 ms</button><button class="tool" id="zero">Reset</button></div><div class="hint" id="eventRead"></div></div>`;
      const sh=bindRange("shift",v=>{
        offset=v;probe=measure(m,v);
        const fixed=m.response_ms==null?"unknown":signed(m.response_ms+v,0)+" ms";
        const msg=probe.hit==null?(probe.invalid?"unscorable":"no hit by 1 s"):signed(probe.hit,0)+" ms";
        $("#eventRead").innerHTML=`Original quote shifted to <b>${fixed}</b>. New baseline <b>${cents(probe.mid)}</b> · first aligned tick <b>${msg}</b>.`;
        if(geometry)display()
      },v=>signed(v,0)+" ms");
      for(const [sel,v] of [["#minus100",-100],["#zero",0]])$(sel).onclick=()=>{sh.value=v;sh.oninput()};
      note.innerHTML="The white line is the midpoint. The first aligned quote uses a newly measured baseline. Dots show public prints. The BTC clock stays fixed.";
  }else{
    note.innerHTML=`<span><strong>Polymarket · 250 ms samples</strong> · ${fmt(m.l2_rows)} book rows · ${fmt(m.print_count)} trades. ${mode==="heat"?"Color intensity tracks displayed quantity by 1¢ band.":"Brightness tracks displayed quantity. Select Event zoom to time the response."}</span>`;
  }
  index=triggerIndex;redraw(display);
  const observer=new ResizeObserver(()=>{if(!geometry)display()});observer.observe($("#terrain"));
  onExit(()=>{cancelAnimationFrame(raf);observer.disconnect()});
}
function navigateReplay(i,kind){location.hash=`replay/${i}/${kind}`}
function asof(rows,t){
  let a=0,b=rows.length;while(a<b){const j=(a+b)>>1;if(rows[j][0]<=t)a=j+1;else b=j}
  return a-1
}
function nearest(rows,t){
  let a=asof(rows,t);
  if(a<0)return 0;
  if(a+1>=rows.length)return a;
  return t-rows[a][0]<=rows[a+1][0]-t?a:a+1
}
function zoomState(m,ms,shift){
  const b=m.zoom.book[asof(m.zoom.book,(ms-shift)*1000)];
  const v=m.zoom.btc[asof(m.zoom.btc,ms*1000)];
  const valid=!!b&&b[0]<=1000*(ms-shift)&&ms-shift>=-1000&&ms-shift<=1500;
  return [m.trigger_ms+ms,valid?b[1]:null,valid?b[2]:null,v?v[1]:null,valid?b[5]:null,valid?b[6]:null,null,null,null,null,null,valid?b[7]:"outside"];
}
function measure(m,shift){
  const start=-shift*1000; const rows=m.zoom.book;
  const prev=asof(rows,start-1), base=rows[prev];
  if(!base||base[7]!=="ok"||!base[4])return {mid:null,hit:null,invalid:true};
  const mid=(base[1]+base[2])/2;
  for(let j=prev+1;j<rows.length;j++){
    const b=rows[j],t=(b[0]-start)/1000;
    if(t>1000)break;
    if(b[7]!=="ok")return {mid,hit:null,invalid:true};
    if(((b[1]+b[2])/2-mid)*Math.sign(m.shock_bps)>=base[4]-1e-7)return {mid,hit:t,invalid:false}
  }
  return {mid,hit:null,invalid:false}
}

/* A projected, per-vertex shaded ladder. Each mesh column is one verified chart frame.
   Texture encodes log quantity, each strip is a 1-cent price band. No generated price paths. */
function mesh(c,w,h,frames,x,y,span){
  const dpr=Math.min(1.5,window.devicePixelRatio||1),W=Math.round(w*dpr),H=Math.round(h*dpr);
  const buf=document.createElement("canvas");buf.width=W;buf.height=H;
  const ctx=buf.getContext("2d"),image=ctx.createImageData(W,H),pixels=image.data;
  function tri(a,b,d){
    let x0=Math.max(0,Math.floor(Math.min(a[0],b[0],d[0]))),x1=Math.min(W-1,Math.ceil(Math.max(a[0],b[0],d[0])));
    for(let i=x0;i<=x1;i++){
      const t=i+.5;
      let start=null,end=null;
      for(const pair of [[a,b],[a,d],[b,d]]){
        const [u,v]=pair;
        if(t<Math.min(u[0],v[0])||t>=Math.max(u[0],v[0]))continue;
        const q=(t-u[0])/(v[0]-u[0]);
        const cut=[u[1]+q*(v[1]-u[1]),u[2]+q*(v[2]-u[2]),u[3]+q*(v[3]-u[3]),u[4]+q*(v[4]-u[4])];
        if(!start)start=cut;else end=cut;
      }
      if(!start||!end)continue;
      if(start[0]>end[0]){const tmp=start;start=end;end=tmp}
      const j0=Math.max(0,Math.floor(start[0])),j1=Math.min(H,Math.ceil(end[0]));
      const den=Math.max(.1,end[0]-start[0]);
      for(let j=j0;j<j1;j++){
        const f=bounds((j+.5-start[0])/den,0,1),p=4*(j*W+i);
        pixels[p]=start[1]+f*(end[1]-start[1]);
        pixels[p+1]=start[2]+f*(end[2]-start[2]);
        pixels[p+2]=start[3]+f*(end[3]-start[3]);pixels[p+3]=255;
      }
    }
  }
  const n=frames.length;
  for(const side of [2,1]){
    const bid=side===1, sign=bid?1:-1;
    const values=frames.filter(r=>r[side]!=null).flatMap(r=>r[side+3]||[]).filter(v=>v>0).sort((a,b)=>a-b);
    const max=Math.log1p(values[Math.floor(values.length*.96)]||1);
    const bands=Array.from({length:11},()=>new Array(n));
    for(let i=0;i<n;i++){
      const f=frames[i],touch=f[side],z=f[side+3];
      if(touch==null||!z)continue;
      const prev=frames[Math.max(0,i-2)][side]??touch,next=frames[Math.min(n-1,i+2)][side]??touch;
      const light=bounds((next-prev)/4,-1,1);
      for(let j=0;j<=10;j++){
        const k=j/10,level=bounds(touch-sign*j,0,100);
        const sum=[0,1,2].reduce((a,d)=>a+(z[bounds(j+d-1,0,9)]||0)*(d===1?.5:.25),0);
        const strength=bounds(Math.log1p(sum)/max,0,1);
        const fore=bid?.216:.066;
        const off=sign*fore*h*Math.min(k,(bid?touch:100-touch)/10);
        const xx=x(f[0])+sign*Math.min(k,(bid?touch:100-touch)/10)*span*((f[0]/frames.at(-1)[0]-.5)*.091+.009);
        const yy=y(level)+off;
        let shade=(.20+.80*strength+.115*light)*(.995-.68*k**1.55);
        const tip=Math.exp(-k*15);
        if(bid)shade*=1.07;
        const col=bid?[5+9*shade+110*tip,17+169*shade+38*tip,20+121*shade+30*tip]:
                      [42+176*shade+43*tip,15+91*shade+61*tip,12+46*shade+67*tip];
        bands[j][i]=[xx*dpr,Math.min(yy,h*.938)*dpr,...col];
      }
    }
    for(let step=0;step<10;step++){
      const j=bid?step:9-step;
      for(let i=0;i<n-1;i++){
        const a=bands[j][i],b=bands[j][i+1],d=bands[j+1][i],e=bands[j+1][i+1];
        if(!a||!b||!d||!e)continue;
        tri(a,b,d);tri(d,b,e)
      }
    }
  }
  ctx.putImageData(image,0,0);
  c.save();c.drawImage(buf,0,0,w,h);
  const g=c.createLinearGradient(0,.65*h,0,.94*h);g.addColorStop(0,"#08080b00");g.addColorStop(1,"#08080b77");
  c.fillStyle=g;c.fillRect(0,.65*h,w,.29*h);c.restore();
}
function btcStrip(c,w,h,points,x,left,right){
  const vals=points.filter(p=>p[1]!=null).map(p=>p[1]);
  const lo=Math.min(...vals),hi=Math.max(...vals),span=hi-lo||1;
  const b=v=>h*(.186-.128*(v-lo)/span);
  line(c,left,b(vals[0]),right,b(vals[0]),"#ffffff30",1,[7,8]);
  ribbon(c,points.map(([t,v])=>v==null?null:[x(t),b(v)]),blue,w<550?1:1.15);
  if(w>720){textAt(c,price(hi),right,b(hi)-13,"#9db8e5","right",12,400,true);textAt(c,price(lo),right,b(lo)+13,"#9db8e5","right",12,400,true)}
  return b;
}
function overview(m,kind){
  const {c,w,h}=setup($("#terrain")), dense=w<650;
  const left=dense?35:Math.max(53,w*.050), right=w-(dense?19:Math.max(47,w*.051)),span=right-left;
  const x=t=>left+span*t/m.duration_ms;
  const depth=kind==="depth", y=p=>h*(depth?.75-p*.00446:.897-p*.00632);
  const bottom=.938*h;
  const b=btcStrip(c,w,h,m.frames.map(f=>[f[0],f[3]]),x,left,right);
  const points=m.frames;
  for(const p of [0,25,50,75,100]){
    const yy=y(p);
    line(c,left-1,yy,right,yy,"#ffffff12",1);
    textAt(c,p+"¢",left-8,yy,"#8c8c97","right",12,400,true);
  }
  const step=m.duration_ms/(dense?3:5);
  for(let i=0;i<=(dense?3:5);i++){
    const t=i*step,xx=x(t);
    line(c,xx,h*.248,xx,bottom,"#ffffff0c",1);
    textAt(c,clock(m.start_ms+t,false).slice(0,5),xx,h-13,"#a2a2ae","center",12,400,true)
  }
  if(depth){
    const fade=c.createLinearGradient(0,.36*h,0,h);
    fade.addColorStop(0,"#0707098c");fade.addColorStop(1,"#030305");
    c.fillStyle=fade;c.beginPath();c.moveTo(left,.46*h);c.lineTo(right,.46*h);c.lineTo(w,bottom);c.lineTo(0,bottom);c.fill();
    for(let j=0;j<=5;j++)line(c,left*(1-j/6),h*(.46+.092*j),right+(w-right)*j/6,h*(.46+.092*j),"#ffffff09",1);
    mesh(c,w,h,points,x,y,span)
  }else{
    c.save();c.beginPath();c.rect(left,y(100),span,y(0)-y(100));c.clip();
    for(let i=0;i<points.length-1;i++){
      const f=points[i],xx=x(f[0]),width=x(points[i+1][0])-xx+.5;
      for(const side of [2,1]){
        if(f[side]==null)continue;
        const sign=side===1?-1:1;
        c.fillStyle=side===1?green:orange;
        for(let j=0;j<10;j++){
          const q=f[side+3][j]; if(!q)continue;
          c.globalAlpha=bounds(Math.log1p(q)/8.5,.07,1);
          const yy=y(f[side]+sign*(j+.5));
          c.fillRect(xx,yy-h*.00315,width,h*.0065+.35)
        }
      }
    }
    c.restore()
  }
  ribbon(c,points.map(f=>f[1]!=null&&f[2]!=null?[x(f[0]),y((f[1]+f[2])/2)]:null),"#fffdf2e0",depth?1.02:1.35);
  const tx=x(m.trigger_ms),idx=nearest(points,m.trigger_ms),btc=points[idx][3];
  const label=signed(m.shock_bps,2)+" bp";
  if(btc!=null){
    const ty=b(btc);
    dot(c,tx,ty,4.5,blue);line(c,tx,ty,tx,h*.222,"#91baff7a");
    sticker(c,tx,h*.225,label,blue,"center",dense?12:14)
  }
  if(!dense){
    const end=points.findLast(f=>f[1]!=null&&f[2]!=null&&f[11]==="ok");
    if(end){
      const X=right,Y=y((end[1]+end[2])/2);
      const yy=Y>h*.49?Y-h*.10:Y+h*.085;
      line(c,X,Y,X-22,yy,"#72dfb899");dot(c,X,Y,4.4,green);
      sticker(c,X-21,yy,"Settled "+m.winner.toUpperCase()+" · "+price(m.closing_reference_usd),green,"right",13)
    }
    const mid=m.baseline_mid_cents;
    const tip=mid!=null?y(mid):y(98);
    const label=m.response_ms==null?"No two-sided quote":`Aligned tick +${m.response_ms} ms`;
    line(c,tx,tip,tx-23,tip-h*.117,"#ffffff83");
    sticker(c,tx-22,tip-h*.117,label,white,tx<left+230?"left":"right",13);
    if(mid!=null)dot(c,tx,tip,4.5,white)
  }
  return {left,right,x,y,b}
}
function eventDrawing(m,shift,probe){
  const {c,w,h}=setup($("#terrain")),small=w<660;
  const left=small?35:62,right=w-(small?16:40),x=t=>left+(right-left)*(t+1000)/2500;
  const rows=m.zoom.book.map(f=>[f[0]/1000+shift,f[1],f[2]]).filter(f=>f[0]>=-1000&&f[0]<=1500);
  const initial=zoomState(m,-1000,shift);
  if(initial[1]!=null||initial[2]!=null)rows.unshift([-1000,initial[1],initial[2]]);
  const last=rows.at(-1);if(last)rows.push([Math.min(1500,1500+shift),...last.slice(1)]);
  const lo=Math.max(0,Math.floor(Math.min(...rows.flatMap(f=>f.slice(1)).filter(v=>v!=null)))-2);
  const hi=Math.min(100,Math.ceil(Math.max(...rows.flatMap(f=>f.slice(1)).filter(v=>v!=null)))+2);
  const y=v=>h*(.854-.551*(v-lo)/(hi-lo));
  const trades=m.zoom.btc.filter(v=>v[0]>=-1000000&&v[0]<=1500000).map(f=>[f[0]/1000,f[1]]);
  const prior=m.zoom.btc[asof(m.zoom.btc,-1000000)];
  if(prior)trades.unshift([-1000,prior[1]]);
  const b=btcStrip(c,w,h,trades,x,left,right);
  c.fillStyle="#7097ee11";c.fillRect(x(0),h*.24,x(250)-x(0),h*.677);
  const span=hi-lo,dy=Math.max(1,Math.ceil(span/5));
  for(let v=lo;v<=hi;v+=dy){
    textAt(c,cents(v),left-7,y(v),dim,"right",12,400,true);line(c,left,y(v),right,y(v),"#ffffff19")
  }
  for(const ms of [-1000,-500,0,250,500,1000,1500]){
    if(small&&(ms===500||ms===250))continue;
    line(c,x(ms),h*.26,x(ms),h*.922,ms===0?"#abbfe5b5":"#ffffff19",1,ms===0?[4,5]:[]);
    textAt(c,(ms>0?"+":"")+ms+(ms===0?" ms":""),x(ms),h-13,ms===0?white:dim,ms===1500?"right":"center",12,400,true)
  }
  for(const key of [1,2,0]){
    const pts=[];let prev=null;
    for(const row of rows){
      const value=key?row[key]:(row[1]!=null&&row[2]!=null?(row[1]+row[2])/2:null);
      if(prev!=null)pts.push([x(row[0]),y(prev)]);
      pts.push(value==null?null:[x(row[0]),y(value)]);prev=value;
    }
    ribbon(c,pts,key===1?green:key===2?orange:white,key?1.35:1.65)
  }
  for(const [t,v,qty,sign] of m.zoom.prints){
    const ms=t/1000+shift;
    if(ms< -1000||ms>1500||v<lo||v>hi)continue;
    dot(c,x(ms),y(v),bounds(Math.log1p(qty),2,5),sign>0?green:orange)
  }
  sticker(c,x(0),h*.237,"BTC shock",blue,"center",small?12:13);
  if(probe?.hit!=null){
    const X=x(probe.hit),value=zoomState(m,probe.hit,shift);
    const Y=y((value[1]+value[2])/2);
    line(c,X,Y,X+14,h*.37,"#ffffff73");dot(c,X,Y,4.8,white);
    sticker(c,X+14,h*.37,"+"+probe.hit+" ms",white,"left",small?12:13);
  }
  return {left,right,x,y,b}
}
