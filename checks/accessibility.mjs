import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const axe=process.env.CHECK_A11Y?readFileSync(require.resolve('axe-core/axe.min.js'),'utf8'):null;
export async function scan(page,name){
 if(!axe)return;
 if(!await page.evaluate(()=>!!window.axe))await page.evaluate(axe);
 const problems=await page.evaluate(async()=>{
    const results=await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']},resultTypes:['violations']});
    return results.violations.map(v=>[v.id,v.nodes.length,v.nodes[0].target]);
 });
 if(problems.length){
   console.log("Accessibility",name,JSON.stringify(problems));
   if(process.env.CHECK_A11Y==='strict')throw new Error('Accessibility check failed');
 }
}
