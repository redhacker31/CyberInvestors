"use strict";
if(location.hash==="#private"){
  const back=document.createElement("button");back.textContent="Back to market desk";back.onclick=()=>{if(history.length>1)history.back();else window.close()};document.querySelector("aside").append(back)
}
const replayFetch=(path,options)=>window.CI?window.CI.local(path,options):window.fetch(path,options);
const sharedMode=Boolean(window.shared);
const names=["Command centre","Market scanner","Stock analysis","AI intelligence","News terminal","Event intelligence","Sector heatmap","Strategy laboratory","Backtesting","Model laboratory","Paper trading","Portfolio analytics","Risk centre","System monitoring","Settings"];
const groups={0:"Market",3:"Intelligence",7:"Research",10:"Paper account",13:"Operations"};
const el=id=>document.getElementById(id);
const pct=n=>(n*100).toFixed(2)+"%";
const bp=n=>(n*10000).toFixed(2)+" bp";
const money=n=>"₹"+(n/100).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
const time=t=>new Date(t).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour12:false});
const date=t=>new Date(t).toLocaleDateString("en-GB",{day:"numeric",month:"short",year:"numeric",timeZone:"Asia/Kolkata"});
const signed=(n,fn=pct)=>`<span class="${n>=0?'pos':'neg'}">${n>0?'+':''}${fn(n)}</span>`;
const escapeText=s=>String(s??"").replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'","&#39;");
// Keep raw data unmutated so JSON/CSV exports are never corrupted and strings are never double-escaped.
// Always escape strings at HTML render time with escapeText().
function displayJSON(value){return value}
const title=k=>(k.startsWith('event')?'Market + news':'Market only')+' · '+k.replace(/\D/g,'')+' min';
const select=(id,items,selected,caption,format=v=>v)=>`<label>${escapeText(caption)} <select id="${escapeText(id)}">${items.map(v=>`<option value="${escapeText(v)}" ${v==selected?'selected':''}>${escapeText(format(v))}</option>`).join('')}</select></label>`;
const button=(text,action,cls="")=>`<button class="${escapeText(cls)}" data-action="${escapeText(action)}">${escapeText(text)}</button>`;
const card=(name,text)=>`<article><h2>${name}</h2>${text}</article>`;
const cards=items=>`<div class="cards">${items.map(([name,value,more])=>`<div class="metric"><span class="eyebrow">${name}</span><strong>${value}</strong><small>${more}</small></div>`).join("")}</div>`;
const table=(columns,rows)=>`<div class="scroll" tabindex="0"><table><thead><tr>${columns.map(c=>`<th scope="col">${c}</th>`).join("")}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(v=>`<td>${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const split=(left,right)=>`<div class="split">${left}${right}</div>`;
const jumps=(i,label)=>button(label,"view"+i,"link");
let D,A,times,at,quotes,active,feed,events,model,report,bt;
let page=window.CI?.page??0,symbol="SIM.A",key="event15",cost=9,timer=null,busy=false,sort="move",filter="All";
const costs=[1,3,9,18];
const method=()=>select("model",Object.keys(D.runs),key,"Study",title);
const costPick=()=>select("cost",costs,cost,"Round trip",v=>v+" bp");
const choose=()=>select("instrument",D.symbols,symbol,"Stock");
const pick=(s)=>button(s,'stock'+s,'link');
const current=(s)=>A.stale?null:D.frames[at]?.[s]?.[active];
const candles=(s)=>times.slice(0,A.index+1).filter(t=>t.slice(0,10)===at.slice(0,10)).map(t=>[t,...D.candles[t][s]]);
const move=(s)=>quotes[s][3]/candles(s)[0][1]-1;
const decision=r=>!r?'UNAVAILABLE':r.gross>cost/10000?'POSITIVE EDGE':'WATCH';
function chart(s){
  const rows=candles(s), W=680, H=242, x=600/rows.length;
  const low=Math.min(...rows.map(r=>r[3]))-2, high=Math.max(...rows.map(r=>r[2]))+2;
  const y=p=>12+(high-p)/(high-low)*172;
  const grid=[0,.25,.5,.75,1].map(q=>`<path d="M0 ${12+q*172}H600" stroke="#25394a"/><text x="608" y="${17+q*172}" fill="#9db3c8" font-size="12">${((high-q*(high-low))/100).toFixed(2)}</text>`).join("");
  const volume=Math.max(...rows.map(r=>r[5]));
  const series=rows.map(([t,o,h,l,c,v],i)=>{
    const colour=c>=o?"#5ee5c2":"#ff92a1",w=Math.min(14,x*.65);
    return `<g transform="translate(${(i+.5)*x},0)" fill="${colour}"><title>${time(t)} O ${money(o)} H ${money(h)} L ${money(l)} C ${money(c)}</title><path d="M0 ${y(h)} V${y(l)}" stroke="${colour}"/><rect x="${-w/2}" y="${y(Math.max(c,o))}" width="${w}" height="${Math.max(1,Math.abs(y(c)-y(o)))}"/><rect x="${-w/2}" y="${220-v/volume*26}" width="${w}" height="${v/volume*26}" opacity=".45"/></g>`;
  }).join('');
  return `<svg class="chart" role="img" aria-label="${s} minute candles and volume, last price ${money(rows.at(-1)[4])}" viewBox="0 0 ${W} ${H}">${grid}${series}<g fill="#a2b6c8" font-size="12"><text y="240">${time(rows[0][0])}</text><text x="528" y="240">${time(at)} IST</text></g></svg>`;
}
function breakdown(s){
  const r=current(s);
  if(!r)return '<p>Forecast unavailable. A fresh feed, 16 observed bars and a same-session target are required.</p>';
  const labels=["Rise","Flat","Fall"];
  const horizon=Number(active.replace(/\D/g,""));
  return `<p>${title(active)} · target ${time(new Date(Date.parse(at)+horizon*60000))} IST · ${horizon*60-5} seconds remaining at issue</p><div class="prob">${r.p.map(p=>`<i style="width:${p*100}%"></i>`).join("")}</div><div class="row">${r.p.map((p,i)=>`<span>${labels[i]} <b>${pct(p)}</b></span>`).join("")}</div>
    ${table(["Estimate","Return"],[["Expected gross",signed(r.gross,bp)],["Assumed cost",cost+" bp"],["Expected net",signed(r.gross-cost/10000,bp)],["80% interval",bp(r.quantiles[0])+" to "+bp(r.quantiles[2])]])}
    <div class="row"><b class="label">${decision(r)}</b>${jumps(3,"Explain estimate →")}</div>`;
}
function scan(){
  let list=[...D.symbols].sort((a,b)=>sort==="move"?move(b)-move(a):sort==="volume"?quotes[b][4]-quotes[a][4]:a.localeCompare(b));
  return table(["Stock","Sector","Close","Session","Volume","Rise","Net","Study"],list.map(s=>{
    const r=current(s);
    return [pick(s),escapeText(D.sectors[s]),money(quotes[s][3]),signed(move(s)),quotes[s][4].toLocaleString("en-IN"),r?pct(r.p[0]):"—",r?signed(r.gross-cost/10000,bp):"—",decision(r)];
  }));
}
function scannerContext(){
  if(sharedMode || A.stale) return "";
  const c=D.scanner[at], r=A.news?c.event:c.market;
  const format=n=>n==null?"—":signed(n);
  return card("Five-minute context · "+time(at)+" IST",
    cards([["Market regime",r.label.replaceAll("_"," "),"General model retained"],
      ["Coverage",r.matched+" / "+r.total,"Six consecutive closes"],
      ["Breadth",c.breadth==null?"—":pct(c.breadth),"Positive five-minute returns"],
      ["Volatility",r.volatility==null?"—":bp(r.volatility),"Equal-weight basket"]])+
    table(["Stock","Sector peers","Relative return"],D.symbols.map(s=>[s,...(c.rows[s]||[null,null]).map(format)]))+
    "<p>Each stock is excluded from its peer group. Relative volume needs 20 prior sessions. A material event means a known contract worth at least 3% of synthetic annual revenue per year.</p>");
}
function market(){
  const up=D.symbols.filter(s=>move(s)>0).length;
  const ch=card(symbol+" &nbsp; "+money(quotes[symbol][3])+" &nbsp; "+signed(move(symbol)),chart(symbol)+`<div class="row"><small>1 min · volume below · INR</small>${jumps(2,"Inspect candles →")}</div>`);
  const score=card("Probability & costs",breakdown(symbol));
  if(page===1)return card("Rank the five synthetic stocks",select("sort",["move","volume","symbol"],sort,"Sort by")+scan())+scannerContext();
  if(page===2)return split(ch,score)+card("Recorded minute bars",table(["End · IST","Open","High","Low","Close","Volume"],candles(symbol).reverse().map(([t,o,h,l,c,v])=>[time(t),money(o),money(h),money(l),money(c),v])));
  if(page===3){
    const r=current(symbol);
    if(!r)return score;
    const fields=["Intercept","Five-minute return","Realized volatility","VWAP gap","Contract scale","Outlook","Event present"];
    const show=r.background_id&&r.explanation_method==="ridge-standardized-v1"&&Array.isArray(r.components);
    const attribution=show?table(["Ridge feature","Contribution"],r.components.map((v,i)=>[fields[i],signed(v,bp)]))+
      `<p>Contributions sum to the gross estimate. Training reference · ${escapeText(r.background_id.slice(0,12))}</p>`:
      "<p>Contributions unavailable. The training reference or explanation is missing.</p>";
    return split(score,card("Mean return contributions",attribution))+
      card("Evidence at cutoff",`<p>${time(r.cutoff)} IST · Neutral band ±${bp(r.band)} · ${r.event_version?"News available at "+time(r.event_version):"No event features used"}</p>
      <p>Model · ${escapeText(D.runs[active].model_hash.slice(0,12))}. The logistic model uses temperature scaling on a separate synthetic session. The interval uses empirical residuals. The price model can show a positive edge even when account limits block entry.</p>${jumps(5,"Inspect event history →")}`);
  }
  if(page===6)return cards([...new Set(Object.values(D.sectors))].map(sector=>{
    const members=D.symbols.filter(s=>D.sectors[s]===sector);
    const avg=members.reduce((sum,s)=>sum+move(s),0)/members.length;
    return [sector,signed(avg),members.join(" · ")];
  }))+card("Equal-weight session returns",'<p>Sector returns are the mean change since the session open. All five synthetic names are present.</p>'+scan());
  return cards([["Advancing",up+" / 5","Since session open"],["Disclosures",new Set(events.map(e=>e.id)).size,"Independent clusters"],["Virtual equity",money(A.equity),A.status],["Cost assumption",cost+" bp","Per round trip"]])+split(ch,score)+card("Market watch",scan());
}
function news(){
 if(!A.news)return card("News feed offline","<p>The market-only model is active. Restore the news feed in System monitoring.</p>"+jumps(13,"Open monitoring →"));
 if(page===4){
    const filtered=events.filter(e=>filter==="All"||e.symbol===filter);
    return card("Available disclosures",select("filter",["All",...D.symbols],filter,"Issuer")+
     (filtered.length?table(["Available · IST","Issuer","Headline","Relation"],filtered.map(e=>[time(e.available),button(e.symbol,"event"+e.symbol,"link"),escapeText(e.title),escapeText(e.relation)])):"<p>No eligible story yet.</p>"));
  }
  const rows=events.filter(e=>e.symbol===symbol),latest=rows.find(e=>e.relation!=="Duplicate");
  if(!latest)return card(symbol,"<p>No disclosure available at this cutoff.</p>");
  return card(escapeText(latest.title),`<p>${escapeText(symbol)} · ${escapeText(latest.relation)} · Synthetic issuer disclosure</p>
  <p>${latest.annual_scale!=null?"Simple annual scale "+pct(latest.annual_scale)+" using ₹25,000 crore annual sales. This assumes equal delivery over "+escapeText(latest.years)+" years.":"Directional language only. Surprise is unknown."}</p><p>Unknown · ${escapeText(latest.unknown)}</p>`)+
  (latest.analogue?.support?card("Mature synthetic analogues",`<p>${latest.analogue.support} prior clusters · Mean 15 min move ${pct(latest.analogue.mean)} · Standard deviation ${latest.analogue.dispersion===null?"Unavailable":pct(latest.analogue.dispersion)}</p><p>Ranked by event type, issuer and annual scale before comparing returns. Descriptive only.</p>`):"")+
  card("Source versions",table(["Published","Received","Available","Version","Claim"],rows.map(e=>[time(e.published),time(e.received),time(e.available),escapeText(e.relation),escapeText(e.title)]))+
  '<p>Duplicate stories never count twice. Corrections apply only after their availability time.</p>');
}

function fills(account){
 return account.fills.length?table(["Date · IST","Stock","Side","Qty","Price","Friction","Cash change"],[...account.fills].reverse().map(f=>[date(f.at)+" "+time(f.at),escapeText(f.symbol),escapeText(f.side),f.qty,money(f.price),money(f.fee),signed(f.delta,money)])):"<p>No simulated fills. A zero-trade result is valid when costs exceed the expected move.</p>";
}
function depthStudy(){
 const q=D.quote_study;
 return card("Synthetic quote replay", `<p>Two orders share a single ask at ₹100.10. A 250 ms delay rules out the first quote. The next quote shows 50 shares, of which 10% are available to the simulation. A repeated quote adds no liquidity.</p>`+
   table(["Order","Quote","Requested","Filled","Cancelled","Fee","Cash change"],q.events.map(e=>[e.id,e.book,e.requested,e.filled,e.cancelled,money(e.fee),signed(e.delta,money)]))+
   `<p>Cash used including a 10 bp fee per fill · ${money(10000000-q.totals.cash)}. This separate example leaves your virtual account unchanged.</p>`);
}
function research(){
 const compare=table(["Model","Log loss","Brier","Accuracy","80% coverage"],Object.entries(D.runs).map(([k,r])=>[title(k),r.logistic.log_loss.toFixed(4),r.logistic.brier.toFixed(4),pct(r.logistic.accuracy),pct(r.logistic.coverage_80)]));
 if(page===9)return card("Paired validation",compare+"<p>Lower log loss and Brier scores indicate better probability estimates. These synthetic sessions do not qualify a model for promotion.</p>")+
 card(title(key),`<p>${report.train_count} training examples · Calibration ${report.calibration_session} · ${report.validation_count} validation examples · ${report.model.epochs} iterations</p><p>Model fingerprint &nbsp; ${report.model_hash}</p>`+
 table(["Feature","Train mean","Train scale","Ridge weight"],report.model.features.map((f,i)=>[escapeText(f),report.model.mean[i].toFixed(5),report.model.scale[i].toFixed(5),report.model.mean_coefficients[i+1].toFixed(6)])));
 if(page===7)return card("Configure a replay",`<p>${title(key)} · ${cost} bp per round trip. Change the selectors above to compare configurations. These selections do not change your running paper account.</p>
 <p>Enter only when the estimated return exceeds costs. Buy at the next one-minute close and exit at the original target close. Cap by position, sector, volume, volatility and cash. The volume cap is a proxy for liquidity.</p>
 <p>Training · ${report.train_sessions.join(" / ")}<br>Validation · ${report.validation_sessions.join(" / ")}</p>${button("Review backtest","view8","primary")}`)+
 card("Friction sensitivity",table(["Cost","Fills","Total fees and friction","Change"],costs.map(c=>{const b=D.tests[key][c];return [c+" bp",b.fills.length,money(b.fees),signed(b.equity-10000000,money)]})));
 const dd=performancePanel.summarize(bt,times).worst;
 return cards([["Net change",signed(bt.equity-10000000,money),"Both validation days"],["Fills",bt.fills.length,"Buys and sells"],["Friction",money(bt.fees),cost+" bp round trip"],["Max drawdown",pct(dd),"Marked every minute"]])+
 card("Full-session replay",`<p>${title(key)} · Uses the full two-day validation window, independently of the paper clock. To inspect sample fills, try the 1 bp scenario. This is a synthetic cost assumption.</p>${button("Export result","export")}`)+performancePanel.renderCard(bt,true)+card("Simulated fills",fills(bt))+depthStudy();
}
function paper(){
 const equity=A.stale?"—":money(A.equity);
 const stats=cards([["Virtual equity",equity,"Marked at close"],["Available cash",money(A.cash),"No leverage"],["Open names",Object.keys(A.holdings).length+" / 5","Long only"],["Friction",money(A.fees),"Actual simulated fills"]]);
 const positions=card("Open positions",Object.keys(A.holdings).length?table(["Name","Shares","Entry","Mark","Gross change","Exit · IST"],Object.entries(A.holdings).map(([n,p])=>[escapeText(n),p.qty,money(p.entry),A.stale?"—":money(quotes[n][3]),A.stale?"—":signed((quotes[n][3]-p.entry)*p.qty,money),time(times[p.exit])])):"<p>No holdings at this replay time.</p>");
 if(page===11)return stats+performancePanel.renderCard(A,false)+positions+card("Account history",fills(A)+button("Export ledger","ledger"));
 if(page===12)return stats+card("Risk limits",table(["Limit","Value","Threshold"],[
 ["Gross exposure",A.stale?"—":pct(1-A.cash/A.equity),"20%"],["Session loss",A.stale?"—":pct(Math.max(0,1-A.equity/A.opening)),"1%"],["Weekly loss",A.stale?"—":pct(Math.max(0,1-A.equity/10000000)),"2%"],["Drawdown",A.stale?"—":pct(1-A.equity/A.peak),"3%"],["Individual holding","At entry","5%"],["Sector","At entry","10%"]]))+
 card("Account stress",`<p>Estimated loss for a uniform 3% price decline before exit friction &nbsp; <b>${A.stale?"Unknown":money(Math.floor(((A.equity-A.cash)*3+50)/100))}</b>.</p>Paper replay uses a 1% minute-volume cap. The bar replay has no historical correlations or quote depth.`)+
 card("Sizing example · synthetic quotes",`<p>At ₹1,000 per share and ₹1 lakh of equity, the 5% stock cap allows ${D.quote_study.sizing.base} shares. With correlation above 0.80 to a holding, the cap falls to ${D.quote_study.sizing.correlated}. With fewer than 60 aligned daily returns it falls to ${D.quote_study.sizing.missing}. These example limits apply only to the separate quote study.</p>`);
 return stats+card("Replay controls",`<p>${A.status} · ${title(A.key)} · ${A.cost} bp · Step ${A.index+1} of ${times.length}</p>
 <div class="row">${A.status==="PAUSED"&&A.index<times.length-1?button("Start","START","primary"):""}
 ${A.status==="KILLED"?button("Resume after review","RESUME","primary"):""}
 ${A.status==="RUNNING"?button("Next minute","STEP")+button(timer?"Stop autoplay":"Autoplay","auto")+button("Pause","PAUSE"):""}
 ${A.status!=="KILLED"?button("Kill","KILL","danger"):""}
 ${A.status!=="RUNNING"&&!A.stale&&Object.keys(A.holdings).length?button("Close all at next replay price","LIQUIDATE","danger"):""}
 ${(A.status==="PAUSED"||(A.status==="KILLED"&&!A.stale&&(A.equity*100<=A.opening*99||A.equity*100<=980000000||A.equity*100<=A.peak*97)))&&!Object.keys(A.holdings).length?button("New replay","RESET"):""}</div>
 <p>Start unlocks the clock. Each step processes one minute. Kill stops the simulation and preserves positions. Pause to close all paper holdings at the next price, or wait for scheduled exits. ${sharedMode?"An owner must authorize recovery.":"This laptop mode assumes one local owner."}</p>`)+
 (A.status==="PAUSED"&&!A.fills.length?card("Apply a strategy",`<p>${title(key)} · ${cost} bp. The default 9 bp scenario has no trades. Choose 1 bp above to exercise the simulated ledger.</p>${button("Apply to account","CONFIG")}`):"")+positions+card("Fill journal",fills(A));
}
function system(){
 if(page===13)return card("Replay diagnostics",`<p>${D.validated_feed.accepted.toLocaleString("en-IN")} minute bars verified across ${D.validated_feed.instruments} stocks and ${D.validated_feed.sessions} sessions.</p><p>Price feed · ${A.stale?"Stale simulations block entry":"Synthetic replay ready"} &nbsp; / &nbsp; News · ${A.news?"Synthetic feed":"Market fallback"}</p>
 ${button(A.stale?"Restore prices":"Simulate stale feed","STALE")} ${button(A.news?"Disconnect news":"Restore news","NEWS")}<p>These switches affect the replay only. A stale feed pauses the account until a manual restart.</p>`)+
 card("Completed study monitoring",table(["Model","Matured","Coverage","Feature drift","Recent log loss","Outcome alerts"],
 Object.entries(D.runs).map(([k,r])=>[title(k),r.monitor.matured,pct(r.monitor.coverage),escapeText(r.drift.status.replaceAll("_"," ").toLowerCase()),r.monitor.log_loss?.toFixed(4)??"Unavailable",escapeText(r.monitor.alerts.join(", ")||"None")]))+
 `<p>Historical synthetic study, independent of the paper clock. Latest 60 matured outcomes per model, ending ${date(D.runs[key].monitor.end)} at ${time(D.runs[key].monitor.end)} IST. Review starts above 1.5 log loss or a one standard deviation feature shift. Alerts never replace a model.</p>`)+
 card("Recent control events",A.messages.length?table(["Version","Time · IST","Action","State"],[...A.messages].reverse().map(m=>[m.version,time(m.at),escapeText(m.action),escapeText(m.status)])):"<p>No control changes yet.</p>");
 return card("Local configuration",`<p>Offline · Asia/Kolkata · INR · No real order routing</p>
 <p>View settings &nbsp; ${title(key)} / ${cost} bp. Change the study controls on Strategy laboratory. Apply them separately to a paused account before its first fill.</p>
 <p>Data checksum &nbsp; ${D.input_hash}</p><p>Event checksum &nbsp; ${D.event_hash}</p>${jumps(7,"Strategy laboratory →")}`)+(sharedMode?"":card("Storage","<p>The launcher stores this virtual account in a local SQLite file. See START-HERE.txt for its location. Restarting the terminal pauses a running account. The kill state survives restart. Do not open more than one server for this folder.</p>"+button("Export account","ledger")));
}
function render(){
 if(window.CI)window.CI.sync(page,A);
 at=times[A.index];quotes=D.candles[at];active=A.news?key:key.replace("event","market");report=D.runs[key];bt=D.tests[key][cost];
 events=A.news?D.events.filter(e=>e.available.slice(0,10)===at.slice(0,10)&&Date.parse(e.available)<=Date.parse(at)+3000).reverse():[];
 el("clock").textContent=date(at)+" · "+time(at)+" IST";
 el("actions").innerHTML=button(A.status+" · Paper","view10")+(A.status==="RUNNING"?button("Step +1","STEP")+button("Kill","KILL","danger"):"");
 el("notice").textContent=[A.stale?"STALE · Current market data hidden. Restore prices under System monitoring.":"",!A.news?"News disconnected · market fallback for replay.":"",A.status==="KILLED"?"KILLED · Positions retained. Review Paper trading.":""].filter(Boolean).join(" ");
 const selectors=[0,1,2,3,7,8,9,10].includes(page)?method()+costPick():"";
 let panel;
 if(A.stale&&[0,1,2,3,6].includes(page))panel=card("Market data unavailable","<p>No current probabilities are shown while the price feed is stale.</p>"+jumps(13,"Review system status →"));
 else if(page===4||page===5)panel=news();
 else if(page<=6)panel=market();
 else if(page<=9)panel=research();
 else if(page<=12)panel=paper();
 else panel=system();
 el("content").innerHTML=`<div class="title"><h1>${names[page]}</h1><div>${[0,2,3,5].includes(page)?choose():""}${selectors}</div></div>`+panel;
 performancePanel.bind();
 if(sharedMode)window.shared.decorate();
 if(busy)setBusy(true);
 document.querySelectorAll('#nav button').forEach((b,i)=>{if(i===page)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
}
function stop(){clearInterval(timer);timer=null}
function setBusy(value){
 busy=value;
 // A stream refresh can replace the controls while a previous action is pending.
 (document.getElementById("workbench")||document.body).setAttribute("aria-busy",String(value));
 for(const control of (document.getElementById("workbench")||document).querySelectorAll("button[data-action],select"))control.disabled=value;
}
let checking=false,interrupted=false;
const localLaunch=document.querySelector('meta[name=launch]')?.content;
function connectionLost(message){
  stop();
  interrupted=true;
  el("actions").replaceChildren();
  el("clock").textContent="Disconnected";
  el("notice").textContent=message;
  el("content").innerHTML=card("Paper account unavailable",
    "<p>Autoplay has stopped. The terminal will check again automatically. Reopen the launcher if you closed its console.</p>"+
    button("Retry connection","retry","primary"));
}
async function syncAccount(){
  if(sharedMode||checking||!A||busy||window.CI?.away())return;
  checking=true;
  const version=A.version;
  try{
    const r=await replayFetch("/account",{cache:"no-store",signal:AbortSignal.timeout(4000)});
    if(busy||A.version!==version)return;
    if(!r.ok)throw Error();
    if(r.headers.get("X-Launch")!==localLaunch){
       connectionLost("Server restarted. Reload this tab from the current console address.");return;
    }
    const next=displayJSON(await r.json());
    if(busy||A.version!==version)return;
    if(!Number.isSafeInteger(next.version)||next.version<version)throw Error();
    if(next.version!==version||interrupted){
      stop();
      const changed=next.version!==version;
      A=next;interrupted=false;render();
      el("notice").textContent=(changed?"Account updated in another tab. ":"Local connection restored. ")+el("notice").textContent;
    }
  }catch{
    if(!busy&&A.version===version)connectionLost("Cannot verify the current paper state. The last screen has been hidden.");
  }finally{checking=false}
}
  setInterval(()=>{if(!sharedMode&&!document.hidden)syncAccount()},4000);
  document.addEventListener("visibilitychange",()=>{
    if(document.hidden&&timer){stop();render()}
    else if(!sharedMode&&!document.hidden)syncAccount();
  });

async function act(action){
 if(!action||!A||busy)return;
 if(interrupted){if(action==="retry")await syncAccount();return}
 if(action.startsWith("view")||action.startsWith("stock")||action.startsWith("event")){
   if(action.startsWith("view"))page=Number(action.slice(4));
   else{symbol=action.slice(5);page=action.startsWith("stock")?2:5}
   render();el("content").focus({preventScroll:true});window.scrollTo(0,0);return;
 }
 if(!sharedMode&&action==="tradeCSV"){performancePanel.download();return}
 if(!sharedMode&&action==="verifyLedger"){
   stop();setBusy(true);
   const text=el("ledger-status");text.classList.remove("verify-error");text.textContent="Checking all recorded actions…";
   try{
     const r=await replayFetch("/verify-ledger",{cache:"no-store",signal:AbortSignal.timeout(30000)});
     const result=await r.json();
     if(!r.ok||!result.verified)throw Error(result.error||"Could not verify account.");
     if(result.version!==A.version)throw Error("Account changed in another tab. Reload this view.");
     text.textContent="Verified · "+result.actions+" actions · "+result.fills+" fills in this replay · Version "+result.version;
   }catch(e){text.classList.add("verify-error");text.textContent=e.message}finally{setBusy(false)}
   return;
 }
 if(action==="LIQUIDATE"&&!confirm("Close every paper position at the next synthetic close? The replay will stay stopped."))return;
 if(sharedMode&&action!=="auto"){
   if(action==="RESET"&&!confirm("Archive this account and start a fresh replay?"))return;
   if(action!=="STEP")stop();setBusy(true);
   try{await window.shared.handle(action)}catch(e){stop();await window.shared.refresh();el("notice").textContent=e.message}finally{setBusy(false)}return;
 }
 if(action==="export"||action==="ledger"){
   const content=JSON.stringify({synthetic:true,inputHash:D.input_hash,eventHash:D.event_hash,
       ...(action==="ledger"?{account:A}:{run:report,simulation:bt,independent_quote_example:D.quote_study})},null,2);
   const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([content],{type:'application/json'}));
   a.download="cyberinvestors-"+action+".json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);return;
 }
 if(action==="auto"){if(timer)stop();else timer=setInterval(()=>act("STEP"),sharedMode?1200:500);render();return}
 if(action==="RESET"&&!confirm("Start a fresh virtual account? The previous replay will leave this view."))return;
 if(action==="RESUME"&&!confirm("Resume this killed simulation with the retained positions?"))return;
 if(action!=="STEP")stop();
 setBusy(true);
 try{
  const response=await replayFetch("/control",{method:"POST",signal:AbortSignal.timeout(15000),headers:{"Content-Type":"application/json","X-Session":document.querySelector('meta[name=session]').content},body:JSON.stringify({action,version:A.version,key,cost,confirm:["RESET","LIQUIDATE"].includes(action)})});
  const value=await response.json();
  if(!response.ok)throw new Error(value.error);
  A=displayJSON(value);
  if(A.status!=="RUNNING")stop();
  render();
 }catch(e){
   stop();
   if(e.name==="TimeoutError"||e instanceof TypeError)connectionLost("The last action could not be confirmed. It will not be resent.");
   else{el("notice").textContent=e.message+" Checking the latest account.";setTimeout(syncAccount,0)}
 }finally{setBusy(false)}
}
document.addEventListener("click",e=>{const b=e.target.closest("button");if(b)act(b.dataset.action)});
document.addEventListener("change",e=>{
 if(!A||e.target.id==="allViews"||e.target.id==="inspect-minute"||(window.CI&&!e.target.closest("#workbench")))return; const v=e.target.value;
 if(sharedMode)window.shared.change(e.target.id,v);
 switch(e.target.id){case "model":key=v;break;case "instrument":symbol=v;break;case "cost":cost=Number(v);break;case "sort":sort=v;break;case "filter":filter=v;break}
 render();el(e.target.id)?.focus();
});
if(window.CI)window.CI.showLab=(n)=>{
 stop();if(n==null)return;
 page=n;if(A&&!interrupted){render();syncAccount()}
};
el("nav").innerHTML=names.map((n,i)=>(groups[i]?`<small>${groups[i]}</small>`:"")+button(`<em>${String(i+1).padStart(2,'0')}</em>${n}`,"view"+i)).join("");
if(sharedMode)window.shared.login();else Promise.all(["/study","/account"].map(url=>replayFetch(url).then(async r=>{const value=await r.json();if(!r.ok)throw Error(value.error||"Check the local server");return value}))).then(([data,account])=>{
 D=displayJSON(data);A=displayJSON(account);times=Object.keys(D.candles).sort();key=A.key;cost=A.cost;render()
}).catch(e=>{el("content").textContent="Could not load the local server. "+e.message});
