"use strict";
(()=>{
const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const icons={
 layout:"M3 4h18v16H3z M9 4v16 M3 9h6",grid:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
 search:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",right:"m9 6 6 6-6 6",arrow:"M4 12h16m-6-6 6 6-6 6",
 down:"m6 9 6 6 6-6",plus:"M5 12h14M12 5v14",x:"M5 5l14 14M19 5 5 19",menu:"M3 5h18M3 12h18M3 19h18",
 star:"m12 2 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z",
 pulse:"M2 12h5l3-9 4 18 3-9h5",list:"M8 6h13M8 12h13M8 18h13M3 6h.2M3 12h.2M3 18h.2",
 chart:"M3 3v18h18M6 15l4-5 4 2 7-8m-5 0h5v5",candles:"M5 3v5m0 7v6M3 8h4v7H3zM12 2v3m0 6v6M10 5h4v6h-4zM19 6v5m0 7v4m-2-11h4v7h-4z",
 expand:"M4 9V4h5m6 0h5v5m0 6v5h-5M4 15v5h5",sliders:"M4 6h3m4 0h9M7 4h4v4H7zM4 17h9m4 0h3m-7-2h4v4h-4z",
 settings:"m10 2-.7 2.5-2.2 1.3L4.6 5 2.5 9l1.9 1.7v2.6L2.5 15l2.1 4 2.5-.8 2.2 1.3L10 22h4l.7-2.5 2.2-1.3 2.5.8 2.1-4-1.9-1.7v-2.6L21.5 9l-2.1-4-2.5.8-2.2-1.3L14 2zM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
 refresh:"M20 10a8 8 0 0 0-14-4l-2 3M4 4v5h5m-5 5a8 8 0 0 0 14 4l2-3m0 5v-5h-5",
 paper:"M4 7h16v14H4zM9 7V3h6v4M4 12h6m4 0h6m-10-1h4v3h-4z",
 pie:"M10 3a9 9 0 1 0 11 11H10zM14 2v8h8a9 9 0 0 0-8-8z",
 shield:"m12 2 8 3v6q0 7-8 11-8-4-8-11V5zM8 12l3 3 5-6",
 news:"M5 4h16v15q0 2-2 2H5q-3 0-3-3V8h3v11M9 8h8M9 12h8M9 16h5",
 db:"M4 6c0-5 16-5 16 0S4 11 4 6v12c0 5 16 5 16 0V6M4 12c0 5 16 5 16 0",
 flask:"M8 3h8m-6 0v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8",
 history:"M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v6l4 2",
 rise:"M5 17 17 5M7 5h10v10",fall:"m5 5 12 12M7 17h10V7",flat:"M5 12h14",save:"M12 3v12m-5-5 5 5 5-5M4 15v6h16v-6",
 book:"M5 3h15v18H5q-2 0-2-2V5q0-2 2-2zM3 17h17M8 8h7M8 12h4",
 radar:"M4 9V4h5m6 0h5v5m0 6v5h-5M4 15v5h5M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0"
};
const icon=name=>`<svg viewBox="0 0 24 24" class="icon" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[name]}"/></svg>`;
document.querySelectorAll("[data-icon]").forEach(e=>e.innerHTML=icon(e.dataset.icon));
const nav=[
 ["Markets",["overview","Overview","grid","OV"],["forecasts","Forecasts","pulse","FC"],["watchlist","Watchlist","star","WL"],["reports","Market data","db","MD"],["headlines","News desk","news","NW"]],
 ["Simulation",["lab10","Paper trading","paper","PT"],["lab11","Portfolio","pie","PF"],["lab12","Risk centre","shield","RK"]],
 ["Research",["lab1","Scanner","radar","SC"],["lab7","Strategy lab","flask","SL"],["lab8","Backtesting","history","BT"],["lab9","Models","chart","ML"],["journal","Forecast journal","book","FJ"]]
];
const COMMANDS={
 OV:"overview",GP:"overview",OVERVIEW:"overview",
 FC:"forecasts",DF:"forecasts",FORECAST:"forecasts",FORECASTS:"forecasts",
 WL:"watchlist",WATCH:"watchlist",WATCHLIST:"watchlist",
 MD:"reports",DATA:"reports",REPORTS:"reports",
 NW:"headlines",NEWS:"headlines",
 PT:"lab10",PAPER:"lab10",TRADE:"lab10",
 PF:"lab11",PORT:"lab11",PORTFOLIO:"lab11",
 RK:"lab12",RISK:"lab12",
 SC:"lab1",SCAN:"lab1",SCANNER:"lab1",
 SL:"lab7",LAB:"lab7",
 BT:"lab8",BACKTEST:"lab8",
 ML:"lab9",MOD:"lab9",MODELS:"lab9",
 FJ:"journal",JRN:"journal",JOURNAL:"journal",
 CN:"connections",CONN:"connections",CONNECTIONS:"connections",
 MON:"lab13",SYS:"lab13",SET:"lab14",
 ALERTS:"__alerts",HELP:"__help"
};
const titles={connections:"Connections"};
$("sidenav").innerHTML=nav.map(([group,...rows])=>`<div class="group">${group}</div>`+rows.map(([v,t,i,m])=>{titles[v]=t;return `<button data-view="${v}">${icon(i)}<span>${t}</span><b class="mnem">${m}</b></button>`}).join("")).join("");
const fmt=(v,n=2)=>Number.isFinite(v)?v.toLocaleString("en-IN",{minimumFractionDigits:n,maximumFractionDigits:n}):"—";
const signed=v=>(v>0?"+":"")+fmt(v);
const color=v=>v===0?"flat":v>0?"up":"down";
const day=t=>new Date(t).toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric",timeZone:"Asia/Kolkata"});
const hm=t=>new Date(t).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",hour12:false});
const full=t=>t?day(t)+(t.includes("T")?" · "+hm(t)+" IST":""):"—";
const time=()=>{$("ist").textContent=new Date().toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour12:false})+" IST"};
time();setInterval(time,1000);
let config,series,active,listing=[],desk,view="overview",epoch=0,feedCheck=0,priceTick=0,ticket=0,toastTimer,expires=0,deskSerial=0,deskRev=0,live=null,until=0,refreshing=false,found=[],pinMode=false,loaded=false,deskBusy=false,alerts=[],prefsLoaded=false;
const access=location.hash.slice(1);
if(location.search==="?shared"){sessionStorage.setItem("ci-team","yes");sessionStorage.setItem("ci-start","lab10")}
if(/^[a-zA-Z0-9_-]{32,128}$/.test(access))sessionStorage.setItem("ci-session",access);
history.replaceState({},'',location.pathname);
const session=sessionStorage.getItem("ci-session")||"";
const teamMode=sessionStorage.getItem("ci-team")==="yes";
const extent=vals=>{let lo=Infinity,hi=-Infinity;for(const v of vals){if(Number.isFinite(v)){if(v<lo)lo=v;if(v>hi)hi=v}}return [lo,hi]};
const savePrefs=patch=>api("save-prefs",patch).catch(()=>{});
CIChart.onChange(chart=>savePrefs({chart}));
function checkAlerts(key,price,symbol){
 if(!Number.isFinite(price)||!alerts.length)return;
 let changed=false;
 for(const a of alerts){
  if(a.key!==key||a.triggered)continue;
  if(a.dir==="above"&&price>=a.price||a.dir==="below"&&price<=a.price){
   a.triggered=true;changed=true;
   announce("Alert · "+(symbol||a.symbol)+" "+a.dir+" "+fmt(a.price)+" (last "+fmt(price)+")");
  }
 }
 if(changed)savePrefs({alerts});
}
function openAlerts(){
 const rows=alerts.map((a,i)=>`<div class="sigrow"><span><b>${esc(a.symbol)}</b> ${esc(a.dir)} ${fmt(a.price)} ${a.triggered?'<span class="up">· Triggered</span>':""}</span><button class="square" data-del-alert="${i}" aria-label="Delete alert">${icon("x")}</button></div>`).join("")||"<p>No alerts configured yet.</p>";
 const opts=config.watch.map(w=>`<option value="${esc(w.key)}">${esc(w.symbol)}</option>`).join("");
 pop("Local price alerts",`<form id="alertForm" class="flex"><select id="alertKey" aria-label="Alert symbol">${opts}</select><select id="alertDir" aria-label="Condition"><option value="above">Above</option><option value="below">Below</option></select><input id="alertPrice" type="number" step="0.01" min="0.01" required placeholder="Price" aria-label="Target price" style="width:110px"><button class="primary" type="submit">Add</button></form><p class="tiny">Alerts run only while this workstation is visible.</p><div id="alertList">${rows}</div>`);
 $("alertForm").onsubmit=e=>{
  e.preventDefault();
  const key=$("alertKey").value,item=config.watch.find(w=>w.key===key),price=Number($("alertPrice").value);
  if(!item||!Number.isFinite(price)||price<=0)return;
  if(alerts.length>=40){announce("Remove an alert first (limit 40).");return}
  alerts.push({id:String(Date.now()),key,symbol:item.symbol,dir:$("alertDir").value,price,triggered:false});
  savePrefs({alerts});openAlerts();
 };
}
const announce=msg=>{$("toast").textContent=msg;$("toast").hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").hidden=true,4800)};
function connected(yes,message=""){
 $("engineState").textContent=yes?"Local engine":"Disconnected";$("engineState").parentNode.classList.toggle("lost",!yes);
 $("offline").hidden=yes;$("offline").textContent=message;
}
async function post(op,body,signal){
 return fetch("/api/"+op,{method:"POST",headers:{"X-Session":session},body,signal:signal||AbortSignal.timeout(96000),cache:"no-store"})
}
async function api(op,data={},raw=false){
 const response=await post(op,raw?data:JSON.stringify({generation:config?.generation,...data}),AbortSignal.timeout(raw?115000:40000));
 const r=await response.json();if(!response.ok)throw Error(r.error||"Request failed. Refresh the workspace.");
 return r
}
const problem=e=>e.name==="TimeoutError"?"The request took too long. Check the data connection.":e instanceof TypeError?"Cannot reach the local engine. Keep the launcher running.":e.message;
const listen=(id,fn)=>$(id).onclick=e=>Promise.resolve().then(()=>fn(e)).catch(e=>announce(problem(e)));
const title=(name,description,actions="")=>`<div class="panelHead"><div><h1>${esc(name)}</h1><p>${esc(description)}</p></div><div class="flex">${actions}</div></div>`;
const btn=(v,text,cls="")=>`<button class="${cls}" data-view="${v}">${text}</button>`;
const card=(name,body)=>`<section class="pad panel"><h2>${name}</h2>${body}</section>`;
const table=(columns,rows)=>`<div class="scroll" tabindex="0"><table><thead><tr>${columns.map(v=>`<th>${v}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(v=>`<td>${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const pop=(text,html)=>{$("popTitle").textContent=text;$("popBody").innerHTML=html;if(!$("modal").open)$("modal").showModal()};
function mark(symbol){
 const rows={"NIFTY 50":["#ff9e1b","#050608","N50"],"BANK NIFTY":["#38bdf8","#050608","BNK"],"RELIANCE":["#f59e0b","#050608","RL"],"TCS":["#22c55e","#050608","TCS"],"INFY":["#38bdf8","#050608","INF"],"HDFCBANK":["#fb7185","#050608","HDB"]};
 const [bg,fg,t]=rows[symbol]||["#1f2736","#ffcf87",symbol.slice(0,2)];
 return `<span class="symbolMark" style="color:${fg};background:${bg}">${esc(t)}</span>`
}
function spark(values,s){
 if(!values?.length)return "<span></span>";
 const lo=Math.min(...values),span=Math.max(...values)-lo||1;
 const pts=values.map((v,i)=>fmtPlain(2+94*i/Math.max(values.length-1,1))+","+fmtPlain(29-(v-lo)/span*25)).join(" ");
 return `<svg viewBox="0 0 100 34" preserveAspectRatio="none" class="spark ${s}" aria-hidden="true"><polygon points="2,34 ${pts} 96,34" fill="currentColor" opacity=".06"/><polyline points="${pts}" stroke="currentColor" fill="none" vector-effect="non-scaling-stroke" stroke-linejoin="round" stroke-width="1.35"/></svg>`
}
const fmtPlain=v=>v.toFixed(1);
function watchRows(manage=false){
 return config.watch.map((a,i)=>{
  const tick=config.mode==="fyers"&&fyersMarket.get(a.key);
  const item=tick?{last:tick.price,prev:tick.prev,asof:tick.at,fresh:true,trend:listing.find(x=>x.key===a.key)?.trend}:listing.find(x=>x.key===a.key)||a;
  const v=item.prev&&item.last?(item.last/item.prev-1)*100:null,c=color(v||0);
  const symbol=a.symbol;
  const status=config.mode==="direct"?(!item.asof?esc(item.status||"Checking…"):item.status==="Previous session"?day(item.asof):item.status+" · "+hm(item.asof)):tick?(tick.verified?"Live · ":"Received · ")+hm(tick.at):item.snapshot?"Snapshot · "+hm(item.asof):!item.last?"Waiting":config.demo?(i<2?"NSE · Index":"NSE · Equity"):item.fresh?hm(item.asof)+" IST":day(item.asof);
  return `<div class="watchline"><button class="asset ${a.key===active.key?"current":""}" data-pick="${i}">${mark(symbol)}<span><b>${esc(symbol)}</b><small>${status}</small></span>${spark(item.trend,c)}<span class="num"><b>${fmt(item.last)}</b><small class="${c}">${v==null?"—":signed(v)+"%"}</small></span></button>${manage&&i>1?`<button class="square" data-remove="${i}" aria-label="Remove ${esc(symbol)}">${icon("x")}</button>`:""}</div>`
 }).join("")
}
const lastPrices=new Map();
function flashEl(el,up){
 if(!el)return;
 el.classList.remove("flash-up","flash-down");
 void el.offsetWidth;
 el.classList.add(up?"flash-up":"flash-down");
}
function tickerTape(){
 const tape=$("tickerTape");
 if(!tape||!config?.watch?.length)return;
 tape.innerHTML=config.watch.map((a,i)=>{
  const tick=config.mode==="fyers"&&fyersMarket.get(a.key);
  const item=tick?{last:tick.price,prev:tick.prev}:listing.find(x=>x.key===a.key)||a;
  const pct=item.prev&&item.last?(item.last/item.prev-1)*100:null,c=color(pct||0);
  return `<button class="tapeItem ${active&&a.key===active.key?"activeTape":""}" data-pick="${i}"><span class="tapeSym">${esc(a.symbol)}</span><span class="tapePx">${fmt(item.last)}</span><span class="${c}">${pct==null?"—":signed(pct)+"%"}</span></button>`;
 }).join("")||'<span class="tapeEmpty">No symbols on tape</span>';
}
function watch(){
 $("watchItems").innerHTML=watchRows()+(config.watch.length<=2?'<div class="watchHint"><p>Search your feed and add equities alongside the pinned indices.</p><button class="smallLink" id="suggestStock">Find an instrument</button></div>':"");
 if($("suggestStock"))listen("suggestStock",()=>find(true));
 if(view==="watchlist"&&$("manageList"))$("manageList").innerHTML=watchRows(true);
 tickerTape();
}
const horizon=r=>r.h+(r.unit==="min"?" min":r.h===1?" month":" months");
function call(r){
 const cls={Rise:"up",Fall:"down",Flat:"flat",Mixed:"mixed"}[r.signal];
 return r.signal?`<span class="call ${cls}">${icon(cls==="mixed"?"flat":r.signal.toLowerCase())}${r.signal}</span>`:"—";
}
const mix=r=>`<div class="mix"><span class="up">${r.percent[0]}%</span><div class="track" title="Rise ${r.percent[0]}% · Flat ${r.percent[1]}% · Fall ${r.percent[2]}%">${r.percent.map(n=>`<i style="flex:${n}"></i>`).join("")}</div><span class="down">${r.percent[2]}%</span></div>`;
function rangeMeter(label,lo,hi,val){
 if(!Number.isFinite(lo)||!Number.isFinite(hi)||!Number.isFinite(val)||hi<=lo)return "";
 const pct=Math.max(0,Math.min(100,(val-lo)/(hi-lo)*100));
 return `<div class="rangeMeter"><div class="rangeMeterTop"><span>${label}</span><span>${fmt(lo)} — ${fmt(hi)}</span></div><div class="rangeMeterTrack"><div class="rangeMeterFill" style="width:${pct.toFixed(1)}%"></div><div class="rangeMeterPin" style="left:${pct.toFixed(1)}%"></div></div></div>`;
}
function snapshot(){
 const q=series?.quote;
 if(!q)return '<p class="pad">'+esc(series?.notes?.[0]||(series?"No verified exchange quote.":"Requesting the latest quote from NSE…"))+'</p>';
 const stats=[["Previous close",q.prev],["Open",q.opening],["High",q.high],["Low",q.low],["52-week high",q.yearHigh],["52-week low",q.yearLow]];
 const dayBar=rangeMeter("Day Range",q.low,q.high,q.last);
 const yrBar=rangeMeter("52-Week Range",q.yearLow,q.yearHigh,q.last);
 const bars=(dayBar||yrBar)?'<div class="rangeBars">'+dayBar+yrBar+'</div>':"";
 return '<div class="nseStats">'+stats.map(([k,v])=>'<div>'+k+'<b>'+fmt(v)+'</b></div>').join("")+'</div>'+bars+
 '<div class="nseMeta"><span>'+(q.key.startsWith("NSE_INDEX|")?"INDEX · POINTS":"VOLUME · "+fmt(q.volume,0))+'</span><span>NSE · '+full(q.asof)+'</span></div>'
}
const researchNote="Experimental · Delayed snapshots · No trading use";
const momentumCaution="The fixed rule trailed an always-rise guess at all three monthly horizons on 20 archived equities. Intraday accuracy is unknown.";
const moment=t=>t?.includes("T")?day(t)+" · "+new Date(t).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour12:false})+" IST":day(t);
function directOutlook(){
 const rows=series?.outlook||[];
 if(!rows.length)return '<p class="pad">'+esc(series?.notes?.[0]||"Checking exchange timestamps…")+'</p>';
 const html=rows.map((r,i)=>{
  const minute=r.unit==="min",due=r.signal?(minute?hm(r.due)+" IST":day(r.due)):"";
  const mark=r.signal?(r.split?"Mixed trend":r.weak?"Small move":"Aligned"):"";
  return '<button class="outlookRow" data-outlook="'+i+'"><b>'+horizon(r)+'</b>'+
  (r.signal?call(r)+'<span class="trendInfo">'+mark+'</span><span>'+due+'</span>':'<span class="waiting">'+esc(r.reason)+'</span>')+icon("right")+'</button>'
 }).join("");
 return '<div class="outlookRow head"><span>Horizon</span><span>Direction</span><span class="trendInfo">Evidence</span><span>Target</span><span></span></div>'+html+
 '<div class="caution">Experimental · Monthly results lagged an always-rise guess. Intraday accuracy unknown.</div>'
}
function directDetail(r){
 const minute=r.unit==="min";
 const rationale=minute?"Keep the market view open during regular trading. The 5-minute estimate needs three or more quotes spanning at least 3 minutes. The 15-minute estimate needs four or more spanning at least 6 minutes. Only distinct exchange times count. Quotes can arrive too late.":"This estimate requires "+(r.h*15+1)+" completed daily closes. A stale close, large gap or possible corporate action can pause it.";
 if(!r.signal)return '<p><b>'+esc(r.reason)+'</b></p><p>'+rationale+'</p><p class="tiny">'+esc(researchNote)+'</p>';
 const line=(k,v)=>'<div class="sigrow">'+k+'<b>'+v+'</b></div>';
 const warning=minute?"The horizon starts at the delayed exchange timestamp. Part of this interval has already passed.":"The target is the first session close on or after the date shown.";
 const risk=r.split?" The two moves disagree.":"";
 return '<div class="flex">'+call(r)+'<b>'+esc(active.symbol)+'</b><span class="tiny">Fixed momentum</span></div>'+
 line("Reference",fmt(r.price)+" · "+moment(r.asof))+line("Target",moment(r.due))+line("Calculated",moment(r.issued))+
 '<p>'+warning+'</p>'+line("From "+moment(r.start),signed(r.full)+"%")+line("From "+moment(r.mid),signed(r.half)+"%")+
 '<p>The rule takes the average of the two past changes, using '+r.points+(minute?" delayed quotes":" daily closes")+'. Its sign gives the direction.'+risk+(r.weak?" The average move is small.":"")+' No confidence probability or price target is implied.</p><p class="tiny">'+momentumCaution+'</p>'
}
function expireDirect(){
 if(!series?.outlook)return;
 const now=Date.now();
 let changed=false;
 series.outlook=series.outlook.map(r=>{
  if(!r.signal||Date.parse(r.expires)>now)return r;
  changed=true;
  return {h:r.h,unit:r.unit,reason:"Expired · waiting for update"}
 });
 if(changed){$("modal").close();currentView()}
}
function publicAnalysis(){
 const bars=(series?.daily||[]).slice().reverse();
 let html=title(titles[view],active.symbol+" · NSE Direct · 1–3 min delay",'<button id="pickOther">Change symbol</button>');
 if(view==="journal"){
  html+=card("Journal unavailable for NSE Direct",'<p>Public estimates are temporary. Choose a separate permitted source for recording or review the current estimates.</p>'+btn("forecasts","View forecasts")+" "+btn("connections","Choose a feed"));
 }else{
  html+='<section class="panel forecasts"><div class="sectionTop"><h2>Direction estimates</h2><span class="tiny">Fixed rule</span></div>'+directOutlook()+'</section>';
  html+='<div class="two">'+card("How it works",'<p>Choose a row to see the exact reference, target and calculation. The sign of two averaged past returns gives Rise, Fall or Flat. Conflicting returns are marked Mixed trend.</p><p>Intraday horizons start at the exchange timestamp. Leave this window visible for at least 3–6 minutes during the regular session. Monthly estimates use completed closes.</p>')+
  card("Historical check",'<p>'+momentumCaution+'</p>'+table(["Months","Correct","Always rise"],[[1,"331 / 635","359 / 635"],[2,"137 / 318","191 / 318"],[3,"101 / 217","125 / 217"]])+'<p class="tiny">2018–2020 · 20 selected stocks · No index or intraday validation. For personal learning only.</p>')+'</div>';
  html+=card("Daily history",bars.length?table(["Date (IST)","Open","High","Low","Close"],bars.map(([t,c,o,h,l])=>[day(t),fmt(o),fmt(h),fmt(l),fmt(c)])):'<p>'+esc(series?.notes?.[0]||(series?"No completed candles.":"Loading…"))+'</p>');
 }
 $("detail").innerHTML=html;listen("pickOther",()=>find())
}
function prediction(){
 if(config.mode==="direct")return directOutlook();
 const html=(series?.rows||[]).map((r,i)=>`<button class="pred" data-row="${i}"><b>${horizon(r)}</b>${call(r)}${r.signal?mix(r):'<span class="tiny">No estimate</span>'}<span class="median ${color(r.median_pct||0)}">${r.signal?signed(r.median_pct)+"%":"—"}</span>${icon("right")}</button>`).join("");
 return html?'<div class="pred labels"><span>Horizon</span><span>Direction</span><span class="distLabel"><span>Rise</span><span>Flat</span><span>Fall</span></span><span class="median">Median</span></div>'+html:'<p class="pad">Waiting for verified data.</p>'
}
function detailRow(r){
 if(!r.signal)return `<p>${esc(r.reason)}</p>${btn("connections","Check data sources")}`;
 const c=r.checks;
 return `<div class="flex">${call(r)}<span>${esc(active.symbol)} · ${esc(config.feed)}</span></div><div class="breakdown">${["Rise","Flat","Fall"].map((name,i)=>`<div class="${["up","flat","down"][i]}">${name}<b>${r.percent[i]}%</b></div>`).join("")}</div>
 ${mix(r)}<p>Median move ${signed(r.median_pct)}% across ${r.peers} comparable cases. The flat range is ±${r.neutral_pct}%. Mixed means the two leading estimates are less than five percentage points apart.</p>
 <div class="sigrow">Reference <b>${fmt(r.price)} · ${full(r.asof)}</b></div><div class="sigrow">Target <b>${full(r.due)}</b></div>
 <div class="sigrow">Past matches <b>${c.hits} / ${c.n}</b></div><div class="sigrow">Frequency baseline <b>${c.baseline} / ${c.n}</b></div>
 <div class="sigrow">Log loss <b>${fmt(c.log_loss,4)}</b></div><div class="sigrow">Brier score <b>${fmt(c.brier,4)}</b></div>
 ${c.reliability?.length?table(["Confidence","Hit rate","Cases"],c.reliability.map(v=>[fmt(v.confidence*100,1)+"%",fmt(v.accuracy*100,1)+"%",v.n])):""}
 <p class="tiny">${esc(r.version)} · Small historical samples cannot establish future accuracy.</p>`
}

function signals(points){
 const prices=points.map(a=>a[1]), n=prices.length;
 if(n<20)return '<p>At least 20 consecutive closing prices are needed for technical signals.</p>';
 const dif=prices.slice(1).map((v,i)=>v-prices[i]).slice(-14);
 const total=dif.reduce((x,y)=>x+Math.abs(y),0);
 const rsi=total?100*dif.reduce((x,y)=>x+Math.max(y,0),0)/total:50;
 const ma=prices.slice(-20).reduce((a,v)=>a+v,0)/20;
 const ema=prices.reduce((a,v)=>.8*a+.2*v);
 const ret=(prices[n-1]/prices[n-11]-1)*100;
 const point=(angle,r)=>[86+r*Math.cos(angle),81-r*Math.sin(angle)].join(",");
 const arc=(a,b,c)=>`<path d="M${point(Math.PI*(1-a),68)} A68 68 0 0 1 ${point(Math.PI*(1-b),68)}" stroke="${c}" stroke-width="10" stroke-linecap="butt" fill="none"/>`;
 const dial=`<svg viewBox="0 0 172 96" role="img" aria-label="RSI ${fmt(rsi)}">${arc(0,.25,"#ff5c6c")+arc(.30,.70,"#394457")+arc(.75,1,"#00d97e")}
 <path d="M81 82L86 24L91 82Z" fill="#ff9e1b" transform="rotate(${rsi*1.8-90} 86 81)"/><circle cx="86" cy="81" r="6" fill="#0b0e14" stroke="#ff9e1b" stroke-width="2.5"/></svg>`;
 const dir=rsi>70?"Overbought":rsi<30?"Oversold":"Neutral";
 return `<div class="gauge">${dial}<div><span class="tiny">RSI · 14</span><div><strong>${fmt(rsi,1)}</strong></div><div class="${rsi>70?"down":rsi<30?"up":"flat"}">${dir}</div></div></div>`+
 [["EMA · 9",fmt(ema)],["SMA · 20",fmt(ma)],["10-period change",`<span class="${color(ret)}">${signed(ret)}%</span>`]].map(([k,v])=>`<div class="sigrow">${k}<b>${v}</b></div>`).join("")
}
function showQuote(){
 const points=series?.minutes?.length?series.minutes:series?.daily||[],tick=live&&performance.now()<until?live:null;
 const q=series?.quote;
 const amount=q?.last??tick?.price??points.at(-1)?.[1],prev=q?q.prev:series?.daily?.at(series.minutes?.length?-1:-2)?.[1];
 const priceEl=$("price");
 if(active&&amount){
   const old=lastPrices.get(active.key);
   if(old!==undefined&&old!==amount)flashEl(priceEl,amount>old);
   lastPrices.set(active.key,amount);
 }
 priceEl.textContent=amount?fmt(amount):"—";
 if(active&&amount)checkAlerts(active.key,amount,active.symbol);
 const change=$("change"),pc=tick?tick.change:prev?(amount/prev-1)*100:null;
 change.className=color(pc||0);
 change.textContent=pc==null?"":tick?signed(pc)+"%":signed(amount-prev)+" ("+signed(pc)+"%)";
 $("basis").textContent=q?q.status+" · "+full(q.asof):tick?(tick.verified===false?"Received · ":tick.verified?"Live · ":"Quote · ")+new Date(tick.at).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour12:false})+" IST":amount?(config.demo?"Simulated · ":"")+(series.minutes?.length?hm(points.at(-1)[0])+" IST · Close":day(points.at(-1)[0])+" · Daily close"):"No verified price";
}
function currentView(){
 $("ticker").textContent=active.symbol;$("symbolMark").outerHTML=mark(active.symbol).replace('class="symbolMark"','class="symbolMark" id="symbolMark"');
 const pinned=config.watch.some(w=>w.key===active.key);
 $("pin").classList.toggle("active",pinned);$("pin").title=config.watch.slice(0,2).some(w=>w.key===active.key)?"Pinned index":pinned?"Remove from watchlist":"Add to watchlist";
 showQuote();watch();CIChart.set(series||(config.mode==="direct"?{public:true}:null),true);
 const points=series?.minutes?.length?series.minutes:series?.daily||[], prices=points.map(a=>a[1]);
 const [hiVal]=[extent(points.map(p=>p[3]??p[1]))[1]];
 const [loVal]=[extent(points.map(p=>p[4]??p[1]))[0]];
 $("rangeRow").innerHTML=(prices.length?[["First",prices[0]],["High",hiVal],["Low",loVal],["Last",prices.at(-1)]]:[]).map(([k,v])=>`<div>${k}<b>${fmt(v)}</b></div>`).join("");
 $("signalPeriod").textContent=series?.minutes?.length?"1 min closes":"Daily closes";
 let cut=0;
 for(let i=1;i<points.length;i++)if(Date.parse(points[i][0])-Date.parse(points[i-1][0])>(series?.minutes?.length?60000:604800000))cut=i;
 $("signals").innerHTML=signals(points.slice(cut));
 $("emptyGraph").hidden=!!prices.length;
 $("emptyGraph").innerHTML=series?`<p>${esc(series.notes?.[0]||"No price history available.")}</p>${btn("connections","Check feed")}`:"<p>Loading verified prices…</p>";
 $("prediction").innerHTML=prediction();
 $("publicSummary").hidden=config.mode!=="direct";
 $("directStats").innerHTML=config.mode==="direct"?snapshot():"";
 $("notices").textContent=(series?.notes||[]).join(" ");
 const hasOhlc=!!(series?.public||series?.daily_ohlc?.length||series?.minute_ohlc?.length);
 if($("chartBadge"))$("chartBadge").textContent=config.feed.toUpperCase()+" · "+(hasOhlc?"OHLC":"CLOSE")+" · IST";
 $("disclaimer").innerHTML=config.mode==="direct"?"<span>EDUCATIONAL ESTIMATES · NO TRADING USE</span><span>COMPLETED DAILY CANDLES · IST</span>":`<span>${config.demo?"SIMULATION · "+day(series?.checked||"2026-01-14")+" · ":""}RESEARCH ONLY · LIVE ORDERS DISABLED</span><span>${hasOhlc?"OHLCV CANDLES":"SAMPLED CLOSES"} · IST</span>`;
 if(["forecasts","journal"].includes(view))analysis()
}
function analysis(){
 if(config.mode==="direct"){publicAnalysis();return}
 const heading=title(titles[view],active.symbol+" · "+config.feed+(config.demo?" · Simulated prices":""),'<button id="pickOther">Change symbol</button><button id="snapshot" class="primary">Export JSON</button>');
 let html=heading;
 if(view==="forecasts"){
   html+=`<section class="panel forecasts"><div class="sectionTop"><h2>${icon("pulse")} ${esc(active.symbol)}</h2><span class="tiny">${series?.checked?full(series.checked):"Loading…"}</span></div>${prediction()}</section>`;
   html+='<div class="two">'+(series?.rows||[]).map(r=>card(horizon(r),detailRow(r))).join("")+"</div>"
 }else{
   const rows=series?.journal||[];
   html+=card(config.journal?"Recording on this PC":"Recording is off",`<p>${config.demo?"Demo forecasts are never recorded. Choose a real source and enable recording under Connections.":"When enabled, this journal stores the original estimate and scores it on refresh once its target price is available. Revisit the same instrument to update pending results."}</p>${btn("connections","Journal settings")}`);
   if(rows.length)html+='<br>'+card("Recorded forecasts",table(["Horizon","Saved","Scored","Pending","Hits","Brier"],rows.map(r=>[horizon(r),r.total,r.scored,r.total-r.scored,r.hits,fmt(r.brier,4)])));
   if(config.journal&&!rows.length)html+="<p>No saved estimates for this symbol yet.</p>";
   html+='<p>Minute forecasts need the exact target close. Monthly targets use the first available daily close within seven days after the anniversary, including the anniversary itself. Mixed estimates are scored by the leading class.</p>'
 }
 $("detail").innerHTML=html;listen("pickOther",()=>find());$("snapshot").disabled=!series?.rows?.some(r=>r.signal);
 listen("snapshot",()=>{const link=document.createElement("a");link.download="CyberInvestors-"+active.symbol.replace(/\W+/g,"-")+"-forecast.json";
 link.href=URL.createObjectURL(new Blob([JSON.stringify({source:config.feed,simulated:config.demo,symbol:active.symbol,checked:series.checked,forecasts:series.rows,journal:series.journal},null,2)],{type:"application/json"}));link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000)})
}
const marketViews=["overview","forecasts","watchlist","journal"];
async function prices(){
 const id=++priceTick;
 try{
 const snap=await api("prices");
 if(id!==priceTick)return;
 listing=snap.items;mergeLinked();
 for(const item of listing)if(item.last)checkAlerts(item.key,item.last,item.symbol);
 watch()
 }catch(e){if(id===priceTick){listing=[];watch();announce(problem(e))}}
}
function mergeLinked(){
 if(config.mode==="direct"&&series?.quote){
   const a=listing.find(v=>v.key===active.key);
   if(a&&(!a.asof||a.asof<=series.quote.asof))Object.assign(a,series.quote,{trend:(series.daily||[]).map(r=>r[1])});
   return
 }
 if(!["upstox","fyers"].includes(config.mode)||!series)return;
 const minute=series.minutes?.length,pts=minute?series.minutes:series.daily;
 if(!pts?.length)return;
 const item=listing.find(v=>v.key===active.key);
 if(item)Object.assign(item,{snapshot:false,trend:pts.slice(-90).map(r=>r[1]),asof:pts.at(-1)[0],fresh:!!minute,last:pts.at(-1)[1],prev:series.daily?.at(minute?-1:-2)?.[1]})
}
let quoteBusy=false,quoteInfo="";
function fyersStatus(){
 if(config.mode!=="fyers")return;
 const tick=fyersMarket.get(active.key);
 live=tick||null;until=live?performance.now()+Math.max(0,tick.expires-Date.now()):0;
 quoteInfo=config.market==="ACCESS_STOPPED"?"Session stopped. Check data limits or sign in again.":(config.market==="NORMAL_CLOSE"?"Outside regular hours · ":"")+fyersMarket.info();
 if($("sourceNote"))$("sourceNote").textContent=quoteInfo;
 if($("fyState"))$("fyState").textContent=quoteInfo;
 $("socketStatus").textContent=tick?(tick.verified?"Streaming · Exchange timestamp":"Stream receipt only · No exchange timestamp"):quoteInfo+" · Chart shows completed prices";
 showQuote();watch();
}
async function quotes(){
 if(!config||config.demo||config.mode==="direct"||quoteBusy||document.hidden||(!marketViews.includes(view)&&view!=="connections"))return;
 if(config.mode==="fyers"){
   fyersMarket.start(config,[active.key,...config.watch.map(a=>a.key)],api,fyersStatus);
   fyersStatus();return
 }
 const id=epoch;
 quoteBusy=true;
 try{
   const keys=[...new Set([active.key,...config.watch.slice(0,2).map(r=>r.key)])];
   const q=await api("quotes",{keys});if(id!==epoch)return;
   quoteInfo=q.info||q.state;live=q.ticks?.[active.key];until=performance.now()+1000*Math.min(10,live?.expires||0);
   if($("sourceNote"))$("sourceNote").textContent=quoteInfo;
   showQuote();
 }catch{if(id===epoch){live=null;showQuote()}}finally{quoteBusy=false}
}
async function refresh(clear=false){
 if(!config||!marketViews.includes(view))return;
 if(refreshing&&!clear)return;
 const id=++epoch;refreshing=true;
 if(clear){series=live=null;expires=0;currentView()}
 $("reload").classList.add("spin");
 try{
   const request=api(config.mode==="direct"?"direct":"forecast",{key:active.key});
   prices();
   const snap=await request;
   if(id!==epoch)return;if(snap.key!==active.key)throw Error("Instrument changed. Refresh the chart.");
   if(snap.public&&$("modal").open&&$("popTitle").textContent.endsWith(" estimate"))$("modal").close();
   series=snap;expires=config.mode==="direct"?0:performance.now()+snap.ttl*1000;mergeLinked();currentView();quotes()
 }catch(e){
   if(id!==epoch)return;
   if(config.mode==="direct")$("modal").close();
   live=null;series={notes:[problem(e)],rows:[],public:config.mode==="direct"};expires=0;currentView();announce(problem(e))
 }finally{if(id===epoch){refreshing=false;$("reload").classList.remove("spin")}}
}
function renderMatches(){
 const pinned=config.watch.map(v=>v.key);
 $("matches").innerHTML=`<p>${esc(config.feed)} · ${pinMode?"Add to watchlist":"Open instrument"}</p>`+
 (found.map((r,i)=>`<button class="searchrow" data-found="${i}">${mark(r.symbol)}<span>${esc(r.symbol)}<small>${esc(r.name)}</small></span><span class="end">${pinned.includes(r.key)?"Watching":pinMode?"Add":"Open"}</span></button>`).join("")||"<p>No matches. Check your data source or spelling.</p>")+
 (config.mode==="upstox"?'<button id="useList">Search NSE directory</button>':"");
 if($("useList"))listen("useList",()=>lookup("directory"))
}
let debounce;
async function lookup(type="search"){
 const id=++ticket,q=$("query").value.trim();
 if(!q){found=config.watch;renderMatches();return}
 $("matches").textContent="Searching…";
 try{const answer=await api(type,{query:q||"N"});
 if(id===ticket){found=answer.matches;renderMatches()}}catch(e){if(id===ticket)$("matches").textContent=problem(e)}
}
function find(add=false){
 clearTimeout(debounce);ticket++;
 pinMode=add;$("query").value="";found=config.watch;
 renderMatches();if(!$("finder").open)$("finder").showModal();$("query").focus();
 if(config.demo){$("matches").insertAdjacentHTML("afterbegin",'<p>Try INFY, SBIN or one of the simulated instruments below.</p>')}
}
function openHelp(){
 pop("Terminal commands & shortcuts",table(["Mnemonic","Action"],[
  ["OV / GP","Overview chart & watchlist (F1)"],["FC / DF","Forecasts & momentum breakdown (F2)"],
  ["WL","Manage watchlist (F3)"],["MD / DATA","Market data & CSV import (F4)"],
  ["NW / NEWS","News desk & ET RSS (F5)"],["PT / PAPER","Paper trading simulator (F6)"],
  ["PF / PORT","Portfolio analytics (F7)"],["RK / RISK","Risk centre (F8)"],
  ["SC / SL / BT / ML","Scanner · Strategy lab · Backtest · Models"],
  ["FJ / CN / MON","Forecast journal · Connections · Monitoring"],
  ["ALERTS","Open local price alerts"],["Ctrl+K","Command / instrument search"]
 ]));
}
function runCommand(raw){
 const code=String(raw||"").trim().toUpperCase();
 const target=COMMANDS[code];
 if(!target)return false;
 $("finder").close();
 if(target==="__alerts")openAlerts();
 else if(target==="__help")openHelp();
 else navigate(target);
 return true;
}
$("findForm").onsubmit=e=>{e.preventDefault();clearTimeout(debounce);if(!runCommand($("query").value))lookup()};
$("query").oninput=()=>{clearTimeout(debounce);ticket++;found=[];$("matches").textContent=config.mode==="upstox"?"Press Enter to search.":"Searching…";if(config.mode!=="upstox")debounce=setTimeout(lookup,config.mode==="direct"?500:180)};
async function pin(item,add){
 config=await api("watch",{key:item.key,add});
 announce(add?"Added to watchlist":"Removed from watchlist");currentView();await prices()
}
function select(item){
 active=item;live=series=null;expires=0;
 if(view==="overview")refresh(true);else navigate("overview",true)
}
function toggleNav(open){$("rail").classList.toggle("open",open);$("shade").hidden=!open}
listen("burger",()=>toggleNav(true));listen("shade",()=>toggleNav(false));
listen("instrumentPick",()=>find());listen("addStock",()=>find(true));listen("searchOpen",()=>find());listen("alertsBtn",openAlerts);
listen("pin",()=>pin(active,!config.watch.some(w=>w.key===active.key)));
listen("expand",()=>{$("hero").classList.toggle("expanded")});
listen("studies",()=>{
 pop("Chart indicators",[["fast","EMA 9 · Exponential moving average"],["slow","SMA 20 · Simple moving average"],["bands","Bollinger bands · 20 periods, 2σ"],["vwap","VWAP · Volume-weighted average price"],["rsi","RSI 14 · Relative strength sub-pane"]].map(([k,t])=>`<label class="sigrow">${t}<input type="checkbox" data-study="${k}" ${CIChart.state[k]?"checked":""}></label>`).join("")+'<p>Indicators recompute on the selected candle timeframe (1m, 2m, 5m, 15m or 1D). VWAP requires exchange volume.</p>');
});
$("popBody").onchange=e=>{if(e.target.dataset.study){CIChart.state[e.target.dataset.study]=e.target.checked;CIChart.draw();CIChart.notify()}};
document.addEventListener("keydown",e=>{
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&config){e.preventDefault();find()}
 if(e.key==="Escape"){toggleNav(false);$("hero").classList.remove("expanded")}
 if(config&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName||"")){
  const fkeys={F1:"overview",F2:"forecasts",F3:"watchlist",F4:"reports",F5:"headlines",F6:"lab10",F7:"lab11",F8:"lab12"};
  if(fkeys[e.key]){e.preventDefault();navigate(fkeys[e.key])}
 }
});
for(const d of document.querySelectorAll("dialog")){
 d.querySelector(".close").onclick=()=>d.close();
 d.onclose=()=>{ticket++;clearTimeout(debounce)};
}

function badge(){
 const direct=config.mode==="direct";
 $("dirTitle").textContent=direct?"Direction estimates":"Direction forecast";
 $("dirAction").textContent=direct?"Details":"View analysis";
 $("techTitle").textContent=direct?"Technical indicators":"Technical signals";
 $("socketStatus").hidden=!direct&&config.mode!=="fyers";
 $("query").placeholder=direct?"Ticker or command (SBIN, OV, FC, NEWS, HELP)":"Ticker, company or command (OV, FC, PAPER, HELP)";
 if(direct)$("socketStatus").textContent="NSE Direct · 1–3 min delay · Information only";
 if(config.mode==="fyers"){
   fyersMarket.start(config,[active.key,...config.watch.map(a=>a.key)],api,fyersStatus);
   fyersStatus()
 }else fyersMarket.stop();
 $("feedLabel").textContent=config.feed;
 $("feed").className="source"+(config.demo?"":config.market==="NORMAL_OPEN"?" real":" wait");
}
function fyersPanel(){
 return card("FYERS Standard · Live NSE",`<div class="fyBox">
 <p>Free API plan for FYERS account holders. Stream equities and indices, and load daily and minute history automatically. No paid data plan or Upstox needed.</p>
 ${config.mode==="fyers"?'<div class="flex"><button id="fySnap">Refresh watchlist snapshots</button><button id="fyRetry">Restart stream</button><button id="fyEnd">Disconnect and return to demo</button></div><p id="fyState"></p>':""}
 <details id="fyForm" ${config.mode==="fyers"?"":"open"}><summary>Sign in with your non-trading app</summary>
 <p>1. In the <a href="https://fyers.in/web/api-dashboard/user-apps" target="_blank" rel="noreferrer noopener">FYERS API Dashboard</a>, create a non-trading app with this redirect URL.</p>
 <code>https://trade.fyers.in/api-login/redirect-uri/index.html</code>
 <p>2. Enter your app ID and generate a private sign-in link.</p>
 <div class="flex"><input id="fyId" type="text" aria-label="FYERS app ID" maxlength="52" autocomplete="off" placeholder="App ID with suffix"><button id="fyStart" class="primary">Get login link</button></div>
 <div id="fyStep" hidden>
 <p>3. <a id="fyURL" target="_blank" rel="noreferrer noopener">Open FYERS sign-in ↗</a> and complete 2FA there. Copy the entire address you land on, then return here.</p>
 <input id="fyReturn" aria-label="FYERS return URL" autocomplete="off" type="password" placeholder="Paste complete return URL">
 <input id="fySecret" aria-label="FYERS app secret" autocomplete="off" type="password" placeholder="App secret">
 <button class="primary" id="fyConnect">Connect FYERS</button></div>
 <details><summary>Already have a daily access token?</summary>
 <p>Enter your app ID above and the token below.</p>
 <input type="password" id="fyToken" aria-label="FYERS access token" autocomplete="off" placeholder="Daily access token"><button id="fyDirect">Connect with token</button></details>
 <p class="tiny">Only enter your password and 2FA on FYERS. The local engine keeps the session in memory. Do not share your return URL, secret or token.</p>
 <div id="fyResult" role="status"></div></details></div>`)
}
function fyersButtons(){
 const result=$("fyResult"),step=$("fyStep"),id=$("fyId");
 const busy=v=>{for(const el of document.querySelectorAll(".fyBox button,[data-source]"))el.disabled=v};
 id.oninput=()=>{step.hidden=true;$("fyURL").removeAttribute("href")};
 listen("fyStart",async()=>{
   step.hidden=true;busy(true);
   try{const r=await api("fyers-start",{client:id.value.trim()});$("fyURL").href=r.link;step.hidden=false;result.textContent="This sign-in link is valid for 10 minutes."}
   catch(e){result.textContent=problem(e)}finally{busy(false)}
 });
 const login=async direct=>{
   const payload={client:id.value.trim(),journal:$("record").checked};
   if(direct)payload.token=$("fyToken").value;else{payload.secret=$("fySecret").value;payload.redirect=$("fyReturn").value}
   for(const name of ["fySecret","fyReturn","fyToken"])$(name).value="";
   busy(true);result.textContent="Verifying access to NSE quotes…";
   try{const next=await api("fyers-login",payload);if(config.generation!==next.generation)resetFeed(next)}
   catch(e){result.textContent=problem(e)+(direct?"":" Generate a new login link to retry.")}
   finally{busy(false)}
 };
 listen("fyDirect",()=>login(true));listen("fyConnect",()=>login(false));
 if($("fySnap"))listen("fySnap",async()=>{
   const button=$("fySnap");button.disabled=true;
   try{const r=await api("fyers-snapshot");await prices();announce(r.total+" FYERS snapshots received. A snapshot is not a live tick.")}
   finally{button.disabled=false}
 });
 if($("fyRetry"))listen("fyRetry",()=>{fyersMarket.stop();badge()});
 if($("fyEnd"))listen("fyEnd",()=>changeSource("demo"))
}
function connectionPage(){
 const selected=config.mode, current="Current source", use=(mode,label)=>`<button data-source="${mode}" class="${selected===mode?"":"primary"}">${selected===mode?"Reconnect":label}</button>`;
 $("detail").innerHTML=title("Connections","Manage price feeds and choose where paper research runs.")+
 `<div class="panel pad"><div class="flex"><span class="led"></span><b>${current} · ${esc(config.feed)}</b><span class="tiny">${config.demo?"Synthetic prices":esc((config.market||"Checking").replaceAll("_"," "))}</span></div><p id="sourceNote">${selected==="direct"?"Public NSE quotes · 1–3 min delay · No sign-in":config.demo?"Synthetic prices for trying out the software offline.":esc(quoteInfo||"Checking the data source…")}</p>
 <label><input type="checkbox" id="record" ${config.journal?"checked":""}> Save and score forecasts on this PC</label>
 <p class="tiny">Applies to forecast feeds only. NSE Direct and Demo never record forecasts. This saves prices in an unencrypted local SQLite journal. Only enable it if your provider permits storage.</p></div>
 <div class="two">
 ${card("NSE Direct · No account",`<p>View NSE equities, Nifty 50 and Bank Nifty directly from NSE. No broker, API key or payment. Quotes usually lag by 1–3 minutes. The chart uses completed daily candles.</p>
 <p>For personal learning only. Fixed momentum estimates use delayed quotes and completed closes. No training, recording or trading.</p>
 <div class="barActions">${use("direct","Connect to NSE")}<a class="smallLink" href="https://www.nseindia.in/nse-mcp" target="_blank" rel="noopener noreferrer">NSE data guide ↗</a></div>`)}
 ${fyersPanel()}
 ${card("NSE folder · No broker login",`<p>Configure your authorized data exporter to update feed.csv with completed minute prices and history.csv with previous sessions and daily closes.</p>
 <code>${esc(config.folder)}</code><div class="barActions"><button id="openFolder">Open folder</button>${use("folder","Connect folder")}</div>
 <details><summary>CSV layout</summary><p>Use symbol,interval,timestamp,close as the header. Use 1m for the end of a closed minute with a time zone, tick for an optional trade or 1d for a dated final close. Symbols include NIFTY50 and BANKNIFTY. Read docs/NSE.md for full requirements.</p><button id="template">Get CSV header</button></details>`)}
 ${card("NSE CM01 · Direct SFTP",`<p>Requires a licensed one-minute CM01 subscription, registered IP, trusted host fingerprint, and a configured OpenSSH key. Load historical CSV files separately.</p>
 <input type="text" id="userNse" autocomplete="off" placeholder="Assigned NSE username" aria-label="Assigned NSE username">
 <div class="barActions"><select id="hostNse" aria-label="NSE server"><option value="1">NSE server 1</option><option value="2">NSE server 2</option></select>${use("sftp","Connect SFTP")}</div>`)}
 ${card("Demo feed",`<p>Explore six sample instruments plus additional search results with a fictional session. Both indices and every stock use simulated prices in this mode.</p><div class="barActions">${use("demo","Use demo feed")}</div>`)}
 ${card("Upstox · Optional",`<p>Use a permitted read-only Analytics Token. Confirm in the local console. For the private quote and news desk, optionally list equity keys below.</p><input type="text" placeholder="NSE_EQ|… , NSE_EQ|…" id="keys" aria-label="Optional equity keys"><div class="barActions">${use("upstox","Start console login")}<span id="loginHint" class="tiny">${config.connecting?"Check the launcher window.":esc(config.message)}</span></div>`)}
 </div>`+
 card("Paper trading and strategy backend",`<p>${teamMode?"Shared PostgreSQL is selected. Start the backend and use the console token when asked.":"Using the local SQLite account. Your paper ledger runs on this PC without Docker."} To use the shared account, start Start-Backend.cmd with Docker Desktop. The integrated terminal checks the local service on port 8000 every six seconds while open.</p>
 <div class="flex"><button id="backendSwitch">Switch to ${teamMode?"local SQLite":"shared PostgreSQL"}</button>${btn("lab13","System monitoring")}${btn("lab14","Replay settings")}</div>`);
 fyersButtons();
 listen("openFolder",async()=>{const r=await api("open-folder");announce(r.folder)});
 listen("backendSwitch",()=>{sessionStorage.setItem("ci-team",teamMode?"no":"yes");sessionStorage.setItem("ci-start","lab10");location.reload()});
 listen("template",()=>{const a=document.createElement("a");a.href="data:text/csv;charset=utf-8,symbol%2Cinterval%2Ctimestamp%2Cclose%0D%0A";a.download="NSE-template.csv";a.click()});
 quotes();
}
async function changeSource(mode){
 const data={mode,journal:$("record").checked,username:$("userNse").value,server:Number($("hostNse").value),keys:$("keys").value};
 const buttons=document.querySelectorAll("[data-source]");buttons.forEach(b=>b.disabled=true);
 try{
  const next=await api("connect",data);
  if(next.connecting){$("loginHint").textContent="Finish login in the console window.";announce("Check your launcher for the hidden token prompt.");return}
  resetFeed(next);
 }finally{buttons.forEach(b=>b.disabled=false)}
}
function resetFeed(next){
 clearTimeout(debounce);ticket++;feedCheck++;config=next;desk=null;deskRev=0;deskSerial++;active=config.watch[0];listing=[];lastPrices.clear();live=series=null;epoch++;priceTick++;quoteInfo="";expires=until=0;badge();
 for(const dlg of document.querySelectorAll("dialog[open]"))dlg.close();
 navigate("overview",true);announce(config.feed+" selected")
}
function stories(rows){
 return (rows||[]).slice(0,40).map(r=>`<div class="item"><a href="${esc(/^https:\/\//.test(r.link)?r.link:"#")}" rel="noreferrer noopener" target="_blank">${esc(r.title)}</a><p class="tiny">${full(r.published)} ${r.key?" · "+esc(r.key)+" · Revision "+r.revision:""} ${r.facts?.amount_inr?" · Reported value ₹"+esc(r.facts.amount_inr):""}</p></div>`).join("")||"<p>No headlines loaded.</p>"
}
let sourceTab="daily",qFilter="";
function deskPage(){
 const d=desk.data,s=desk.status,notes=desk.incidents.map(i=>`<p>${esc(i[1])} · ${esc(i[2])}</p>`).join("");
 if(view==="headlines"){
  $("detail").innerHTML=title("News desk","Headlines stay separate from the direction model.",btn("reports","Market data"))+
  card("ET Markets · "+esc(s.rss),`<p>Optional RSS headlines refresh every five minutes. Opening an article takes you to its publisher.</p><button id="rssToggle" class="primary" ${s.rss==="PAUSED"?"disabled":""}>${desk.rss_enabled?"Pause":"Enable"} RSS</button>${stories(d.rss?.items)}`)+"<br>"+
  card("Company news",desk.provider?esc(s.company)+(d.company?.truncated?" · First five pages":"")+stories(d.company?.items):"<p>To enable company news, connect Upstox with permitted equity keys.</p>"+btn("connections","Connections"))+notes;
  listen("rssToggle",()=>deskRequest("rss"));return
 }
 if(view!=="reports")return;
 const archive=d.archive,stats=archive?.final;
 $("detail").innerHTML=title("Market data","Inspect a daily NSE report or reproduce the historical comparison.",btn("headlines","News desk"))+
 '<div class="two">'+card("NSE equity report",`<p>Choose one trading day in CM UDiFF or security-wise CSV format. Include EQ rows only. Files stay in memory.</p><label class="file">Import CSV or ZIP<input type="file" accept=".csv,.zip" id="dailyFile"></label>`)+
 card("Historical sample · "+esc(s.archive),`<p>Compare 20 equities using a fixed 2018–2021 basket. Load downloads about 19 MB from Kaggle or reuses the local cache.</p>
 <div class="flex"><button id="archiveLoad" ${desk.busy.includes("archive")?"disabled":""}>Load study</button><label class="file">Use ZIP<input type="file" accept=".zip" id="zipFile"></label></div>`)+'</div>'+
 card("Equities",`<div class="flex"><select aria-label="Price source" id="priceSource"><option value="daily">Imported file</option><option value="archive">Archive</option></select><input type="search" aria-label="Filter by symbol" placeholder="Filter symbol or company" id="filterRows" value="${esc(qFilter)}"></div><div id="bookTable"></div>`)+
 (stats?"<br>"+card("Historical comparison",`<p>${archive.bars} records through ${esc(archive.end)} · ${stats.days} evaluation days · ${stats.n} paired cases</p>${table(["Model","Log loss"],[["Daily classifier",fmt(stats.candidate.log_loss,4)],["Baseline",fmt(stats.control.log_loss,4)]])}<p>Lower loss is better. The basket has survivorship bias and cannot establish live accuracy.</p><details><summary>Study evidence</summary><p>Trial ${esc(archive.trial)}</p><p>Data ${esc(archive.manifest.dataset)}</p><p>Intervals ${esc(JSON.stringify(stats.intervals))}</p></details>`):"")+
 (desk.provider?"<br>"+card("Private quotes · "+esc(s.quotes),table(["Stock","Price","Bid","Ask","Time"],(d.quotes?.items||[]).map(r=>[esc(r.symbol),fmt(r.last),fmt(r.bid?.[0]),fmt(r.ask?.[0]),full(r.at)]))+
 `<p>${esc(s.minutes)} · Historical minute study</p><select id="minuteKey" aria-label="Study instrument">${desk.keys.map(k=>`<option>${esc(k)}</option>`).join("")}</select><button id="studyMinutes" ${desk.minutes_allowed&&!desk.busy.includes("minutes")?"":"disabled"}>Study recent minutes</button>${(d.minutes?.trials||[]).map(r=>`<p>${r.horizon} min · Model loss ${fmt(r.evaluation.candidate.log_loss,4)} · Baseline ${fmt(r.evaluation.control.log_loss,4)}</p>`).join("")}`):"")+
 "<br>"+card("Storage and diagnostics",notes+'<p>Clearing the private desk removes its cached archive, imports and headlines. It stops desk feeds until restart. Your original files, paper account and forecast journal are separate.</p><button class="danger" id="purgeDesk">Clear private desk</button>');
 $("priceSource").value=sourceTab;
 $("priceSource").onchange=e=>{sourceTab=e.target.value;equities()};
 $("filterRows").oninput=e=>{qFilter=e.target.value;equities()};equities();
 for(const [id,action] of [["dailyFile","daily"],["zipFile","archive"]])$(id).onchange=e=>{const f=e.target.files[0];if(f)deskRequest(action,f)};
 listen("archiveLoad",()=>deskRequest("archive"));
 if($("studyMinutes"))listen("studyMinutes",()=>deskRequest("minutes",$("minuteKey").value));
 listen("purgeDesk",()=>{if(confirm("Clear imports and archive and stop the private feeds?"))return deskRequest("purge")})
}
function equities(){
 const report=desk.data[sourceTab],rows=report?.securities||report?.profile||[];
 const matches=rows.filter(r=>(r.symbol+" "+r.name).toUpperCase().includes(qFilter.toUpperCase()));
 $("bookTable").innerHTML=rows.length?`<p>${matches.length} securities · ${esc(report.day||report.end)} · First 150 matches</p>`+
 table(["Symbol","Close","Open to close","Volume","Inspect"],matches.slice(0,150).map(r=>[esc(r.symbol),fmt(r.close),`<span class="${color(r.move)}">${signed(r.move*100)}%</span>`,fmt(r.volume,0),`<button class="link" data-lookup="${esc(r.symbol)}">Search feed</button>`])):"<p>Import a report or load the historical sample above.</p>"
}
async function deskRequest(op="state",body=null){
 if(deskBusy&&op==="state")return;
 const id=++deskSerial;
 if(op!=="state"){deskBusy=true;announce("Processing request…")}
 try{
  const d=await api(op,body,true);
  if(id!==deskSerial)return;
  const changed=d.revision!==deskRev;
  desk=d;deskRev=d.revision;
  if(op!=="state"){announce("Private desk updated");if(["archive","daily"].includes(op)){sourceTab=op;qFilter=""}}
  if(changed||op!=="state"||!$("detail").children.length)deskPage()
 }catch(e){announce(problem(e));if(op==="state"){desk=null;$("detail").textContent="Desk unavailable. Retrying…"}}
 finally{if(op!=="state")deskBusy=false}
}

function script(path){
 return new Promise((resolve,reject)=>{const js=document.createElement("script");js.src=path;js.onload=resolve;js.onerror=()=>reject(Error("Failed to load "+path));document.head.append(js)})
}
function navState(){
 $("crumb").textContent=titles[view]||"Research";
 document.querySelectorAll(".rail [data-view]").forEach(b=>{
  if(b.dataset.view===view)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current")
 });
}
window.CI={
 local:(path,options={})=>post(path.slice(1),options.body||"{}",options.signal),
 team:(path,options)=>post("team",JSON.stringify({method:options.method||"GET",path,authorization:options.headers.Authorization,id:options.headers["Idempotency-Key"],body:options.body?JSON.parse(options.body):undefined}),options.signal),
 away:()=>$("workbench").hidden,
 sync(n){
   this.page=n;
   if(!this.away()){view="lab"+n;navState();requestAnimationFrame(()=>{
     const all=$("allViews"), group=i=>i<7?1:i<10?2:i<13?3:4;
     const items=[...$("nav").querySelectorAll("button")];
     if(all.options.length===1){
       items.forEach((b,i)=>{all.add(new Option(b.textContent.slice(2),i));titles["lab"+i]??=b.textContent.slice(2)});
       all.onchange=()=>{if(all.selectedIndex>0)navigate("lab"+all.value)};
     }
     all.selectedIndex=0;all.hidden=false;
     items.forEach((b,i)=>b.hidden=group(i)!==group(n));
     navState();
     const b=$("nav").querySelector("[aria-current]");if(b&&b.offsetLeft+b.offsetWidth>$("nav").offsetLeft+$("nav").clientWidth)$("nav").scrollLeft=b.offsetLeft-$("nav").offsetLeft;else $("nav").scrollLeft=0
   })}
 }
};
async function navigate(next,clear=false){
 if(!config)return;
 toggleNav(false);view=next;navState();
 const lab=view.startsWith("lab");
 $("workbench").hidden=!lab;$("marketPage").hidden=view!=="overview";$("detail").hidden=lab||view==="overview";
 $("detail").replaceChildren();
 $("disclaimer").textContent=lab?(teamMode?"Shared PostgreSQL":"Local SQLite")+" · Synthetic replay · Virtual INR only":config.feed+" · Research only · Live orders disabled";
 window.scrollTo(0,0);
 if(!lab)CI.showLab?.(null);
 if(lab){
   CI.page=Number(view.slice(3));
   if(!loaded){
     try{
       await script("/performance.js");
       if(teamMode){$("allViews").hidden=true;await script("/shared.js")}
       await script("/app.js");
       loaded=true;
     }catch(err){
       announce(problem(err));
       $("content").innerHTML='<article>Could not load simulation scripts. Select Paper trading again to retry.</article>';
       return;
     }
   }else CI.showLab?.(CI.page);
 }else if(marketViews.includes(view)){
   if(next==="watchlist"){
    $("detail").innerHTML=title("Watchlist",config.feed+" · Pinned indices and up to ten saved equities.",'<button id="plusWatch" class="primary">Add instrument</button>')+'<section class="panel" id="manageList"></section>';
    listen("plusWatch",()=>find(true))
   }
   if(!clear)currentView();refresh(clear)
 }else if(next==="connections")connectionPage();
 else if(["reports","headlines"].includes(view)){if(desk)deskPage();deskRequest()}
}
document.addEventListener("click",async e=>{
 const b=e.target.closest("button");if(!b||b.disabled)return;
 const d=b.dataset;
 try{
   if(d.view){$("modal").close();await navigate(d.view)}
   else if(d.pick!=null)select(config.watch[Number(d.pick)]);
   else if(d.remove!=null)await pin(config.watch[Number(d.remove)],false);
   else if(d.delAlert!=null){alerts.splice(Number(d.delAlert),1);savePrefs({alerts});openAlerts()}
   else if(d.outlook!=null&&config.mode==="direct"){
     const r=series?.outlook?.[Number(d.outlook)];
     if(r&&(!r.signal||Date.parse(r.expires)>Date.now()))pop(horizon(r)+" estimate",directDetail(r));else expireDirect()
   }
   else if(d.row!=null&&series?.rows?.length){const r=series.rows[Number(d.row)];pop(horizon(r)+" forecast",detailRow(r))}
   else if(d.source)await changeSource(d.source);
   else if(d.lookup){find();$("query").value=d.lookup;lookup()}
   else if(d.found!=null){const r=found[Number(d.found)];$("finder").close();if(pinMode&&!config.watch.some(w=>w.key===r.key))await pin(r,true);else select(r)}
 }catch(e){announce(problem(e))}
});
async function heartbeat(){
 const id=++feedCheck;
 try{
   const next=await api("setup");
   if(id!==feedCheck)return;
   connected(true);
   if(!config||config.generation!==next.generation){
     if(config)resetFeed(next);
     else{
       config=next;active=config.watch[0];badge();
       if(!prefsLoaded){
         prefsLoaded=true;
         api("get-prefs").then(p=>{if(p.chart)CIChart.applyPrefs(p.chart);if(Array.isArray(p.alerts))alerts=p.alerts;if(series)CIChart.set(series)}).catch(()=>{});
       }
       const start=sessionStorage.getItem("ci-start");sessionStorage.removeItem("ci-start");
       navigate(start||"overview")
     }
   }else{
     if(JSON.stringify(config.watch)!==JSON.stringify(next.watch)){config=next;prices()}
     config=next;badge();if($("loginHint"))$("loginHint").textContent=next.connecting?"Finish login in the console window.":next.message;
   }
 }catch(e){
   if(id!==feedCheck)return;
   epoch++;priceTick++;refreshing=false;$("reload").classList.remove("spin");$("modal").close();
   fyersMarket.stop();connected(false,problem(e));series=live=null;listing=[];expires=0;
   if(config)currentView()
 }
}
listen("reload",async()=>{await heartbeat();if(marketViews.includes(view))refresh();else if(view==="connections")connectionPage();else if(view.startsWith("lab"))teamMode?window.shared?.refresh():CI.showLab?.(CI.page);else deskRequest()});
setInterval(()=>{
 if(document.hidden)return;
 if(live&&until<=performance.now()){live=null;showQuote()}
 if(config?.mode==="direct"&&marketViews.includes(view)){
   expireDirect();
   let changed=false;
   for(const q of [...listing,series?.quote]){
     if(q?.status==="Delayed"&&Date.now()-Date.parse(q.asof)>300000){q.status="Stale";changed=true}
   }
   if(changed){showQuote();watch()}
 }
 if(expires&&expires<=performance.now()&&!config.demo){
   expires=0;series=null;listing=[];live=null;$("modal").close();currentView();refresh()
 }
 if(config&&!config.demo&&$("offline").hidden)quotes()
},1000);
setInterval(()=>{if(!document.hidden&&config&&!config.demo&&config.mode!=="direct"&&marketViews.includes(view))refresh()},15000);
let wasRegular=false;
setInterval(()=>{
 if(document.hidden||config?.mode!=="direct"||!["overview","forecasts","watchlist"].includes(view))return;
 const regular=config.market==="DELAYED_QUOTES";
 if(regular||wasRegular)refresh();
 wasRegular=regular;
},55000);
setInterval(()=>{if(!document.hidden&&["headlines","reports"].includes(view))deskRequest()},4000);
setInterval(()=>{if(!document.hidden)heartbeat()},5000);
document.addEventListener("visibilitychange",()=>{
 if(document.hidden){$("modal").close();if(!config?.demo){live=null;series=null;listing=[];expires=0;if(config)currentView()}}
 else {heartbeat();if(marketViews.includes(view))refresh();else if(["reports","headlines"].includes(view))deskRequest()}
});
heartbeat();
})();
