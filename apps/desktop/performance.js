"use strict";
// Work only with already marked paper checkpoints. This code never advances the clock.
const performancePanel=(()=>{
  function summarize(account,clock){
    const start=account.index+1-account.history.length;
    if(start<0||account.index>=clock.length||account.history.at(-1)!==account.equity)throw Error("Invalid account timeline");
    const open=new Map(),closed=[];
    const costs=new Map();
    let realized=0,peak=account.history[0],worst=0;
    for(const f of account.fills){
      costs.set(f.at,(costs.get(f.at)||0)+f.fee);
      if(f.side==="BUY"){
        if(open.has(f.symbol))throw Error("Duplicate open position");
        open.set(f.symbol,f);
      }else{
        const entry=open.get(f.symbol);
        if(f.side!=="SELL"||!entry||entry.qty!==f.qty)throw Error("Unpaired paper fill");
        const net=entry.delta+f.delta;
        realized+=net;
        closed.push({symbol:f.symbol,opened:entry.at,closed:f.at,qty:f.qty,
                     entry:entry.price,exit:f.price,friction:entry.fee+f.fee,net});
        open.delete(f.symbol);
      }
    }
    const series=account.history.map((equity,i)=>{
      const stamp=clock[start+i];
      // Risk policy marks the position before deducting the minute's charges.
      peak=Math.max(peak,equity+(costs.get(stamp)||0));
      const drawdown=1-equity/peak;
      worst=Math.max(worst,drawdown);
      return {stamp,equity,net:equity-account.history[0],drawdown};
    });
    const total=series.at(-1).net;
    const openChange=account.equity-account.cash+[...open.values()].reduce((n,f)=>n+f.delta,0);
    if(total!==realized+openChange||peak!==account.peak)throw Error("Performance does not match the ledger");
    return {series,total,realized,openChange,worst,closed};
  }

  let selected=null;
  function coordinates(p){
    const values=p.series.map(x=>x.net);
    const high=Math.max(...values,0),low=Math.min(...values,0);
    const margin=Math.max(50,(high-low)*0.12);
    const x=i=>18+i*704/Math.max(1,values.length-1);
    const y=v=>14+158*(high+margin-v)/(high-low+2*margin);
    return {x,y,high,low};
  }
  function draw(p){
    const {x,y,high,low}=coordinates(p);
    const rows=p.series;
    if(rows.length<2)return '<p>Advance the paper clock to compare equity across minutes.</p>';
    const i=rows.length-1,first=rows[0].stamp,last=rows[i].stamp;
    const coords=rows.map((r,n)=>x(n).toFixed(2)+","+y(r.net).toFixed(2)).join(" ");
    const boundary=rows.findIndex(r=>r.stamp.slice(0,10)!==first.slice(0,10));
    const splitLine=boundary>0?`<path d="M${x(boundary)} 8V180" stroke="#93a8be" stroke-dasharray="3 5"/>`:"";
    return `<div class="curve-header"><strong>${signed(p.total,money)}</strong>
      <span>Low ${money(low)} · High ${money(high)} · ${rows.length} marks</span></div>
      <svg id="pnl-line" class="curve" viewBox="0 0 740 186" preserveAspectRatio="none" role="img"
        aria-label="Cumulative change in virtual INR after costs. Low ${money(low)}. High ${money(high)}. Final ${money(p.total)}.">
        <defs><linearGradient id="shade" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#5ee5c2" stop-opacity=".22"/><stop offset="1" stop-color="#5ee5c2" stop-opacity=".02"/></linearGradient></defs>
        <path d="M18 14H722 M18 93H722 M18 172H722" stroke="#263d53"/>
        <polygon points="18,180 ${coords} 722,180" fill="url(#shade)"/>
        <path d="M18 ${y(0)}H722" stroke="#a0b5c9" stroke-dasharray="6 6"/>${splitLine}
        <polyline points="${coords}" stroke="#62e2c2" fill="none" stroke-linejoin="round" stroke-width="2.25" vector-effect="non-scaling-stroke"/>
        <path id="cursor-stem" stroke="#f1c879" stroke-width="1.5"/><ellipse id="cursor-dot" rx="5" ry="5" fill="#f1c879"/>
      </svg>
      <div class="curve-axis"><span>${date(first)} · ${time(first)}</span><span>${date(last)} · ${time(last)}</span></div>
      <label class="curve-control">Inspect a minute
        <input id="inspect-minute" type="range" min="0" max="${i}" value="${i}" step="1">
      </label>
      <output id="mark-readout" for="inspect-minute"></output>
      <p>Times in IST. The horizontal dashed line marks zero change.${boundary>0?" The vertical line marks the next session.":""}</p>`;
  }

  function renderCard(account,full){
    selected=null;
    if(account.stale)return card("Equity history","<p>Restore prices to inspect account performance.</p>");
    const p=summarize(account,times);
    selected=p;
    const journal=p.closed.length?table(["Stock","Entry · IST","Exit · IST","Qty","Entry price","Exit price","Costs","Net change"],p.closed.slice().reverse().map(t=>[
        escapeText(t.symbol),date(t.opened)+" · "+time(t.opened),time(t.closed),t.qty,money(t.entry),money(t.exit),money(t.friction),signed(t.net,money)
      ])):"<p>There are no completed trades in this window.</p>";
    const review= !full&&!sharedMode ? `<div class="row">${button("Verify ledger","verifyLedger")}<span id="ledger-status" role="status"></span></div>`:"";
    const output= !sharedMode && p.closed.length ? button("Download trades CSV","tradeCSV","link"):"";
    return card(full?"Backtest equity change":"Paper equity change",draw(p)+
      `<div class="pnl-totals"><div>Closed trades<strong>${p.closed.length}</strong></div>
       <div>Realized net<strong>${signed(p.realized,money)}</strong></div>
       <div>Open change<strong>${signed(p.openChange,money)}</strong></div>
       <div>Max drawdown<strong>${pct(p.worst)}</strong></div></div>
       <p>Open change includes paid entry costs. Drawdown uses the highest mark before that minute’s charges.</p>`+review)+
      card("Completed trades",output+journal);
  }

  let resize;
  function bind(){
    resize?.disconnect();
    const slider=el("inspect-minute");
    if(!slider||!selected)return;
    const p=selected,{x,y}=coordinates(p);
    const update=()=>{
      const i=Number(slider.value),r=p.series[i];
      el("cursor-stem").setAttribute("d",`M${x(i)} 8V179`);
      const box=el("pnl-line").getBoundingClientRect();
      el("cursor-dot").setAttribute("rx",5*740/Math.max(1,box.width));
      el("cursor-dot").setAttribute("ry",5*186/Math.max(1,box.height));
      el("cursor-dot").setAttribute("cx",x(i));el("cursor-dot").setAttribute("cy",y(r.net));
      const text=`${date(r.stamp)} · ${time(r.stamp)} IST · Equity ${money(r.equity)} · Change ${money(r.net)} · Drawdown ${pct(r.drawdown)}`;
      el("mark-readout").textContent=text;
      slider.setAttribute("aria-valuetext",text);
    };
    resize=new ResizeObserver(update);
    resize.observe(el("pnl-line"));
    slider.addEventListener("input",update);
    el("pnl-line").addEventListener("click",e=>{
      const r=e.currentTarget.getBoundingClientRect();
      slider.value=Math.round(((e.clientX-r.left)*740/r.width-18)/704*Number(slider.max));
      update();
    });
    update();
  }

  function download(){
    if(sharedMode||!selected?.closed.length||![8,11].includes(page))return;
    const decimal=n=>(n/100).toFixed(2);
    const label=page===8?"backtest":"paper";
    const state=page===8?bt:A;
    const lines=["simulation,model,round_trip_bp,symbol,entry_utc,exit_utc,shares,entry_inr,exit_inr,costs_inr,net_inr"];
    for(const trade of selected.closed){
      const fields=[label,state.key,state.cost,trade.symbol,trade.opened,trade.closed,trade.qty,
        decimal(trade.entry),decimal(trade.exit),decimal(trade.friction),decimal(trade.net)];
      if(!D.symbols.includes(trade.symbol)||!times.includes(trade.opened)||!times.includes(trade.closed))throw Error("Invalid replay row");
      lines.push(fields.map(v=>{const s=String(v);return /[",\r\n]/.test(s)?'"'+s.replaceAll('"','""')+'"':s}).join(","));
    }
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([lines.join("\r\n")+"\r\n"],{type:"text/csv;charset=utf-8"}));
    a.download="cyberinvestors-"+label+"-trades.csv";
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
  return {summarize,renderCard,bind,download};
})();
