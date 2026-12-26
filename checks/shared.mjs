import {scan} from './accessibility.mjs';
// All actions below are for the throwaway verification database only.
import {chromium} from "playwright-core";
if(process.env.DISPOSABLE_REPLAY!=="yes"||!process.env.LOCAL_CHECK_TOKEN)throw Error("Disposable test required")
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,headless:true});
try {
 const p=await browser.newPage({viewport:{width:1440,height:960}});
 p.setDefaultTimeout(15000);
 const errors=[];
 p.on("pageerror",e=>errors.push(e.message));
 p.on("response",r=>{if(r.status()>=400&&!(r.status()===401&&r.url().endsWith("/terminal/state")))errors.push(r.url().split("?")[0]+" "+r.status())});
 p.on("dialog",d=>d.accept("Synthetic verification"));
 let frames=0;
 await p.addInitScript(()=>{
   const RealSocket=window.WebSocket;
   window.WebSocket=class extends RealSocket {constructor(...args){super(...args);window.testConnection=this;}};
 });
 p.on("websocket",ws=>ws.on("framereceived",()=>frames++));
 const b=a=>p.locator('[data-action="'+a+'"]').first();
 const click=a=>b(a).click();
 const wait=a=>b(a).waitFor();
 await p.goto("http://127.0.0.1:18134/");
 await p.setViewportSize({width:320,height:640});
 await p.fill("#access","synthetic-invalid-session");
 await p.keyboard.press("Enter");
 await p.getByRole("alert").filter({hasText:"valid bearer"}).waitFor();
 if(await p.inputValue("#access"))throw Error("Uncleared credentials");
 await scan(p,"login error");
 await p.setViewportSize({width:1440,height:960});
 await p.fill("#access",process.env.LOCAL_CHECK_TOKEN);
 await p.getByText("Connect",{exact:true}).click();
 await p.getByText("Connected",{exact:true}).waitFor();
 const before=frames;
 await p.evaluate(()=>window.testConnection.close());
 await p.getByText("Reconnecting",{exact:true}).waitFor();
 await p.getByText("Connected",{exact:true}).waitFor();
 if(frames<=before)throw Error("No new SYNC");
 console.log("Stream reconnect passed");
 await p.screenshot({path:"artifacts/shared.png",fullPage:true});
 for(const width of [1440,640,390,320]){
   await p.setViewportSize({width,height:920});
   for(let n=0;n<15;n++){
     if(width<=640){await b("view"+n).focus();await p.keyboard.press("Enter");}
     else await click("view"+n);
await scan(p,"shared "+width+" "+n);
     if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error("Overflow "+n);
     if(await p.locator("h1").textContent()!==(await p.locator("nav button").nth(n).textContent()).slice(2))throw Error("Navigation "+n);
   }
 }
 console.log("Authenticated terminal passed 60 layout checks");
 await p.setViewportSize({width:1320,height:960});
 await click("view8");await p.selectOption("#cost","1");await p.locator("#inspect-minute").press("Home")
 if(await p.locator('[data-action="tradeCSV"],[data-action="verifyLedger"]').count())throw Error("Local export enabled in shared session");
 await click("view0");await click("watchSIM.A");
 await p.getByText("✓ SIM.A",{exact:true}).waitFor();
 await click("view7");await p.selectOption("#horizon","All four");
 await click("queue");await p.getByText("Inspect",{exact:true}).first().waitFor({timeout:60000});
 await p.getByText("Inspect",{exact:true}).first().click();
 await p.getByText("Diagnostic Brier").waitFor();
 await p.getByText(/Matched cases across both families/).waitFor();
 const download=p.waitForEvent("download");await p.getByText("JSON",{exact:true}).first().click();await download;
 console.log("Queue, worker, review and export passed");
 await click("view10");await p.selectOption("#cost","1");await click("CONFIG");await p.waitForFunction(()=>A.cost===1);
 // Re-render while a command is in flight, as a stream invalidation can do.
 await p.evaluate(()=>{
   setBusy(true);
   try {
     render();
     if(!document.querySelector('[data-action="START"]').disabled)throw Error("Action exposed while busy");
   } finally {setBusy(false)}
 });
 await click("START");await wait("STEP");await click("STEP");
 await p.waitForFunction(()=>A.fills.length>0);
 await click("KILL");await wait("RESUME");await click("RESUME");await wait("PAUSE");await click("PAUSE");await wait("START")
if(await p.locator('[data-action="RESET"]').count())throw Error("Reset offered while holding shares");
 await click("view3");
 const issue=p.waitForEvent("download");await p.getByText("Download issued forecast").click();await issue;
 await click("view10");await click("KILL");await wait("RESUME");
 if(frames<2||errors.length)throw Error(JSON.stringify({frames,errors}));
 console.log("Paper controls, issue export, watchlist and stream passed");
}finally{await browser.close()}
