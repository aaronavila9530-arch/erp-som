const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1130-87-0_26.1130.87.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const fixture=JSON.parse(fs.readFileSync(path.join(process.argv[2],'SPAR ELECTRA-cases.json')));
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 try{
  for(const company of ['MCI-CR','MSL-CR'])for(const width of [1440,800]){
   const page=await browser.newPage({viewport:{width,height:1000}}),errors=[];let calculateCalls=0,saveCalls=0;
   page.on('pageerror',e=>errors.push(e.message));
   const item=()=>({id:1,report_number:'TEST',vessel:'SPAR ELECTRA',client:'TEST',status:'Draft',revision:1,workbook_view:fixture.view,results:fixture.view.results,narrative:{},calculation_model:fixture.model});
   await page.route('http://draft.test/**',async route=>{
    const request=route.request(),p=new URL(request.url()).pathname;
    if(p==='/')return route.fulfill({contentType:'text/html',body:`<meta charset="utf-8"><style>body{font-family:Arial,sans-serif}</style><link rel="stylesheet" href="/draft.css"><div id="root"></div><script src="/draft-calculator.js"></script><script src="/draft.js"></script>`});
    if(['/draft.js','/draft-calculator.js','/draft.css'].includes(p))return route.fulfill({path:path.join(root,'backend_api/assets/draft',p.slice(1)),contentType:p.endsWith('.js')?'text/javascript':'text/css'});
    if(p.endsWith('/bootstrap'))return route.fulfill({json:{ready:true,permissions:{view:true,edit:true,create:true},narrative_fields:{}}});
    if(p.endsWith('/calculate')){calculateCalls++;return route.fulfill({status:500,json:{detail:'Unexpected server calculation'}});}
    if(request.method()==='PATCH'){saveCalls++;return route.fulfill({json:item()});}
    if(p.endsWith('/1'))return route.fulfill({json:item()});
    if(p.startsWith('/som/logo'))return route.fulfill({body:''});
    return route.fulfill({json:{data:[item()]}});
   });
   await page.goto('http://draft.test/');await page.evaluate(company=>SOMDraft.mount(document.querySelector('#root'),{company,headers:()=>({})}),company);
   await page.locator('[data-open]').click();
   const input=page.locator('[data-sheet="Draft"][data-address="A8"]');
   await page.evaluate(()=>{document.querySelector('#draft-form').addEventListener('input',()=>window.draftInputAt=performance.now());new MutationObserver(()=>{if(document.querySelector('#draft-state').textContent.startsWith('Recalculado'))window.draftResponseMs=performance.now()-window.draftInputAt;}).observe(document.querySelector('#draft-state'),{childList:true,subtree:true,characterData:true});});
   const start=performance.now();await input.fill('13');await input.press('Enter');
   await page.waitForFunction(()=>document.querySelector('#draft-state').textContent.startsWith('Recalculado'));
   const elapsed=performance.now()-start, responseMs=await page.evaluate(()=>window.draftResponseMs);
   assert.equal(await page.evaluate(()=>document.activeElement.dataset.address),'A9');
   await page.locator('[data-sheet="Draft"][data-address="A9"]').fill('15');
   await page.locator('[data-sheet="Draft"][data-address="A10"]').fill('17');
   await page.waitForFunction(()=>document.querySelector('[data-cell="Draft!AG34"]').textContent==='61,188.91');
   for(const address of ['A8','A9','A10'])await page.locator(`[data-sheet="Draft"][data-address="${address}"]`).fill('');
   await page.waitForFunction(()=>document.querySelector('[data-cell="Draft!AG34"]').textContent==='14,789.54');
   await input.fill('13,25');await page.waitForFunction(()=>document.querySelector('[data-cell="Draft!J8"]').textContent==='12.3350');
   assert.equal(calculateCalls,0);assert.equal(saveCalls,0);assert.equal(await input.inputValue(),'13,25');
   assert.equal(await page.locator('#draft-error').textContent(),'');
   await page.screenshot({path:path.join(root,`tmp/draft-engine-probe/local-${company}-${width}.png`)});
   await page.locator('#draft-save').click();await page.waitForFunction(()=>document.querySelector('#draft-state').textContent==='');
   assert.equal(saveCalls,1);assert.deepEqual(errors,[]);
   console.log(`${company} ${width}px: ${Math.round(responseMs)}ms input-event to updated screen (${Math.round(elapsed)}ms including browser automation); zero per-edit API calls; save retained`);
   await page.close();
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
