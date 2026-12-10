const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1130-87-0_26.1130.87.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const fs=require('fs'),path=require('path'),assert=require('assert');
const root=path.resolve(__dirname,'../..');
const view=JSON.parse(fs.readFileSync(path.join(root,'tmp/draft-web-audit/view.json'),'utf8'));
(async()=>{const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});try{
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];let calculates=0,patches=0,previewBody,hold=false,release;
 page.on('pageerror',e=>errors.push(e.message));
 const item=()=>({id:1,report_number:'TEST',vessel:'AMIS TREASURE',client:'TEST',status:'Draft',revision:2,workbook_view:structuredClone(view),results:view.results,narrative:{}});
 await page.route('http://draft.test/**',async route=>{
  const req=route.request(),p=new URL(req.url()).pathname;
  if(p==='/')return route.fulfill({contentType:'text/html',body:`<style>${fs.readFileSync(path.join(root,'backend_api/assets/draft/draft.css'),'utf8')}</style><div id="root"></div><script>${fs.readFileSync(path.join(root,'backend_api/assets/draft/draft.js'),'utf8')}</script>`});
  if(p.endsWith('/bootstrap'))return route.fulfill({json:{ready:true,permissions:{view:true,create:true,edit:true},narrative_fields:{}}});
  if(p.endsWith('/calculate')){
   calculates++;const v=item(),body=req.postDataJSON(),a=Number(body.edits.find(e=>e.address==='A8')?.value||0);
   if(hold){hold=false;await new Promise(resolve=>release=resolve);}
   v.results={...v.results,survey_figure:a*1000};v.workbook_view.results=v.results;
   v.workbook_view.layouts.Draft.rows.flatMap(r=>r.cells).find(c=>c.address==='AG34').value=a*1000;
   return route.fulfill({json:v});
  }
  if(p.endsWith('/open-excel')){previewBody=req.postDataJSON();return route.fulfill({json:{...item(),path:'/informes/draft/office-preview/'+ 'a'.repeat(43)+'/Draft-aaaaaaaa.xlsx'}});}
  if(req.method()==='PATCH'){patches++;return route.fulfill({json:item()});}
  if(p.endsWith('/1'))return route.fulfill({json:item()});
  if(p.startsWith('/som/logo'))return route.fulfill({body:''});
  return route.fulfill({json:{data:[item()]}});
 });
 await page.goto('http://draft.test/');await page.evaluate(()=>SOMDraft.mount(document.querySelector('#root'),{company:'MCI-CR',headers:()=>({})}));
 await page.evaluate(()=>document.addEventListener('click',e=>{if(e.target.closest('a')?.href.startsWith('ms-excel:'))e.preventDefault();},true));
 await page.locator('[data-open]').click();const input=page.locator('[data-sheet=Draft][data-address=A8]');
 await input.fill('12');await input.press('Enter');
 await page.waitForFunction(()=>document.activeElement.dataset.address==='A9');
 await page.waitForFunction(()=>document.querySelector('[data-cell="Draft!AG34"]').textContent==='12,000.00');
 assert.equal(await input.inputValue(),'12');assert.equal(patches,0);
 hold=true;await input.fill('13');await input.press('Tab');
 await page.waitForFunction(()=>document.querySelector('#draft-state').textContent==='Recalculando...');
 while(!release)await new Promise(r=>setTimeout(r,10));
 await input.fill('14');release();
 await page.waitForFunction(()=>document.querySelector('[data-cell="Draft!AG34"]').textContent==='14,000.00');
 assert.equal(await input.inputValue(),'14');assert.equal(patches,0);
 await input.fill('');
 await page.waitForFunction(()=>document.querySelector('[data-cell="Draft!AG34"]').textContent==='0.00');
 await input.fill('15');let downloads=0;page.on('download',()=>downloads++);await page.locator('#draft-preview').click();
 await page.locator('#draft-excel-link').waitFor();
 assert.equal(await page.locator('#draft-excel-link').getAttribute('href'),'ms-excel:ofv|u|http://draft.test/informes/draft/office-preview/'+'a'.repeat(43)+'/Draft-aaaaaaaa.xlsx');
 assert.equal(previewBody.edits.find(e=>e.address==='A8').value,'15');
 assert.equal(await page.locator('dialog').count(),0);
 assert.equal(downloads,0);assert.equal(await input.inputValue(),'15');
 assert.equal(patches,0);
 assert.deepEqual(errors,[]);console.log('PASS Enter, automatic recalculation, stale-response protection, unsaved Excel preview, no implicit saves.');
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1)});
