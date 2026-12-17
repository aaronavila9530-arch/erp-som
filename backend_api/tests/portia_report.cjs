const {chromium}=require(process.env.PLAYWRIGHT_PATH||'playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'msedge'});
 try{
 const page=await browser.newPage({viewport:{width:840,height:850}});
 page.setDefaultTimeout(4500);
 page.on('pageerror',e=>console.error(e.message));
 await page.setContent('<main></main>');
 for(const file of ['report-portia','mci_surveys/editor'])await page.addScriptTag({path:'backend_api/assets/'+file+'.js'});
 await page.evaluate(async()=>{
   window.sent=[];
   const transport=async url=>Response.json(url.includes('bootstrap')?
    {ready:true,permissions:{edit:true},sections:{scope:'Scope',work:'Work',findings:'Findings'},groups:{scope:['work','findings']}}:
    {version:'test',data:{id:1,kind:'cargo',status:'Draft',content:{language:'ES',sections:{scope:{enabled:true,blocks:[]},work:{enabled:true,blocks:[{text:'Inspección'}]},findings:{enabled:true,blocks:[{text:'Carga seca'}]}}}}});
   await SOMMCISurveys.mount(document.querySelector('main'),{kind:'cargo',sharedId:1,headers:()=>({}),transport,portia:async b=>{
    sent.push(b);return Response.json({texts:b.texts.map(t=>b.style==='formal'?'Formal':t==='Inspección'?'Inspection':'Dry cargo')});
   }});
 });
 const input=page.locator('[data-block=work]');
 await page.locator('.mci-text-block button').first().click();
 await page.getByText('Generar propuesta').click();
 await page.getByText('Otra propuesta').click();
 await page.locator('[aria-label=Propuestas]').selectOption('1');
 await page.getByText('Aplicar selección').click();
 assert.equal(await input.inputValue(),'Inspection');
 assert.equal(await page.locator('[data-block=findings]').inputValue(),'Carga seca');
 assert.equal(await page.locator('#mci-form select[aria-label="Idioma del informe"]').inputValue(),'ES');
 await page.click('[data-portia-all]');
 await page.getByText('Generar propuesta').click();
 await page.getByText('Cerrar',{exact:true}).click();
 assert.equal(await page.locator('[data-block=findings]').inputValue(),'Carga seca');
 await page.click('[data-portia-all]');
 await page.getByText('Generar propuesta').click();
 await page.getByText('Aplicar selección').click();
 assert.equal(await page.locator('[data-block=findings]').inputValue(),'Dry cargo');
 assert.equal(await page.locator('#mci-form select[aria-label="Idioma del informe"]').inputValue(),'EN');
 assert.deepEqual(await page.evaluate(()=>sent.map(b=>b.texts.length)),[1,1,2,2]);
 console.log('Cargo PORTIA OK');
 }finally{await browser.close();}
})();
