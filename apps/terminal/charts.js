"use strict";
window.CIChart=(()=>{
 const $=id=>document.getElementById(id), canvas=$("plot"),ctx=canvas.getContext("2d"),tip=$("chartTip");
 const up="#00d97e", down="#ff5c6c",ma1="#ff9e1b",ma2="#38bdf8",vwapColor="#c084fc";
 const num=n=>n==null||!Number.isFinite(n)?"—":n.toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
 const fmtVol=v=>v>=1e7?(v/1e7).toFixed(2)+" Cr":v>=1e5?(v/1e5).toFixed(2)+" L":v>=1e3?(v/1e3).toFixed(1)+" K":String(Math.round(v));
 const stamp=(t,daily)=>daily?new Date(t).toLocaleDateString("en-GB",{timeZone:"Asia/Kolkata",day:"numeric",month:"short"}):new Date(t).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",hour12:false});
 const state={step:5,area:false,fast:true,slow:true,bands:false,vwap:false,rsi:false};
 let doc,rows=[],daily=false,hover=null,axis=[],period=2,hasOhlc=false,hasVol=false,onChange=null;
 function extent(values){
   let lo=Infinity,hi=-Infinity;
   for(const v of values){if(Number.isFinite(v)){if(v<lo)lo=v;if(v>hi)hi=v}}
   return [lo,hi];
 }
 function series(){
   const useMin=!!(doc?.minutes?.length||doc?.minute_ohlc?.length);
   daily=state.step===0||!useMin;
   period=daily?1:state.step;
   const raw=daily?(doc?.daily_ohlc?.length?doc.daily_ohlc:doc?.daily):(doc?.minute_ohlc?.length?doc.minute_ohlc:doc?.minutes);
   const points=raw||[];
   hasOhlc=!!(daily&&(doc?.public||doc?.daily_ohlc?.length)||!daily&&doc?.minute_ohlc?.length);
   let last,out=[];
   // Step 1: Aggregate into timeframe buckets preserving genuine OHLCV when supplied.
   for(const entry of points){
     const [at,p,op,hi,lo,vol]=entry;
     const ts=Date.parse(at),delta=ts-last;
     const broken=last!==undefined&&(daily?delta>7*86400000:delta!==60000);
     const slot=daily?ts:Math.floor((ts/60000-226)/period);
     const o=hasOhlc&&Number.isFinite(op)?op:p;
     const h=hasOhlc&&Number.isFinite(hi)?hi:p;
     const l=hasOhlc&&Number.isFinite(lo)?lo:p;
     const v=Number.isFinite(vol)&&vol>0?vol:0;
     if(broken||out.at(-1)?.slot!==slot){
       out.push({slot,ts,open:o,high:h,low:l,close:p,vol:v,broken});
     }else{
       const a=out.at(-1);
       a.high=Math.max(a.high,h);a.low=Math.min(a.low,l);a.close=p;a.ts=ts;a.vol+=v;
     }
     last=ts;
   }
   // Step 2: Compute EMA 9, SMA 20, Bollinger Bands, VWAP, and RSI 14 on the displayed timeframe bars.
   let ema=null,values=[],diffs=[],cumPV=0,cumV=0,prevClose=null,prevDay=null;
   for(const a of out){
     const dayKey=new Date(a.ts).toLocaleDateString("en-CA",{timeZone:"Asia/Kolkata"});
     if(a.broken){ema=null;values=[];diffs=[];prevClose=null}
     if(a.broken||(!daily&&dayKey!==prevDay)){cumPV=0;cumV=0}
     ema=ema==null?a.close:ema+(a.close-ema)*0.2;
     values.push(a.close);if(values.length>20)values.shift();
     a.ema=values.length>=9?ema:null;
     if(values.length===20){
       a.sma=values.reduce((s,x)=>s+x,0)/20;
       const sd=Math.sqrt(values.reduce((s,x)=>s+(x-a.sma)**2,0)/20);
       a.max=a.sma+2*sd;a.min=a.sma-2*sd;
     }
     if(a.vol>0){
       const tp=(a.high+a.low+a.close)/3;
       cumPV+=tp*a.vol;cumV+=a.vol;
       a.vwap=cumV>0?cumPV/cumV:null;
     }else a.vwap=null;
     if(prevClose!=null){
       diffs.push(a.close-prevClose);if(diffs.length>14)diffs.shift();
       if(diffs.length===14){
         const tot=diffs.reduce((s,d)=>s+Math.abs(d),0);
         a.rsi=tot?100*diffs.reduce((s,d)=>s+Math.max(d,0),0)/tot:50;
       }else a.rsi=null;
     }else a.rsi=null;
     prevClose=a.close;prevDay=dayKey;
   }
   rows=out.slice(daily?-100:period===1?-110:-140);
   hasVol=rows.some(r=>r.vol>0);
 }
 function legend(i){
   const r=rows[i];if(!r){$("legend").textContent="";return}
   const parts=[];
   for(const [on,color,name,v] of [
     [state.fast,ma1,"EMA 9",r.ema],
     [state.slow,ma2,"SMA 20",r.sma],
     [state.bands,ma2,"BB 20",r.max],
     [state.vwap&&hasVol,vwapColor,"VWAP",r.vwap],
     [state.rsi,"#ffcf87","RSI 14",r.rsi]
   ]){
     if(on)parts.push('<span><i class="sw" style="background:'+color+'"></i>'+name+' <b style="color:'+color+'">'+num(v)+'</b></span>')
   }
   if(hasVol&&r.vol>0)parts.push('<span>Vol <b>'+fmtVol(r.vol)+'</b></span>');
   $("legend").innerHTML=parts.join("")||'<span>Close prices</span>';
 }
 function draw(){
   const box=canvas.getBoundingClientRect(),W=box.width,H=box.height;
   if(!W||!H)return;
   const dpr=Math.min(3,window.devicePixelRatio||1);
   canvas.width=W*dpr;canvas.height=H*dpr;ctx.scale(dpr,dpr);
   const n=rows.length;
   if(!n){tip.hidden=true;return}
   const left=6,right=W-(W<440?70:82),top=12;
   const showRsi=state.rsi&&rows.some(r=>r.rsi!=null)&&H>=210;
   const rsiH=showRsi?54:0,base=H-32-rsiH-(showRsi?10:0);
   const last=rows[n-1],span=right-left;
   const axisVals=rows.flatMap(r=>[r.high,r.low,state.fast?r.ema:null,state.slow?r.sma:null,state.bands?r.max:null,state.bands?r.min:null,state.vwap&&hasVol?r.vwap:null]);
   const [rawLow,rawHigh]=extent(axisVals);
   if(!Number.isFinite(rawLow)||!Number.isFinite(rawHigh)){tip.hidden=true;return}
   const pad=Math.max(.015,(rawHigh-rawLow)*.085);
   const rough=(rawHigh-rawLow+2*pad)/5,baseTick=10**Math.floor(Math.log10(rough));
   const tick=baseTick*([1,1.5,2,2.5,3,4,5,6,8,10].find(d=>d*baseTick>=rough)||10);
   const lo=rawLow-pad,hi=rawHigh+pad;
   const y=v=>top+(hi-v)*(base-top)/(hi-lo);
   const width=span/Math.max(n,5);
   const a=rows[0].ts,b=last.ts;
   const x=t=>left+width*.5+(t-a)/Math.max(1,b-a)*(span-width-5);
   axis=rows.map(r=>x(r.ts));
   function line(x1,y1,x2,y2,c,w=1,style=[]){
     ctx.strokeStyle=c;ctx.setLineDash(style);ctx.lineWidth=w;ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();ctx.setLineDash([])
   }
   function text(v,tx,ty,align="left",color="#9ba6b5"){
     ctx.fillStyle=color;ctx.textAlign=align;ctx.textBaseline="middle";ctx.fillText(v,tx,ty)
   }
   ctx.font='600 10.5px "Cascadia Mono",Consolas,monospace';
   for(let p=Math.ceil(lo/tick)*tick;p<=hi;p+=tick){
     const yy=y(p);
     line(left,yy,right+2,yy,"#161b24",.85,[3,4]);
     if(Math.abs(yy-y(last.close))>16)text(num(p),W-5,yy,"right");
   }
   const maxTicks=Math.min(n,Math.max(3,Math.floor(span/93)));
   const usedLabels=new Set();
   for(let j=0;j<maxTicks;j++){
     const target=a+(b-a)*j/(maxTicks-1||1);
     const t=daily||j===0||j===maxTicks-1||b-a<maxTicks*300000?target:Math.round(target/300000)*300000;
     const label=stamp(t,daily);
     if(usedLabels.has(label)&&j!==maxTicks-1)continue;
     usedLabels.add(label);
     const xx=x(t);
     line(xx,top,xx,showRsi?H-32:base,"#141922",.8,[3,5]);
     text(label,xx,(showRsi?H-32:base)+19,j===0?"left":j===maxTicks-1?"right":"center")
   }
   if(hasVol){
     const maxV=extent(rows.map(r=>r.vol))[1]||1;
     const vBand=Math.max(20,(base-top)*0.22);
     const bw=Math.max(1.4,Math.min(14,width*.68));
     rows.forEach((r,i)=>{
       if(r.vol<=0)return;
       const h=r.vol/maxV*vBand;
       ctx.fillStyle=r.close>=r.open?"#00d97e38":"#ff5c6c38";
       ctx.fillRect(axis[i]-bw/2,base-h,bw,h);
     });
   }
   const curve=(key,color,fill=false,lw=1.45,mapY=y)=>{
     const gradient=ctx.createLinearGradient(0,top,0,base);
     gradient.addColorStop(0,"#ff9e1b38");gradient.addColorStop(1,"#ff9e1b02");
     let start=null,end;
     function finish(){
       if(start==null)return;
       ctx.strokeStyle=color;ctx.lineWidth=lw;ctx.lineJoin="round";ctx.stroke();
       if(fill){ctx.lineTo(end,base);ctx.lineTo(start,base);ctx.closePath();ctx.fillStyle=gradient;ctx.fill()}
       start=null
     }
     rows.forEach((r,i)=>{
       if(r.broken||r[key]==null)finish();
       if(r[key]==null)return;
       const xx=axis[i],yy=mapY(r[key]);
       if(start===null){start=xx;ctx.beginPath();ctx.moveTo(xx,yy)}else ctx.lineTo(xx,yy);
       end=xx;
     });
     finish()
   };
   if(state.bands){curve("max","#a78bfa88");curve("min","#a78bfa88")}
   const area=state.area||(period===1&&!hasOhlc);
   if(area){
     curve("close","#ff9e1b",true,2.1);
     ctx.beginPath();ctx.fillStyle="#ffcf87";ctx.arc(axis[n-1],y(last.close),3.4,0,Math.PI*2);ctx.fill()
   }else{
     const bw=Math.max(1.6,Math.min(16,width*.72));
     rows.forEach((r,i)=>{
       const c=r.close>=r.open?up:down,xx=axis[i];
       line(xx,y(r.high),xx,y(r.low),c,1.15);
       ctx.fillStyle=c;ctx.fillRect(xx-bw/2,y(Math.max(r.open,r.close)),bw,Math.max(1.6,Math.abs(y(r.close)-y(r.open))))
     })
   }
   if(state.slow)curve("sma",ma2);
   if(state.fast)curve("ema",ma1);
   if(state.vwap&&hasVol)curve("vwap",vwapColor,false,1.35);
   if(showRsi){
     const rt=base+10,rb=rt+rsiH,ry=v=>rb-(v/100)*rsiH;
     line(left,rt,right,rt,"#283040",1);
     line(left,ry(70),right,ry(70),"#ff5c6c77",.8,[3,3]);
     line(left,ry(30),right,ry(30),"#00d97e77",.8,[3,3]);
     text("RSI",left+2,rt+8,"left","#7e8b9e");
     text("70",W-5,ry(70),"right","#7e8b9e");
     text("30",W-5,ry(30),"right","#7e8b9e");
     curve("rsi","#ffcf87",false,1.4,ry);
   }
   const refClose=doc?.quote?.prev??(rows.length>1?rows[rows.length-2].close:rows[0].open);
   const c=last.close>=refClose?up:down,py=y(last.close);
   line(left,py,right+5,py,c,.9,[4,4]);
   ctx.fillStyle=c;ctx.beginPath();ctx.roundRect(right+3,py-10,W-right-4,20,2);ctx.fill();
   ctx.font='700 10.5px "Cascadia Mono",Consolas,monospace';text(num(last.close),(W+right+2)/2,py+1,"center","#050608");
   if(hover!=null&&rows[hover]){
     const r=rows[hover],xx=axis[hover],yy=y(r.close);
     line(xx,top,xx,showRsi?H-32:base,"#ff9e1b99",1,[3,3]);line(left,yy,right,yy,"#ff9e1b99",1,[3,3]);
     const kind=area?" · Close "+num(r.close):hasOhlc?(daily?" · Daily candle":" · OHLC candle"):" · Sampled closes";
     const lines=[stamp(r.ts,daily)+" IST"+kind];
     if(!area){lines.push("Open "+num(r.open),"High "+num(r.high),"Low  "+num(r.low),"Last "+num(r.close))}
     if(hasVol&&r.vol>0)lines.push("Vol  "+fmtVol(r.vol));
     if(state.vwap&&r.vwap!=null)lines.push("VWAP "+num(r.vwap));
     if(state.rsi&&r.rsi!=null)lines.push("RSI  "+num(r.rsi));
     tip.textContent="";
     lines.forEach((ln,idx)=>{if(idx)tip.append(document.createElement("br"));tip.append(document.createTextNode(ln))});
     tip.hidden=false;tip.style.left=Math.max(0,Math.min(W-tip.offsetWidth,xx>W/2?xx-tip.offsetWidth-10:xx+10))+"px";tip.style.top="12px";
     canvas.setAttribute("aria-label",lines.join(" "));
   }else tip.hidden=true;
   legend(hover??n-1);
 }
 function set(data,reset=false){
   doc=data;hover=null;axis=[];tip.hidden=true;series();draw();legend(rows.length-1);
   if(reset)canvas.setAttribute("aria-label","Price history. Use left and right arrows to inspect each period.");
   const area=state.area||(period===1&&!hasOhlc);
   $("chartType").disabled=period===1&&!hasOhlc;
   $("chartType").title=hasOhlc?(area?"Show candles":"Show price line"):period===1?"Only closing prices supplied at this interval":area?"Show sampled candles":"Show price line";
   const hasDaily=!!(doc?.daily?.length||doc?.daily_ohlc?.length),hasMin=!!(doc?.minutes?.length||doc?.minute_ohlc?.length);
   $("timeframes").innerHTML=doc?.public?'<button class="selected" data-step="0">1D · 3 mo</button>':[1,2,5,15,0].map(n=>'<button class="'+((daily?0:state.step)===n?"selected":"")+'" data-step="'+n+'" '+((!n&&!hasDaily||n&&!hasMin)?"disabled":"")+'>'+(n?n+'m':'1D')+'</button>').join("");
 }
 function applyPrefs(saved){
   if(!saved||typeof saved!=="object")return;
   if([0,1,2,5,15].includes(saved.step))state.step=saved.step;
   for(const k of ["area","fast","slow","bands","vwap","rsi"])if(typeof saved[k]==="boolean")state[k]=saved[k];
 }
 function notify(){onChange?.({...state})}
 $("timeframes").onclick=e=>{if(e.target.dataset.step!=null){state.step=Number(e.target.dataset.step);set(doc);notify()}};
 $("chartType").onclick=()=>{state.area=!state.area;set(doc);notify()};
 canvas.onpointermove=e=>{if(!axis.length)return;let px=e.clientX-canvas.getBoundingClientRect().left;const i=axis.reduce((j,v,k)=>Math.abs(v-px)<Math.abs(axis[j]-px)?k:j,0);if(i!==hover){hover=i;draw()}};
 canvas.onpointerleave=canvas.onblur=()=>{hover=null;draw()};
 canvas.onkeydown=e=>{if(["ArrowLeft","ArrowRight"].includes(e.key)){e.preventDefault();hover=Math.min(rows.length-1,Math.max(0,(hover??rows.length-1)+(e.key==="ArrowRight"?1:-1)));draw()}};
 new ResizeObserver(draw).observe(canvas);
 return {set,state,applyPrefs,onChange:fn=>{onChange=fn},draw:()=>set(doc),notify};
})();
