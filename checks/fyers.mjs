// Offline protocol exercise. No live login or network access.
import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {chromium} from 'playwright-core';
import {scan} from './accessibility.mjs';
const local=spawn('python',['-S','-m','checks.fyers_sample'],{stdio:['ignore','pipe','inherit']});
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH, headless:true});
try{
 let url;
 for await(const line of createInterface({input:local.stdout})){if(line.startsWith('http://127.0.0.1:')){url=line;break}}
 assert(url);
 const p=await browser.newPage({viewport:{width:1430,height:930}});
 const errors=[];
 p.setDefaultTimeout(24000);
 p.on("pageerror",e=>{console.log("Issue",e.message);errors.push(e.message)});
 p.on("console",m=>{if(m.type()==="error"&&m.text().includes("Content Security Policy"))console.log(m.text().slice(0,130))});
 const host=new URL(url).origin;
 await p.route("**/*",async route=>{
   const address=new URL(route.request().url());
   if(address.origin!==host){errors.push("External call");return route.abort()}
   if(address.pathname==="/vendor.js"){
     // Mock the documented Web SDK interface, including timestamps on equity updates.
     const data="window.fyersDataSocket={getInstance(a){if(!a.startsWith('TESTAPP-100:'))throw Error('Missing app');const f={};return {on(n,h){f[n]=h},connect(){f.connect()},mode(){},unsubscribe(){},subscribe(items){window.inject=(symbol,price,stamp)=>f.message({type:symbol.endsWith('INDEX')?'if':'sf',symbol,ltp:price,exch_feed_time:stamp,prev_close_price:1000,chp:2});for(const s of items)window.inject(s,s.endsWith('INDEX')?12345.67:1020,Math.floor(Date.now()/1000))}}}}";
     return route.fulfill({contentType:"text/javascript",body:data});
   }
   return route.continue()
 });
 await p.clock.setFixedTime(new Date('2026-01-14T11:45:08+05:30'));
 await p.goto(url);await p.waitForSelector("#prediction .call");
 const settings=()=>p.click(".rail [data-view=connections]");
 await settings();
 await p.fill("#fyId","TESTAPP-100");
 const start=async()=>{await p.click("#fyStart");await p.waitForSelector("#fyURL");return new URL(await p.getAttribute("#fyURL","href"))};
 const sign=async (u,state)=>{
   const callback=new URL(u.searchParams.get("redirect_uri"));
   callback.searchParams.set("state",state);callback.searchParams.set("auth_code","test-only");
   await p.fill("#fyReturn",callback.href);await p.fill("#fySecret","offline-test-only");await p.click("#fyConnect")
 };
 const first=await start();
 assert.equal(first.hostname,"api-t1.fyers.in");
 await sign(first,"incorrect-state");
 await p.waitForFunction(()=>document.querySelector("#fyResult")?.textContent.includes("does not match"));
 assert.equal(await p.inputValue("#fySecret"),"");
 assert.match(await p.innerText("#feed"),/Demo/);
 const second=await start();
 await p.check("#record");
 await sign(second,second.searchParams.get("state"));
 await p.waitForFunction(()=>document.querySelector("#feed").innerText.includes("FYERS"));
 await p.waitForFunction(()=>document.querySelector("#basis").textContent.includes("Live"));
 assert.equal(await p.innerText("#price"),"12,345.67");
 const five=()=>p.waitForFunction(()=>document.querySelectorAll("#prediction .call").length===5);
 await five();
 await scan(p,'FYERS connected');
 await p.click("#watchItems [data-pick='1']");await five();
 assert.equal(await p.innerText("#ticker"),"BANK NIFTY");
 await p.keyboard.press("Control+k");await p.fill("#query","SAMPLE");await p.click("[data-found]");
 await five();await p.waitForFunction(()=>document.querySelector("#price").textContent==="1,020.00");
 assert.equal(await p.innerText("#ticker"),"SAMPLE");
 const frame=p.frames().find(f=>f.url().endsWith("/stream.html"));
 assert(frame);
 await frame.evaluate(()=>{window.inject("NSE:SAMPLE-EQ",9945,Math.floor(Date.now()/1000)-11);window.inject("NSE:OTHER-EQ",4321,Math.floor(Date.now()/1000))});
 await p.waitForTimeout(1250);assert.equal(await p.innerText("#price"),"1,020.00");
 await p.clock.setFixedTime(new Date('2026-01-14T11:45:22+05:30'));
 await p.waitForFunction(()=>!document.querySelector("#basis").textContent.includes("Live"));
 assert.notEqual(await p.innerText("#price"),"1,020.00");
 await p.click(".rail [data-view=journal]");await p.waitForSelector("#detail tbody tr");assert.equal(await p.locator("#detail tbody tr").count(),5);
 await settings();await p.click("#fyEnd");
 await p.waitForFunction(()=>document.querySelector("#feed").innerText.includes("Demo"));
 assert.equal(await p.locator("iframe").count(),0);
 assert.deepEqual(errors,[]);
 if(existsSync("runtime/fyers-web-1.3.0.js")){
   // Use the packaged Web SDK with a local, non-network transport to verify initialization.
   const sdk=await browser.newPage();
   sdk.setDefaultTimeout(9000);
   await sdk.route("**/*",r=>new URL(r.request().url()).origin===host?r.continue():r.abort());
   await sdk.addInitScript(()=>{
     window.WebSocket=class{
       constructor(url){window.connectionAttempt=new URL(url).hostname}
       close(){} send(){} addEventListener(){}
     }
   });
   await sdk.goto(url);
   await sdk.evaluate(()=>{
     const iframe=document.createElement("iframe");
     iframe.setAttribute("sandbox","allow-scripts");
     iframe.src="/stream.html";
     iframe.onload=()=>{
       const pipe=new MessageChannel();
       pipe.port1.onmessage=({data})=>{
          if(data.state==="ready"){
             pipe.port1.postMessage({symbols:["NSE:NIFTY50-INDEX"]});
             const dummy=btoa(JSON.stringify({hsm_key:"offline-fixture",exp:2000000000}));
             pipe.port1.postMessage({access:"TESTAPP-100:test."+dummy+".none"})
          }
       };
       iframe.contentWindow.postMessage("CI-feed","*",[pipe.port2])
     };
     document.body.append(iframe)
   });
   await sdk.waitForSelector("iframe",{state:"attached"});
   const child=await sdk.locator('iframe').elementHandle().then(handle=>handle.contentFrame());
   await child.waitForFunction(()=>window.connectionAttempt==="socket.fyers.in",null,{polling:100});
   console.log("Bundled FYERS SDK initialized inside the sandbox with a local WebSocket substitute.");
   await sdk.close()
 }
 console.log("FYERS fixture passed state rejection, sign-in, stream isolation, both indices, EQ, freshness, five horizons, journal and disconnect.");
}finally{local.kill();await browser.close()}
