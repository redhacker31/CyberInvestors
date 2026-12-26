// Run a real local NSE dashboard over synthetic files at a frozen IST instant.
import {scan} from './accessibility.mjs';
import {chromium} from 'playwright-core';
import {spawn} from 'node:child_process';
import {mkdtempSync,writeFileSync,readFileSync,rmSync,renameSync} from 'node:fs';
import {createInterface} from 'node:readline';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import assert from 'node:assert/strict';
import {once} from 'node:events';

const folder=mkdtempSync(join(tmpdir(),'NSE test '));
const code=String.raw`
import sys
from pathlib import Path
from apps.outlook.__main__ import serve
from apps.outlook.demo import Demo,CLOCK
from nifds.connectors.nse import Source,instrument,DAY
root=Path(sys.argv[1])
demo=Demo()
with (root/'history.csv').open('w') as h,(root/'feed.csv').open('w') as f:
    for file in (h,f):
        file.write('symbol,interval,timestamp,close\n')
    for symbol in ['NIFTY50','BANKNIFTY','SAMPLE']:
        key=instrument(symbol)
        for daily,kind in [(False,'1m'),(True,'1d')]:
            for t,p in demo.historical(key,CLOCK.date()-DAY,daily):
                h.write(f'{symbol},{kind},{t.isoformat()},{p}\n')
        for t,p in demo.current(key):
            f.write(f'{symbol},1m,{t.isoformat()},{p}\n')
s=Source(root,clock=lambda:CLOCK)
with serve(s) as http:
    s.start()
    print(http.address,flush=True)
    http.serve_forever()
`;
const server=spawn(process.env.DESK_PYTHON||'python',['-S','-c',code,folder]);
server.stderr.pipe(process.stderr);
let browser;
try{
  let address;
  for await(const line of createInterface({input:server.stdout})){
    if(line.startsWith('http://127.0.0.1:')){address=line;break}
  }
  assert(address);
  browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,headless:true});
  const p=await browser.newPage();
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',req=>{if(!req.url().startsWith(new URL(address).origin+'/'))errors.push('Unexpected network request')});
  await p.goto(address);
  await p.waitForFunction(()=>document.querySelectorAll('#rows button:enabled').length===5);
  assert((await p.locator('#mode').innerText()).includes('NSE'));
  assert(!(await p.locator('body').innerText()).toLowerCase().includes('upstox'));
  assert(await p.locator('#directory').isHidden());
  await p.locator('#watch button').nth(1).click();
  await p.waitForFunction(()=>document.querySelector('#name').innerText==='BANK NIFTY');
  await p.locator('#q').fill('sample');
  await p.locator('#q').press('Enter');
  await p.locator('#matches button').first().click();
  await p.waitForFunction(()=>document.querySelector('#name').innerText==='SAMPLE'&&document.querySelector('#feedState').textContent==='1 MIN SNAPSHOT');
  await p.locator('#nseHelp summary').click();
  for (const width of [1440,640,390,320]){
    await p.setViewportSize({width,height:990});
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await scan(p,'NSE folder '+width);
  }
  await p.locator('#nseHelp summary').click();
  const replace=content=>{
    writeFileSync(join(folder,'next.csv'),content);
    renameSync(join(folder,'next.csv'),join(folder,'feed.csv'));
  };
  const original=await p.locator('#price').textContent();
  replace('symbol,interval,timestamp,close\nSAMPLE,tick,2026-01-14T11:45:07+05:30,9876.54\n');
  await p.waitForFunction(()=>document.querySelector('#quoteNow').textContent.includes('9,876.54'));
  assert.equal(original,await p.locator('#price').textContent());
  const [dl]=await Promise.all([p.waitForEvent('download'),p.locator('#save').click()]);
  const out=JSON.parse(readFileSync(await dl.path()));
  assert(out.provider.includes('NSE')&&out.rows.length===5&&out.rows.every(r=>r.percent));
  replace('invalid header\n');
  await p.waitForFunction(()=>document.querySelector('#feedInfo').textContent.includes('rejected'));
  await p.waitForFunction(()=>!document.querySelector('#quoteNow').textContent.includes('9,876.54'));
  assert.deepEqual(errors,[]);
  console.log('NSE dashboard passed four widths, two indices, stock lookup, five horizons, CSV updates, bad input, isolated network and export.');
}finally{
  if(browser)await browser.close();
  if(server.exitCode===null){const done=once(server,'exit');server.kill();await done}
  rmSync(folder,{recursive:true,force:true});
}
