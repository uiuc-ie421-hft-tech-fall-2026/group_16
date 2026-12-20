"use strict";
const E = window.EVIDENCE;
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const markets = E.depth.markets;
const green="#76c4b2", orange="#d78356", blue="#92b4d6", dim="#b3b3b9", white="#efeff0";
const fmt=(v,n=0)=>v==null||!Number.isFinite(+v)?"—":(+v).toLocaleString("en-US",{minimumFractionDigits:n,maximumFractionDigits:n});
const signed=(v,n=2)=>v==null?"—":(v<0?"−":v>0?"+":"")+fmt(Math.abs(v),n);
const percent=(v,n=1)=>v==null?"—":fmt(100*v,n)+"%";
const cents=v=>v==null?"—":fmt(v,Math.abs(v-Math.round(v))>1e-8?1:0)+"¢";
const price=v=>v==null?"—":"$"+fmt(v,2);
const clock=(t,ms=true)=>new Date(Math.round(t)).toISOString().slice(11,ms?23:19);
const marketDate=m=>new Date(m.start_ms).toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
const interval=m=>clock(m.start_ms,false).slice(0,5)+"–"+clock(m.start_ms+m.duration_ms,false).slice(0,5)+" UTC";
const bounds=(v,a,b)=>Math.min(b,Math.max(a,v));
const listLabel=m=>"BTC 5m · "+m.label;
const numColor=(n,zero=false)=>n>0?"good":n<0?"warm":zero?"good":"neutral";
const svg=(d,extra="")=>`<svg viewBox="0 0 24 24" aria-hidden="true" ${extra}><path d="${d}"/></svg>`;
const legend=items=>`<div class="legend">${items.map(([color,label])=>`<span><i style="--color:${color}"></i>${label}</span>`).join("")}</div>`;
const options=(a,v)=>a.map(([k,s])=>`<option value="${k}" ${String(k)===String(v)?"selected":""}>${s}</option>`).join("");
const select=(id,label,items,val)=>`<label class="control"><span>${label}</span><select id="${id}">${options(items,val)}</select></label>`;
const segment=(id,label,items,val)=>`<div class="seg" id="${id}" role="group" aria-label="${label}">${items.map(([k,v])=>`<button data-val="${k}" aria-pressed="${String(k)===String(val)}">${v}</button>`).join("")}</div>`;
const range=(id,label,low,high,step,v)=>`<div class="rangebox"><div class="row"><label class="slidername" for="${id}">${label}</label><output id="${id}Out" for="${id}"></output></div><input type="range" id="${id}" min="${low}" max="${high}" step="${step}" value="${v}"><div class="limits"><span></span><span></span></div></div>`;
function fillRange(el) { el.style.setProperty("--percent",((+el.value-(+el.min))/(+el.max-(+el.min)||1))*100+"%"); }
function bindRange(id,fn,f=fmt){
  const el=$("#"+id), ends=el.nextElementSibling.children;
  ends[0].textContent=f(+el.min); ends[1].textContent=f(+el.max);
  el.oninput=()=>{ fillRange(el); const str=f(+el.value); $("#"+id+"Out").textContent=str;el.setAttribute("aria-valuetext",str);fn(+el.value); };
  el.oninput(); return el;
}
function bindSeg(id,fn){
  const group=$("#"+id);
  group.querySelectorAll("button").forEach(b=>b.onclick=()=>{
    group.querySelectorAll("button").forEach(a=>a.setAttribute("aria-pressed",String(a===b)));
    fn(b.dataset.val);
  });
}
const table=(head,rows)=>`<div class="tablewrap" tabindex="0"><table><thead><tr>${head.map(h=>`<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(v=>`<td>${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const kpis=arr=>`<dl class="kpi">${arr.map(([k,v,cl=""])=>`<div><dt>${k}</dt><dd class="${cl}">${v}</dd></div>`).join("")}</dl>`;
const fold=(title,desc)=>`<details class="fold"><summary>${title}</summary><div class="prose">${desc}</div></details>`;
const intro=(tag,title,desc,action="")=>`<div class="heading"><div class="copy"><h1>${title}</h1><div class="eyebrow">${tag}</div><p>${desc}</p></div>${action?`<div class="actions">${action}</div>`:""}</div>`;
const plot=(id,label,extra="")=>`<div class="plot ${extra}"><canvas id="${id}" role="img" aria-label="${label}"></canvas></div>`;
const dl=(id,label)=>`<button class="tool" id="${id}">${svg("M12 3v12m-4-4 4 4 4-4M4 15v5h16v-5")}${label}</button>`;
function saveFile(name,data,type="text/csv"){
  const blob=new Blob([data],{type:type+";charset=utf-8"}), link=document.createElement("a");
  link.href=URL.createObjectURL(blob);link.download=name;document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
function csv(name,head,rows){
  const quote=x=>{let v=x==null?"":String(x); return /[",\n]/.test(v)?'"'+v.replaceAll('"','""')+'"':v};
  saveFile(name+".csv",[head,...rows].map(r=>r.map(quote).join(",")).join("\r\n")+"\r\n");
}
let cleanups=[], page="replay", current=1, mode="depth", drawTasks=[];
const view=$("#view");
function redraw(fn){drawTasks.push(fn);fn()}
function onExit(fn){cleanups.push(fn)}
function reset(){cleanups.forEach(f=>f());cleanups=[];drawTasks=[]}
function refresh(){if(view.clientWidth>0)drawTasks.forEach(f=>f())}
let resizeWait;
addEventListener("resize",()=>{clearTimeout(resizeWait);resizeWait=setTimeout(refresh,90)});
function setup(el,maxDpr=2){
  const w=el.clientWidth,h=el.clientHeight,dpr=Math.min(window.devicePixelRatio||1,maxDpr);
  const c=el.getContext("2d"), W=Math.round(w*dpr), H=Math.round(h*dpr);
  if(el.width!==W||el.height!==H){el.width=W;el.height=H}
  c.setTransform(dpr,0,0,dpr,0,0);c.clearRect(0,0,w,h);
  return {c,w,h,dpr};
}
const font=(size=13,weight=400,mono=false)=>`${weight} ${size}px ${mono?'Menlo, "Liberation Mono", monospace':'"Helvetica Neue", Arial, sans-serif'}`;
function textAt(c,str,x,y,color=dim,align="left",size=13,weight=400,mono=false){
  c.font=font(size,weight,mono);c.textAlign=align;c.textBaseline="middle";c.fillStyle=color;c.fillText(str,x,y)
}
function line(c,x,y,X,Y,color,width=1,dashes=[]){
  c.beginPath();c.moveTo(x,y);c.lineTo(X,Y);c.strokeStyle=color;c.lineWidth=width;c.setLineDash(dashes);c.stroke();c.setLineDash([])
}
function dot(c,x,y,r,fill,outline="#101013"){
  c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.closePath();c.fillStyle=fill;c.fill();
  if(outline){c.strokeStyle=outline;c.lineWidth=1.5;c.stroke()}
}
function ribbon(c,points,color,width=1,dashes=[]){
  c.beginPath();let run=false;for(const p of points){
    if(!p||!Number.isFinite(p[1])){run=false;continue}
    if(!run)c.moveTo(...p);else c.lineTo(...p);run=true;
  }
  c.strokeStyle=color;c.lineWidth=width;c.lineJoin="round";c.setLineDash(dashes);c.stroke();c.setLineDash([])
}
function sticker(c,x,y,str,fg=white,align="left",size=13){
  c.save();c.font=font(size,550);let w=c.measureText(str).width+22, h=size+14;
  let left=bounds(align==="right"?x-w:align==="center"?x-w/2:x,4,c.canvas.clientWidth-w-4);
  c.beginPath();c.roundRect(left,y-h/2,w,h,2);c.fillStyle="#1b1b1df5";c.fill();c.lineWidth=1;c.strokeStyle="#454549";c.stroke();
  textAt(c,str,left+11,y+.5,fg,"left",size,550);c.restore();return [left,left+w]
}
const pages={replay:"Replay",delay:"Delay change",clocks:"Clock audit",stress:"Noise tests",checks:"Controls",research:"Research"};
function route(){
  const [section,n,kind]=location.hash.slice(1).split("/");
  if(section==="main"){ $("#main").focus();return }
  page=Object.hasOwn(pages,section)?section:"replay";
  if(page==="replay"){
    if(n!=null&&Number.isInteger(+n)&&markets[+n])current=+n;
    if(["depth","heat","event"].includes(kind))mode=kind;else mode="depth";
  }
  reset();
  $$("nav a").forEach(a=>{if(a.hash==="#"+page)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")});
  $('footer a[href^="orderbook-3d.html"]').href=bookLink();
  document.title=pages[page]+" · Signal & Delay";
  try{({replay,delay:delayPage,clocks,stress,checks,research})[page]()}
  catch(err){reset();view.innerHTML='<p class="loading">The study could not load. Reload the page, reopen the complete folder, or use the paper.</p>';throw err}
  window.scrollTo(0,0);
}
const find=$("#searchBox"),query=$("#query");
function bookLink(){return `orderbook-3d.html#${current}/${mode}`}
function results(){
  const choices=[
    ...markets.map((m,i)=>[`#replay/${i}/depth`,listLabel(m),marketDate(m)+" · "+interval(m)+" · "+m.slug]),
    ["#delay","Delay change","August 17 order hold, taker delay, response curves, length of the move, the failed prediction"],
    ["#clocks","Clock audit","Who moved first? Two clock histories, arrival order, what a stamp marks, the clock alarm"],
    ["#stress","Noise tests","Clock errors, missing quotes, worst cases, the missing-outcome map and synthetic recovery"],
    ["#checks","Controls","Falsification, specification curve, momentum, distance, the speed of light, Tokyo and London, rotation, outages, planted moves"],
    [bookLink(),"3D order book","Rotate the depth surface for the selected replay market"],
    ["sensitivity.html","Sensitivity tests","Missing quotes and response width"],
    ["#research","Research","Thesis, data, rule dates, settlement, missing hours, sources"]];
  const v=query.value.toLowerCase().trim().split(/\s+/);
  $("#results").innerHTML=choices.filter(r=>v.every(term=>r.join(" ").toLowerCase().includes(term))).map(([href,title,context])=>`<a href="${href}">${title}<small>${context}</small></a>`).join("")||'<p class="note">No match. Try clock, delay, noise or a UTC time.</p>';
}
function openFind(){if(find.open)return;query.value="";results();find.showModal();query.focus()}
$("#openSearch").onclick=openFind;$("#dismiss").onclick=()=>find.close();query.oninput=results;
query.onkeydown=e=>{if(e.key==="Enter")$("#results a")?.click();if(e.key==="ArrowDown"){e.preventDefault();$("#results a")?.focus()}};
find.addEventListener("click",e=>{if(e.target.closest("a"))find.close();if(e.target===find&&e.clientY<find.getBoundingClientRect().top)find.close()});
addEventListener("keydown",e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();openFind()}
});
addEventListener("hashchange",route);addEventListener("DOMContentLoaded",route);
