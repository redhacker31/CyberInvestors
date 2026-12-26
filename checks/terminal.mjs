import {chromium} from "playwright-core";
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {createInterface} from "node:readline";
import {mkdtempSync,rmSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {tmpdir} from "node:os";
import {scan} from "./accessibility.mjs";

const folder=mkdtempSync(join(tmpdir(),"Quant terminal "));
const nse=join(folder,"incoming");
const engine=spawn("python",["-S","-u","-m","apps.terminal","--no-browser","--profile",folder,"--folder",nse],{stdio:["ignore","pipe","inherit"]});
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,headless:true});
try{
 let url;
 for await(const line of createInterface({input:engine.stdout})){
  if(line.startsWith("http://127.0.0.1:")){url=line;break}
 }
 assert(url);
 const p=await browser.newPage({viewport:{width:1440,height:960}});
 p.setDefaultTimeout(14000);
 const errors=[];
 p.on("pageerror",e=>{errors.push(e.message);console.log("Page error",e.message)});
 p.on("dialog",d=>d.accept());
 const click=sel=>p.locator(sel).first().click();
 const wait=sel=>p.locator(sel).first().waitFor();
 const view=async name=>{
   if(p.viewportSize().width<=1120)await click("#burger");
   await click('.rail button[data-view="'+name+'"]')
 };
 const noOverflow=async name=>{
   if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))throw Error(name+" overflows at "+p.viewportSize().width)
 };
 await p.goto(url);
 await wait('.pred[data-row="4"]');
 assert.equal(await p.locator("#price").textContent(),"25,543.51");
 assert.equal(await p.locator("#watchItems button.asset").count(),6);
 for(const width of [1440,1280,1024,820,390,320]){
    await p.setViewportSize({width,height:900});await noOverflow("overview");
    if([1440,390].includes(width))await scan(p,"workstation "+width)
 }
 await p.setViewportSize({width:1440,height:960});
 await click('[data-step="15"]');await click("#studies");await click('[data-study="bands"]');await p.keyboard.press("Escape");
 await click("#chartType");await click("#expand");await p.keyboard.press("Escape");
 await click('[data-row="0"]');await wait("#modal[open]");await p.keyboard.press("Escape");
 await click('[data-pick="1"]');await p.waitForFunction(()=>document.querySelector("#ticker").textContent==="BANK NIFTY"&&document.querySelectorAll("#prediction .pred").length===6);
 await p.keyboard.press("Control+k");await p.fill("#query","SBIN");await click("[data-found]");
 await p.waitForFunction(()=>document.querySelector("#ticker").textContent==="SBIN"&&document.querySelectorAll("#prediction .pred").length===6);
 await click("#pin");await p.waitForSelector("#pin.active");
 await view("watchlist");await wait('#manageList [data-pick="6"]');
 await click('[data-remove="6"]');await p.locator('#manageList [data-pick="6"]').waitFor({state:"detached"});
 await view("forecasts");await wait("#snapshot:enabled");
 const download=p.waitForEvent("download");await click("#snapshot");assert.match((await download).suggestedFilename(),/SBIN/);
 await scan(p,"Forecasts");
 // An old response must never populate the chart for another instrument.
 const heldForecast=async()=>{
   let deliver,ready;
   const gate=new Promise(resolve=>{deliver=resolve});
   const received=new Promise(resolve=>{ready=resolve});
   await p.route("**/api/forecast",async route=>{
     const response=await route.fetch();
     ready();
     await gate;
     await route.fulfill({response})
   },{times:1});
   await click("#reload");
   await Promise.race([received,p.waitForTimeout(5500).then(()=>{throw Error("No forecast after refresh")})]);
   return deliver
 };
 await p.waitForSelector("#reload:not(.spin)");
 const release=await heldForecast();
 await click("#pickOther");await click('[data-found="0"]');
 await p.waitForFunction(()=>document.querySelector("#price").textContent==="25,543.51");
 release();await p.waitForTimeout(150);
 assert.equal(await p.locator("#ticker").textContent(),"NIFTY 50");
 assert.equal(await p.locator("#price").textContent(),"25,543.51");
 console.log("Forecasts, stale response rejection and watchlist controls passed");
 await view("journal");await wait("#detail .pad");
 await view("reports");await wait("#dailyFile");
 await p.setInputFiles("#dailyFile",{name:"test.csv",mimeType:"text/csv",buffer:Buffer.from("SYMBOL,SERIES,DATE1,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,CLOSE_PRICE,TTL_TRD_QNTY\nINFY,EQ,02-Jan-2025,100,102,99,101,345\n")});
 await wait("#bookTable td");assert.match(await p.locator("#bookTable").textContent(),/101.00/);await scan(p,"Daily import");
 await view("headlines");await wait("#rssToggle");await scan(p,"News");
 await view("overview");await wait('.pred[data-row="4"]');
 await p.waitForSelector("#reload:not(.spin)");
 const previousFeed=await heldForecast();
 await view("connections");await scan(p,"Data sources");
 await click('[data-source="folder"]');await wait("#emptyGraph");previousFeed();await p.waitForTimeout(150);assert.equal(await p.locator("#price").textContent(),"—");
 writeFileSync(join(nse,"history.csv"),"symbol,interval,timestamp,close\nNIFTY50,1d,2026-01-12,12345.20\nINFY,1d,2026-01-12,997.50\n");
 await p.waitForTimeout(1400);await click("#reload");await p.waitForFunction(()=>document.querySelector("#price").textContent==="12,345.20");
 await view("connections");await click('[data-source="demo"]');await wait('.pred[data-row="4"]');
 console.log("Workspace feed switching, mobile viewports, watchlist, chart, reports and exports passed");
 await view("lab10");await wait("[data-action=START]");await scan(p,"Paper trading");
 await p.selectOption("#cost","1");await click("[data-action=CONFIG]");await wait("[data-action=CONFIG]:enabled");
 await click("[data-action=START]");await click("[data-action=STEP]");await wait("[data-action=PAUSE]:enabled");await click("[data-action=PAUSE]");
 await wait("[data-action=START]");
 for(const w of [1440,390,320]){
   await p.setViewportSize({width:w,height:900});
   for(let n=0;n<15;n++){
     await p.selectOption("#allViews",String(n));await noOverflow("lab "+n)
   }
   for(const name of ["connections","reports","headlines","forecasts","journal","watchlist","overview"]){
     await view(name);await noOverflow(name)
   }
   await view("lab11")
 }
 await click("[data-action=verifyLedger]");
 await p.waitForFunction(()=>document.querySelector("#ledger-status")?.textContent.includes("Verified"));
 console.log("All 15 simulation views, ledger actions and 3 responsive layouts passed");
 if(process.env.CI_TEST_TEAM==="yes"){
    await p.setViewportSize({width:1440,height:960});
    await view("connections");await click("#backendSwitch");
    await wait("#access");await p.fill("#access",process.env.LOCAL_CHECK_TOKEN);
    await p.keyboard.press("Enter");await wait("#stream");
    await view("lab7");await wait("[data-action=queue]");
    await p.selectOption("#allViews","13");await wait("[data-action=sync]");await click("[data-action=sync]");
    await wait("[data-action=sync]:enabled");
    console.log("PostgreSQL bridge, shared research, state refresh and role controls passed")
 }
 assert.deepEqual(errors,[]);
}finally{
 await browser.close();
 engine.kill();rmSync(folder,{recursive:true,force:true})
}
