const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1130-87-0_26.1130.87.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const fs=require('fs'),path=require('path'),assert=require('assert');
const root=path.resolve(__dirname,'../..'),out=path.join(root,'tmp/draft-create-qa');
const view=JSON.parse(fs.readFileSync(path.join(out,'view.json'),'utf8'));
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 try{
  const page=await browser.newPage(),errors=[],posts=[];let company='MSL-CR',allowed=true;
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://draft-create.test/**',route=>{
   const req=route.request(),p=new URL(req.url()).pathname;
   if(p==='/')return route.fulfill({contentType:'text/html',body:`<meta charset="utf-8"><style>body{font:14px Arial;margin:16px}${fs.readFileSync(path.join(root,'backend_api/assets/draft/draft.css'),'utf8')}</style><main></main><script>${fs.readFileSync(path.join(root,'backend_api/assets/draft/draft.js'),'utf8')}</script>`});
   if(p.startsWith('/som/logo/'))return route.fulfill({contentType:'image/png',body:fs.readFileSync(path.join(root,'backend_api/assets',company==='MSL-CR'?'msl_logo.png':'mci_logo.png'))});
   if(p.endsWith('/bootstrap'))return route.fulfill({json:{ready:true,permissions:{view:true,create:allowed,edit:true,approve:true},narrative_fields:{word_port:'Port'}}});
   if(p.endsWith('/services'))return route.fulfill({json:{data:[{consec:77,num_informe:'NEW-TEST',buque_contenedor:'MV NEW TEST',cliente:'NEW CLIENT'}]}});
   if(p.endsWith('/create')){
    assert.equal(req.method(),'POST');assert.deepEqual(req.postDataJSON(),{service_id:77});
    assert.equal(req.headers()['x-company-code'],company);posts.push(company);
    return route.fulfill({json:{id:9,report_number:'NEW-TEST',vessel:'MV NEW TEST',status:'Draft',revision:1,workbook_view:view,results:view.results,narrative:{}}});
   }
   return route.fulfill({json:{data:[]}});
  });
  for(company of ['MSL-CR','MCI-CR']){
   await page.goto('http://draft-create.test/');
   await page.evaluate(company=>SOMDraft.mount(document.querySelector('main'),{company,headers:()=>({'X-Company-Code':company})}),company);
   await page.getByRole('button',{name:'Crear informe',exact:true}).click();
   assert.equal(await page.locator('input[type=file]').count(),0);
   await page.getByRole('textbox',{name:'Buscar servicio'}).fill('NEW');
   await page.getByRole('button',{name:'Buscar servicio',exact:true}).click();
   await page.locator('select[name=service_id]').selectOption('77');
   await page.getByRole('button',{name:'Crear borrador',exact:true}).click();
   await page.getByText('Borrador: calculos pendientes de completar.',{exact:true}).waitFor();
   assert.equal(await page.locator('[data-address=A8][data-sheet=Draft]').count(),1);
   await page.locator('[data-sheet=Draft][data-address=AN3]').check();
   await page.locator('[data-sheet=Draft][data-address=AN4]').check();
   assert.equal(await page.locator('[data-sheet=Draft][data-address=AN3]').isChecked(),false);
   await page.setViewportSize({width:1440,height:1000});
   await page.screenshot({path:path.join(out,`create-${company}.png`),fullPage:true});
  }
  allowed=false;await page.goto('http://draft-create.test/');
  await page.evaluate(()=>SOMDraft.mount(document.querySelector('main'),{company:'MCI-CR',headers:()=>({})}));
  assert.equal(await page.locator('#draft-create').count(),0);
  assert.deepEqual(posts,['MSL-CR','MCI-CR']);assert.deepEqual(errors,[]);
  console.log('PASS create button, service search, no Excel required, MSL/MCI isolation, blank editor and create permission.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
