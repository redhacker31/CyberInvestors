"use strict";
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const n=document.createElement(tag);n.textContent=text??'';if(cls)n.className=cls;return n};
const rawHash=location.hash.slice(1);
const session=/^[A-Za-z0-9_-]{32,128}$/.test(rawHash)?rawHash:(sessionStorage.getItem('local-session')||'');
if(location.hash){if(/^[A-Za-z0-9_-]{32,128}$/.test(rawHash))sessionStorage.setItem('local-session',session);history.replaceState(null,'',location.pathname)}
const fmt=n=>new Intl.NumberFormat("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2}).format(n);
const when=(stamp,short=false)=>{
  const t=new Date(stamp);
  return new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',...(short?{}:{day:'numeric',month:'short',year:'numeric'}),...(stamp.includes("T")?{hour:'2-digit',minute:'2-digit',hour12:false}:{})}).format(t)
};
const svg=(tag,attr)=>{const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const k of Object.keys(attr))n.setAttribute(k,attr[k]);return n};
const horizon=r=>r.h+' '+r.unit;
let demo=true,nse=false,blocked=false,selected=0,chosen=0,slots=[],searchId=0;
async function post(path,req={}){
  const res=await fetch('/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Session':session},body:JSON.stringify(req),signal:AbortSignal.timeout(path==='quotes'?3500:65000)});
  const data=await res.json().catch(()=>{throw Error("No valid response. Check the local connection and retry.")});
  if(data.stopped||res.status===403){
    blocked=true;clearWire('stopped');
    $('warning').textContent=data.error;
    for(const s of slots){s.data=null;s.issue='Connection stopped';s.seq++}
    render();
  }
  if(!res.ok)throw Error(data.error||'Request failed.');
  return data
}

// Live prices are display data. Only confirmed closed candles enter the models.
let stream={state:'checking',ticks:{}},busyWire=false,wireGeneration=0;
const wireMessages={
  checking:'Checking NSE session and data access…',
  closed:'Outside active trading · Check the reference date below.',
  connecting:'Opening the Upstox price stream…',
  waiting:'Waiting for a fresh price from Upstox…',
  retrying:'Quote stream interrupted. Retrying automatically. Candle checks continue.',
  offline:'Connection lost. Waiting for the local service.',
  stopped:'Access stopped. Check your token and provider limits.',
  idle:'Quote stream paused.'
};
function drawStream(){
  if(demo)return;
  const state=blocked?'stopped':stream.state;
  const quotes=blocked?{}:stream.ticks;
  const now=performance.now();
  let fresh=false;
  const active=slots[selected];
  if(!active)return;
  slots.forEach((s,i)=>{
    const tick=quotes[s.key],tile=$('watch').children[i];
    if(!tile)return;
    const label=tile.children[1];
    if(tick&&tick.until>now){
      label.textContent=fmt(tick.price)+(nse?' · Feed':' · Live');
      label.className='up';
      fresh=true;
    }else{
      label.textContent=s.data?.chart.length?fmt(s.data.chart.at(-1)[1])+' · Close':'—';
      label.className='';
    }
  });
  const tick=quotes[active.key];
  const ok=!!tick&&tick.until>now;
  $('wire').hidden=false;
  $('wire').dataset.fresh=ok?'yes':'no';
  if(nse&&stream.info)$('feedInfo').textContent=stream.info;
  const snap=nse&&!ok&&active.data?.fresh&&active.expires>performance.now()&&active.data.chart.length;
  $('feedState').textContent=ok?(nse?'FEED PRICE':'LIVE PRICE'):snap?'1 MIN SNAPSHOT':(state==='closed'?'OUTSIDE SESSION':state==='stopped'?'STOPPED':'PRICE FEED');
  $('quoteNow').textContent=snap?active.symbol+'   '+fmt(active.data.chart.at(-1)[1])+(active.key.startsWith('NSE_INDEX')?' pts':' INR'):ok?active.symbol+'   '+fmt(tick.price)+(active.key.startsWith('NSE_INDEX')?' pts':' INR'):'';
  $('quoteChange').textContent=ok&&tick.change!==null?(tick.change>0?'+':'')+tick.change.toFixed(2)+'% vs previous close':'';
  $('quoteTime').textContent=snap?'Interval ending around '+when(active.data.chart.at(-1)[0],true)+' IST':ok?(tick.stamp==='trade'?'Trade':'Feed')+' at '+tick.at.slice(11,19)+' IST  ·  Forecasts use closed minutes':
    nse&&state==='waiting'?'Waiting for a fresh feed update.':nse&&state==='snapshot'?'Waiting for a fresh close for this symbol.':wireMessages[state]||(fresh?'Waiting for a fresh price for this instrument.':wireMessages.waiting);
}
function clearWire(state){
  wireGeneration++;stream={state,ticks:{}};drawStream()
}
async function updateStream(){
  if(demo||busyWire||blocked||document.hidden||(!nse&&!navigator.onLine)||!slots.length)return;
  busyWire=true;
  const gen=wireGeneration,start=performance.now();
  try{
    const packet=await post('quotes',{keys:slots.map(s=>s.key)});
    if(gen!==wireGeneration||blocked||document.hidden)return;
    for(const tick of Object.values(packet.ticks)){
      tick.until=start+Math.min(10,tick.expires)*1000;
    }
    stream=packet;
  }catch{
    if(gen===wireGeneration)clearWire('offline')
  }finally{busyWire=false;drawStream()}
}

function ribbon(r){
  const bar=svg('svg',{viewBox:'0 0 100 1',preserveAspectRatio:'none',class:'strip','aria-hidden':'true'});
  let x=0;
  r.percent.forEach((value,i)=>{bar.append(svg('rect',{x,y:0,width:value,height:1,fill:['#00816c','#9bafbc','#c14660'][i]}));x+=value});
  return bar
}
function draw(data){
  const pairs=data.chart, box=$('chart');
  box.replaceChildren();
  $('chartTitle').textContent=data.fresh?'Minute closes':'Daily closes';
  $('range').textContent=$('first').textContent=$('last').textContent='';
  if(!pairs.length){box.textContent='No recent reference prices.';return}
  const prices=pairs.map(p=>p[1]),lo=Math.min(...prices),hi=Math.max(...prices);
  const plot=svg('svg',{viewBox:'0 0 400 110',preserveAspectRatio:'none','aria-hidden':'true'});
  for(let y=5;y<110;y+=32)plot.append(svg('line',{x1:0,x2:400,y1:y,y2:y,stroke:'#dce5e8'}));
  const ts=pairs.map(([stamp])=>Date.parse(stamp));
  const span=Math.max(1,ts.at(-1)-ts[0]);
  const xy=prices.map((v,i)=>[(ts[i]-ts[0])*400/span,hi===lo?54:102-(v-lo)/(hi-lo)*96]);
  let part=[];
  function segment(){
    if(part.length===1)plot.append(svg('circle',{cx:part[0][0],cy:part[0][1],r:2,fill:'#00755e'}));
    else if(part.length)plot.append(svg('polyline',{points:part.join(' '),stroke:'#00755e','stroke-width':2.4,'vector-effect':'non-scaling-stroke',fill:'none','stroke-linejoin':'round'}));
    part=[];
  }
  xy.forEach((point,i)=>{if(i&&data.fresh&&ts[i]-ts[i-1]!==60000)segment();part.push(point)});
  segment();
  box.append(plot);
  $('range').textContent=fmt(lo)+' – '+fmt(hi);
  $('first').textContent=when(pairs[0][0],data.fresh);
  $('last').textContent=when(pairs.at(-1)[0],data.fresh)
}
function explain(r){
  $('facts').replaceChildren();$('check').textContent='';
  $('selection').textContent=r?horizon(r)+' · '+r.signal:'Waiting for data';
  if(!r)return;
  const facts=[['Reference',when(r.asof)],['Target'+(r.unit==='mo'?' on or after':''),when(r.due)],
    ['Median move',r.median_pct+'%'],['Flat band','±'+r.neutral_pct+'%'],['Similar periods',r.peers+' of '+r.history.toLocaleString('en-IN')]];
  for(const [name,value] of facts){const n=el('div','','fact');n.append(el('span',name),el('strong',value));$('facts').append(n)}
  const {n,hits,baseline}=r.checks;
  $('check').textContent=n?'Historical checks · Most likely class matched '+hits+' of '+n+' cases. The frequency baseline matched '+baseline+' of '+n+'. Log loss '+r.checks.log_loss+' · Brier score '+r.checks.brier+'. Confidence vs observed hit rate · '+(r.checks.reliability||[]).map(b=>Math.round(b.confidence*100)+'% vs '+Math.round(b.accuracy*100)+'% ('+b.n+')').join(', ')+'. Small samples cannot establish future accuracy.':'Too few past cases for a historical comparison.'
}
function render(){
  const active=document.activeElement;
  const focus=active?.dataset?.focus;
  const slot=slots[selected];
  if(!slot)return;
  $('watch').replaceChildren();
  slots.forEach((s,i)=>{
    const b=el('button','','watch');
    b.dataset.focus='slot'+i;b.setAttribute('aria-pressed',i===selected);
    b.append(el('span',s.symbol),el('span',s.data?.chart.length?fmt(s.data.chart.at(-1)[1]):'—'));
    let label=s.issue||'Loading…';
    if(s.data){
      const [a,b]=s.data.rows;
      label=s.data.fresh?'5m '+(a.signal||'—')+' · 15m '+(b.signal||'—'):'Daily view';
    }
    b.append(el('small',label));
    b.onclick=()=>{selected=i;render()};
    $('watch').append(b)
  });
  $('refresh').disabled=blocked||slots.every(s=>s.busy);
  $('save').disabled=!slot.data||blocked;
  const d=slot.data;
  $('detail').hidden=!d;$('message').textContent=d?'':slot.symbol+' · '+(slot.issue||'Loading and checking price history…');
  if(d){
    $('name').textContent=slot.symbol;
    $('key').textContent=(demo?'Synthetic series':slot.key)+' · '+(d.fresh?'Completed minute':d.open?'Waiting for fresh prices':d.market==='WAITING_FOR_FEED'?'Waiting for data':'Outside regular trading');
    const last=d.chart.at(-1);
    $('price').textContent=last?'Reference  '+fmt(last[1])+(slot.key.startsWith('NSE_INDEX')?' pts':' INR'):'—';
    $('ref').textContent=last?when(last[0])+' IST · '+(d.fresh?'Minute close':'Daily close'):'No recent price';
    $('notice').textContent=[...d.notes,...(d.fresh?['Monthly estimates use the latest closed minute as a provisional daily close.']:[])].join(' ');
    $('stamp').textContent=(demo?'Fixed simulation':'Checked '+when(d.checked)+' IST · '+d.market.replaceAll('_',' '))+'  /  '+(demo?'Fictional prices only':'Visible page refreshes every 15 seconds');
    $('rows').replaceChildren();
    if(!d.rows[chosen]?.percent)chosen=d.rows.findIndex(r=>r.percent);
    d.rows.forEach((r,i)=>{
      const b=el('button'),line=el('span','','row');
      b.dataset.focus='row'+i;
      line.append(el('span',horizon(r)));
      if(r.reason){
        b.disabled=true;line.append(el('span',r.reason,'why'));b.append(line)
      }else{
        b.setAttribute('aria-pressed',i===chosen);
        b.setAttribute('aria-describedby','legend');
        line.append(el('span',r.signal,'outlook '+(r.signal==='Rise'?'up':r.signal==='Fall'?'down':'')));
        r.percent.forEach((p,j)=>line.append(el('span',p+'%',['up','','down'][j])));
        b.append(line,ribbon(r));
        b.onclick=()=>{chosen=i;render()};
      }
      $('rows').append(b)
    });
    draw(d);explain(d.rows[chosen]);
    const journal=$('journal');journal.hidden=!d.journal;journal.replaceChildren();
    if(d.journal){
      journal.append(el('h3','Local forecast journal'));
      for(const item of d.journal)journal.append(el('p',horizon(item)+' · '+item.total+' saved · '+item.scored+' scored · '+item.hits+' correct'+(item.brier===null?'':' · Brier '+item.brier.toFixed(3))));
    }
  }else{
    $('rows').replaceChildren();$('chart').replaceChildren();explain(null)
  }
  drawStream();
  if(focus)document.querySelector('[data-focus="'+focus+'"]')?.focus({preventScroll:true})
}
function expire(){
  let changed=false;
  for(const s of slots)if(s.data&&!demo&&s.expires<=performance.now()){
    s.issue='Data expired. Refresh pending.';s.data=null;changed=true
  }
  if(changed)render()
}
async function load(s){
  if(!s||s.busy||blocked||(!demo&&!nse&&!navigator.onLine))return;
  const id=++s.seq;
  s.busy=true;
  if(!s.data)s.issue='';
  render();
  try{
    const started=performance.now();
    const d=await post('forecast',{key:s.key});
    if(id!==s.seq||blocked||d.key!==s.key||d.demo!==demo||(!demo&&!nse&&!navigator.onLine))return;
    if(demo||document.visibilityState!=='hidden'){
      s.data=d;s.issue='';
      s.expires=performance.now()+d.ttl*1000-500-Math.min(performance.now()-started,1500);
    }
  }catch(err){
    if(id===s.seq){s.data=null;s.issue=err instanceof TypeError?'Connection lost. Check the console.':err.message}
  }finally{if(s.seq===id)s.busy=false;render();expire()}
}
function refresh(){for(const s of slots)load(s)}
function makeSlot(key,symbol){return {key,symbol,seq:0}}
$('refresh').onclick=refresh;
$('save').onclick=()=>{
  expire();
  const s=slots[selected];
  if(!s?.data)return;
  const copy={...s.data,symbol:s.symbol,description:demo?'Synthetic demonstration':'Research estimates only',order:['rise','flat','fall'],limits:'No verified live accuracy. Compare each historical score with its baseline. Estimates use provider prices without corporate-action adjustments.'};
  delete copy.chart;delete copy.ttl;
  const a=el('a');
  a.download='CyberInvestors-'+(demo?'DEMO-':'')+s.symbol.replace(/[^A-Za-z0-9_-]/g,'_')+'-'+Date.now()+'.json';
  a.href=URL.createObjectURL(new Blob([JSON.stringify(copy,null,2)],{type:'application/json'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
};
$('q').oninput=()=>{searchId++;$('matches').replaceChildren();$('response').textContent=''};
$('lookup').onsubmit=async e=>{
  e.preventDefault();
  if(blocked)return;
  const query=$('q').value.trim(),id=++searchId;
  $('matches').replaceChildren();$('response').textContent='Searching…';
  try{
    const {matches}=await post(e.submitter?.id==='directory'?'directory':'search',{query});if(searchId!==id)return;
    $('response').textContent=matches.length?'Choose a result below.':demo?'Demo symbols only. Try DEMO.':nse?'No match in the feed. Check the symbol or load the security master.':'No match. Try an exact symbol or ISIN.';
    for(const m of matches){
      const b=el('button',m.symbol+' · '+m.name+' · '+m.key);
      b.onclick=()=>{
        let i=slots.findIndex(s=>s.key===m.key);
        if(i<0){slots[2]=makeSlot(m.key,m.symbol);i=2}
        selected=i;$('matches').replaceChildren();$('response').textContent='';$('q').value='';
        render();$('watch').children[i].focus();load(slots[i]);
      };
      $('matches').append(b)
    }
  }catch(err){if(searchId===id)$('response').textContent=err.message}
};
document.addEventListener('visibilitychange',()=>{
  if(demo)return;
  if(document.hidden){
    clearWire('idle');for(const s of slots){s.seq++;s.busy=false;s.data=null;s.issue='Paused while hidden.'}
    render()
  }else{refresh();updateStream()}
});
window.addEventListener('offline',()=>{
  if(!demo&&!nse){clearWire('offline');for(const s of slots){s.data=null;s.seq++;s.busy=false;s.issue='Offline. Waiting for a connection.'}render()}
});
window.addEventListener('online',()=>{if(!demo)refresh()});
(async()=>{
  try{
    const setup=await post('setup');
    demo=setup.demo;
    nse=!!setup.nse;
    $('directory').hidden=demo||nse;
    if(nse){
      $('q').placeholder='NSE symbol or company';
      $('feedInfo').hidden=false;
      $('nseHelp').hidden=false;
      $('guide').textContent='Search loaded instruments. Direct NSE snapshots use approximate interval times. See docs/NSE.md for setup.';
      wireMessages.stopped='Access stopped. Check the console.';
      wireMessages.waiting='Waiting for a fresh feed update.';
    }
    if(!demo)$('guide').hidden=false;
    $('mode').textContent=demo?'OFFLINE DEMO':nse?setup.feed:'UPSTOX · READ ONLY';
    $('mode').className=demo?'demo':'';
    $('intro').textContent=demo?'Fixed replay · 14 January 2026 · All times in IST':'NSE equities and indices · Closed minute bars · All times in IST';
    $('warning').textContent=demo?'Synthetic prices only. Search DEMO to switch examples. For real markets, run Start-Live-Forecasts.cmd.':'';
    if(demo)$('q').placeholder='Try DEMO or NIFTY';
    slots=Object.entries(setup.indices).map(([k,s])=>makeSlot(k,s));
    if(demo)slots.push(makeSlot(...Object.entries(setup.examples)[0]));
    refresh();
    if(!demo){
      function poll(){if(blocked)return;updateStream();setTimeout(poll,!nse&&stream.state==='closed'?15000:1000)}
      function bars(){if(blocked)return;if(!document.hidden)refresh();setTimeout(bars,slots.every(s=>s.data?.market==='NORMAL_CLOSE')?90000:15000)}
      poll();setInterval(drawStream,500);setTimeout(bars,15000);setInterval(expire,500)
    }
  }catch(err){$('message').textContent=err.message}
})();
