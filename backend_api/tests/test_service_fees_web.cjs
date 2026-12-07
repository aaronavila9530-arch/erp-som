const fs=require('fs'),path=require('path'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1130-87-0_26.1130.87.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const root=path.resolve(__dirname,'../..');
const source=process.env.SOM_WEB_SOURCE ? fs.readFileSync(process.env.SOM_WEB_SOURCE,'utf8') : fs.readFileSync(path.join(root,'backend_api/routers/som_web.py'),'utf8');
const cut=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
const payload=cut('    function serviceFormValue(', '    function estimatedServiceAmount(');
const lines=cut('    function surveyorLineHtml(', '    let disposeServiceVoice');
const saving=cut('    function closeModal()', '    async function editSelectedService()');
const opening=cut('    async function openServiceForm(', '    function closeModal()');
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 try{
  for(const company of ['MCI-CR','MSL-CR']){
   const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
   await page.setContent('<div id="notifications"></div>');
   await page.addScriptTag({content:`
    const $=id=>document.getElementById(id),esc=x=>String(x??''),rowsList=x=>x.data||x;
    const session={usuario:'captain',rol:'admin'}, company=${JSON.stringify(company)};
    let serviceSaveBusy=false,serviceSavedId=null,serviceEditBaseline=null,serviceCreditApprovalCache=null,disposeServiceVoice=null,servicePage=1;
    let serviceSurveyorCatalog=[],serviceMeta={clientesCatalog:[],operacionesCatalog:[]};
    const serviceSelectOptions=(catalog,value)=>'<option value="'+(value||'')+'">'+(value||'')+'</option>';
    const ensureServiceCatalogs=async()=>{},serviceInputDate=x=>x||'',serviceInputTime=x=>x||'';
    const loadFormLocation=async()=>{for(const [key,value] of [['continente','America'],['pais','Costa Rica'],['puerto','Caldera']])$('svcForm_'+key).innerHTML='<option>'+value+'</option>';};
    let calls=[],failDetail=false,failLoad=false,failRefresh=false,delay=0;
    const getJSON=async()=>{if(failLoad)throw Error('catalog unavailable');return {data:[{surveyor_nombre:'Surveyor A',honorario:400}]};};
    const sendJSON=async(method,url,body)=>{calls.push({method,url,body,company});if(delay)await new Promise(r=>setTimeout(r,delay));if(failDetail&&url.startsWith('/servicios-surveyors/'))throw Error('detail unavailable');return {status:'ok',consec:549};};
    const postJSON=(url,body)=>sendJSON('POST',url,body);
    const serviceNeedsCreditCheck=()=>false,serviceCreditCacheKey=()=>'',applyCreditReleaseIfNeeded=async x=>x;
    const loadServiceMeta=async()=>{if(failRefresh)throw Error('refresh unavailable');},loadServicios=async()=>{},refreshSummary=async()=>{};
    const showServiceMsg=x=>$('notifications').textContent=x;
    ${payload}
    ${lines}
    ${opening}
    ${saving}
    window.setup=async(editing=true)=>{serviceSaveBusy=false;closeModal();calls=[];failDetail=false;failLoad=false;failRefresh=false;delay=0;
      await openServiceForm(editing?{consec:549,tipo:'Buque',cliente:'Client',buque_contenedor:'Vessel',operacion:'Survey',surveyor:'Surveyor A',honorarios:400,fecha_inicio:'2026-12-04',hora_inicio:'08:00'}:null);
      if(!editing){for(const [key,value]of [['buque_contenedor','Vessel'],['fecha_inicio','2026-12-04'],['hora_inicio','08:00']])$('svcForm_'+key).value=value;
        for(const key of ['cliente','operacion'])$('svcForm_'+key).innerHTML='<option>Test</option>';
        document.querySelector('.svcSurveyorName').innerHTML='<option>Surveyor A</option>';}
    };
   `});
   await page.evaluate(()=>setup());
   await page.fill('#svcForm_honorarios','650');
   assert.equal(await page.inputValue('.svcSurveyorAmount'),'650');
   assert.equal(await page.evaluate(()=>servicePayload().honorarios),'650');
   await page.click('#svcSaveButton');
   assert.deepEqual(await page.evaluate(()=>calls.map(c=>c.body.honorarios??c.body.surveyors[0].honorario)),['650',650]);
   assert.equal(await page.locator('#svcModal').count(),0);
   await page.evaluate(()=>setup());await page.fill('#svcForm_honorarios','0');
   assert.equal(await page.evaluate(()=>servicePayload().honorarios),'0');
   assert.equal(await page.evaluate(()=>readSurveyorLines()[0].honorario),0);
   await page.evaluate(()=>addSurveyorLine('Surveyor B',200));
   assert.equal(await page.locator('#svcForm_honorarios').getAttribute('readonly'),'');
   assert.equal(await page.evaluate(()=>servicePayload().honorarios),'200');
   await page.locator('.surveyor-line').last().locator('button').click();
   assert.equal(await page.evaluate(()=>$('svcForm_honorarios').readOnly),false);
   await page.evaluate(()=>setup(false));await page.fill('#svcForm_honorarios','700');
   await page.evaluate(()=>{failDetail=true;});await page.click('#svcSaveButton');
   await page.waitForFunction(()=>$('svcFormMsg').textContent.includes('desglose de honorarios no'));
   assert.equal(await page.inputValue('#svcForm_honorarios'),'700');
   await page.evaluate(()=>{failDetail=false;});await page.click('#svcSaveButton');
   assert.equal(await page.evaluate(()=>calls.filter(c=>c.url==='/servicios/add').length),1);
   assert.equal(await page.evaluate(()=>calls.filter(c=>c.url==='/servicios/editar/549').length),1);
   await page.evaluate(()=>setup());await page.evaluate(async()=>{delay=50;await Promise.all([saveService(549),saveService(549)]);});
   assert.equal(await page.evaluate(()=>calls.length),2);
   await page.evaluate(()=>setup());await page.evaluate(()=>{failRefresh=true;});await page.click('#svcSaveButton');
   await page.waitForFunction(()=>$('notifications').textContent.includes('guardados. No se pudo refrescar'));
   await page.evaluate(async()=>{failLoad=true;await openServiceForm({consec:549});});
   assert.equal(await page.locator('#svcSaveButton').isDisabled(),true);
   assert.equal(errors.length,0,JSON.stringify(errors));
   console.log(company+': PASS single, zero, multiple, partial failure retry, double click, refresh failure, failed initial load');
   await page.close();
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
