const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1130-87-0_26.1130.87.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const fs=require('fs'),path=require('path'),assert=require('assert');
const root=path.resolve(__dirname,'../..'),out=path.join(root,'tmp/draft-web-audit');
const view=JSON.parse(fs.readFileSync(path.join(out,'view.json'),'utf8'));
const somCss=fs.readFileSync(path.join(root,'backend_api/routers/som_web.py'),'utf8').split('<style>')[1].split('</style>')[0];
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 try{
  const page=await browser.newPage(),errors=[],writes=[];let conflict=false,company='MCI-CR';
  page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>d.accept());
  const item=()=>({id:1,report_number:'2266-2511-2026',vessel:'MV AMIS TREASURE',client:'EL SURCO',revision:1,status:'Draft',workbook_view:structuredClone(view),results:view.results,narrative:{word_imo:'9865362'}});
  await page.route('http://draft.test/**',route=>{
   const req=route.request(),p=new URL(req.url()).pathname,send=json=>route.fulfill({json});
   if(p==='/')return route.fulfill({contentType:'text/html',body:`<meta charset="utf-8"><style>${somCss}${fs.readFileSync(path.join(root,'backend_api/assets/draft/draft.css'),'utf8')}</style><main style="background:white"><div id="somReportWorkspace"></div></main><script>${fs.readFileSync(path.join(root,'backend_api/assets/draft/draft.js'),'utf8')}</script>`});
   if(p.startsWith('/som/logo/'))return route.fulfill({contentType:'image/png',body:fs.readFileSync(path.join(root,'backend_api/assets',p.endsWith('/mci')?'mci_logo.png':'msl_logo.png'))});
   if(p.endsWith('/bootstrap'))return send({ready:true,permissions:{view:true,edit:true,create:true,approve:true},narrative_fields:{word_imo:'IMO'}});
   if(req.method()==='PATCH'){
    writes.push(req.postDataJSON());if(conflict)return route.fulfill({status:409,json:{detail:'Conflicto de version. Cambios no aplicados.'}});
    const r=item();r.revision=2;for(const edit of req.postDataJSON().edits){const cell=r.workbook_view.sections.find(g=>g.name===edit.sheet).cells.find(c=>c.address===edit.address);cell.value=edit.value;}return send(r);
   }
   if(p.endsWith('/1'))return send(item());
   return send({data:[item()]});
  });
  for(company of ['MSL-CR','MCI-CR']){
   await page.goto('http://draft.test/');
   await page.evaluate(company=>SOMDraft.mount(document.querySelector('#somReportWorkspace'),{company,headers:()=>({'X-Company-Code':company})}),company);
   await page.locator('[data-open]').click();await page.locator('#draft-form').waitFor();
   assert.equal(await page.locator('.draft-sheet thead, .draft-sheet th').count(),0);
   assert.equal(await page.locator('[data-address=AG34]').count(),0);
   assert.equal(await page.locator('[data-address=X1]').count(),0);
   assert.equal(await page.locator('[data-address]').count(),view.sections.reduce((n,g)=>n+g.cells.length,0));
   assert.equal(await page.locator('[data-cell="Draft!AG34"]').innerText(),'51,273.85');
   const initial=await page.locator('[data-sheet=Draft][data-address=A8]').boundingBox(),final=await page.locator('[data-sheet=Draft][data-address=Z8]').boundingBox();
   assert(Math.abs(initial.y-final.y)<1);assert(final.x>initial.x);
   await page.getByRole('button',{name:'Draft',exact:true}).click();
   await page.locator('[data-sheet=Draft][data-address=A8]').fill('11.62');
   await page.locator('#draft-save').click();await page.getByText(/Rev. 2/).waitFor();
   assert.equal(writes.at(-1).edits[0].value,'11.62');
   conflict=true;await page.getByRole('button',{name:'Draft',exact:true}).click();
   await page.locator('[data-sheet=Draft][data-address=A8]').fill('11.63');await page.locator('#draft-save').click();
   await page.getByText('Conflicto de version. Cambios no aplicados.',{exact:true}).waitFor();
   assert.equal(await page.locator('[data-sheet=Draft][data-address=A8]').inputValue(),'11.63');conflict=false;
   for(const width of [1440,800,390]){
    await page.setViewportSize({width,height:1000});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.screenshot({path:path.join(out,`draft-${company}-${width}.png`),fullPage:true});
   }
   await page.setViewportSize({width:1440,height:1000});
   await page.getByRole('button',{name:'General',exact:true}).click();
   await page.screenshot({path:path.join(out,`draft-general-${company}.png`),fullPage:true});
   await page.getByRole('button',{name:'Draft',exact:true}).click();
   await page.getByRole('button',{name:'Tablas hidrostáticas',exact:true}).click();
   await page.locator('[data-sheet=Draft][data-address=BG27]').fill('11.66');
   await page.locator('[data-sheet=Draft][data-address=BH27]').fill('64111.3');
   await page.locator('#draft-save').click();await page.getByText(/Rev. 2/).waitFor();
   assert.equal(await page.getByRole('button',{name:'Tablas hidrostáticas',exact:true}).getAttribute('aria-pressed'),'true');
   assert(writes.at(-1).edits.some(e=>e.address==='BH27'&&e.value==='64111.3'));
   assert.equal(await page.locator('[data-address=BH28]').count(),0);
   for(const width of [1440,800,390]){
    await page.setViewportSize({width,height:1000});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const pane=page.locator('[data-panel=hydro]');assert(await pane.isVisible());
    await page.screenshot({path:path.join(out,`draft-hydro-${company}-${width}.png`),fullPage:true});
   }
   await page.setViewportSize({width:1440,height:1000});
   await page.screenshot({path:path.join(out,`draft-hydro-${company}.png`),fullPage:true});
  }
  assert.deepEqual(errors,[]);console.log('PASS Draft: MSL/MCI, protected formulas/identity, edit/save, conflict retention, desktop/tablet/mobile.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
