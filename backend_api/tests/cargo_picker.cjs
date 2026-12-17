const {chromium}=require(process.env.PLAYWRIGHT_PATH||'playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'msedge'});
 try{
 const p=await browser.newPage();p.setDefaultTimeout(4000);
 await p.setContent('<main></main>');
 for(const path of ['mci_surveys/editor','report_links/admin'])await p.addScriptTag({path:'backend_api/assets/'+path+'.js'});
 await p.evaluate(()=>{
   window.calls=[];
   window.fetch=async(url,opt={})=>{
     const r={consec:556,buque_contenedor:'MV Fabulous Diva V1',cliente:'PANDI',fecha_inicio:'2026-12-08',hora_inicio:'09:20:00',operacion:'CARGO DISCHARGE SUPERVISION',num_informe:window.started?'TEST':''};
     if(opt.body)calls.push(JSON.parse(opt.body));
     if(url.includes('/confirmar/')){window.started=true;return Response.json({num_informe:'TEST'});}
     if(url.includes('/bootstrap'))return Response.json({permissions:{create:true,edit:true},ready:true,sections:{},groups:{}});
     if(url.includes('/services?'))return Response.json({data:window.saved?[]:[r]});
     if(url.endsWith('/admin'))return Response.json(opt.method==='POST'?{path:'/report-links#test'}:{types:{'mci:cargo':'Cargo Condition'},links:[]});
     if(url.includes('/search?'))return Response.json(window.saved?[{id:11,label:'TEST'}]:[]);
     if(url.includes('/recipients'))return Response.json([{name:'Manfred',code:'MCI-test'}]);
     if(opt.method==='POST'){window.saved=true;return Response.json({data:{id:11,content:JSON.parse(opt.body).content,report_number:'TEST'}});}
     return Response.json({data:[]});
   };
   return SOMMCISurveys.mount(document.querySelector('main'),{kind:'cargo',headers:()=>({})});
 });
 await p.click('[data-create]');
 p.once('dialog',d=>d.dismiss());await p.click('[data-service]');
 assert.equal(await p.evaluate(()=>calls.length),0);
 p.on('dialog',d=>d.accept());await p.click('[data-service]');
 await p.fill('[name=report_type]','Pre Discharging Survey');
 await p.click('#mci-form button[type=submit]');
 assert.equal(await p.evaluate(()=>calls[1].content.report_type),'Pre Discharging Survey');
 await p.evaluate(()=>{started=false;saved=false;return reportLinks(fetch,{},'MCI-CR')});
 await p.selectOption('#rid','service:556');await p.click('#prepare');
 await p.getByText('Crear borrador',{exact:true}).click();
 await p.waitForFunction(()=>document.querySelector('#rid').value==='11');
 assert.equal(await p.evaluate(()=>calls.length),4);
 await p.click('#close');
 await p.evaluate(()=>{saved=false;return reportLinks(fetch,{},'MCI-CR')});
 await p.selectOption('#rid','service:556');
 await p.selectOption('#recipient','MCI-test');
 await p.selectOption('#mode','edit');await p.selectOption('#unit','86400000');
 await p.fill('#hours','8');
 await p.click('#shareReports button[type=submit]');
 await p.waitForSelector('#out input');
 const [draft,link]=await p.evaluate(()=>calls.slice(4));
 assert.equal(draft.service_id,556);assert.equal(link.rid,11);
 assert.equal(link.recipient_code,'MCI-test');assert.equal(link.editable,true);
 assert.equal(Math.round((Date.parse(link.expires_at)-Date.now())/86400000),8);
 assert.ok((await p.inputValue('#out input')).endsWith('#test'));
 console.log('Cargo picker and links OK');
 }finally{await browser.close();}
})();
