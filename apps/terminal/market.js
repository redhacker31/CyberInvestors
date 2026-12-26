"use strict";
window.fyersMarket=(()=>{
 const wire=key=>key==="NSE_INDEX|Nifty 50"?"NSE:NIFTY50-INDEX":key==="NSE_INDEX|Nifty Bank"?"NSE:NIFTYBANK-INDEX":"NSE:"+key.slice(4)+"-EQ";
 const reverse=new Map(), ticks=new Map();
 let frame,port,state="off",generation=0,session=0,latest=0,notify=()=>{},timer;
 const states={
  off:"Disconnected",opening:"Opening FYERS data socket…",ready:"Waiting for FYERS…",
  connected:"Connected · Waiting for fresh prices",price:"Data socket active",lost:"Disconnected · Waiting to reconnect",
  missing:"Web SDK unavailable. Recheck your Windows package.",rejected:"Data connection failed. Check permissions and sign in again.",
  waiting:"No recent tick. Check the trading session, connection or sign-in."
 };
 function info(){
   return states[state==="price"&&Date.now()-latest>=10000?"waiting":state]+(latest?" · Last receipt "+new Date(latest).toLocaleTimeString("en-GB",{timeZone:"Asia/Kolkata",hour12:false})+" IST":"")
 }
 function stop(){
   session++;generation=0;latest=0;state="off";
   clearTimeout(timer);port?.close();frame?.remove();port=frame=null;ticks.clear();reverse.clear()
 }
 function subscribe(keys){
   const names=[...new Set(keys)].map(wire).sort();
   if(!port||names.join(",")===[...reverse.keys()].sort().join(","))return;
   reverse.clear();keys.forEach(key=>reverse.set(wire(key),key));
   for(const key of ticks.keys())if(!keys.includes(key))ticks.delete(key);
   port.postMessage({symbols:names});
 }
 function parse(m,now=Date.now()){
   const key=reverse.get(m.symbol),price=Number(m.ltp),prev=Number(m.prev_close_price);
   if(!key||!(price>0&&price<1e10))return;
   const exchange=Number(m.exch_feed_time||m.last_traded_time||0);
   const verified=exchange>0;
   if(!verified&&(!m.symbol.endsWith("-INDEX")||exchange!==0))return;
   const time=verified?(exchange>1e12?exchange:exchange*1000):now;
   const ist=new Date(time+19800000),minutes=ist.getUTCHours()*60+ist.getUTCMinutes();
   const age=now-time;
   const closes=time+(930-minutes)*60000-ist.getUTCSeconds()*1000-ist.getUTCMilliseconds();
   if(now>=closes)return;
   if(!Number.isFinite(age)||age< -2000||age>=10000||minutes<555||minutes>=930||![1,2,3,4,5].includes(ist.getUTCDay()))return;
   if(ticks.get(key)?.time>time)return;
   const change=Number(m.chp);
   ticks.set(key,{price,prev:prev>0?prev:null,change:Number.isFinite(change)?change:null,time,
     at:new Date(time).toISOString(),verified,expires:Math.min(now+10000,time+10000,closes)});
   latest=now;state="price";
 }
 function get(key){
   const row=ticks.get(key);
   if(row&&Date.now()<row.expires&&Date.now()>=row.time-2000)return row;
   ticks.delete(key)
 }
 function start(config,keys,api,changed){
   if(config.mode!=="fyers"||config.market==="ACCESS_STOPPED"){stop();return}
   if(generation===config.generation){subscribe(keys);return}
   stop();notify=changed;generation=config.generation;const id=session;
   state="opening";
   const channel=new MessageChannel();
   port=channel.port1;frame=document.createElement("iframe");frame.hidden=true;
   frame.setAttribute("sandbox","allow-scripts");frame.title="Private FYERS market data";
   port.onmessage=async({data})=>{
     if(session!==id)return;
     if(data.state==="price"){parse(data.tick);return}
     if(!Object.hasOwn(states,data.state))return;
     state=data.state;
     if(state==="ready"){
       try{
        const {access}=await api("fyers-stream");
        if(session!==id)return;
        port.postMessage({access});
       }catch{if(session===id)state="rejected"}
     }
     if(["rejected","lost","missing"].includes(state))ticks.clear();
     if(session===id)notify()
   };
   frame.onload=()=>{if(id===session)frame.contentWindow.postMessage("CI-feed","*",[channel.port2])};
   frame.src="/stream.html";document.body.append(frame);subscribe(keys);
   timer=setTimeout(()=>{if(id===session&&["opening","ready","connected"].includes(state)){state="waiting";notify()}},18000)
 }
 return {start,stop,get,info};
})();
