(() => {
  'use strict';
  let active;
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const amount=v=>typeof v==='number'?v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}):'—';
  function canLeave(){return !active||(!active.busy&&(!active.dirty||confirm('Hay cambios sin guardar. Desea salir?')));}
  function destroy(){if(active){active.controller.abort();window.removeEventListener('beforeunload',active.unload);}active=null;}
  async function mount(root,options){
    const fetch=window.SOMOffline?.transport||options.transport||window.fetch.bind(window);
    destroy();
    const s=active={root,options,controller:new AbortController(),dirty:false,busy:false,record:null};
    const alive=()=>active===s;
    const $=q=>root.querySelector(q);
    s.unload=e=>{if(s.dirty||s.busy){e.preventDefault();e.returnValue='';}};
    window.addEventListener('beforeunload',s.unload);
    root.classList.add('som-draft');
    const error=m=>{if(alive()&&$('#draft-error'))$('#draft-error').textContent=m;};
    async function api(path='',method='GET',body){
      const multipart=body instanceof FormData;
      const headers={...options.headers()};
      if(multipart)delete headers['Content-Type'];else headers['Content-Type']='application/json';
      const response=await fetch('/informes/draft'+path,{method,headers,signal:s.controller.signal,body:body===undefined?undefined:multipart?body:JSON.stringify(body)});
      if(!response.ok){const data=await response.json().catch(()=>({}));throw new Error(typeof data.detail==='string'?data.detail:`No se pudo completar la operacion (${response.status}).`);}
      return response;
    }
    async function json(...args){return (await api(...args)).json();}
    async function run(fn){
      if(s.busy)return;s.cancelCalculation?.();s.busy=true;error('');root.setAttribute('aria-busy','true');
      const controls=[...root.querySelectorAll('button,input,select,textarea')].map(e=>[e,e.disabled]);controls.forEach(([e])=>e.disabled=true);
      try{await fn();}catch(e){if(e.name!=='AbortError')error(e.message);}
      finally{s.busy=false;root.removeAttribute('aria-busy');controls.forEach(([e,d])=>{if(e.isConnected)e.disabled=d;});}
    }
    function shell(body){
      if(!alive())return;
      root.innerHTML=`<header class="draft-head"><h2>Draft Survey</h2><span>${esc(options.company)}</span></header><div id="draft-error" role="alert"></div>${body}`;
    }
    async function list(q='',offset=0){
      const data=await json('?q='+encodeURIComponent(q)+'&offset='+offset);if(!alive())return;s.record=null;s.dirty=false;
      shell(`<form class="draft-tools" id="draft-search"><input name="q" value="${esc(q)}" aria-label="Buscar informe" placeholder="Informe, buque o cliente"><button>Buscar</button>${s.boot.permissions.create?'<button type="button" id="draft-import">Importar Excel</button>':''}</form><div class="draft-scroll"><table><thead><tr><th>Informe</th><th>Buque</th><th>Cliente</th><th>Estado</th><th>Draft (MT)</th><th></th></tr></thead><tbody>${data.data.map(r=>`<tr><td>${esc(r.report_number)}</td><td>${esc(r.vessel)}</td><td>${esc(r.client)}</td><td>${esc(r.status)}</td><td class="numeric">${amount(r.results.survey_figure)}</td><td><button type="button" data-open="${r.id}">Abrir</button></td></tr>`).join('')||'<tr><td colspan="6">No hay informes web para esta consulta.</td></tr>'}</tbody></table></div>`);
      $('#draft-search').onsubmit=e=>{e.preventDefault();run(()=>list(new FormData(e.target).get('q')));};
      const paging=document.createElement('div');paging.className='draft-tools';paging.innerHTML=`<button id="draft-list-prev" ${offset?'':'disabled'}>Anterior</button><span>Pagina ${Math.floor(offset/50)+1}</span><button id="draft-list-next" ${data.more?'':'disabled'}>Siguiente</button>`;root.append(paging);
      $('#draft-list-prev').onclick=()=>run(()=>list(q,Math.max(0,offset-50)));$('#draft-list-next').onclick=()=>run(()=>list(q,offset+50));
      root.querySelectorAll('[data-open]').forEach((b,i)=>{const detail=document.createElement('div');detail.className='report-operation';detail.textContent=data.data[i].operation||'Draft Survey';b.closest('tr').children[1].append(detail);b.textContent='Editar / revisar';});
      if(s.boot.permissions.create){const create=document.createElement('button');create.type='button';create.id='draft-create';create.textContent='Crear informe';$('#draft-import').before(create);create.onclick=()=>run(()=>pick('',true));}
      if($('#draft-import'))$('#draft-import').onclick=()=>run(()=>pick());
      root.querySelectorAll('[data-open]').forEach((b,i)=>{
        const r=data.data[i];
        if(!r.desktop)b.onclick=()=>run(async()=>editor(await json('/'+b.dataset.open)));
        if(!r.desktop&&!r.desktop_id)return;
        const pdf=r.desktop?b:document.createElement('button');
        if(!r.desktop)b.after(pdf);
        b.closest('tr').querySelector('.report-operation').textContent=r.desktop?'Escritorio · Solo lectura':'Escritorio: '+r.desktop_status;
        pdf.textContent='PDF Escritorio sin anexos';
        pdf.onclick=()=>run(async()=>{
          const response=await api('/desktop/'+(r.desktop_id||r.id)+'/pdf');
          const url=URL.createObjectURL(await response.blob()),a=document.createElement('a');
          a.href=url;a.download=r.report_number+' Draft Survey Escritorio.pdf';a.click();
          setTimeout(()=>URL.revokeObjectURL(url),30000);
        });
      });
    }
    async function pick(q='',creating=false,offset=0){
      const data=await json('/services?q='+encodeURIComponent(q)+'&offset='+offset+'&importing='+(!creating));if(!alive())return;
      shell(`<nav class="draft-tools"><button type="button" aria-pressed="true">Crear Draft</button><button type="button" id="draft-back">Editar / revisar</button></nav><form id="draft-service-search" class="draft-tools"><input name="q" value="${esc(q)}" placeholder="Buque, cliente, informe o puerto" aria-label="Buscar servicio"><button>Buscar</button></form><form id="draft-upload" class="draft-selection"><div class="draft-scroll"><table><thead><tr><th></th><th>Buque / informe</th><th>Servicio contratado</th><th>Cliente</th><th>Puerto</th><th>Fecha</th></tr></thead><tbody>${data.data.map(r=>`<tr><td><input type="radio" name="service_id" value="${r.consec}" required aria-label="Seleccionar ${esc(r.num_informe)}"></td><td><strong>${esc(r.buque_contenedor)}</strong><div>${esc(r.num_informe)}</div></td><td>${esc(r.operacion)}</td><td>${esc(r.cliente)}</td><td>${esc(r.puerto)}</td><td>${esc(String(r.fecha_inicio||'').slice(0,10))}</td></tr>`).join('')||'<tr><td colspan="6">No hay servicios Draft pendientes de crear.</td></tr>'}</tbody></table></div><label>Draft Survey Excel<input type="file" name="file" accept=".xlsx" required></label><button ${data.data.length?'':'disabled'}>Importar y verificar formulas</button></form><div class="draft-tools"><button id="draft-prev" ${offset?'':'disabled'}>Anterior</button><span>${data.total??data.data.length} servicios pendientes</span><button id="draft-next" ${data.more?'':'disabled'}>Siguiente</button></div>`);
      $('#draft-back').onclick=()=>run(()=>list());
      $('#draft-prev').onclick=()=>run(()=>pick(q,creating,Math.max(0,offset-50)));
      $('#draft-next').onclick=()=>run(()=>pick(q,creating,offset+50));
      if(creating){$('#draft-upload input[type=file]').closest('label').remove();$('#draft-upload button').textContent='Crear borrador';}
      $('#draft-service-search').onsubmit=e=>{e.preventDefault();run(()=>pick(new FormData(e.target).get('q'),creating));};
      $('#draft-upload').onsubmit=e=>{e.preventDefault();const body=new FormData(e.target);run(async()=>editor(await json(creating?'/create':'/import','POST',creating?{service_id:Number(body.get('service_id'))}:body)));};
    }
    function editor(record){
      if(!alive())return;const previousPanel=s.record?.id===record.id?s.panel:null;s.record=record;s.dirty=false;
      const editable=s.boot.permissions.edit&&record.status!=='Approved';
      const sections=record.workbook_view.sections;
      shell(`<div class="draft-tools"><button id="draft-back">Volver</button><strong>${esc(record.report_number)} · ${esc(record.vessel)}</strong><span>${esc(record.status)} · Rev. ${record.revision}</span></div><div class="draft-results">${[['initial_net','Initial net'],['final_net','Final net'],['survey_figure','Draft figure'],['bl_figure','B/L figure'],['difference','Difference']].map(([k,l])=>`<div><span>${l} (MT)</span><strong title="${esc(record.results[k])}">${amount(record.results[k])}</strong></div>`).join('')}</div><div class="draft-tools">${editable?'<button id="draft-save">Guardar y recalcular</button><button id="draft-submit">Enviar a revision</button>':''}${s.boot.permissions.approve?'<button id="draft-approve">Aprobar</button><button id="draft-reject">Rechazar</button>':''}<select id="draft-format" aria-label="Exportable"><option value="complete">Presentacion + informe + certificados PDF</option><option value="word">Informe Word</option><option value="excel">Excel completo</option><option value="pdf">Informe PDF</option><option value="presentation">Presentacion PDF</option><option value="source">Excel original</option></select><button id="draft-download">Descargar</button><span id="draft-state" role="status"></span></div><nav class="draft-tabs" aria-label="Hojas del informe">${sections.map((g,i)=>`<button data-tab="${i}" aria-pressed="${i===0}">${esc(g.name)}</button>`).join('')}<button data-tab="narrative" aria-pressed="false">Report</button></nav><form id="draft-form">${sections.map((g,i)=>`<section data-panel="${i}" ${i?'hidden':''}><h3>${esc(g.name)}</h3><div class="draft-fields">${g.cells.map(c=>`<label><span>${esc(c.label)} <small>${esc(c.address)}</small></span><input data-sheet="${esc(g.name)}" data-address="${esc(c.address)}" data-kind="${c.kind}" type="${['date','time'].includes(c.kind)?c.kind:'text'}" ${c.kind==='number'?'inputmode="decimal"':''} ${c.kind==='time'?'step="1"':''} value="${esc(c.value)}" ${editable?'':'disabled'}></label>`).join('')}</div></section>`).join('')}<section data-panel="narrative" hidden><h3>Report</h3><div class="draft-fields">${Object.entries(s.boot.narrative_fields).map(([k,l])=>`<label>${esc(l)}<input data-narrative="${esc(k)}" value="${esc(record.narrative[k])}" ${editable?'':'disabled'}></label>`).join('')}</div></section></form>`);
      const deductionIndex=sections.findIndex(g=>g.name==='Deductions');
      if(record.workbook_view.calculation_pending)$('#draft-state').textContent='Borrador: calculos pendientes de completar.';
      const flagGroups=new Map(sections.flatMap(g=>g.cells.filter(c=>c.kind==='flag').map(c=>[g.name+'!'+c.address,c.group])));
      root.querySelectorAll('[data-kind="flag"]').forEach(input=>{input.type='checkbox';if(input.value==='X')input.setAttribute('checked','');input.value='X';input.dataset.flagGroup=flagGroups.get(input.dataset.sheet+'!'+input.dataset.address);});
      if(deductionIndex>=0&&record.workbook_view.deductions){
        const panel=root.querySelector(`[data-panel="${deductionIndex}"]`),existing=new Map([...panel.querySelectorAll('[data-address]')].map(e=>[e.dataset.address,e]));
        const used=new Set();
        const html=record.workbook_view.deductions.map((table,i)=>`<details class="draft-tanks" ${i===0?'open':''}><summary>${esc(table.title)}</summary><div class="draft-scroll"><table><thead><tr>${['Tank','Height (m)','Sounding (m)','Volume (m3)','Density','Weight (MT)'].map(t=>`<th>${t}</th>`).join('')}</tr></thead><tbody>${table.rows.map(row=>`<tr>${row.map((c,j)=>{used.add(c.address);const input=existing.get(c.address);return `<td>${input?input.outerHTML.replace('data-kind=',`aria-label="${esc(table.title+' '+c.address)}" data-kind=`):`<output title="${esc(c.address)}">${esc(j===0&&c.value===0?'':typeof c.value==='number'?c.value.toLocaleString('en-US',{maximumFractionDigits:j===5?5:6}):c.value)}</output>`}</td>`;}).join('')}</tr>`).join('')}</tbody></table></div></details>`).join('');
        const advanced=[...existing].filter(([address])=>!used.has(address)).map(([,input])=>input.closest('label').outerHTML).join('');
        panel.innerHTML='<h3>Deductions</h3>'+html+(advanced?'<details class="draft-tanks"><summary>Additional calculation inputs</summary><div class="draft-fields">'+advanced+'</div></details>':'');
      }
      const layouts=record.workbook_view.layouts;
      function sheetValue(c){
        if(c.value==null)return '';
        if(c.formula&&typeof c.value==='string'&&c.value.startsWith('#'))return 'Pendiente';
        if(typeof c.value==='string'&&/^\d{4}-\d{2}-\d{2}T00:00:00$/.test(c.value)){const [y,m,d]=c.value.slice(0,10).split('-');return `${d}/${m}/${y}`;}
        if(typeof c.value!=='number')return esc(options.company==='MCI-CR'?String(c.value).replace(/MSL\s+SURVEYOR/g,'MCI SURVEYOR'):c.value);
        const pattern=(c.format||'General').split(';')[0].replace(/"[^"]*"/g,'');
        const decimals=pattern.match(/\.([0#]+)/);
        const digits=decimals?Math.min(decimals[1].length,10):Number.isInteger(c.value)?0:4;
        return esc(c.value.toLocaleString('en-US',{minimumFractionDigits:digits,maximumFractionDigits:digits,useGrouping:pattern.includes(',')}));
      }
      function worksheet(layout,inputs,used,title){
        const total=layout.widths.reduce((a,b)=>a+b,0);
        return `<div class="draft-sheet-scroll" tabindex="0" role="region" aria-label="${esc(title)}"><table class="draft-sheet" aria-label="${esc(title)}" style="--sheet-width:${Math.max(1120,total*1.25)}px"><colgroup>${layout.widths.map(w=>`<col style="width:${w/total*100}%">`).join('')}</colgroup><tbody>${layout.rows.map(row=>`<tr>${row.cells.map(c=>{
          const input=inputs.get(c.address);if(input)used.add(c.address);
          const borders=c.borders.map((b,i)=>b?`border-${['top','right','bottom','left'][i]}:1px solid #7b858a`: '').filter(Boolean);
          const styles=[...borders,c.fill?`background:${c.fill}`:'',c.color?`color:${c.color}`:'',c.bold?'font-weight:700':'',`text-align:${['left','center','right'].includes(c.align)?c.align:typeof c.value==='number'?'right':'left'}`].filter(Boolean).join(';');
          const brand=layout.sheet==='Draft'&&c.address==='A1'&&c.value==null&&c.colspan>=10?`<img class="draft-brand" src="/som/logo/${options.company==='MCI-CR'?'mci':'msl'}" alt="${esc(options.company)}">`:null;
          return `<td rowspan="${c.rowspan}" colspan="${c.colspan}" class="${input?'draft-entry':c.formula?'draft-calculated':'draft-label'} ${c.rotation?'draft-vertical':''}" style="${styles}" title="${esc(layout.sheet+'!'+c.address)}">${brand|| (input?input.outerHTML.replace('data-kind=',`aria-label="${esc(title+' '+c.address)}" data-kind=`):`<span data-cell="${esc(layout.sheet+'!'+c.address)}">${sheetValue(c)}</span>`)}</td>`;
        }).join('')}</tr>`).join('')}</tbody></table></div>`;
      }
      if(layouts){
        let hydroPanel='';
        for(const name of ['Draft','General']){
          const index=sections.findIndex(g=>g.name===name),layout=layouts[name];if(index<0||!layout)continue;
          const panel=root.querySelector(`[data-panel="${index}"]`);
          const inputs=new Map([...panel.querySelectorAll('[data-address]')].map(e=>[e.dataset.address,e])),used=new Set();
          let content=worksheet(layout,inputs,used,name==='Draft'?'Initial / Final Draft Survey':'Vessel / Survey');
          if(name==='Draft'&&layouts.Hydrostatics)hydroPanel=`<section data-panel="hydro" hidden>${worksheet(layouts.Hydrostatics,inputs,used,'Hydrostatic tables & interpolation')}</section>`;
          const remaining=[...inputs].filter(([a])=>!used.has(a)).map(([,input])=>input.closest('label').outerHTML).join('');
          panel.innerHTML=content+(remaining?`<details class="draft-support"><summary>Additional inputs</summary><div class="draft-fields">${remaining}</div></details>`:'');
        }
        if(hydroPanel)$('#draft-form').insertAdjacentHTML('beforeend',hydroPanel);
        const tabs=root.querySelector('.draft-tabs'),mainNames=['Draft','General','Deductions'];
        const annexes=sections.map((g,i)=>({name:g.name,index:i})).filter(g=>!mainNames.includes(g.name));
        tabs.innerHTML=mainNames.map(name=>{const i=sections.findIndex(g=>g.name===name);return i<0?'':`<button type="button" data-tab="${i}" aria-pressed="${name==='Draft'}">${name}</button>`+(name==='Draft'&&hydroPanel?'<button type="button" data-tab="hydro" aria-pressed="false">Tablas hidrostáticas</button>':'');}).join('')+'<button type="button" data-tab="narrative" aria-pressed="false">Report</button>'+(annexes.length?`<select id="draft-annex" aria-label="Anexos de calculo"><option value="">Anexos</option>${annexes.map(g=>`<option value="${g.index}">${esc(g.name)}</option>`).join('')}</select>`:'');
        const initial=String(sections.findIndex(g=>g.name==='Draft'));
        root.querySelectorAll('[data-panel]').forEach(p=>p.hidden=p.dataset.panel!==initial);
        if($('#draft-annex'))$('#draft-annex').onchange=e=>{if(e.target.value)showPanel(e.target.value);};
      }
      function showPanel(value){s.panel=value;root.querySelectorAll('[data-tab]').forEach(n=>n.setAttribute('aria-pressed',String(n.dataset.tab===value)));root.querySelectorAll('[data-panel]').forEach(p=>p.hidden=p.dataset.panel!==value);if($('#draft-annex'))$('#draft-annex').value=[...$('#draft-annex').options].some(o=>o.value===value)?value:'';}
      root.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>showPanel(b.dataset.tab));
      showPanel(previousPanel??(layouts?String(sections.findIndex(g=>g.name==='Draft')):'0'));
      $('#draft-form').onsubmit=e=>e.preventDefault();
      if(editable)window.SOMReportPortia?.scratch($('#draft-save').parentElement,options);
      if(editable)window.SOMOffline?.bind($('#draft-form'),'/informes/draft/'+record.id,changes,()=>s.dirty,
        result=>{s.cancelCalculation?.();editor(result);},()=>s.busy);
      let calculationTimer,calculationSequence=0,calculating=false;
      let localCalculator=null;
      if(record.calculation_model&&window.SOMDraftCalculator){
        try{localCalculator=window.SOMDraftCalculator.create(record.calculation_model);}
        catch(e){console.warn('Draft: using verified server calculation.',e.message);}
      }
      s.cancelCalculation=()=>{clearTimeout(calculationTimer);calculationSequence++;};
      const currentEditor=()=>alive()&&s.record===record;
      function queueCalculation(delay=localCalculator?0:150){clearTimeout(calculationTimer);if(editable)calculationTimer=setTimeout(recalculate,delay);}
      const outputCells=new Map([...$('#draft-form').querySelectorAll('[data-cell]')].map(el=>[el.dataset.cell,el]));
      const deductionOutputs=new Map([...$('#draft-form').querySelectorAll('output[title]')].map(el=>[el.title,el]));
      function applyCalculation(calculated){
          for(const layout of Object.values(calculated.workbook_view.layouts||{}))for(const row of layout.rows)for(const cell of row.cells){
            const el=outputCells.get(layout.sheet+'!'+cell.address);if(el){const value=sheetValue(cell);if(el.innerHTML!==value)el.innerHTML=value;}
          }
          for(const table of calculated.workbook_view.deductions||[])for(const row of table.rows)for(const cell of row){
            const el=deductionOutputs.get(cell.address);if(el){const value=typeof cell.value==='number'?cell.value.toLocaleString('en-US',{maximumFractionDigits:5}):String(cell.value??'');if(el.textContent!==value)el.textContent=value;}
          }
          const keys=['initial_net','final_net','survey_figure','bl_figure','difference'];
          root.querySelectorAll('.draft-results strong').forEach((el,i)=>{el.textContent=amount(calculated.results[keys[i]]);el.title=calculated.results[keys[i]]??'';});
          error('');$('#draft-state').textContent=calculated.workbook_view.calculation_pending?'Recalculado; faltan datos. Sin guardar.':'Recalculado. Cambios sin guardar.';
      }
      async function recalculate(){
        if(!currentEditor()||s.busy||!s.dirty||calculating)return;
        const sequence=calculationSequence;calculating=true;$('#draft-state').textContent='Recalculando...';
        try{
          const body=changes();
          const calculated=localCalculator?localCalculator.run(body.edits,record.workbook_view):await json('/'+record.id+'/calculate','POST',body);
          if(!currentEditor()||s.busy||sequence!==calculationSequence)return;
          applyCalculation(calculated);
        }catch(e){if(currentEditor()&&sequence===calculationSequence&&e.name!=='AbortError'){error(e.message);$('#draft-state').textContent='No se pudo recalcular. Datos sin guardar.';}}
        finally{calculating=false;if(currentEditor()&&!s.busy&&sequence!==calculationSequence&&s.dirty)queueCalculation();}
      }
      $('#draft-form').oninput=e=>{if(e.target.type==='checkbox'&&e.target.checked)root.querySelectorAll('[data-flag-group]').forEach(input=>{if(input!==e.target&&input.dataset.flagGroup===e.target.dataset.flagGroup)input.checked=false;});s.dirty=true;calculationSequence++;$('#draft-state').textContent='Cambios sin guardar; recalculo pendiente.';if(e.target.dataset.address)queueCalculation();};
      $('#draft-form').onchange=e=>{if(e.target.dataset.address)queueCalculation(0);};
      $('#draft-form').onkeydown=e=>{
        if(e.key!=='Enter'||e.isComposing||!e.target.matches('input[data-address]'))return;
        e.preventDefault();
        const inputs=[...root.querySelectorAll('[data-panel]:not([hidden]) input[data-address]:not(:disabled)')].filter(el=>el.getClientRects().length);
        const column=e.target.dataset.address.replace(/\d/g,''),row=Number(e.target.dataset.address.replace(/\D/g,''));
        const next=inputs.find(el=>el.dataset.sheet===e.target.dataset.sheet&&el.dataset.address.replace(/\d/g,'')===column&&Number(el.dataset.address.replace(/\D/g,''))>row)||inputs[inputs.indexOf(e.target)+1];
        e.target.blur();if(next){next.focus();if(next.type==='text')next.select();}queueCalculation(0);
      };
      $('#draft-back').onclick=()=>{if(canLeave())run(()=>list());};
      function changes(){
        const original=new Map(sections.flatMap(g=>g.cells.map(c=>[g.name+'!'+c.address,c.value])));
        const value=e=>e.type==='checkbox'?(e.checked?'X':''):e.value;
        const previous=e=>{const old=original.get(e.dataset.sheet+'!'+e.dataset.address);return e.type==='checkbox'?(old==='X'?'X':''):String(old??'');};
        const edits=[...root.querySelectorAll('[data-address]')].filter(e=>previous(e)!==value(e)).map(e=>({sheet:e.dataset.sheet,address:e.dataset.address,value:value(e)}));
        const narrative=Object.fromEntries([...root.querySelectorAll('[data-narrative]')].map(e=>[e.dataset.narrative,e.value]));
        return {revision:record.revision,edits,narrative};
      }
      if(editable){$('#draft-save').onclick=()=>run(async()=>editor(await json('/'+record.id,'PATCH',changes())));$('#draft-submit').onclick=()=>run(async()=>editor(await json('/'+record.id,'PATCH',{...changes(),submit:true})));}
      const preview=document.createElement('button');preview.type='button';preview.id='draft-preview';preview.textContent='Abrir en Excel';$('#draft-format').before(preview);
      preview.onclick=()=>run(async()=>{
        const data=await json('/'+record.id+'/open-excel','POST',changes());if(!currentEditor())return;
        if(!/^\/informes\/draft\/office-preview\/[A-Za-z0-9_-]{43}\/Draft-[A-Za-z0-9_-]{8}\.xlsx$/.test(data.path))throw new Error('Enlace de Excel invalido.');
        applyCalculation(data);
        $('#draft-excel-link')?.remove();
        const link=document.createElement('a');link.id='draft-excel-link';link.textContent='Abrir Excel';
        link.href='ms-excel:ofv|u|'+location.origin+data.path;link.rel='noreferrer';preview.after(link);link.click();
        $('#draft-state').textContent='Excel: copia de consulta preparada.';
      });
      for(const [id,status] of [['draft-approve','Approved'],['draft-reject','Rejected']])if($('#'+id))$('#'+id).onclick=()=>{if(s.dirty){error('Guarde los cambios antes de cambiar el estado.');return;}run(async()=>editor(await json('/'+record.id+'/status','POST',{revision:record.revision,status})));};
      $('#draft-download').onclick=()=>{if(s.dirty){error('Guarde y recalcule antes de exportar.');return;}const format=$('#draft-format').value;run(async()=>{const response=await api('/'+record.id+'/export/'+format);const blob=await response.blob();if(!alive())return;const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=record.report_number+' Draft Survey.'+(format==='word'?'docx':['source','excel'].includes(format)?'xlsx':'pdf');a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);});};
    }
    shell('<p role="status">Cargando Draft Survey...</p>');
    await run(async()=>{s.boot=await json('/bootstrap');if(!s.boot.ready)throw new Error('Draft Survey esta pendiente de habilitacion.');if(options.sharedId)editor(await json('/'+options.sharedId));else await list();});
  }
  window.SOMDraft={mount,destroy,canLeave};
})();
