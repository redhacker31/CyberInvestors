// The desk runs in a disposable profile. There are no provider requests.
import {scan} from './accessibility.mjs';
import {chromium} from 'playwright-core';
import {spawn} from 'node:child_process';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createInterface} from 'node:readline';
import assert from 'node:assert/strict';
import {once} from 'node:events';

const home=mkdtempSync(join(tmpdir(),'cyber-smoke-'));
const server=spawn(process.env.DESK_PYTHON||'python',['-S','-m','checks.private_fixture','--no-browser'],{
  env:{...process.env,HOME:home,LOCALAPPDATA:home}
});
server.stderr.pipe(process.stderr);
let browser;
try{
  let address;
  for await(const line of createInterface({input:server.stdout})){
    if(line.startsWith('http://127.0.0.1:')){address=line;break}
  }
  assert(address);
  browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,headless:true});
  const p=await browser.newPage({viewport:{width:1420,height:980}});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('dialog',dialog=>dialog.accept());
  await p.goto(address);
  await p.waitForFunction(()=>document.getElementById('qstatus').innerText==='NO ACCOUNT');
  assert(!p.url().includes('#'));
  assert.equal(await p.locator('#nstatus').innerText(),'OFF');
  await p.locator('#rss').press('Enter');
  await p.getByText('Synthetic market update & test').waitFor();
  assert.equal(await p.locator('.story b').count(),0);
  assert((await p.locator('.story a').first().innerText()).includes('<b>sample</b>'));

  await p.locator('#report').setInputFiles({name:'daily.csv',mimeType:'text/csv',buffer:Buffer.from(
    'TradDt,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol\n2025-01-06,TEST,EQ,100,102,99,101,998\n'
  )});
  await p.getByRole('button',{name:'TEST',exact:true}).waitFor();
  await p.locator('#zip').setInputFiles({name:'wrong.zip',mimeType:'application/zip',buffer:Buffer.from('invalid')});
  await p.waitForFunction(()=>document.querySelector('#astatus').textContent.includes('checksum mismatch'));
  assert.equal(await p.locator('tbody tr').count(),1);
  if(process.env.ARCHIVE_INPUT){
    await p.locator('#zip').setInputFiles(process.env.ARCHIVE_INPUT);
    await p.waitForFunction(()=>document.querySelectorAll('tbody tr').length===20,null,{timeout:90000});
    assert((await p.locator('#evaluation').innerText()).includes('0.9392'));
    console.log('Historical reproduction passed on 20 names, including source switching');
  }
  for(const width of [320,390,640,1440]){
    await p.setViewportSize({width,height:920});
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await scan(p,'private '+width);
    const name=process.env.ARCHIVE_INPUT?'INFY':'TEST';
    await p.locator('#find').fill(name);
    assert.equal(await p.locator('tbody tr').count(),1);
    await p.locator('tr.selected button').press('Enter');
    assert((await p.locator('#chart').innerText()).includes(name));
    await p.locator('#find').fill('');
  }
  await p.reload();
  await p.locator('tr.selected').waitFor();
  await p.locator('#sources summary').click();
  await p.locator('#purge').click();
  await p.waitForFunction(()=>!document.querySelector('tr.selected')&&!document.querySelector('.story'));
  assert.equal(await p.locator('#nstatus').innerText(),'PAUSED');
  const [tab]=await Promise.all([p.context().waitForEvent("page"),p.locator('#offline').click()]);
  await tab.waitForFunction(()=>document.querySelector('header')?.innerText.includes('SYNTHETIC'));
  await tab.locator('h1').waitFor();
  await tab.getByRole('button',{name:'Back to market desk'}).waitFor();
  await tab.close();
  assert.deepEqual(errors,[]);
  console.log('Private desk passed keyboard, RSS fixture, CSV, bad archive, reload, purge and simulator');
}finally{
  if(browser)await browser.close();
  if(server.exitCode===null && server.signalCode===null){
    const exit=once(server,'exit');
    server.kill();
    await exit;
  }
  rmSync(home,{force:true,recursive:true});
}
