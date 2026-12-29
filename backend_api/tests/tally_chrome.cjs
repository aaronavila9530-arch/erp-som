const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const dir=path.join(__dirname,'../../chrome-som-turnos');
const source=n=>fs.readFileSync(path.join(dir,n),'utf8');
for(const c of JSON.parse(source('manifest.json')).content_scripts)
  for(const f of c.js)new vm.Script(source(f));
new vm.Script(source('worker.js'));
const header={isConnected:true,querySelector:()=>({title:'GRUPO MV PRUEBA'})};
const node=(time,message)=>({getAttribute:()=>time,querySelector:()=>({innerText:message})});
const one=node('[6:05 p. m., 26/12/2026] Ana: ','Quedo en puesto filtro 1 de 18 a 06');
const main={querySelector:()=>one,querySelectorAll:()=>[one,one,
  node('[05:10, 27/12/26] José: ','Salida B2'),node('[00:00, 25/12/26] Ana: ','Entrada'),
  node('[06:00, 26/12/26] José: ','Gracias')]};
one.parentElement=main;
const document={querySelector:s=>s==='#main'?main:header,
  querySelectorAll:()=>[{title:'Otro chat'},{title:'GRUPO MV PRUEBA'},{title:'Bodega 2'}]};
const ctx=vm.createContext({document,chrome:{runtime:{onMessage:{addListener(){}}}}});
vm.runInContext(source('reader.js'),ctx);
(async()=>{
  const info=ctx.inspect('MV Prueba');
  assert.equal(info.suggestions.join(','),'GRUPO MV PRUEBA,Bodega 2');
  const request={group:info.group,first:'2026-12-26',last:'2026-12-27'};
  const result=await ctx.collect(request);
  assert.equal(result.count,2);
  assert.match(result.text,/26\/12\/2026, 18:05 - Ana/);
  assert.doesNotMatch(result.text,/Gracias|Entrada/);
  assert.equal(result.partial,false);
  await assert.rejects(ctx.collect({...request,group:'Otra operación'}),/cambió/);
  await assert.rejects(ctx.collect({...request,first:'2027-01-01'}),/No hay avisos/);
  console.log('OK: sugerencias, reloj 12/24 h, rango, texto, duplicados, chat cambiado, sin avisos');
})().catch(e=>{console.error(e);process.exitCode=1});
