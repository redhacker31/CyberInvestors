import {readFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {scan} from './accessibility.mjs';
// Use a disposable account only. The walkthrough exercises reset, kill and resume.
import {chromium as driver} from "playwright-core";
if (process.env.DISPOSABLE_REPLAY!=="yes") throw Error("Use an isolated test profile");
let browser=await driver.launch({headless:true,executablePath:process.env.CHROMIUM_PATH});
try {
let p=await browser.newPage({viewport:{width:1440,height:960}})
p.setDefaultTimeout(4000)
let errs=[]
p.on("pageerror",e=>errs.push(String(e)))
p.on("response",r=>{if(r.status()>=400)errs.push("HTTP "+r.status())})
p.on("console",m=>{if(m.type()==="error")console.log(m.text())})
await p.goto("http://127.0.0.1:18133/")
await p.waitForSelector("h1")
await p.keyboard.press("Tab")
if(!await p.locator(".skip").evaluate(el=>el===document.activeElement&&getComputedStyle(el).outlineStyle!=="none"))throw Error("Skip link focus")
await p.keyboard.press("Enter")
if(!await p.locator("#content").evaluate(el=>el===document.activeElement))throw Error("Skip navigation")

await p.screenshot({path:"artifacts/terminal.png",fullPage:true})
const cases=await p.evaluate(()=>{
 let n=0;
 for(const group of Object.values(D.tests))for(const scenario of Object.values(group)){
   const result=performancePanel.summarize(scenario,times);
   if(result.total!==scenario.equity-10000000||result.realized!==result.total||result.openChange!==0||
      result.closed.length*2!==scenario.fills.length||result.series.length!==scenario.history.length||
      result.closed.reduce((sum,f)=>sum+f.friction,0)!==scenario.fees||
      result.closed.some(t=>(t.exit-t.entry)*t.qty-t.friction!==t.net))throw Error("Unreconciled performance");
   n++;
 }
 return n
});
assert.equal(cases,16)
console.log("Reconciled all 16 backtests, realized returns and fees")

async function click(a){await p.locator('[data-action="'+a+'"]').first().click()}
async function wait(a){await p.locator('[data-action="'+a+'"]').first().waitFor()}
for (const w of [1440,640,390,320]) {
await p.setViewportSize({width:w,height:915})
for(let i=0;i<15;i++){
if(w<=640)await p.locator('[data-action="view'+i+'"]').first().press("Enter");
else await click('view'+i)
await scan(p,"demo "+w+" "+i);
if(i===13){
  await p.getByText("Completed study monitoring").waitFor();
  if(w===640)await p.screenshot({path:"artifacts/monitor.png",fullPage:true});
}
if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))throw Error("Overflow "+i)
if(await p.locator('h1').textContent()!==(await p.locator('nav button').nth(i).textContent()).slice(2))throw Error("View "+i)
}
}
console.log('60 layout checks')
await p.setViewportSize({width:1380,height:950})
await click("view3");await p.getByText("Ridge feature").waitFor()
await p.evaluate(()=>{const score=current(symbol);const reference=score.background_id;delete score.background_id;render();score.background_id=reference})
await p.getByText(/Contributions unavailable/).waitFor()
await p.getByText(/seconds remaining at issue/).waitFor()
await click("view5");await p.getByText("Mature synthetic analogues",{exact:true}).waitFor()
await click("view8");await p.getByText("Synthetic quote replay",{exact:true}).waitFor()
await click("view1");await p.getByText("MATERIAL EVENT",{exact:true}).waitFor()
await click("view13")
await click("NEWS");await p.getByText("Restore news",{exact:true}).waitFor()
await click("view1")
if(await p.getByText("MATERIAL EVENT",{exact:true}).count())throw Error("Offline news leaked into regime")
await click("view13")
await click("STALE");await p.getByText("Restore prices",{exact:true}).waitFor()
await click("view0");await p.getByText("Market data unavailable",{exact:true}).waitFor()
await click("view13");await click("STALE");await p.getByText("Simulate stale feed",{exact:true}).waitFor()
await click("NEWS");await p.getByText("Disconnect news",{exact:true}).waitFor()
// Check the disconnected state without stopping the real disposable server.
await p.evaluate(async()=>{
 const actual=window.fetch;
 try{
   window.fetch=async()=>{throw new TypeError("test outage")};
   await syncAccount();
 }finally{window.fetch=actual}
});
await wait("retry")
if(await p.locator("[data-action=STEP]").count())throw Error("Stale action visible")
await click("retry");await wait("STALE")
const other=await browser.newPage();
await other.goto("http://127.0.0.1:18133/");
await other.locator("[data-action=view13]").click()
await other.locator("[data-action=STALE]").click()
await other.waitForFunction(()=>A.stale)
await p.evaluate(()=>syncAccount())
await p.waitForFunction(()=>A.stale)
await other.close()
await click("STALE");await p.waitForFunction(()=>!A.stale)
console.log("Reconnect and second tab refresh passed")
await click("view10")
await p.selectOption("#cost","1")
await click("CONFIG");await p.waitForFunction(()=>A.cost===1)
await click("START");await wait("STEP")
for(let i=0;i<65;i++){
 let prev=await p.evaluate(()=>A.version)
 await click("STEP");await p.waitForFunction(v=>A.version>v,prev)
 if(await p.evaluate(()=>A.fills.length))break
}
if(!(await p.evaluate(()=>A.fills.length))) throw Error('No fill')
await click("view11")
await wait("verifyLedger");await click("verifyLedger");
await p.getByText(/Verified · .* actions/).waitFor();
assert(await p.evaluate(()=>performancePanel.summarize(A,times).openChange===A.equity-10000000));
await click("view10")
await click("KILL");await wait("RESUME")
await p.reload();await wait("view10");await click("view10");await wait("RESUME")
p.on("dialog",d=>d.accept())
await click("RESUME");await wait("PAUSE");await click("PAUSE");await wait("START")
if(await p.locator('[data-action="RESET"]').count())throw Error("Reset offered while holding shares")
await click("START");await wait("STEP")
for(let i=0;i<140 && await p.evaluate(()=>A.status==="RUNNING" && Object.keys(A.holdings).length>0);i++){
 const version=await p.evaluate(()=>A.version)
 await click("STEP");await p.waitForFunction(v=>A.version>v,version)
}
if(await p.evaluate(()=>A.status==="RUNNING"))await click("PAUSE")
await wait("RESET")
await click("view11");await wait("tradeCSV");
const csvEvent=p.waitForEvent("download");await click("tradeCSV")
const csv=await csvEvent,rows=(await readFile(await csv.path(),"utf8")).trim().split(/\r?\n/);
assert.equal(csv.suggestedFilename(),"cyberinvestors-paper-trades.csv")
assert.equal(rows[0].split(",").length,11)
assert.equal(rows.length-1,await p.evaluate(()=>A.fills.length/2))
assert.equal(rows.slice(1).reduce((total,x)=>total+Math.round(Number(x.split(",").at(-1))*100),0),await p.evaluate(()=>A.equity-10000000));
await click("view10");await click("RESET");await wait("CONFIG")
await click("view8")
await p.selectOption("#cost","1")
await p.locator("#inspect-minute").press("Home")
assert.equal(await p.locator("#inspect-minute").inputValue(),"0")
assert((await p.locator("#mark-readout").textContent()).includes(await p.evaluate(()=>money(10000000))))
await p.locator("#inspect-minute").press("ArrowRight")
assert.equal(await p.locator("#inspect-minute").inputValue(),"1")
await p.locator("#inspect-minute").press("End")
await p.screenshot({path:"artifacts/curve.png",fullPage:false})
await scan(p,"backtest with trades")
let download=p.waitForEvent("download");await click("export");console.log((await download).suggestedFilename())
console.log('page errors',errs);if(errs.length)throw Error('JS')
} finally { await browser.close() }
