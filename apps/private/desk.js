"use strict";
const by=id=>document.getElementById(id);
const key=/^#[A-Za-z0-9_-]{32,128}$/.test(location.hash)?location.hash.slice(1):sessionStorage.getItem('cap')||'';
if(key){sessionStorage.setItem('cap',key);history.replaceState({},'',location.pathname)}
const fmt=new Intl.NumberFormat('en-IN',{maximumFractionDigits:2,minimumFractionDigits:2});
const stamp=s=>new Date(s).toLocaleString("en-IN",{dateStyle:"medium",timeStyle:"medium",timeZone:"Asia/Kolkata"})+" IST";
const tag=(kind,text,cls)=>{const e=document.createElement(kind);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e};
const put=(id,t)=>{by(id).textContent=t};
const fixed=x=>x.toFixed(4);
const cell=(tr,value)=>{const td=tag("td");td.append(value);tr.append(td)};
let preferred='',state={},source='',active='',marketId='',newsId='',studyId='',minuteId='',sequence=0,applied=0,pending=0,studyKey="";
function story(r){
  const div=tag('div',null,'story'),a=tag('a',r.title);
  a.href=r.link;a.rel='noreferrer noopener';a.target='_blank';
  div.append(a,tag('time',stamp(r.published)));
  if(r.key)div.append(tag('small',r.key+' · revision '+r.revision+' · '+(r.facts?.amount_inr?'Reported contract ₹'+r.facts.amount_inr+(r.facts.years?' over '+r.facts.years+' years':' · term unknown')+' · surprise unknown':'Review source')));
  return div
}
function prices(){
  const data=state.data||{},daily=source==='daily',rows=daily?data.daily?.securities:data.archive?.profile;
  by('chart').replaceChildren();by('table').replaceChildren();
  by('find').hidden=!rows;
  if(!rows){
    put('asof','No prices loaded');put('origin','Open a daily NSE report from your PC or load the historical research sample.');return
  }
  put('asof',(daily?'Imported · ':'Archive · ')+(daily?data.daily.day:data.archive.end));
  put('origin',(daily?'NSE file on this PC':'Kaggle · fixed historical basket')+' · '+rows.length+' stocks · Open-to-close change in INR. These prices are historical.');
  const filtered=rows.filter(r=>(r.symbol+' '+r.name).toLowerCase().includes(by('find').value.trim().toLowerCase()));
  const selected=filtered.find(r=>r.symbol===active)||filtered[0];
  if(!selected){put('table','No matching security.');return}
  active=selected.symbol;
  const top=tag("div",null,"row");
  top.append(tag("strong",active+" · ₹"+fmt.format(selected.close)),tag("small",selected.isin||"EQ"));
  by('chart').append(top);
  if(selected.trend){
    const points=selected.trend,lo=Math.min(...points),hi=Math.max(...points);
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 500 120");svg.setAttribute("preserveAspectRatio","none");
    svg.setAttribute('role','img');svg.setAttribute('aria-label','Last 60 archived closes for '+active+' from '+points[0]+' to '+points.at(-1)+' INR');
    const path=document.createElementNS(svg.namespaceURI,'path');
    path.setAttribute("d",points.map((v,i)=>(i?"L":"M")+(i*500/(points.length-1))+" "+(110-100*(v-lo)/(hi-lo||1))).join(" "));
    svg.append(path);by('chart').append(svg,tag('small','60 archived closes · raw prices · '+selected.drift.status.replaceAll('_',' ')+' drift check'))
  }
  by('chart').append(tag('p',selected.name||active));
  const table=tag("table"),head=table.createTHead().insertRow(),body=table.createTBody();
  for(const title of ["Symbol","Close (₹)","O → C","Volume"]){const th=tag("th",title);th.scope="col";head.append(th)}
  for(const item of filtered.slice(0,150)){
    const row=body.insertRow(),pick=tag("button",item.symbol);
    if(item===selected)row.className="selected";
    pick.onclick=()=>{const y=by('table').scrollTop;active=item.symbol;prices();by('table').scrollTop=y;by('table').querySelector('tr.selected button')?.focus({preventScroll:true})};
    cell(row,pick);cell(row,fmt.format(item.close));cell(row,tag("span",(item.move>=0?"+":"")+(item.move*100).toFixed(2)+"%",item.move>=0?"up":"down"));cell(row,item.volume.toLocaleString("en-IN"))
  }
  by("table").append(table);
  if(filtered.length>150)by("table").append(tag("p","Showing the first 150 by volume. Search all symbols above."))
}
function evaluation(a,busy){
  const e=by('evaluation');e.replaceChildren();
  if(!a){
    e.append(tag("p",busy?"Checking the archive, fitting the model and testing later sessions. This may take a minute.":"Load the historical study to compare a daily classifier with a baseline on the same dates. The archive ends in April 2021."));
    return
  }
  const f=a.final,stats=tag('div',null,'metrics');
  for(const [title,value] of [['Daily records',a.bars.toLocaleString()],['Model loss',fixed(f.candidate.log_loss)],['Baseline loss',fixed(f.control.log_loss)]]){
    const card=tag('div');card.append(tag('small',title),tag('b',value));stats.append(card)
  }
  e.append(stats,tag('h3','Exploratory comparison · '+f.days+' evaluated sessions'),
  tag('p','The target is the next session’s open-to-close direction. Lower log loss is better. A gain above zero favors the model. The two 95% intervals are '+Object.values(f.intervals).map(v=>v?'['+v.map(fixed).join(', ')+']':'unavailable').join(' and ')+'. The evidence is inconclusive.'),
  tag('p','The fixed basket has survivorship bias. This study cannot establish current intraday performance.'))
  const d=tag('details');d.append(tag('summary','Study design and provenance'),
    tag('p','20 equities · '+a.start+' to '+a.end+'. Training used 2018–19. Calibration and validation used separate halves of 2020. The retired test period covers January–April 2021. The model used only within-session price features. Intervals use 5- and 10-session blocks.'),
    tag('p','Paired cases '+f.n+' · Training cases '+a.train+' · Archive regime '+a.regime.label.replaceAll('_',' ')),
    tag('p','Trial SHA-256 '+a.trial),tag('p','Dataset SHA-256 '+a.manifest.dataset));
  e.append(d)
}
function render(s){
  const status=s.status,d=s.data;state=s;
  put('clock',stamp(s.clock));put('qstatus',status.quotes);put('astatus',status.archive);
  put('nstatus',d.rss?d.rss.items.length+' headlines':status.rss);
  by('rss').hidden=status.rss==='PAUSED';
  by('rss').textContent=s.rss_enabled?'Pause RSS':'Enable RSS';
  by('load').disabled=s.busy.includes("archive");
  put("load",by('load').disabled?"Running study…":d.archive?"Reproduce study":"Load historical study");
  if(newsId!==(d.rss?.received||status.rss)){
    newsId=d.rss?.received||status.rss;
    put('receipt',status.rss==='OFF'?'Headlines are off. Enable them to check ET Markets every five minutes.':d.rss?'Retrieved '+stamp(d.rss.received)+' · Check every 5 min':status.rss);
    by('stories').replaceChildren(...(d.rss?.items||[]).map(story))
  }
  const m=(d.daily?.sha||'')+'|'+(d.archive?.trial||'');
  if(marketId!==m){
    marketId=m;const select=by("universe");
    const avail=['daily','archive'].filter(k=>d[k]);
    select.replaceChildren(...avail.map(k=>new Option(k==='daily'?'Imported file':'Archive',k)));
    select.hidden=avail.length<2;source=avail.includes(preferred)?preferred:avail[0]||'';select.value=source;by('find').value='';active='';prices()
  }
  if(studyId!==status.archive){studyId=status.archive;evaluation(d.archive,s.busy.includes("archive"))}
  by('quotes').hidden=!s.provider;
  if(!s.provider){
    by('book').replaceChildren();by('company').replaceChildren();delete by('company').dataset.version;
  }else{
    by("book").replaceChildren(tag('p',status.quotes+' · Snapshots only. Quotes older than 10 seconds are hidden.'));
    for(const r of d.quotes?.items||[])by('book').append(tag('p',r.symbol+' · ₹'+fmt.format(r.last)+' · bid '+(r.bid?.[0]??'—')+' / ask '+(r.ask?.[0]??'—')+' · '+stamp(r.at)));
    if(by('company').dataset.version!==(d.company?.received||status.company)){
      by('company').dataset.version=d.company?.received||status.company;
      by('company').replaceChildren(tag('h3','Company headlines · '+status.company+(d.company?.truncated?' · First five pages only':'')),...(d.company?.items||[]).slice(0,8).map(story))
    }
  }
  if(minuteId!==status.minutes+String(s.provider)){
    minuteId=status.minutes+String(s.provider);const node=by("minute");node.replaceChildren();
    if(s.provider){
      const run=tag('button','Study recent minutes');run.disabled=!s.minutes_allowed||s.busy.includes('minutes');const chooser=tag('select');chooser.setAttribute('aria-label','Study instrument');
      for(const id of s.keys){const item=tag('option',id);item.value=id;chooser.append(item)}
      if(s.keys.includes(studyKey))chooser.value=studyKey;
      chooser.onchange=()=>{studyKey=chooser.value};
      run.onclick=()=>send('minutes',chooser.value);node.append(chooser);
      node.append(tag('h3','Upstox · minute study'),tag('p',status.minutes+' · Completed sessions only. Historical arrival times are modeled.'),run)
      for(const t of d.minutes?.trials||[])node.append(tag('p',t.horizon+' min · '+t.evaluation.n+' cases · model loss '+fixed(t.evaluation.candidate.log_loss)+' · baseline '+fixed(t.evaluation.control.log_loss)+' · drift '+t.drift.status));
    }
  }
  by('issues').replaceChildren(...s.incidents.map(v=>tag("p",stamp(v[0])+" · "+v[1]+" · "+v[2])));
  if(!s.incidents.length)put('issues','No incidents recorded in this session.')
}
async function send(action='state',body=null){
  if(action==='state'&&(pending||document.hidden))return;
  if(action!=='state')pending++;
  const serial=++sequence;
  const tab=action==='simulator'?window.open('about:blank','_blank'):null;
  if(action!=='state')put("feedback","");
  try{
    const r=await fetch('/'+action,{method:'POST',headers:{'X-Desk':key},body,signal:AbortSignal.timeout(["daily","archive","simulator"].includes(action)?110000:16000)});
    const record=await r.json();
    if(!r.ok)throw Error(record.error||"Request refused");
    if(action==='simulator'){if(tab){tab.opener=null;tab.location.replace(record.address+'#private')}else window.location.assign(record.address+'#private');return}
    if(serial>applied&&(action!=="state"||!pending)){
      applied=serial;
      if(action==='daily'||action==='archive'){preferred=action;marketId=''}
      if(action==='purge')preferred='';
      render(record);
    }
  }catch(err){
    if(tab)tab.close();
    if(serial<applied && action==='state')return;
    put("feedback",err.message);
    if(action==='state'){applied=serial;put("clock","Disconnected");put("qstatus","OFFLINE");put("nstatus","OFFLINE");by("quotes").hidden=true;by("book").replaceChildren();by("company").replaceChildren();delete by('company').dataset.version;by("stories").replaceChildren();put('receipt','Disconnected');newsId=''}
  }finally{if(action!=='state')pending--}
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)send()});
by('rss').onclick=()=>send('rss');
by('load').onclick=()=>send('archive');
by('offline').onclick=()=>send('simulator');
by("find").oninput=prices;
by("universe").onchange=e=>{source=preferred=e.target.value;by('find').value='';prices()};
by("purge").onclick=()=>{if(confirm("Clear the private desk cache and stop feeds until restart?"))send("purge")};
for(const [id,action] of [['report','daily'],['zip','archive']]){
  by(id).onchange=e=>{const file=e.target.files[0];if(file)send(action,file);e.target.value=''}
}
function expire(){
  if(state.data?.quotes?.items.some(q=>Date.now()-Date.parse(q.at)>10000||Date.now()-Date.parse(q.trade)>10000)){
    put('book','Refreshing stale snapshot…');if(!by('quotes').hidden)put('qstatus','STALE')
  }
}
document.addEventListener('visibilitychange',expire);
setInterval(expire,500);
send();setInterval(()=>send(),3000);
