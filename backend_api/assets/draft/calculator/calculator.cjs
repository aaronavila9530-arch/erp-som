'use strict';
const calculate = require('xlsx-calc');
const functions = require('@formulajs/formulajs');
calculate.import_functions(functions);
// xlsx-calc's built-in ROUND uses Math.round (wrong at negative half ties).
// Formula.js preserves Excel's symmetric decimal rounding.
calculate.import_functions({ROUND:functions.ROUND,SUM:functions.SUM,
  VLOOKUP:(key,table,index,approx)=>functions.VLOOKUP(key,table.filter(row=>row[0]!=null&&row[0]!==''),index,approx)
},{override:true});
const rawIf=require('xlsx-calc/src/formulas-raw.js').IF;
calculate.import_raw_functions({IF:function(...args){const result=rawIf(...args);if(result instanceof Error)throw result;return result;}});
calculate.import_raw_functions({CONCATENATE:(...args)=>functions.CONCATENATE(...args.map(expression=>{
  const reference=expression.args?.length===1&&expression.args[0];
  if(reference?.parseRef){const r=reference.parseRef(),cell=r.sheet[r.cell_name];if(!cell||!cell.f&&(cell.v==null||cell.v===''))return '';}
  const value=expression.calc();
  return typeof value==='number'?String(Number(value.toPrecision(15))).replace('.',','):value;
}))});
const clone = value => JSON.parse(JSON.stringify(value));
const errorCodes = {0:'#NULL!',7:'#DIV/0!',15:'#VALUE!',23:'#REF!',29:'#NAME?',36:'#NUM!',42:'#N/A'};
function valueOf(cell) {
  if (!cell) return null;
  if (cell.t === 'e') return cell.w || (cell.v instanceof Error ? cell.v.message : errorCodes[cell.v]) || String(cell.v);
  if (typeof cell.v === 'number' && !Number.isFinite(cell.v)) return '#NUM!';
  return cell.f && cell.v == null ? 0 : cell.v ?? null;
}
const isError=v=>typeof v==='string'&&/^#(DIV\/0!|VALUE!|REF!|N\/A|NAME\?|NUM!|NULL!)/.test(v);
function equal(a,b) {return typeof a === 'number' && typeof b === 'number' ? Math.abs(a-b)<=1e-8 : a===b || isError(a)&&isError(b);}
function create(model) {
  const source = clone(model.workbook);
  for (const cells of Object.values(source.Sheets)) for (const cell of Object.values(cells)) if(cell.f) {
    // Legacy Excel accepts repeated leading unary + and + before a text
    // literal. Normalize these two template spellings only, not saved formulas.
    cell.f=cell.f.replace(/^\++/,'');
    if(cell.f==='E!Y18&+" MT"')cell.f='CONCATENATE(E!Y18," MT")';
  }
  const inputs = new Map(model.inputs.map(i=>[i.sheet+'!'+i.address,i]));
  const formulas = Object.entries(source.Sheets).flatMap(([s,cells])=>Object.entries(cells).filter(([,c])=>c.f).map(([a])=>[s,a]));
  const epoch = Date.parse(model.epoch+'T00:00:00Z');
  function evaluate(edits) {
    // Start from the saved graph every time: cleared or restored inputs cannot
    // inherit a value or an error from an earlier calculation.
    const book = clone(source);
    for (const edit of edits) {
      const input = inputs.get(edit.sheet+'!'+edit.address);
      if (!input) throw new Error('Celda no editable: '+edit.sheet+'!'+edit.address);
      let v=edit.value;
      if (v==null || v==='') {delete book.Sheets[edit.sheet][edit.address];continue;}
      if (typeof v==='string' && (/^[=+@]/.test(v)||v.length>4000)) throw new Error('El dato debe ser un valor, no una formula.');
      if (input.kind) {
        if (String(v).includes('-')) {
          const stamp=Date.parse(String(v).slice(0,10)+'T00:00:00Z');
          v=(stamp-epoch)/86400000;
          if (model.epoch==='1899-12-30' && v>0 && v<=60) v--;
        } else {
          const parts=String(v).split(':').map(Number);
          v=(parts[0]*3600+parts[1]*60+(parts[2]||0))/86400;
        }
      } else if (edit.sheet==='Deductions' && /^(G|Z)(1[1-9]|[23][0-9]|40|4[7-9]|5[0-2])$/.test(edit.address) && /^(EMPTY|GAUGE)$/i.test(String(v))) {
        v=String(v).toUpperCase();
      } else if (input.numeric) {
        const number=String(v).trim().replace(/^(-?\d*),(\d*)$/,'$1.$2');
        if (!/^-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(number)) throw new Error(edit.sheet+'!'+edit.address+': numero invalido');
        v=Number(number);
      }
      if (typeof v==='number' && !Number.isFinite(v)) throw new Error('Numero invalido');
      book.Sheets[edit.sheet][edit.address]={v,t:typeof v==='number'?'n':'s'};
    }
    calculate(book);
    return book;
  }
  // An unfamiliar formula or a mismatch disables this fast path. Never show a
  // locally calculated result merely because the engine accepted the syntax.
  const initial=evaluate([]);
  for (const [s,a] of formulas) {
    const expected=source.Sheets[s][a].v;
    if (!equal(expected,valueOf(initial.Sheets[s][a]))) throw new Error('Verificacion local pendiente: '+s+'!'+a);
  }
  function run(edits, baseline) {
    const book=evaluate(edits), view=clone(baseline);
    const get=(s,a)=>valueOf(book.Sheets[s]?.[a]);
    const dates=new Map(model.dates.map(([s,a,k])=>[s+'!'+a,k]));
    for (const input of model.inputs) if(input.kind) dates.set(input.sheet+'!'+input.address,input.kind);
    function displayed(s,a) {
      const v=get(s,a),kind=dates.get(s+'!'+a);
      if (typeof v!=='number'||!kind) return v;
      if (kind==='time') return new Date(Math.round(v*86400000)).toISOString().slice(11,19);
      const serial=model.epoch==='1899-12-30'&&v>0&&v<60?v+1:v;
      return new Date(epoch+Math.round(serial*86400000)).toISOString().replace('.000Z','');
    }
    for(const layout of Object.values(view.layouts||{}))for(const row of layout.rows)for(const cell of row.cells)cell.value=displayed(layout.sheet,cell.address);
    for(const table of view.deductions||[])for(const row of table.rows)for(const cell of row)cell.value=get('Deductions',cell.address);
    const errors=formulas.map(([s,a])=>[s,a,get(s,a)]).filter(([, ,v])=>typeof v==='string'&&/^#(DIV\/0!|VALUE!|REF!|N\/A|NAME\?|NUM!|NULL!)/.test(v));
    const results=Object.fromEntries(Object.entries(model.results).map(([k,a])=>[k,get('Draft',a)]));
    const pending=errors.length>0||Object.values(results).some(v=>typeof v!=='number'||!Number.isFinite(v));
    view.calculation_pending=pending;
    view.calculation_errors=errors.slice(0,30).map(([s,a,v])=>s+'!'+a+': '+v);
    view.results=pending?Object.fromEntries(Object.keys(results).map(k=>[k,null])):results;
    return {workbook_view:view,results:view.results};
  }
  return {run,evaluate,valueOf};
}
module.exports={create};
