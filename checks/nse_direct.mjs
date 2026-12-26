import {chromium} from "playwright-core";
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {createInterface} from "node:readline";
import {mkdtempSync,rmSync} from "node:fs";
import {join} from "node:path";
import {tmpdir} from "node:os";
import {scan} from "./accessibility.mjs";

const folder=mkdtempSync(join(tmpdir(),"Quant terminal "));
const nse=join(folder,"incoming");
const engine=spawn("python",["-S","-u","-m","checks.nse_fixture","--nse-direct","--no-browser","--profile",folder,"--folder",nse],{stdio:["ignore","pipe","inherit"]});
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
 await wait(".nseStats");
 assert.equal(await p.locator("#price").innerText(),"222.00");
 assert.match(await p.locator("#basis").innerText(),/Previous session/);
 assert.match(await p.locator("#socketStatus").innerText(),/delay/);
 assert.equal(await p.locator(".pred").count(),0);
 assert.equal(await p.locator("#chartType").isEnabled(),true);
 assert.equal(await p.locator("#prediction [data-outlook]").count(),5);
 await click('[data-outlook="0"]');await wait("#modal[open]");
 assert.match(await p.locator("#popBody").innerText(),/distinct exchange times/);await p.keyboard.press("Escape");
 await click("#chartType");await click("#chartType");
 for(const width of [1440,1280,1024,820,390,320]){
    await p.setViewportSize({width,height:900});await noOverflow("NSE Direct");
    if([1440,390].includes(width))await scan(p,"NSE Direct "+width)
 }
 await p.setViewportSize({width:1440,height:960});
 const choose=async query=>{
   await p.keyboard.press("Control+k");await p.fill("#query",query);
   await p.keyboard.press("Enter");await click("[data-found]");
 };
 await choose("MOCK");await wait(".nseStats");
 assert.equal(await p.locator("#price").innerText(),"123.00");
 assert.match(await p.locator("#directStats").innerText(),/18,000/);
 await click("#pin");await wait("#pin.active");await wait('[data-pick="2"]');
 await view("forecasts");await wait("#detail tbody");
 assert.equal(await p.locator("#snapshot").count(),0);
 assert.match(await p.locator("#detail").innerText(),/Historical check/);
 await scan(p,"NSE daily history");
 await choose("MISSING");
 await p.waitForFunction(()=>document.querySelector("#notices").textContent.includes("offline"));
 assert.equal(await p.locator("#price").innerText(),"—");
 assert.equal(await p.locator(".nseStats").count(),0);
 await view("connections");await click('[data-source="demo"]');await wait('.pred[data-row="4"]');
 assert.equal(await p.locator("#socketStatus").isVisible(),false);
 await view("connections");await p.check("#record");await click('[data-source="direct"]');
 await wait(".nseStats");await wait('[data-pick="2"]');
 assert.equal(await p.locator(".pred").count(),0);
 await view("connections");assert.equal(await p.isChecked("#record"),false);
 assert.deepEqual(errors,[]);console.log("NSE Direct offline browser checks passed")
}finally{engine.kill();await browser.close();rmSync(folder,{recursive:true,force:true})}
