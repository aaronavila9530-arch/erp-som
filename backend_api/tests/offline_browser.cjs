const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1130-87-0_26.1130.87.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const fs=require('fs'),assert=require('assert/strict'),db=new(require('node:sqlite').DatabaseSync)(':memory:');
const f=JSON.parse(fs.readFileSync('tmp/draft-engine-probe/SPAR ELECTRA-cases.json'));
db.exec('create table changes(company text,body text,t integer)');
let outage=false;
const probes=[];
const server=require('http').createServer(async(req,res)=>{
 const p=req.url.split('?')[0],json=o=>res.end(JSON.stringify(o));
 if(p==='/')return res.end('<div id="root"></div><script src="/offline.js"></script><script src="/draft-calculator.js"></script><script src="/draft.js"></script>');
 if(['/offline.js','/draft.js','/draft-calculator.js'].includes(p))return res.end(fs.readFileSync('backend_api/assets'+(p==='/offline.js'?'':'/draft')+p));
 if(p==='/som/web-version'){
  probes.push(Date.now());
  if(outage){res.statusCode=503;return json({});}
  return json({asset_version:'test'});
 }
 if(p.endsWith('/bootstrap'))return json({ready:true,permissions:{view:true,edit:true,create:true},narrative_fields:{}});
 const item={id:1,report_number:'TEST',vessel:'SPAR ELECTRA',client:'TEST',status:'Draft',revision:1,workbook_view:f.view,results:f.view.results,narrative:{},calculation_model:f.model};
 if(req.method==='PATCH'){
  assert.equal(p,'/informes/draft/1');
  let b='';for await(const part of req)b+=part;
  db.prepare('insert into changes values(?,?,?)').run(req.headers['x-company-code'],b,Date.now());
  return json({...item,revision:2});
 }
 return json(p.endsWith('/1')?item:{data:[item]});
});
server.listen(0,'127.0.0.1',async()=>{
 let browser;
 try{
 browser=await chromium.launch({channel:'msedge',headless:true});
 for(const width of [1440,800,390]){
  const company=width===800?'MSL-CR':'MCI-CR';
  const page=await browser.newPage({viewport:{width,height:940},hasTouch:width<1000,isMobile:width<1000});
  page.setDefaultTimeout(10000);
  page.on('pageerror',e=>console.error(e.message));
  await page.goto('http://127.0.0.1:'+server.address().port);
  await page.evaluate(company=>{
   const headers=()=>({'X-Company-Code':company,'X-User':'test','Content-Type':'application/json'});
   SOMOffline.start(headers);SOMDraft.mount(document.querySelector('#root'),{company,headers});
  },company);
  await page.locator('[data-open]').click();
  const field=page.locator('[data-sheet="Draft"][data-address="A8"]');
  await field.waitFor({state:'attached'});
  db.exec('delete from changes');
  await page.context().setOffline(true);
  await page.waitForFunction(()=>!navigator.onLine);
  await field.fill('12');await field.fill('13');
  await page.waitForTimeout(5500);
  assert.equal(await field.inputValue(),'13');
  const pending=await page.evaluate(()=>Object.keys(localStorage).filter(k=>k.startsWith('som:outbox:')).map(k=>JSON.parse(localStorage[k]).body));
  assert.equal(pending.length,1);
  assert.ok(pending[0].edits.some(e=>e.address==='A8'&&e.value==='13'));
  assert.equal(db.prepare('select count(*) n from changes').get().n,0);
  outage=width===800;probes.length=0;
  let start=Date.now();await page.context().setOffline(false);
  if(outage){
   await page.waitForTimeout(10600);
   assert.equal(db.prepare('select count(*) n from changes').get().n,0);
   assert.ok(probes.length>=2);
   console.log('503 probes',probes.map(t=>t-start));
   assert.equal(await field.inputValue(),'13');
   start=Date.now();outage=false;
  }
  await page.waitForFunction(()=>!Object.keys(localStorage).some(k=>k.startsWith('som:outbox:')));
  await page.waitForTimeout(600);
  const rows=db.prepare('select * from changes').all();
  assert.equal(rows.length,1);assert.equal(rows[0].company,company);
  assert.deepEqual(JSON.parse(rows[0].body),pending[0]);
  assert.ok(rows[0].t-start<5300);
  console.log(width,company,rows[0].t-start,'ms',width===800?'timer':'online');
  await page.close();
 }
 }catch(e){console.error(e);process.exitCode=1;}finally{await browser?.close();server.close();db.close();}
});
