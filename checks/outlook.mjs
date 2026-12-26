import {scan} from './accessibility.mjs';
import {chromium} from 'playwright-core';
import {spawn} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {createInterface} from 'node:readline';
import assert from 'node:assert/strict';
import {once} from 'node:events';

const server=spawn(process.env.DESK_PYTHON||'python',['-S','-m','apps.outlook','--no-browser']);
server.stderr.pipe(process.stderr);
let browser;
try{
  let address;
  for await(const line of createInterface({input:server.stdout})){
    if(line.startsWith('http://127.0.0.1:')){address=line;break}
  }
  assert(address);
  browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,headless:true});
  const p=await browser.newPage({viewport:{width:1440,height:990}});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',req=>{if(!req.url().startsWith(new URL(address).origin+'/'))errors.push('Unexpected request')});
  await p.goto(address);
  await p.waitForFunction(()=>document.querySelectorAll('#rows button:enabled').length===5 && document.querySelectorAll('.watch small').length===3 && Array.from(document.querySelectorAll('.watch small')).every(x=>x.textContent.includes('15m')));
  assert(!p.url().includes('#'));
  assert.equal(await p.locator('#mode').innerText(),'OFFLINE DEMO');
  for(const width of [1440,640,390,320]){
    await p.setViewportSize({width,height:990});
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await p.locator('#rows button').last().press('Enter');
    assert((await p.locator('#selection').innerText()).includes('3 mo'));
    if(process.env.CI_SHOTS)await p.screenshot({path:process.env.CI_SHOTS+'/outlook-'+width+'.png',fullPage:true});
    await scan(p,'outlook '+width);
  }
  await p.locator('#watch button').nth(1).press('Enter');
  assert.equal(await p.locator('#name').innerText(),'BANK NIFTY');
  await p.locator('#q').fill('demo');
  await p.locator('#q').press('Enter');
  await p.locator('#matches button').nth(1).press('Enter');
  await p.waitForFunction(()=>document.querySelector('#name').innerText==='DEMO TWO'&&!document.querySelector('#detail').hidden);
  const [dl]=await Promise.all([p.waitForEvent('download'),p.locator('#save').click()]);
  const snap=JSON.parse(readFileSync(await dl.path()));
  assert(snap.demo&&snap.rows.length===5&&!snap.chart&&snap.symbol==='DEMO TWO');
  assert(!JSON.stringify(snap).includes(new URL(address).hash.slice(1)));
  for(const row of snap.rows)assert.equal(row.percent.reduce((a,b)=>a+b),100);
  await p.reload();
  await p.locator('#rows button').first().waitFor();
  // Exercise the UI's auto-refresh and stale-data transitions with the same fictional data.
  // This interception is confined to the browser check. It never starts the authenticated launcher.
  let fault=false,recent=false,sendPrice=true;
  await p.route('**/quotes',async route=>{
    const keys=route.request().postDataJSON().keys;
    const ticks=sendPrice?Object.fromEntries(keys.map(key=>[key,{price:3456.78,at:'2026-01-14T11:45:06+05:30',change:1.1,expires:2,stamp:'feed'}])):{};
    await route.fulfill({json:{state:sendPrice?'streaming':'waiting',ticks}});
  });
  await p.route('**/setup',async route=>{
    const response=await route.fetch(),setup=await response.json();
    await route.fulfill({json:{...setup,demo:false,examples:{}}});
  });
  await p.route('**/forecast',async route=>{
    if(fault)return route.fulfill({status:422,json:{error:'Denied by fixture',stopped:true}});
    const response=await route.fetch(),d=await response.json();
    await route.fulfill({json:{...d,demo:false,ttl:recent?1.2:30}});
  });
  await p.reload();
  await p.waitForFunction(()=>document.querySelectorAll('#rows button:enabled').length===5);
  assert(await p.locator('#directory').isVisible());
  await p.locator('#q').fill('DEMO');
  await p.locator('#directory').click();
  await p.locator('#matches button').first().click();
  await p.waitForFunction(()=>document.querySelector('#name').innerText==='DEMO ONE'&&!document.querySelector('#detail').hidden);
  await p.waitForFunction(()=>document.querySelector('#quoteNow').textContent.includes('3,456.78'));
  assert(!(await p.locator('#price').innerText()).includes('3,456.78'));
  for (const width of [1440,640,390,320]){
    await p.setViewportSize({width,height:990});
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    if(process.env.CI_SHOTS)await p.screenshot({path:process.env.CI_SHOTS+'/live-'+width+'.png',fullPage:true});
    await scan(p,'forecast stream fixture '+width);
  }
  sendPrice=false;
  await p.waitForFunction(()=>document.querySelector('#quoteNow').textContent==='');
  assert(await p.locator('#detail').isVisible());
  sendPrice=true;
  await p.waitForFunction(()=>document.querySelector('#quoteNow').textContent.includes('3,456.78'));
  console.log('Live display fixture passed price separation, expiry, recovery and 4 widths.');
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  recent=true;
  const wait=p.waitForResponse(r=>r.url().endsWith('/forecast')&&r.request().postDataJSON().key==='DEMO|ONE');
  await p.locator('#refresh').click();await wait;
  await p.waitForFunction(()=>document.querySelector('#message').textContent.includes('expired'));
  assert(await p.locator('#detail').isHidden());
  recent=false;
  await p.locator('#refresh').click();
  await p.locator('#rows button').first().waitFor();
  fault=true;
  await p.locator('#refresh').click();
  await p.waitForFunction(()=>document.querySelector('#warning').textContent.includes('Denied by fixture'));
  assert(await p.locator('#save').isDisabled()&&await p.locator('#detail').isHidden());
  console.log('Forecast UI simulated provider expiry, recovery and access denial passed.');
  assert.deepEqual(errors,[]);
  console.log('Outlook passed 4 widths, 5 horizons, keyboard, both indices, stock switch, export and reload.');
}finally{
  if(browser)await browser.close();
  if(server.exitCode===null){const done=once(server,'exit');server.kill();await done}
}
