const {chromium}=require('C:/Program Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1130-87-0_26.1130.87.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/playwright');
const fs=require('fs'),assert=require('assert/strict');
const copies=new Map();
let pause=false,release;
const server=require('http').createServer(async(req,res)=>{
 const p=req.url,json=o=>res.end(JSON.stringify(o));
 res.setHeader('Content-Type',p==='/'?'text/html; charset=utf-8':p.endsWith('.js')?'text/javascript; charset=utf-8':'application/json');
 if(p==='/')return res.end('<section id="content"><form><input id="name"><input id="iban"><input id="token"></form></section><script src="/offline.js"></script><script src="/forms.js"></script>');
 if(['/offline.js','/forms.js'].includes(p))return res.end(fs.readFileSync('backend_api/assets'+p));
 if(p==='/som/web-version')return json({asset_version:'test'});
 if(!p.startsWith('/som/recovery/'))return res.end();
 const id=p.split('/').pop(),k=req.headers['x-company-code']+p;
 if(req.method==='PUT'){
  let b='';for await(const part of req)b+=part;
  assert.ok(!b.includes('demo-name'));
  const data=JSON.parse(b);
  if(pause){pause=false;await new Promise(r=>release=r);}
  copies.set(k,data);return json({id,seq:data.seq});
 }
 return json(copies.get(k));
});
server.listen(0,'127.0.0.1',async()=>{
 let browser;
 try{
 browser=await chromium.launch({channel:'msedge',headless:true});
 const page=await browser.newPage({hasTouch:true,viewport:{width:800,height:960}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 page.setDefaultTimeout(14000);
 await page.goto('http://127.0.0.1:'+server.address().port);
 await page.evaluate(()=>{
  window.company='MCI-CR';
  const headers=()=>({'X-Company-Code':company,'X-User':'test','Content-Type':'application/json'});
  SOMOffline.start(headers);SOMForms.start(headers,()=>window.section);
  window.rows=()=>Object.keys(localStorage).filter(k=>k.startsWith('som:forms:')).map(k=>JSON.parse(localStorage[k]));
 });
 const modules=['dashboard','master_data','servicios','finanzas','hhrre','comercial','informes','portia','qa_som','admin_users'];
 await page.context().setOffline(true);await page.waitForFunction(()=>!navigator.onLine);
 for(const m of modules){
  await page.evaluate(m=>window.section=m,m);
  await page.fill('#name','demo-name-'+m);await page.fill('#iban','private'+m);await page.fill('#token','private'+m);
 }
 assert.equal(await page.evaluate(()=>rows().length),10);
 assert.ok(!await page.evaluate(()=>JSON.stringify(rows()).includes('private')));
 await page.evaluate(()=>{company='MSL-CR';SOMForms.switchCompany();});
 await page.context().setOffline(false);await page.waitForTimeout(600);
 assert.equal(copies.size,0);
 await page.evaluate(()=>{company='MCI-CR';SOMForms.switchCompany();});
 await page.waitForFunction(()=>rows().every(r=>r.saved));
 assert.equal(copies.size,10);
 await page.context().setOffline(true);await page.waitForFunction(()=>!navigator.onLine);
 await page.fill('#name','demo-name-next');
 pause=true;
 await page.context().setOffline(false);
 await page.waitForTimeout(500);
 await page.context().setOffline(true);await page.waitForFunction(()=>!navigator.onLine);
 await page.fill('#name','demo-name-updated');
 release();
 await page.context().setOffline(false);
 await page.waitForFunction(()=>rows().every(r=>r.saved));
 assert.equal(copies.size,11);
 assert.equal(await page.evaluate(()=>rows().length),11);
 assert.ok(!await page.evaluate(()=>JSON.stringify(rows()).includes('demo-name')));
 await page.getByText('Ver respaldos de formularios').click();
 for(const b of await page.getByText('Ver campos').all())await b.click();
 await page.waitForFunction(()=>[...document.querySelectorAll('pre')].every(p=>p.textContent.includes('demo-name')));
 const text=await page.locator('dialog').innerText();
 assert.ok(text.includes('demo-name-updated'));assert.ok(!text.includes('Copia local'));
 await page.getByText('Cerrar').click();
 await page.context().setOffline(true);await page.waitForFunction(()=>!navigator.onLine);
 console.log(await page.evaluate(()=>[rows().length,rows().filter(r=>!r.saved).length,document.querySelector('body>button')?.textContent]));
 await page.getByText('Ver respaldos de formularios').click();
 for(const b of await page.getByText('Ver campos').all())await b.click();
 await page.waitForFunction(()=>[...document.querySelectorAll('pre')].every(p=>p.textContent.includes('demo-name')));
 assert.deepEqual(errors,[]);
 console.log('OK: 10 module scopes, encrypted upload, readback, private fields, delayed ACK and company isolation');
 }catch(e){console.error(e);process.exitCode=1;}finally{await browser?.close();server.close();}
});
