"use strict";
// The token exists only in this closure. Backend changes are always authorized server-side.
window.shared = (()=>{
 let token="",roles=[],socket,reconnect,watchdog,attempt=0,refreshing=false,dirty=false;
 let verified=false,streamStatus="Connecting",jobs=[],registry=[],auditRows=[],watch,instruments=[],service,orders=[],risk;
 let contextSnapshot,refreshTimer;
 let horizon="5 + 15",kind="ABLATION",family="EVENT_ADJUSTMENT",detail=null,notice="",studyTimer;
 const can=(...values)=>roles.some(role=>values.includes(role));
 const operator=()=>can("operator","owner");
 const researcher=()=>can("researcher","owner");
 function logout(){
   token="";roles=[];stop();clearTimeout(reconnect);clearTimeout(watchdog);clearTimeout(studyTimer);clearInterval(pollTimer);pollTimer=null;
   if(socket){socket.close();socket=null}
   if(window.CI){
     document.querySelector("#workbench .session")?.remove();
     login();
     return;
   }
   location.reload();
 }
 let pollTimer=null;
 function inrToPaise(str){
   const s=String(str??"").trim(),m=/^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(s);
   if(!m)return NaN;
   const paise=Number(m[2])*100+Number((m[3]||"").padEnd(2,"0"));
   return m[1]? -paise : paise;
 }
 async function api(path,body,method="POST",id=crypto.randomUUID()){
   const headers={Authorization:"Bearer "+token};
   const options={headers,cache:"no-store"};
   if(body!==undefined){
     headers["Content-Type"]="application/json";headers["Idempotency-Key"]=id;
     options.method=method;options.body=JSON.stringify(body);
   }
   let res;
   const send=window.CI?.team||window.fetch.bind(window);
   try{res=await send(path,{...options,signal:AbortSignal.timeout(30000)})}
   catch(e){
     if(body===undefined||method!=="POST")throw e;
     await new Promise(resolve=>setTimeout(resolve,550));
     res=await send(path,{...options,signal:AbortSignal.timeout(30000)});
   }
   if(!res.ok){
     if((res.status===401||res.status===403&&path==="/terminal/state")&&A){logout();throw Error("Sign in again.")}
     const reason=await res.json().catch(()=>({}));
     throw Error(reason.detail||reason.error||"Could not load this resource.");
   }
   const value=await res.json();
   return path.endsWith("/export")||path.startsWith("/terminal/protocol")?value:displayJSON(value);
 }
 function status(text){
   streamStatus=text;
   const node=el("stream"); if(node)node.textContent=text;
 }
 function schedule(){
   if(!token)return;
   clearTimeout(reconnect);stop();status("Reconnecting");
   reconnect=setTimeout(connect,Math.random()*Math.min(29900,1000*2**attempt++)+100);
 }
 function connect(){
   if(window.CI){
     clearInterval(pollTimer);
     status("Connected · 6s refresh");refresh();
     pollTimer=setInterval(()=>{if(token&&!document.hidden&&!window.CI.away()&&!busy)refresh()},6000);
     return;
   }
   const ws=socket=new WebSocket((location.protocol==="https:"?"wss":"ws")+"://"+location.host+"/v2/stream");
   let session=null,seq=0;
   const arm=()=>{clearTimeout(watchdog);watchdog=setTimeout(()=>ws.close(),15000)};
   arm();
   ws.onopen=()=>{
     ws.send(JSON.stringify({type:"AUTH",token}));
     ws.send(JSON.stringify({type:"SUBSCRIBE",topics:["forecast","context","health","paper"]}));
   };
   ws.onmessage=e=>{
     const msg=JSON.parse(e.data);arm();
     if(session&&msg.session_id===session&&msg.sequence<=seq)return;
     if((!session&&msg.type!=="SYNC")||(session&&msg.session_id!==session)||msg.sequence!==seq+1||msg.type==="RESET"){
       ws.close();return;
     }
     session=msg.session_id;seq=msg.sequence;attempt=0;
     if(msg.type==="SYNC")refresh();
     if(msg.type==="INVALIDATE"){
       clearTimeout(refreshTimer);refreshTimer=setTimeout(refresh,75);
     }
   };
   ws.onclose=()=>{clearTimeout(watchdog);if(token) {schedule();refresh()}};
 }
 async function refresh(){
   dirty=true;if(refreshing||!token)return;
   refreshing=true;
   try{
     while(dirty&&token){
       dirty=false;
       const responses=await Promise.allSettled([
         api("/terminal/state"),api("/v2/system/status"),api("/v2/watchlists/default"),api("/v2/models?limit=200"),
         can("owner")?api("/v2/audit/events?limit=12"):null,api("/v2/paper/risk"),api("/v2/paper/orders?limit=20")
       ]);
       if(!token)return;
       if(responses[0].status==="rejected")throw responses[0].reason;
       const [s,sys,list,models,log,risks,ord]=responses.map(r=>r.value);
       if(A&&s.state.version<A.version){dirty=true;continue}
       const snapshotTime=new Date(Date.parse(times[s.state.index])+3000).toISOString();
       const snapshot=s.state.stale?null:await api("/v2/market/context?universe=SIM&as_of="+snapshotTime).catch(()=>null);
       if(!token)return;
       if(A&&s.state.version<A.version){dirty=true;continue}
       A=s.state;verified=s.reconciled;contextSnapshot=snapshot;
       if(A.status!=="RUNNING")stop();
       service=sys;watch=list;registry=models?.items||[];auditRows=log?.items||[];risk=risks;orders=ord?.items||[];
       if(responses.some(r=>r.status==="rejected"))status("Partial refresh");
       else if(!dirty&&window.CI)status("Connected · 6s refresh");
       else if(!dirty&&socket?.readyState===1)status("Connected");
       render();
     }
   }catch(e){stop();status("Refresh failed");el("notice").textContent=e.message}
   finally{refreshing=false}
 }
 function running(job){return ["QUEUED","RUNNING","CANCEL_REQUESTED"].includes(job.status)}
 async function history(){
   clearTimeout(studyTimer);
   if(!researcher())return;
   try{
     jobs=await api("/terminal/history");
     if(page===7||page===9)render();
     if(jobs.some(running))studyTimer=setTimeout(history,1800);
   }catch(e){el("notice").textContent=e.message}
 }
 function login(){
   el("nav").hidden=true;
   el("content").innerHTML='<article class="sign"><span class="eyebrow">Shared workspace · PostgreSQL</span><h1>Open your terminal</h1><p>Use the local access token printed by the backend launcher. Your role determines which controls are available.</p><form id="login"><label for="access">Access token</label><input type="password" id="access" required autocomplete="off" spellcheck="false"><button class="primary" type="submit">Connect</button></form><p id="error" role="alert"></p><small>Private session · Reload to sign out</small></article>';
   el("login").onsubmit=async e=>{
     e.preventDefault();token=el("access").value.trim();el("access").value="";
     el("error").textContent="Verifying access and loading models…";
     try{
       const s=await api("/terminal/state");
       roles=s.roles;verified=s.reconciled;
       const [data,names]=await Promise.all([api("/terminal/study"),api("/v2/instruments")]);
       instruments=names.items;D=data;A=s.state;key=A.key;cost=A.cost;
       times=Object.keys(D.candles).sort();el("nav").hidden=false;
       el("nav").insertAdjacentHTML("beforebegin",'<div class="session"><span id="stream">Connecting</span> · '+escapeText(roles.join(" / "))+'<br>'+button("Sign out","logout","link")+"</div>");
       render();connect();history();
     }catch(err){token="";if(el("error"))el("error").textContent=err.message;else el("notice").textContent=err.message}
   };
 }
 function jobPanel(){
   if(!researcher())return card("Shared studies","<p>A researcher or owner can submit experiments. You can still compare the local replay below.</p>");
   const form='<div class="row">'+select("kind",["ABLATION","BACKTEST","TRAIN","EVALUATE"],kind,"Study type")+
     select("horizon",["5 + 15","5","15","30","60","All four"],horizon,"Minutes")+
     (kind==="ABLATION"?"":select("family",["EVENT_ADJUSTMENT","MARKET_BASELINE"],family,"Inputs"))+
     button("Queue study","queue","primary")+"</div>";
   const results=jobs.length?table(["Study","Run","State","Progress","Report"],jobs.map(j=>[
     escapeText(j.kind),escapeText(j.id.slice(0,8)),escapeText(j.failure_code||j.status),pct(j.progress_fraction),
     j.status==="COMPLETED"?button("Inspect","inspect"+j.id,"link")+" · "+button("JSON","download"+j.id,"link"):
     ["QUEUED","RUNNING"].includes(j.status)?button("Cancel","cancel"+j.id):"—"])):"<p>No saved studies yet for this account.</p>";
   const elapsed=detail?.manifest?.worker_elapsed_ms;
   const report=detail?card("Study "+escapeText(detail.resource_id.slice(0,8))+" · synthetic",table(["Model","Validation log loss","Diagnostic Brier","80% coverage","Fills at 9 bp"],Object.entries(detail.metrics).map(([k,v])=>[escapeText(title(k)),v.validation.log_loss.toFixed(4),v.diagnostic?v.diagnostic.brier.toFixed(4):"—",v.diagnostic?pct(v.diagnostic.coverage_80):"—",v.round_trip_bp?.["9"].fills??"—"]))+
      (detail.manifest.comparison?"<p>"+(detail.manifest.comparison.status==="MATCHED"?"Matched cases across both families":"Single-family study")+" · Seed "+escapeText(detail.manifest.comparison.seed)+" · Worker time "+(Number.isFinite(elapsed)?(elapsed/1000).toFixed(2)+" s":"—")+"</p>":"")+
      "<p>Validation precedes calibration. The later diagnostic uses 9 December. The 10 December final test stays sealed.</p>"):"";
   return card("Run a shared experiment","<p>Five simulated stocks · 105 minutes per session · Fixed chronological splits. Ablation compares both families. The 30 and 60 minute models stay in research.</p>"+form+results)+report;
 }
 function extra(){
   if(page===1&&contextSnapshot&&!A.stale){
     const c=contextSnapshot;
     return card("Five-minute context · "+time(c.as_of)+" IST","<p>Coverage "+c.observed+" / "+c.total+" · Breadth "+(c.breadth==null?"unavailable":pct(c.breadth))+" · "+(A.news?c.regime.replaceAll("_"," "):"Regime hidden while news is offline")+"</p>"+table(["Stock","Sector peers","Relative return","Relative volume"],c.rows.map(r=>[instruments.find(i=>i.id===r.instrument_id)?.symbol||"—",r.sector_return==null?"—":signed(r.sector_return),r.relative_return==null?"—":signed(r.relative_return),r.relative_volume==null?"—":r.relative_volume.toFixed(2)]))+"<p>Each stock is excluded from its own peer group. Relative volume requires 20 earlier sessions.</p>");
   }
   if(page===7)return jobPanel();
   if(page===9)return card("Shared model registry",table(["Model","Scope","Status","Gate","Version"],registry.map(m=>[escapeText(m.name),escapeText(m.deployment_scope),escapeText(m.status),escapeText(m.gate_summary.outcome),m.version]))+"<p>Synthetic results remain ineligible for deployment.</p>");
   if(page===13)return card("Backend status",'<div class="row"><span>'+escapeText(streamStatus)+' · '+escapeText(service?.mode||"OFFLINE")+' · '+(verified?"Ledger reconciled":"Check ledger")+'</span>'+button("Refresh","sync")+'</div><p>Research worker · '+escapeText(service?.components.find(c=>c.component==="research_worker")?.status||"Checking")+'. Live feed disabled. Orders use a virtual replay clock.</p>')+
     (can("owner")?card("Administrative audit",table(["Action","Outcome","Time · IST","Request"],auditRows.map(r=>[escapeText(r.action),escapeText(r.outcome),time(r.occurred_at),escapeText(r.request_id.slice(0,8))]))):"");
   if(page===11)return card("Order history · last 20",orders.length?table(["Stock","Side","Filled","Status","Submitted · IST"],orders.map(o=>[escapeText(instruments.find(i=>i.id===o.instrument_id)?.symbol||"—"),escapeText(o.side),o.filled_quantity,escapeText(o.status),time(o.submitted_at)])):"<p>No submitted orders.</p>");
   if(page===12&&risk)return card("PostgreSQL risk check","<p>"+escapeText(risk.reasons.join(" · ")||"Replay guards clear")+" · Largest modeled shock "+(risk.shock_loss_inr===null?"unavailable":money(inrToPaise(risk.shock_loss_inr)))+(risk.max_correlation==null?"":" · Max correlation "+risk.max_correlation.toFixed(2))+"</p><p>Worst of a 3% market drop, a 5% largest-sector drop and doubled exit friction.</p>");
   if(page===14)return card("Shared account","<p>The paper ledger and run history are stored in PostgreSQL. Restart pauses a running session. Only owners can resume after a kill or archive a completed account.</p>"+button("Download historical example","issueExample"));
   if(page===0&&watch&&!A.stale)return card("My watchlist",'<div class="row">'+D.symbols.map(n=>{
     const active=watch.instrument_ids.includes(instruments.find(i=>i.symbol===n)?.id);
     return operator()?button((active?"✓ ":"+ ")+n,"watch"+n,active?"primary":""):(active?pick(n):"")
   }).join(" ")+(operator()?"":"<small>Read only</small>")+"</div>");
   if(page===3&&A.issues?.[symbol]&&!A.stale)return card("Last account decision","<p>Inspect the immutable issue saved before the last clock step, using the account strategy.</p>"+button("Download issued forecast","issue"+A.issues[symbol]));
   return "";
 }
 function decorate(){
   el("content").querySelector(".title").insertAdjacentHTML("afterend",extra());
   for(const b of document.querySelectorAll("button[data-action]")){
     const a=b.dataset.action;
     if((!operator()&&(/^[A-Z]+$/.test(a)||a==="auto"))||(!can("owner")&&["RESET","RESUME","LIQUIDATE"].includes(a))||["export","ledger"].includes(a))b.remove();
   }
   if(notice)el("notice").textContent=[el("notice").textContent,notice].filter(Boolean).join(" · ");
 }
 function save(doc){
   const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([JSON.stringify(doc,null,2)],{type:"application/json"}));
   a.download="cyberinvestors-"+doc.resource_id+".json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
 }
 async function handle(a){
   notice="";
   if(a==="logout"){logout();return}
   if(a==="sync"){await refresh();await history();return}
   if(a==="queue"){
     const q=new URLSearchParams({kind,family});
     for(const h of horizon==="All four"?[5,15,30,60]:horizon.split(" + "))q.append("minutes",h);
     const spec=await api("/terminal/protocol?"+q);
     await api("/v2/research/runs",spec);detail=null;await history();return;
   }
   if(a.startsWith("issue")){
     const id=a==="issueExample"?"11111111-1111-4111-8111-111111111111":a.slice(5);
     save(await api("/v2/forecasts/"+id+"/export"));return;
   }
   if(a.startsWith("watch")){
     const id=instruments.find(i=>i.symbol===a.slice(5)).id;
     const list=new Set(watch.instrument_ids);if(list.has(id))list.delete(id);else list.add(id);
     watch=await api("/v2/watchlists/default",{expected_version:watch.version,instrument_ids:[...list]},"PUT");
     render();return;
   }
   if(/^(inspect|download|cancel)/.test(a)){
     const job=jobs.find(j=>a.endsWith(j.id));if(!job)return;
     const path="/v2/research/runs/"+job.id;
     if(a.startsWith("cancel")){await api(path+"/cancel",{expected_version:job.version});await history()}
     else{const report=await api(path+"/export");if(a.startsWith("inspect")){detail=displayJSON(report);render()}else save(report)}
     return;
   }
   const body={action:a,expected_version:A.version};
   if(["START","PAUSE","KILL","RESUME"].includes(a)){
     const reason=a==="RESUME"?prompt("Record a reason for recovery","Owner reviewed replay status"):"Terminal "+a;
     if(!reason)return;
     await api("/v2/paper/control",{...body,reason});await refresh();
   }else{
     const result=await api("/terminal/advance",{...body,key,cost,confirm:["RESET","LIQUIDATE"].includes(a)});
     if(result.version>=A.version){A=result;contextSnapshot=null;risk=null}
     if(A.status!=="RUNNING")stop();render();
   }
 }
 function change(id,value){
   if(id==="horizon")horizon=value;
   if(id==="family")family=value;
   if(id==="kind")kind=value;
 }
 return {login,decorate,handle,change,refresh};
})();
