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
const clock=join(folder,"clock");
const tick=seconds=>writeFileSync(clock,String(seconds));tick(0);
const engine=spawn("python",["-S","-u","-m","checks.public_session",clock,"--nse-direct","--no-browser","--profile",folder,"--folder",nse],{stdio:["ignore","pipe","inherit"]});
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
 let requests=0;
 p.on("request",r=>{if(r.url().endsWith("/api/direct"))requests++});
 await p.clock.install({time:new Date("2026-01-14T10:00:00+05:30")});
 await p.goto(url);
 await wait(".nseStats");
 const n=async()=>p.locator("#prediction .call").count();
 assert.equal(await n(),3);
 assert.match(await p.innerText("#basis"),/Delayed/);
 await p.keyboard.press("Control+k");await p.fill("#query","MOCK");await p.keyboard.press("Enter");await click("[data-found]");await wait(".nseStats");
 await click("#pin");await wait('[data-pick="2"]');await wait("#pin.active");
 const advance=async seconds=>{
    const before=requests;
    tick(seconds);await p.clock.fastForward(60000);
    await wait("#reload:not(.spin)");
    assert.equal(requests,before+1);
 };
 for(let i=1;i<=6;i++){
   await advance(i*60);
   assert.equal(await n(),i<3?3:i<6?4:5);
 }
 assert.equal(await p.locator("#prediction .call.up").count(),5);
 for(const i of [0,1,2]){
    await click('[data-pick="'+i+'"]');await wait(".nseStats");
    assert.equal(await n(),5);
    assert.equal(await p.locator("#prediction .call.down").count(),i===1?2:0);
 }
 await click("#prediction [data-outlook='0']");await wait("#modal[open]");
 assert.match(await p.innerText("#popBody"),/10:09:00 IST/);
 await p.keyboard.press("Escape");await scan(p,"Five public estimates");
 await click("#prediction [data-outlook='4']");await wait("#modal[open]");assert.match(await p.innerText("#popBody"),/46 daily closes/);await p.keyboard.press("Escape");
 for(const s of [420,480,540,600,660]){
    await advance(s);assert.equal(await n(),3);
    if(s===600)assert.match(await p.innerText("#basis"),/Daily close/);
 }
 assert.deepEqual(errors,[]);
 console.log("Public outlook browser simulation passed. Five windows for equity and both indices, delayed updates, stale, outage and recovery.")
}finally{engine.kill();await browser.close();rmSync(folder,{recursive:true,force:true})}
