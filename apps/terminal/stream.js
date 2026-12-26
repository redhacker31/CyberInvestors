"use strict";
// Runs in an opaque sandbox. The parent transfers exactly one private message port.
(()=>{
 // The Web SDK can print session metadata. Silence its diagnostics in this isolated frame.
 for(const name of ["log","debug","error","info","warn","trace","dir","table"])console[name]=()=>{};
 let port,feed,opened=false,symbols=[];
 const send=(state,tick)=>port?.postMessage({state,tick});
 const update=()=>{
   if(!opened||!symbols.length)return;
   feed.subscribe(symbols,false,1);
   feed.mode(feed.FullMode,1);
 };
 function message(value){
   const messages=Array.isArray(value)?value:[value];
   for(const m of messages){
     if(!m||typeof m!=="object")continue;
     if(m.s==="error"||Number(m.code)<0){send("rejected");continue}
     if(!["if","sf"].includes(m.type)||!symbols.includes(m.symbol))continue;
     const {symbol,ltp,chp,prev_close_price,exch_feed_time,last_traded_time}=m;
     send("price",{symbol,ltp,chp,prev_close_price,exch_feed_time,last_traded_time});
   }
 }
 window.addEventListener("message",event=>{
   if(port||event.source!==parent||event.origin!==location.origin||event.data!=="CI-feed"||!event.ports.length)return;
   port=event.ports[0];
   port.onmessage=({data})=>{
     try{
       if(data.access&&!feed){
         const factory=window.fyersDataSocket;
         if(!factory){send("missing");return}
         feed=factory.getInstance(data.access);
         feed.on("connect",()=>{opened=true;send("connected");update()});
         feed.on("message",message);
         feed.on("error",()=>send("rejected"));
         feed.on("close",()=>{opened=false;send("lost")});
         feed.autoreconnect?.(5);
         feed.connect();
       }
       if(data.symbols){
         if(opened&&symbols.length)feed.unsubscribe(symbols,false,1);
         symbols=data.symbols;
         update();
       }
     }catch{send("rejected")}
   };
   send("ready");
 });
})();
