const {chromium}=require('C:/Users/aaron/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('fs'),path=require('path'),assert=require('assert');
const root=path.resolve(__dirname,'../..'),assets=path.join(root,'backend_api/assets/tally');
async function run(){
 const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000},hasTouch:process.env.TALLY_TOUCH==='1',isMobile:process.env.TALLY_TOUCH==='1'}),errors=[];
  page.setDefaultTimeout(15000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('https://tally.test/**',async route=>{
   const url=new URL(route.request().url());
   if(url.pathname==='/')return route.fulfill({contentType:'text/html',body:`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>body{margin:12px;font-family:Arial}*{box-sizing:border-box}</style><link rel="stylesheet" href="/tabulator.min.css"><link rel="stylesheet" href="/tally.css"><main id="app"></main><script src="/tabulator.min.js"></script><script src="/papaparse.min.js"></script><script src="/tally.js"></script>`});
   return route.fulfill({contentType:url.pathname.endsWith('.css')?'text/css':'text/javascript',body:fs.readFileSync(path.join(assets,path.basename(url.pathname)))});
  });
  await page.goto('https://tally.test/');
  await page.evaluate(async scroll=>{
   if(scroll)window.testRows=Array.from({length:1500},(_,i)=>i+1);
   const projects=[{id:1,name:'MV LAURA',holds:[1,4],revision:0},{id:2,name:'OTHER OPERATION',holds:[1],revision:0}];
   await SOMTally.mount(document.querySelector('#app'),{user:'test',company:'TEST',headers:()=>({}),
    getJSON:async p=>p==='/tally/bootstrap'?{projects,drivers:[],companies:['AEGRA','GUEAL','MANEJOS'],services:[],editable:true,shift_admin:true,company:'TEST'}:{revision:0,drivers:[{plate:'123',driver:p.includes('/1/sheets')?'LAURA DRIVER':'OTHER DRIVER'}],rows:(window.testRows||[80,79,78,81,77]).map(n=>({id:crypto.randomUUID(),stowage:String(n),plate:'123',date:'2026-10-16'}))},
    sendJSON:async(method,path,body)=>{window.saveAttempts=(window.saveAttempts||0)+1;if(window.failNextSave){window.failNextSave=false;throw Error('Sin conexion');}window.savedRows=body.rows;return {revision:1};},postJSON:async()=>({})});
  },!!process.env.TALLY_SCROLL);
  assert.deepEqual(await page.evaluate(()=>SOMTally.metrics([80,79,78,81,77].map(n=>({id:String(n),stowage:String(n)})))),{count:5,max:81,missing:76,duplicates:0,invalid:0});
  assert.deepEqual(await page.evaluate(()=>SOMTally.metrics([{stowage:'1'},{stowage:'1'},{stowage:'3'},{plate:'123'},{}])),{count:4,max:3,missing:1,duplicates:1,invalid:1});
  assert.equal(await page.evaluate(()=>SOMTally.metrics([{stowage:'con secutivo #12'}]).max),12);
  await page.getByText('LAURA DRIVER',{exact:true}).first().waitFor();
  assert.equal(await page.getByRole('button',{name:'Jornadas y costos'}).count(),0);
  await page.route('**/reports/shifts/people',route=>route.fulfill({json:['Ana']}));
  await page.route('**/reports/shifts/operations',route=>route.fulfill({json:[{id:5,name:'MV SOMERSET',service_id:553}]}));
  await page.evaluate(()=>{const el=document.createElement('section');el.id='shiftTest';document.body.prepend(el);return SOMShifts.mount(el,{company:'TEST',headers:()=>({})});});
  assert.equal(await page.locator('#shiftTest :modal').count(),0);
  assert.equal(await page.locator('#shiftTest input[type=file]').count(),0);
  assert.equal(await page.locator('#shiftTest [name=chatName]').inputValue(),'INFORMACIÓN MV SOMERSET');
  assert(await page.locator('dialog [data-som-chat]').isVisible());
  const form=page.locator('#shiftTest dialog form');
  await form.locator('[name=first]').fill('2026-01-01');
  await form.locator('[name=last]').fill('2026-01-02');
  const notices=group=>form.locator('[data-som-chat]').evaluate((el,g)=>el.dispatchEvent(new CustomEvent('som-shift-notices',{detail:JSON.stringify({group:g,text:'Prueba',count:1})})),group);
  await notices('OTRO GRUPO');
  assert(await form.locator('[data-preview]').isDisabled());
  await notices('INFORMACIÓN MV SOMERSET');
  assert(await form.locator('[data-preview]').isEnabled());
  await form.locator('[data-another]').click();
  await form.locator('[name=chatName]').fill('Bodega 1');
  await notices('Bodega 1');
  await notices('Bodega 1');
  assert.equal(await form.locator('[data-chat-list] button').count(),2);
  await form.locator('[data-chat-list] button').first().click();
  await form.locator('[data-chat-list] button').click();
  await form.locator('[data-add]').click();
  for(const [key,value] of Object.entries({'Persona':'Ana','Puesto':'B1','Entrada':'18:00:00','Fecha final':'2026-01-02','Salida':'06:00:00'})){
    await form.getByLabel(key,{exact:true}).fill(value);
  }
  assert.match(await form.locator('[data-total]').innerText(),/12[,.]00 horas.*180[,.]00/);
  await form.getByLabel('Equipo').selectOption('MSL');
  assert.match(await form.locator('[data-total]').innerText(),/Costo ₡0[,.]00/);
  await page.locator('#shiftTest').evaluate(el=>el.remove());
  await page.getByText('16/10/2026',{exact:true}).first().waitFor();
  if(process.env.TALLY_SCROLL){
   const holder=page.locator('.tabulator-tableholder');
   const guide=page.locator('.tabulator-cell[tabulator-field="guide"]').first();
   await guide.dblclick();
   await guide.locator('input').fill('123456789012345');
   const position=()=>holder.evaluate(h=>[h.scrollTop,h.scrollLeft,document.activeElement.tagName,h.querySelector('.tabulator-range-only-cell-selected')?.getAttribute('tabulator-field')]);
   console.log(await position());
   await page.keyboard.press('ArrowDown');
   console.log(await position());
   assert.equal(await guide.textContent(),'123456789012345');
   assert.equal(await page.locator('.tabulator-range-only-cell-selected').evaluate(c=>c.parentElement.previousElementSibling?.querySelector('[tabulator-field="guide"]').textContent),'123456789012345');
   await holder.hover();
   for(const [x,y] of [[0,400],[300,0],[0,2400],[0,-2800]]){
    await page.mouse.wheel(x,y);await page.waitForTimeout(150);console.log(await position());
   }
   await page.waitForTimeout(600);
   assert.deepEqual((await position()).slice(0,2),[0,300]);
   assert.deepEqual(errors,[]);return;
  }
  for(const [field,value] of [['guide','12345678901234567890'],['entry','09:']]){
   const cell=page.locator('.tabulator-cell[tabulator-field="'+field+'"]').first();
   await cell.dblclick();
   const edit=cell.locator('input');
   await edit.fill(value);
   await page.evaluate(()=>{
    Object.defineProperty(document,'hidden',{configurable:true,value:true});
    document.dispatchEvent(new Event('visibilitychange'));
    document.activeElement.blur();
    delete document.hidden;
    document.dispatchEvent(new Event('visibilitychange'));
   });
   await page.keyboard.type('12');
   assert.equal(await edit.inputValue(),value+'12');
   await edit.press('Escape');
  }
  const dateHeader=page.locator('.tabulator-col[tabulator-field="date"]');
  const originalWidth=(await dateHeader.boundingBox()).width;
  const edge=await dateHeader.boundingBox();
  await page.mouse.move(edge.x+edge.width-2,edge.y+edge.height/2);
  await page.mouse.down();await page.mouse.move(edge.x+25,edge.y+edge.height/2,{steps:12});await page.mouse.up();
  assert.equal((await dateHeader.boundingBox()).width,originalWidth,'Accidental header drag must not shrink a column');
  await page.mouse.dblclick(edge.x+edge.width-2,edge.y+edge.height/2);
  assert.equal((await dateHeader.boundingBox()).width,originalWidth,'Header double-click must not resize a column');
  const entry=page.locator('.tabulator-row .tabulator-cell[tabulator-field="entry"]').first();
  await entry.dblclick();await entry.locator('input').fill('09:01');await entry.locator('input').press('Enter');
  await page.waitForFunction(()=>window.savedRows?.[0]?.entry==='09:01');
  assert.equal(await entry.innerText(),'09:01');
  assert.equal(await page.locator('#tallySave').count(),0);
  assert.equal(await page.locator('#tallyStatus').innerText(),'');
  await page.evaluate(()=>{window.failNextSave=true;});
  await entry.dblclick();await entry.locator('input').fill('09:02');await entry.locator('input').press('Enter');
  await page.getByText('Sin conexion',{exact:true}).waitFor();
  await page.waitForFunction(()=>window.savedRows?.[0]?.entry==='09:02');
  assert.equal(await page.locator('#tallyStatus').innerText(),'');
  await entry.dblclick();await entry.locator('input').fill('09:01');await entry.locator('input').press('Enter');
  await entry.dblclick();await entry.locator('input').fill('25:90');await entry.locator('input').press('Enter');
  assert.equal(await entry.innerText(),'09:01');
  assert.equal(await page.evaluate(()=>SOMTally.pasteValue('entry','09:01:00')),'09:01');
  for(const [field,letter,expected] of [['company','A','AEGRA'],['company','M','MANEJOS'],['company','G','GUEAL'],['company','g','GUEAL'],['seal','S','Si'],['seal','N','No']]){
   const cell=page.locator(`.tabulator-row .tabulator-cell[tabulator-field="${field}"]`).first();
   await cell.dblclick();await cell.locator('input').fill(letter);await cell.locator('input').press('Enter');
   assert.equal(await cell.innerText(),expected);
  }
  const dates=page.locator('.tabulator-row .tabulator-cell[tabulator-field="date"]');
  await dates.first().dblclick();
  assert.equal(await dates.first().locator('input').getAttribute('type'),'text');
  assert.equal(await dates.first().locator('input').inputValue(),'16/10/2026');
  await dates.first().locator('input').fill('17/10/2026');await dates.first().locator('input').press('Enter');
  await dates.first().dblclick();await dates.first().locator('input').fill('31/02/2026');await dates.first().locator('input').press('Enter');
  assert.equal(await dates.first().innerText(),'17/10/2026');
  const first=await dates.first().boundingBox(),third=await dates.nth(2).boundingBox();
  await page.mouse.move(first.x+20,first.y+15);await page.mouse.down();await page.mouse.move(third.x+20,third.y+15,{steps:8});await page.mouse.up();
  await page.keyboard.press('Control+d');
  await page.waitForFunction(()=>window.savedRows?.slice(0,3).every(r=>r.date==='2026-10-17'));
  assert.equal(await dates.nth(2).innerText(),'17/10/2026');
  await page.context().grantPermissions(['clipboard-read','clipboard-write']);
  await dates.first().click();await page.keyboard.press('Control+c');
  assert((await page.evaluate(()=>navigator.clipboard.readText())).includes('2026'));
  const fourth=await dates.nth(3).boundingBox(),fifth=await dates.nth(4).boundingBox();
  await page.mouse.move(fourth.x+20,fourth.y+15);await page.mouse.down();await page.mouse.move(fifth.x+20,fifth.y+15,{steps:8});await page.mouse.up();
  await page.keyboard.press('Control+v');
  await page.waitForFunction(()=>window.savedRows?.slice(0,5).every(r=>r.date==='2026-10-17'));
  assert.equal(await dates.nth(4).innerText(),'17/10/2026');
  assert.equal(await page.evaluate(()=>SOMTally.pasteValue('date','16/10/2026')),'2026-10-16');
  assert.equal(await page.evaluate(()=>SOMTally.payloadRows([{id:'test',date:'2026-10-16'}])[0].date),'2026-10-16');
  const holder=page.locator('.tabulator-tableholder');
  await holder.evaluate(el=>{el.scrollTop=6400;el.scrollLeft=240;});
  await page.waitForTimeout(150);
  const scrollA=await holder.evaluate(el=>({top:el.scrollTop,left:el.scrollLeft}));
  await page.getByRole('tab',{name:'Bodega 4',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[data-hold="4"][aria-selected="true"]')&&!document.querySelector('#tallyReload').disabled);
  assert.equal(await holder.evaluate(el=>el.scrollTop),0);
  await holder.evaluate(el=>{el.scrollTop=3200;el.scrollLeft=120;});
  await page.waitForTimeout(150);
  const scrollB=await holder.evaluate(el=>({top:el.scrollTop,left:el.scrollLeft}));
  await page.getByRole('tab',{name:'Bodega 1',exact:true}).click();
  await page.waitForFunction(()=>!document.querySelector('#tallyReload').disabled&&document.querySelector('.tabulator-tableholder').scrollTop===6400);
  assert.deepEqual(await holder.evaluate(el=>({top:el.scrollTop,left:el.scrollLeft})),scrollA);
  await page.getByRole('tab',{name:'Bodega 4',exact:true}).click();
  await page.waitForFunction(()=>!document.querySelector('#tallyReload').disabled&&document.querySelector('.tabulator-tableholder').scrollTop===3200);
  assert.deepEqual(await holder.evaluate(el=>({top:el.scrollTop,left:el.scrollLeft})),scrollB);
  await page.locator('#tallyProject').selectOption('2');
  await page.getByText('OTHER DRIVER',{exact:true}).first().waitFor();
  assert.equal(await page.getByText('LAURA DRIVER',{exact:true}).count(),0);
  page.on('dialog',dialog=>dialog.accept());
  const row=page.locator('.tabulator-row').first();
  await row.locator('[tabulator-field="date"]').click({button:'right'});
  if(process.env.TALLY_TOUCH==='1'){
   assert.equal(await page.getByText('Eliminar fila(s)',{exact:true}).count(),0,'No floating delete menu on tablet');
   await row.locator('.tabulator-row-header').click();
   await page.locator('#tallyDelete').click();
  }else await page.getByText('Eliminar fila(s)',{exact:true}).click();
  await page.waitForFunction(()=>window.savedRows?.length===4);
  await page.locator('.tabulator-row').first().locator('.tabulator-row-header').click();
  await page.keyboard.press('Delete');
  await page.waitForFunction(()=>window.savedRows?.length===3);
  fs.mkdirSync(path.join(root,'tmp/tally-qa'),{recursive:true});
  if(process.env.TALLY_TOUCH==='1'){
   await page.setViewportSize({width:1024,height:900});
   const height=(await page.locator('.tally-grid').boundingBox()).height;
   const cell=page.locator('.tabulator-row [tabulator-field="plate"]').first();
   const dimensions=async()=>page.locator('.tabulator-row').first().locator('.tabulator-cell').evaluateAll(cells=>cells.map(cell=>({width:cell.offsetWidth,height:cell.offsetHeight})));
   const fixedDimensions=await dimensions();
   await cell.tap();await cell.tap();
   await cell.locator('input').fill('987654');
   assert.deepEqual(await dimensions(),fixedDimensions,'Editing must not change cell dimensions');
   assert(await page.evaluate(()=>Object.keys(sessionStorage).some(key=>key.endsWith(':editing')&&sessionStorage.getItem(key).includes('987654'))));
   await page.setViewportSize({width:1024,height:500});
   assert.equal((await page.locator('.tally-grid').boundingBox()).height,height,'Keyboard viewport must not collapse grid');
   assert.deepEqual(await dimensions(),fixedDimensions,'Keyboard must not resize cells');
   await cell.locator('input').press('Enter');
   await page.setViewportSize({width:600,height:960});
   const spc=page.locator('.tabulator-row [tabulator-field="spc"]').first();
   await spc.tap();await spc.tap();await spc.locator('input').fill('12345678');await spc.locator('input').press('Enter');
   assert.equal(await spc.innerText(),'12345678');
   assert.equal((await spc.boundingBox()).width,120);
   assert(await spc.evaluate(el=>el.scrollWidth<=el.clientWidth),'SPC must show full number in portrait');
   await cell.tap();await cell.tap();
   assert.equal(await cell.locator('input').evaluate(el=>getComputedStyle(el).fontSize),'16px');
   await page.evaluate(()=>window.dispatchEvent(new Event('beforeunload',{cancelable:true})));
   await page.waitForFunction(()=>window.savedRows?.some(row=>row.plate==='987654'));
   await holder.evaluate(el=>{el.scrollTop=3400;el.scrollLeft=0;});
   await page.waitForTimeout(150);
   const target=await page.locator('.tabulator-row [tabulator-field="date"]').evaluateAll(cells=>{const bounds=document.querySelector('.tabulator-tableholder').getBoundingClientRect();return cells.findIndex(el=>{const r=el.getBoundingClientRect();return r.top>bounds.top+60&&r.bottom<bounds.bottom-30;});});
   const dateCell=page.locator('.tabulator-row [tabulator-field="date"]').nth(target);
   const positionBefore=await holder.evaluate(el=>({top:el.scrollTop,left:el.scrollLeft}));
   await dateCell.tap();await dateCell.tap();await dateCell.locator('input').waitFor();
   assert.deepEqual(await holder.evaluate(el=>({top:el.scrollTop,left:el.scrollLeft})),positionBefore,'Double tap must keep the selected row in place');
   for(const offset of [1,0,2,0]){
    const next=page.locator('.tabulator-row [tabulator-field="date"]').nth(target+offset);
    await next.tap();await next.tap();
    await next.locator('input').waitFor();
    assert(await next.evaluate(el=>el.contains(document.activeElement)),'Focus must stay in exactly the tapped cell');
    assert.equal(await page.locator('.tabulator-cell.tabulator-editing').count(),1);
   }
   await dateCell.locator('input').press('Escape');
  }
  for(const width of [1440,390]){
   await page.setViewportSize({width,height:1000});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`overflow ${width}`);
   await page.screenshot({path:path.join(root,`tmp/tally-qa/tally-${width}.png`),fullPage:true});
  }
  await page.evaluate(()=>SOMTally.mount(document.querySelector('#app'),{user:'qa',company:'QA',headers:()=>({}),
   getJSON:async p=>p==='/tally/bootstrap'?{projects:[{id:8,name:'QA',holds:[2]}],drivers:[],companies:[],services:[],editable:false}:
    {revision:0,drivers:[],rows:['3','','03','consecutivo #3','abc','1'].map((stowage,i)=>({id:crypto.randomUUID(),stowage,guide:i===1?'':'G'+i}))}}));
  const repeated=page.locator('[data-detail="duplicates"]:enabled');
  await repeated.hover();
  assert.equal(await repeated.getAttribute('title'),'3 · Filas 1, 3, 4');
  assert.equal(await repeated.locator('strong').textContent(),'2');
  await repeated.click();
  assert.deepEqual(await page.locator('dialog tbody td:nth-child(2)').allTextContents(),['1','3','4']);
  await page.locator('dialog [data-close]').click();
  const missing=page.locator('[data-detail="missing"]');
  assert.equal(await missing.locator('strong').textContent(),'1');
  assert.equal(await missing.locator('small').textContent(),'2 · Ver detalle');
  await missing.locator('strong').click();
  assert.equal(await page.locator('dialog p').first().textContent(),'2');
  await page.locator('dialog [data-close]').click();
  await page.locator('[data-detail="invalid"]').click();
  assert.equal(await page.locator('dialog tbody td:nth-child(2)').textContent(),'5');
  assert.deepEqual(errors,[]);console.log('PASS metrics unordered/duplicates/blanks, project driver isolation, desktop/mobile');
 }finally{await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
