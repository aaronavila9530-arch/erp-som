const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../routers/som_web.py'),'utf8');
const source=html.slice(html.indexOf('function hrHourStatusClass'),html.indexOf('    async function loadHrHours'));
const view={querySelector:()=>null},values={};
const rows=[['2026-12',3.25,'APROBADO'],['2027-01',2,'RECHAZADO'],['2027-01',4,'PENDIENTE']]
  .map(([mes_envio,duracion_horas,estado],i)=>({id:i+1,usuario:'Ana',mes_envio,duracion_horas,estado}));
const exportCode=html.slice(html.indexOf('function downloadHrHoursExcel()')).split('\n    }')[0]+'\n}';
const api=new Function('$','hrRows','valueFrom','esc','enhanceExcelTables','downloadExcelFile',
  'let selectedHrHourIds=new Set(),hrHourPolicies=new Map([["ana",{horas_contratadas:10}]]);'+source+exportCode+
  ';return [renderHrHoursView,toggleHrHourSelection,toggleAllHrHours,downloadHrHoursExcel]')(
  ()=>view,rows,id=>values[id]||'',String,()=>{},(_,data,cols)=>{assert(cols.includes('mes_envio'));assert.deepEqual(data.map(x=>x.id),[2]);});
const [render,pick,all,download]=api;
render();
assert.match(view.innerHTML,/9.25 h visibles/);
pick(1,true);pick(2,true);
assert.match(view.innerHTML,/5.25 h seleccionadas/);
assert.match(view.innerHTML,/Horas sin rechazadas<\/span><strong>3.25 h/);
assert.match(view.innerHTML,/6.75 h/);
values.hrHourFilterMonth='2027-01';render();
assert.match(view.innerHTML,/2 visibles · 1 seleccionados · 2 h/);
download();
all(true);assert.match(view.innerHTML,/6 h seleccionadas/);
all(false);assert.match(view.innerHTML,/6 h visibles/);
console.log('PASS month, selection, rejected hours, balance and Excel scope');
