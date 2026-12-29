(function () {
  'use strict';
  const fields = ['number','date','entry','exit','spc','company','ticket','guide','seal','plate','driver','stowage','notes'];
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const plateKey = value => String(value || '').replace(/[\s-]+/g, '').toUpperCase();
  function pasteValue(field,value) {
    value=String(value ?? '').trim();
    if(field==='date') {const m=value.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);if(m)value=`${m[3]}-${m[2].padStart(2,'0')}-${m[1].padStart(2,'0')}`;}
    if(field==='entry'||field==='exit') {const m=value.match(/^(\d{1,2}):(\d{2})(?::\d{2})?\s*(AM|PM)?$/i);if(m){let h=Number(m[1]);if(m[3])h=h%12+(m[3].toUpperCase()==='PM'?12:0);value=`${String(h).padStart(2,'0')}:${m[2]}`;}}
    return value;
  }
  const blank = () => ({id:crypto.randomUUID(), ...Object.fromEntries(fields.map(f => [f,'']))});
  const payloadRows = data => data.filter(row => fields.some(f => row[f] !== '' && row[f] != null))
    .map(row => ({id:row.id, ...Object.fromEntries(fields.map(f => [f, row[f] ?? '']))}));
  // Three-way merge: never silently replace two different edits to the same cell.
  function mergeRows(base, local, remote, choices={}) {
    const maps=[base,local,remote].map(rows=>new Map(payloadRows(rows).map(r=>[r.id,r])));
    const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
    const rows=[], conflicts=[];
    const pick=(id,field,b,l,r)=>{
      if(same(l,b))return r;
      if(same(r,b)||same(l,r))return l;
      const key=id+':'+field;
      if(choices[key])return choices[key]==='remote'?r:l;
      conflicts.push({key,id,field,local:l,remote:r});return l;
    };
    for(const id of new Set([...maps[2].keys(),...maps[1].keys()])) {
      const [b,l,r]=maps.map(m=>m.get(id));
      let row;
      if(!b||!l||!r)row=pick(id,'row',b,l,r);
      else row={id,...Object.fromEntries(fields.map(f=>[f,pick(id,f,b[f],l[f],r[f])]))};
      if(row)rows.push(row);
    }
    return {rows,conflicts};
  }
  let active = null;
  async function bounded(request) {
    let timeout;
    try {return await Promise.race([request,new Promise((_,reject)=>{timeout=setTimeout(()=>reject(Error('La conexion tardo demasiado. Su borrador se conserva; se reintentara.')),25000);})]);}
    finally {clearTimeout(timeout);}
  }
  function analyze(data) {
    const groups=new Map(),invalid=[],missing=[],duplicates=[];
    let count=0;
    data.forEach((r,i)=>{
      if(!fields.some(f=>r[f]!==''&&r[f]!=null))return;
      count++;
      const match=String(r.stowage||'').trim().match(/^(?:con\s*secutivo\s*#?\s*)?(\d+)$/i);
      const n=Number(match?.[1]),item={line:i+1,row:r};
      if(!Number.isSafeInteger(n)||n<=0){invalid.push(item);return;}
      if(!groups.has(n))groups.set(n,[]);
      groups.get(n).push(item);
    });
    let max=0;
    // Keep gaps as ranges even when a mistyped sequence is enormous.
    for(const n of [...groups.keys()].sort((a,b)=>a-b)){
      if(n>max+1)missing.push(n===max+2?String(max+1):[max+1,n-1].join('–'));
      if(groups.get(n).length>1)duplicates.push([n,groups.get(n)]);
      max=n;
    }
    return {missing,duplicates,invalid,summary:{count,max,missing:max-groups.size,duplicates:count-invalid.length-groups.size,invalid:invalid.length}};
  }
  const metrics=data=>analyze(data).summary;

  async function mount(root, api) {
    if (active) active.destroy();
    root.innerHTML = '<section class="tally-workspace"><h2>Tally Control</h2><div class="tally-toolbar"><div class="tally-actions"><select aria-label="Proyecto" id="tallyProject"><option value="">Seleccionar proyecto</option></select><button id="tallyNew" class="primary">Nuevo proyecto</button><button id="tallySettings">Bodegas</button></div><div class="tally-actions"><button id="tallyCatalog">Catalogos</button><button id="tallyHistory">Historial</button><button id="tallyExcel">Exportar Excel</button></div></div><div class="tally-actions"><button id="tallyAdd">Agregar 20 filas</button><button id="tallyDelete">Eliminar filas seleccionadas</button><button id="tallySave">Guardar</button><button id="tallyReload">Recargar</button><button id="tallyDraft" hidden>Descargar borrador</button><span id="tallyStatus" class="tally-status" role="status"></span></div><div class="tally-tabs" role="tablist" aria-label="Bodegas"></div><div class="tally-grid"></div><div class="tally-footer"></div></section>';
    const $ = selector => root.querySelector(selector);
    $('#tallySave').remove();
    $('.tally-tabs').insertAdjacentHTML('beforebegin','<div class="tally-metrics" aria-live="polite"></div>');
    const labels={max:'Estiba mayor',count:'Lineas ingresadas',missing:'Consecutivos faltantes',duplicates:'Repetidos',invalid:'Sin consecutivo valido'};
    const bar=$('.tally-metrics');
    let detail;
    bar.innerHTML=Object.entries(labels).map(([key,label],i)=>{
      const body=`<span>${label}</span><strong></strong>`;
      return i<2?`<div>${body}</div>`:`<div><button type="button" data-detail="${key}" aria-haspopup="dialog">${body}<small></small></button></div>`;
    }).join('');
    function updateMetrics(data) {
      detail=analyze(data);
      const hints={
        missing:detail.missing.join(', '),
        duplicates:detail.duplicates.map(([n,items])=>n+' · Filas '+items.map(i=>i.line).join(', ')).join('\n'),
        invalid:detail.invalid.map(i=>i.line).join(', ')
      };
      Object.keys(labels).forEach((key,i)=>{
        const box=bar.children[i],button=box.querySelector('button');
        box.querySelector('strong').textContent=detail.summary[key];
        if(!button)return;
        button.disabled=!detail.summary[key];
        button.title=button.disabled?'':(key==='invalid'?'Filas: ':'')+hints[key];
        const preview=button.title.replaceAll('\n',' · ');
        button.querySelector('small').textContent=preview?
          (preview.length>45?preview.slice(0,42)+'…':preview)+' · Ver detalle':'';
      });
    }
    bar.addEventListener('click',event=>{
      const key=event.target.closest('button')?.dataset.detail;
      if(!key||!detail.summary[key])return;
      const title=labels[key]+' · Bodega '+hold;
      if(key==='missing'){dialog(title,'<p style="font-size:20px;font-weight:bold">'+esc(detail.missing.join(', '))+'</p>');return;}
      const items=key==='invalid'?detail.invalid:detail.duplicates.flatMap(([,rows])=>rows);
      const body=items.map(({line,row:r})=>'<tr>'+[r.stowage,line,r.plate,r.guide,pasteValue('entry',r.entry)].map(v=>'<td>'+esc(v||'—')+'</td>').join('')+'</tr>').join('');
      dialog(title,'<div style="overflow:auto;max-height:50vh"><table><thead><tr><th>Estiba</th><th>Fila</th><th>Placa</th><th>Guía</th><th>Entrada</th></tr></thead><tbody>'+body+'</tbody></table></div>');
    },true);
    let boot, current, hold, grid, revision=0, generation=0, saved=0, timer, saving=null, destroyed=false, conflict=false, switching=false, baseRows=[];
    const drafts = key => `som:tally:${api.user}:${api.company}:${key}`;
    const draftKey = () => drafts(`${current.id}:${hold}`);
    let tabId,recoveredBackup=null;
    try {tabId=sessionStorage.getItem('som:tally:tab')||crypto.randomUUID();sessionStorage.setItem('som:tally:tab',tabId);}catch{tabId=crypto.randomUUID();}
    const backupKey=()=>draftKey()+':backup:'+tabId;
    function clearDraft(){if(sessionStorage.getItem(draftKey()+':editing')){remember();return;}sessionStorage.removeItem(draftKey());try{localStorage.removeItem(backupKey());if(recoveredBackup&&localStorage.getItem(recoveredBackup.key)===recoveredBackup.raw)localStorage.removeItem(recoveredBackup.key);recoveredBackup=null;}catch{}}
    const status = (message, error=false) => { if(destroyed)return; $('#tallyStatus').textContent=error?message:''; $('#tallyStatus').classList.toggle('error',error); $('#tallyDraft').hidden=!error; };
    const fail = err => status(err.message || String(err),true);
    const wrap = fn => async (...args) => {try {await fn(...args);} catch(err){fail(err);}};
    const dirty = () => generation !== saved;
    let suspended=null,settling=false;
    const settleEditor=()=>{
      const editor=$('.tabulator-editing input');
      if(!editor)return;
      settling=true;
      try {
        if(document.activeElement===editor)editor.blur();
        else editor.dispatchEvent(new FocusEvent('blur'));
      } finally {settling=false;suspended=null;}
    };
    $('#tallyReload').insertAdjacentHTML('afterend','<button id="tallyResolve" hidden>Revisar cambios</button>');
    const unload = e => {settleEditor();if(dirty()){remember();e.preventDefault();e.returnValue='';}};
    // Switching apps is not a confirmation of a partial time, date or catalog value.
    function suspend(editor){
      if(!editor||!grid||suspended?.editor===editor)return;
      suspended={editor,start:editor.selectionStart,end:editor.selectionEnd};
    }
    function resume(){
      if(!suspended||document.hidden||!document.hasFocus())return;
      const {editor,start,end}=suspended;
      suspended=null;
      if(!editor.isConnected||![document.body,editor].includes(document.activeElement))return;
      editor.focus({preventScroll:true});
      if(start!=null)editor.setSelectionRange(start,end);
    }
    $('.tally-grid').addEventListener('blur',event=>{
      if(!settling&&!event.relatedTarget&&(document.hidden||!document.hasFocus())&&event.target.matches('.tabulator-editing input')){
        suspend(event.target);
        event.stopImmediatePropagation();
      }
    },true);
    window.addEventListener('focus',resume);
    const background=()=>{
      if(!document.hidden){resume();return;}
      suspend($('.tabulator-editing input'));
      if(dirty()){remember();flush().catch(fail);}
    };
    document.addEventListener('visibilitychange',background);
    window.addEventListener('beforeunload',unload);
    const controls = () => {
      if(!boot||destroyed)return;
      for (const id of ['tallySettings','tallyHistory','tallyExcel','tallyReload']) $('#'+id).disabled=!current||switching;
      for (const id of ['tallyAdd','tallyDelete']) $('#'+id).disabled=!current || !boot.editable || conflict||switching;
      $('#tallyNew').disabled=!boot.editable||switching; $('#tallySettings').disabled=!current || !boot.editable||switching;
      $('#tallyProject').disabled=switching;$('#tallyCatalog').disabled=switching;
      for(const id of ['tallyNew','tallySettings','tallyCatalog','tallyHistory'])$('#'+id).hidden=!!boot.restricted;
      $('.tally-grid').inert=switching;
      $('#tallyResolve').hidden=!conflict;
    };
    let snapshotTimer;
    function remember() {
      clearTimeout(snapshotTimer);
      try {const value=JSON.stringify({revision,baseRows,rows:payloadRows(grid.getData()),editing:JSON.parse(sessionStorage.getItem(draftKey()+':editing')||'null'),updatedAt:Date.now()});sessionStorage.setItem(draftKey(),value);localStorage.setItem(backupKey(),value);}
      catch {status('Borrador sin respaldo local. Guarde antes de cerrar.',true);}
    }
    function changed() {
      if (!boot.editable || destroyed) return;
      generation++; remember(); status(conflict ? 'Borrador conservado. Pulse Revisar cambios para continuar.' : 'Cambios pendientes',conflict);
      updateMetrics(grid.getData());
      clearTimeout(timer); if(!conflict) timer=setTimeout(()=>flush().catch(fail),250);
      $('.tally-footer').textContent=`${payloadRows(grid.getData()).length} registros · Bodega ${hold}`;
    }
    async function flush() {
      clearTimeout(timer);
      if(saving) return saving;
      if(!dirty()) return true;
      if(conflict) return false;
      saving=(async()=>{
        try {
          while(dirty()) {
            const snapshot=generation;
            status('Guardando...');
            const sent=payloadRows(grid.getData());
            const result=await bounded(api.sendJSON('PUT',`/tally/projects/${current.id}/sheets/${hold}`,{revision,rows:sent}));
            if(destroyed)return false;
            revision=result.revision; baseRows=sent; saved=snapshot;
            if(dirty()) remember(); else clearDraft();
          }
          status('Guardado'); return true;
        } catch(err) {
          if(/modifico|modificó|sobrescrib|cambio|cambió/i.test(err.message)) {
            conflict=true;remember();
            try {if(await reconcile(false)){timer=setTimeout(()=>flush().catch(fail),250);return false;}}catch(recoveryError){fail(recoveryError);}
          }
          controls();
          if(conflict)status('Borrador conservado. Pulse Revisar cambios para continuar sin salir.',true);
          else fail(err);
          if(!conflict&&!destroyed)timer=setTimeout(()=>flush().catch(fail),5000);
          return false;
        } finally {saving=null;}
      })();
      return saving;
    }
    async function reconcile(interactive) {
      settleEditor();remember();
      const remote=await bounded(api.getJSON(`/tally/projects/${current.id}/sheets/${hold}`));
      if(destroyed)return false;
      settleEditor();
      const local=payloadRows(grid.getData());
      // Old drafts lack a baseline; require an explicit decision instead of guessing.
      const merged=baseRows===null?{rows:local,conflicts:[{key:'legacy',field:'borrador completo',local,remote:remote.rows}]}:mergeRows(baseRows,local,remote.rows);
      if(merged.conflicts.length){
        conflict=true;controls();status('Cambios en la misma celda. Pulse Revisar cambios; su borrador esta conservado.',true);
        if(interactive){
          const show=v=>v===undefined?'Fila eliminada':typeof v==='object'?JSON.stringify(v):String(v);
          const d=dialog('Resolver cambios',merged.conflicts.map((c,i)=>`<label>${esc(c.field)} · ${esc(c.id||'Borrador')}<select data-choice="${i}"><option value="">Seleccione...</option><option value="local">Mi cambio: ${esc(show(c.local))}</option><option value="remote">Guardado: ${esc(show(c.remote))}</option></select></label>`).join('')+'<button id="applyChanges">Aplicar seleccion</button>');
          d.querySelector('#applyChanges').onclick=wrap(async()=>{
            const selections=[...d.querySelectorAll('[data-choice]')];if(selections.some(s=>!s.value)){d.querySelector('[role=alert]').textContent='Seleccione una opcion para cada diferencia.';return;}
            const latest=await bounded(api.getJSON(`/tally/projects/${current.id}/sheets/${hold}`));
            if(latest.revision!==remote.revision){d.close();await reconcile(true);return;}
            const choices=Object.fromEntries(selections.map((s,i)=>[merged.conflicts[i].key,s.value]));
            const resolved=baseRows===null?(choices.legacy==='remote'?remote.rows:local):mergeRows(baseRows,local,remote.rows,choices).rows;
            await acceptMerge(remote,resolved);d.close();await flush();
          });
        }
        return false;
      }
      await acceptMerge(remote,merged.rows);return true;
    }
    async function acceptMerge(remote,rows){
      if(destroyed)return;
      rememberPosition();revision=remote.revision;baseRows=remote.rows;conflict=false;generation++;
      await renderGrid(rows);await restorePosition();remember();controls();
    }
    function driverChoices(plate) {return [...new Set(boot.drivers.filter(d=>d.plate===plateKey(plate)).map(d=>d.driver))];}
    function driver(plate) {const choices=driverChoices(plate);return choices.length===1?choices[0]:'';}
    function enrich(row) {return {...row,hold,driver:row.driver || driver(row.plate)};}
    let typingCell=false;
    const sheetPositions=new Map();
    const positionKey=()=>`${current.id}:${hold}`;
    function rememberPosition() {
      const holder=$('.tabulator-tableholder');
      if(current&&holder)sheetPositions.set(positionKey(),{top:holder.scrollTop,left:holder.scrollLeft});
    }
    async function restorePosition() {
      const position=sheetPositions.get(positionKey());
      if(!position)return;
      const row=grid.getRows()[Math.min(Math.floor(position.top/34),grid.getRows().length-1)];
      if(row)await grid.scrollToRow(row,'top',false);
      const holder=$('.tabulator-tableholder');
      holder.scrollTop=position.top;
      holder.scrollLeft=position.left;
    }
    function choiceEditor(cell,onRendered,success,cancel) {
      const field=cell.getField(),values=field==='company'?boot.companies:field==='driver'?driverChoices(cell.getRow().getData().plate):['Si','No'];
      const box=document.createElement('div'),editor=document.createElement('input'),list=document.createElement('datalist');
      list.id='tally-options-'+crypto.randomUUID();editor.setAttribute('list',list.id);editor.value=cell.getValue()||'';
      values.forEach(value=>{const option=document.createElement('option');option.value=value;list.append(option);});
      box.append(editor,list);let finished=false;
      const commit=()=>{
        if(finished)return;finished=true;
        const value=editor.value.trim(),key=value.toLocaleLowerCase();
        const exact=values.find(v=>v.toLocaleLowerCase()===key),matches=values.filter(v=>v.toLocaleLowerCase().startsWith(key));
        if(!value)success('');
        else if(exact||matches.length===1)success(exact||matches[0]);
        else {cancel();status(matches.length?'Hay varias coincidencias. Seleccione una opcion.':'Seleccione una opcion del catalogo.',true);}
      };
      editor.addEventListener('blur',commit);
      editor.addEventListener('keydown',event=>{
        if(event.key==='Enter'){event.preventDefault();event.stopPropagation();commit();}
        if(event.key==='Escape'){finished=true;cancel();}
      });
      onRendered(()=>{editor.focus({preventScroll:true});editor.select();});return box;
    }
    async function fillDown(event) {
      if(!(event.ctrlKey||event.metaKey)||event.key.toLowerCase()!=='d'||!grid)return;
      if(event.target.closest('input,textarea,select'))return;
      event.preventDefault();event.stopPropagation();
      if(!boot.editable||conflict||switching)return;
      const range=grid.getRanges()[0];if(!range)return;
      const rows=range.getRows().slice().sort((a,b)=>a.getPosition()-b.getPosition());
      const columns=range.getColumns().map(c=>c.getField()).filter(f=>fields.includes(f));
      if(rows.length<2||!columns.length)return;
      const source=rows[0].getData(),values=Object.fromEntries(columns.map(f=>[f,source[f]??'']));
      if(columns.includes('plate')){values.plate=plateKey(values.plate);values.driver=columns.includes('driver')?source.driver:driver(values.plate);}
      clearTimeout(timer);
      for(const row of rows.slice(1))await row.update({...values});
      changed();
    }
    const fillDownHandler=event=>fillDown(event).catch(fail);
    $('.tally-grid').addEventListener('keydown',fillDownHandler,true);
    async function deleteRows(rows) {
      if(!boot.editable||conflict||switching||!rows.length)return;
      if(!confirm(`Eliminar ${rows.length} filas?`))return;
      await grid.deleteRow(rows.map(row=>row.getIndex()));changed();
    }
    const deleteKey=event=>{
      if(!['Delete','Backspace'].includes(event.key)||event.target.closest('input,textarea,select')||!grid)return;
      const range=grid.getRanges()[0];
      if(!range)return;
      const selectedFields=new Set(range.getColumns().map(column=>column.getField()));
      if(!grid.getColumns().filter(column=>column.getField()).every(column=>selectedFields.has(column.getField())))return;
      event.preventDefault();event.stopImmediatePropagation();deleteRows(range.getRows()).catch(fail);
    };
    $('.tally-grid').addEventListener('keydown',deleteKey,true);
    function temporalEditor(cell,onRendered,success,cancel) {
      const field=cell.getField(),type=field==='date'?'date':'time';
      const editor=document.createElement('input');
      editor.type='text';
      editor.value=type==='time'?pasteValue(field,cell.getValue()||''):(cell.getValue()||'');
      if(type==='date'){
        editor.value=String(editor.value).replace(/^(\d{4})-(\d{2})-(\d{2})$/,'$3/$2/$1');
        editor.placeholder='DD/MM/YYYY';editor.maxLength=10;editor.setAttribute('aria-label','Fecha DD/MM/YYYY');
      }
      if(type==='time'){editor.placeholder='HH:MM';editor.maxLength=8;editor.setAttribute('aria-label','Hora HH:MM');}
      let finished=false;
      const commit=()=>{
        if(finished)return;finished=true;
        const value=pasteValue(field,editor.value),check=document.createElement('input');
        check.type=type;check.value=value;
        const valid=type==='time'?/^([01]\d|2[0-3]):[0-5]\d$/.test(value):check.value===value;
        if(value&&!valid){cancel();status(type==='date'?'Fecha invalida. Use DD/MM/YYYY.':'Hora invalida. Use HH:MM (ejemplo 09:01).',true);return;}
        success(value);
      };
      editor.addEventListener('blur',commit);
      editor.addEventListener('keydown',event=>{
        if(event.key==='Enter'){event.preventDefault();commit();}
        if(event.key==='Escape'){finished=true;cancel();}
      });
      onRendered(()=>{editor.focus({preventScroll:true});if(editor.type==='text')editor.select();});
      return editor;
    }
    function startTyping(event) {
      if(!grid||!boot?.editable||conflict||switching||event.defaultPrevented||event.isComposing||event.ctrlKey||event.metaKey||event.altKey||event.key.length!==1)return;
      if(event.target.closest('input,textarea,select,[contenteditable="true"]'))return;
      const selected=$('.tabulator-cell.tabulator-range-only-cell-selected');
      const field=selected?.getAttribute('tabulator-field');
      if(!fields.includes(field))return;
      const cell=grid.getRanges()[0]?.getRows().find(row=>row.getElement().contains(selected))?.getCell(field);
      if(!cell)return;
      typingCell=true;
      try {cell.edit();} finally {typingCell=false;}
      const editor=cell.getElement().querySelector('input,textarea');
      if(!editor)return;
      event.preventDefault();event.stopPropagation();
      editor.value+=event.key;
      editor.dispatchEvent(new Event('input',{bubbles:true}));
      editor.focus({preventScroll:true});editor.setSelectionRange?.(editor.value.length,editor.value.length);
    }
    $('.tally-grid').addEventListener('keydown',startTyping,true);
    $('.tally-grid').addEventListener('keydown',event=>{
      if(event.isComposing||event.shiftKey||event.altKey||event.ctrlKey||event.metaKey)return;
      const input=event.target;
      if(!input.matches('.tabulator-editing input')||!event.key.startsWith('Arrow'))return;
      const horizontal=event.key==='ArrowLeft'||event.key==='ArrowRight';
      if(horizontal&&(input.selectionStart!==input.selectionEnd||
        input.selectionStart!==(event.key==='ArrowLeft'?0:input.value.length)))return;
      if(!horizontal&&input.list&&input.value)return;
      const element=input.closest('.tabulator-cell');
      const row=grid.getRows('visible').find(r=>r.getElement()===element.parentElement);
      if(!row)return;
      const field=element.getAttribute('tabulator-field');
      const next=horizontal?row:event.key==='ArrowUp'?row.getPrevRow():row.getNextRow();
      const column=horizontal?fields[fields.indexOf(field)+(event.key==='ArrowLeft'?-1:1)]:field;
      if(!next||!column)return;
      event.preventDefault();event.stopPropagation();
      settleEditor();
      const target=next.getCell(column);
      grid.addRange(target,target);
      $('.tabulator-tableholder').focus({preventScroll:true});
      target.getElement().scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
    },true);
    // Resolve the touched cell before focus/keyboard changes can move the viewport.
    let touchStart=null,lastTap=null;
    $('.tally-grid').addEventListener('touchstart',event=>{
      touchStart=null;
      if(event.touches.length!==1||event.target.closest('input,textarea,select')){lastTap=null;return;}
      const element=event.target.closest('.tabulator-cell');
      if(!element||!grid)return;
      const row=grid.getRows().find(row=>row.getElement()===element.parentElement);
      const cell=row?.getCell(element.getAttribute('tabulator-field'));
      if(!cell)return;
      const touch=event.touches[0];
      touchStart={cell,x:touch.clientX,y:touch.clientY,time:performance.now()};
      event.stopPropagation();
    },{capture:true,passive:true});
    $('.tally-grid').addEventListener('touchmove',event=>{
      if(touchStart&&(event.touches.length!==1||Math.hypot(event.touches[0].clientX-touchStart.x,event.touches[0].clientY-touchStart.y)>10)){touchStart=null;lastTap=null;}
    },{capture:true,passive:true});
    $('.tally-grid').addEventListener('touchcancel',()=>{touchStart=null;lastTap=null;},{passive:true});
    $('.tally-grid').addEventListener('touchend',event=>{
      const start=touchStart;touchStart=null;if(!start)return;
      event.stopPropagation();
      event.preventDefault(); // Suppress the synthetic mouse click on a shifted row.
      if(switching||performance.now()-start.time>500){lastTap=null;return;}
      const cell=start.cell,key=`${cell.getRow().getIndex()}:${cell.getField()}`,now=performance.now();
      const twice=lastTap?.key===key&&now-lastTap.time<450;
      lastTap=twice?null:{key,time:now};
      if(cell.getElement().classList.contains('tabulator-editing'))return;
      settleEditor();
      grid.addRange(cell,cell);
      if(twice&&boot.editable&&!conflict&&fields.includes(cell.getField()))cell.edit();
    },{capture:true,passive:false});
    $('.tally-grid').addEventListener('input',event=>{
      const element=event.target.closest('.tabulator-cell');
      if(!element||!current||!event.target.matches('input,textarea'))return;
      const row=grid.getRows('visible').find(row=>row.getElement()===element.parentElement);
      const cell=row?.getCell(element.getAttribute('tabulator-field'));
      if(cell)try{
        const key=draftKey();
        sessionStorage.setItem(key+':editing',JSON.stringify({id:row.getIndex(),field:cell.getField(),value:event.target.value}));
        clearTimeout(snapshotTimer);
        snapshotTimer=setTimeout(()=>{if(!destroyed&&current&&draftKey()===key&&sessionStorage.getItem(key+':editing'))remember();},200);
      }catch{status('No se pudo respaldar la celda.',true);}
    });
    async function renderGrid(rows) {
      if(grid)grid.destroy();
      const data=rows.map(enrich);
      const availableRows=Math.max(1000,rows.length+20);
      while(data.length<availableRows)data.push(enrich(blank()));
      const input=(title,field,width=115,extra={})=>({title,field,width,editor:boot.editable&&!conflict?'input':false,formatter:'plaintext',...extra});
      grid=new Tabulator($('.tally-grid'),{
        data,index:'id',height:matchMedia('(pointer:coarse)').matches?Math.max(300,Math.min(640,window.innerHeight*.62)):'min(62vh,640px)',layout:'fitData',rowHeight:34,
        selectableRange:1,selectableRangeColumns:true,selectableRangeRows:true,
        rowContextMenu:boot.editable&&!conflict&&!matchMedia('(any-pointer:coarse)').matches?[{label:'Eliminar fila(s)',action:(event,row)=>{
          const selected=grid.getRanges()[0]?.getRows()||[];
          deleteRows(selected.includes(row)?selected:[row]).catch(fail);
        }}]:false,
        editTriggerEvent:'dblclick',history:true,clipboard:true,
        clipboardCopyRowRange:'range',clipboardCopyConfig:{columnHeaders:false,rowHeaders:false},
        clipboardPasteParser:function(text){
          if(!boot.editable||conflict||switching)return false;
          const range=grid.getRanges()[0];if(!range)return false;
          const cols=grid.getColumns().map(c=>c.getField()).filter(Boolean);
          const left=cols.indexOf(range.getColumns()[0].getField());
          const parsed=Papa.parse(text,{delimiter:'\t',skipEmptyLines:'greedy'});
          if(parsed.errors.length||parsed.data.length>5000){status('Pegado invalido o mayor a 5000 filas',true);return false;}
          const height=parsed.data.length,width=Math.max(...parsed.data.map(row=>row.length));
          if(!height||!width)return false;
          const selectedRows=range.getRows().length,selectedCols=range.getColumns().length;
          const repeat=selectedRows>=height&&selectedCols>=width;
          if(repeat&&(selectedRows%height||selectedCols%width)){
            status('El destino debe ser un multiplo del rango copiado.',true);return false;
          }
          const targetHeight=repeat?selectedRows:height,targetWidth=repeat?selectedCols:width;
          if(targetHeight>5000){status('Pegado mayor a 5000 filas',true);return false;}
          return Array.from({length:targetHeight},(_,r)=>Object.fromEntries(
            Array.from({length:targetWidth},(_,c)=>{
              const field=cols[left+c];return [field,pasteValue(field,parsed.data[r%height][c%width]??'')];
            }).filter(([field])=>fields.includes(field))));
        },clipboardPasteAction:boot.editable&&!conflict?function(rows){
          if(!boot.editable||conflict||switching)return [];
          const ranges=grid.getRanges(); if(!ranges.length)return;
          const start=ranges[0].getRows()[0].getPosition()-1;
          const table=grid;
          clearTimeout(timer);
          (async()=>{
            const needed=start+rows.length-table.getRows().length;
            if(needed>0)await table.addData(Array.from({length:needed},()=>enrich(blank())),false);
            const targets=table.getRows().slice(start,start+rows.length);
            for(let i=0;i<rows.length;i++){const clean=rows[i];
              if(Object.hasOwn(clean,'plate')){clean.plate=plateKey(clean.plate);clean.driver=clean.driver||driver(clean.plate);}
              await targets[i].update(clean);
            }
            changed();
          })().catch(fail);return [];
        }:function(){return [];},
        rowHeader:{formatter:'rownum',width:45,frozen:true,headerSort:false,resizable:false},
        columnDefaults:{headerSort:false,resizable:false,variableHeight:false},
        columns:[{title:'Bodega',field:'hold',width:82,cssClass:'tally-readonly',formatter:'plaintext'},
          input('Fecha','date',120,{editor:boot.editable&&!conflict?temporalEditor:false,formatter:cell=>{
            const value=String(cell.getValue()||''),match=value.match(/^(\d{4})-(\d{2})-(\d{2})$/);
            return match?`${match[3]}/${match[2]}/${match[1]}`:esc(value);
          }}),
          input('Entrada','entry',100,{editor:boot.editable&&!conflict?temporalEditor:false,formatter:cell=>esc(pasteValue('entry',cell.getValue()))}),input('Salida','exit',100,{editor:boot.editable&&!conflict?temporalEditor:false,formatter:cell=>esc(pasteValue('exit',cell.getValue()))}),
          input('SPC','spc',120),input('Empresa','company',155,{editor:boot.editable&&!conflict?choiceEditor:false}),
          input('Ficha','ticket',95),input('Guia Surco','guide',115),input('Guia Sello','seal',105,{editor:boot.editable&&!conflict?choiceEditor:false}),
          input('Placa','plate',120),input('Chofer','driver',260,{editor:boot.editable&&!conflict?choiceEditor:false,
            formatter:cell=>esc(cell.getValue()||(driverChoices(cell.getRow().getData().plate).length>1?'Seleccionar chofer':''))}),
          input('Consecutivo Estiba','stowage',170),input('Observacion','notes',280)
        ].map(column=>({...column,minWidth:column.width,maxWidth:column.width,widthGrow:0,widthShrink:0}))
      });
      grid.on('cellEdited',cell=>{if(cell.getField()==='plate'){const key=plateKey(cell.getValue());cell.getRow().update({plate:key,driver:driver(key)});} sessionStorage.removeItem(draftKey()+':editing');changed();});
      grid.on('historyUndo',()=>changed()); grid.on('historyRedo',()=>changed());
      grid.on('cellEditing',cell=>queueMicrotask(()=>{
        const input=cell.getElement().querySelector('input');
        if(input&&input===document.activeElement&&input.selectionStart!=null)
          input.setSelectionRange(input.value.length,input.value.length);
      }));
      grid.on('cellEditCancelled',()=>{sessionStorage.removeItem(draftKey()+':editing');if(dirty())remember();else clearDraft();});
      await new Promise(resolve=>grid.on('tableBuilt',resolve));
      Object.assign($('.tabulator-tableholder').style,{scrollBehavior:'auto',overflowAnchor:'none',overscrollBehavior:'auto'});
      updateMetrics(rows);
      $('.tally-footer').textContent=`${rows.length} registros · Bodega ${hold}`;
    }
    async function openSheet(next, nextProject=current) {
      if(switching)return;
      switching=true;controls();
      try {
      if(!await flush())return;
      rememberPosition();
      const result=await bounded(api.getJSON(`/tally/projects/${nextProject.id}/sheets/${next}`));
      if(destroyed)return;
      boot.drivers=result.drivers||[];
      current=nextProject;$('#tallyProject').value=current.id;
      hold=next; revision=result.revision; generation=saved=0; conflict=false;baseRows=result.rows;recoveredBackup=null;
      let rows=result.rows;
      try {
        let draft=JSON.parse(sessionStorage.getItem(draftKey())||'null');
        if(!draft){
          const backups=Object.keys(localStorage).filter(k=>k.startsWith(draftKey()+':backup:')).map(k=>({key:k,raw:localStorage.getItem(k),value:JSON.parse(localStorage.getItem(k))})).sort((a,b)=>b.value.updatedAt-a.value.updatedAt);
          if(backups.length&&confirm('Hay un borrador local pendiente de esta bodega. Recuperarlo?')){draft=backups[0].value;recoveredBackup=backups[0];}
        }
        if(draft){rows=draft.rows;generation=1;conflict=draft.revision!==revision;baseRows=draft.baseRows??(conflict?null:result.rows);if(draft.editing&&!sessionStorage.getItem(draftKey()+':editing'))sessionStorage.setItem(draftKey()+':editing',JSON.stringify(draft.editing));}
      } catch{}
      $('.tally-tabs').innerHTML=current.holds.map(n=>`<button role="tab" aria-selected="${n===hold}" data-hold="${n}">Bodega ${n}</button>`).join('');
      $('.tally-tabs').querySelectorAll('button').forEach(btn=>btn.onclick=wrap(()=>openSheet(Number(btn.dataset.hold))));
      await renderGrid(rows); await restorePosition(); controls(); status(conflict?'Borrador recuperado. Revisando cambios pendientes.':dirty()?'Borrador recuperado; pendiente de guardar':'Guardado',conflict);
      if(conflict)await reconcile(false);
      const pending=JSON.parse(sessionStorage.getItem(draftKey()+':editing')||'null');
      if(pending&&boot.editable&&!conflict){
        let row=grid.getRow(pending.id);
        if(!row){await grid.addData([{...enrich(blank()),id:pending.id}],true);row=grid.getRow(pending.id);}
        if(fields.includes(pending.field)){await grid.scrollToRow(row,'center',false);const cell=row.getCell(pending.field);cell.edit();const input=cell.getElement().querySelector('input');if(input){input.value=pending.value;status('Texto recuperado. Confirme la celda para guardarlo.',true);}}
      }
      if(dirty()&&!conflict)await flush();
      } finally {switching=false;controls();if(current)$('#tallyProject').value=current.id;}
    }
    async function refreshBootstrap() {
      boot=await api.getJSON('/tally/bootstrap');
      if(boot.editable&&!boot.restricted&&api.headers)window.SOMReportPortia?.scratch(root.querySelector('.tally-toolbar .tally-actions'),api);
    }
    function projectOptions() {$('#tallyProject').innerHTML='<option value="">Seleccionar proyecto</option>'+boot.projects.map(p=>`<option value="${p.id}">${esc(p.name)}</option>`).join(''); if(current)$('#tallyProject').value=current.id;}
    async function chooseProject(id) {
      if(!await flush()){$('#tallyProject').value=current?.id||'';return;}
      if(!id){$('#tallyProject').value=current?.id||'';return;}
      const nextProject=boot.projects.find(p=>p.id===Number(id));
      await openSheet(nextProject.holds[0],nextProject);
    }
    function dialog(title,content) {
      const el=document.createElement('dialog');el.className='tally-dialog';
      el.innerHTML=`<h2>${esc(title)}</h2>${content}<p class="error" role="alert"></p><div class="tally-actions"><button data-close>Cerrar</button></div>`;
      el.querySelector('[data-close]').onclick=()=>el.close();el.addEventListener('close',()=>el.remove());document.body.append(el);el.showModal();return el;
    }
    async function projectDialog(edit=false) {
      if(!await flush())return;
      const p=edit?current:null;
      const d=dialog(edit?'Configurar proyecto':'Nuevo proyecto',`<form><label>Nombre del proyecto<input name="name" maxlength="150" required value="${esc(p?.name)}"></label><label>Buscar servicio<input name="search" type="search"></label><label>Servicio<select name="service"><option value="">Sin vincular</option></select></label><label>Numeros de bodegas<input name="holds" required value="${esc(p?.holds.join(', ')||'1, 3, 5')}" placeholder="1, 3, 5"></label><button class="primary" type="submit">${edit?'Guardar':'Crear proyecto'}</button></form>`);
      const f=d.querySelector('form'); const serviceOptions=items=>{f.elements.service.innerHTML='<option value="">Sin vincular</option>'+items.map(s=>`<option value="${s.consec}">${s.consec} · ${esc(s.buque_contenedor)} · ${esc(s.cliente)}</option>`).join('');if(p?.service_id){if(!items.some(s=>s.consec===p.service_id))f.elements.service.add(new Option(`Servicio ${p.service_id}`,p.service_id));f.elements.service.value=p.service_id;}};
      serviceOptions(boot.services);
      let searchTimer;f.elements.search.oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(async()=>{try{const data=await api.getJSON('/tally/bootstrap?q='+encodeURIComponent(f.elements.search.value));if(d.isConnected)serviceOptions(data.services);}catch(e){d.querySelector('[role=alert]').textContent=e.message;}},350);};
      f.onsubmit=async e=>{e.preventDefault();const btn=f.querySelector('button');btn.disabled=true;try{
        const parts=f.elements.holds.value.split(/[,;\s]+/).filter(Boolean);if(!parts.length||parts.some(x=>!/^\d+$/.test(x)))throw Error('Indique numeros de bodega separados por comas.');
        const body={name:f.elements.name.value,holds:parts.map(Number),service_id:Number(f.elements.service.value)||null,revision:p?.revision||0};
        const result=edit?await api.sendJSON('PUT',`/tally/projects/${p.id}`,body):await api.postJSON('/tally/projects',body);
        await refreshBootstrap();projectOptions();d.close();$('#tallyProject').value=result.id;await chooseProject(result.id);await tallyMode('review');
      }catch(err){d.querySelector('[role=alert]').textContent=err.message;}finally{btn.disabled=false;}};
    }
    async function catalogDialog() {
      if(!current)throw Error('Seleccione un proyecto para sus choferes.');
      if(!await flush())return;
      const d=dialog('Catalogos',`<form id="driverForm"><label>Placa<input name="plate" maxlength="30" required list="tallyPlates"></label><datalist id="tallyPlates">${boot.drivers.map(x=>`<option value="${esc(x.plate)}">${esc(x.driver)}</option>`).join('')}</datalist><label>Chofer<input name="driver" maxlength="150" required></label><button type="submit">Guardar chofer</button></form><hr><form id="companyForm"><label>Empresa<input name="name" maxlength="100" required></label><button type="submit">Agregar empresa</button></form><p>${boot.companies.map(esc).join(', ')||'Sin empresas'}</p><hr><label>Importar catalogo desde Excel<input id="catalogFile" type="file" accept=".xlsx"></label><button id="catalogImport">Importar hoja Choferes</button><p>${boot.drivers.length} placas registradas</p>`);
      d.querySelector('h2').textContent=`Choferes de ${current.name}`;
      d.querySelector('#driverForm button').textContent='Agregar chofer';
      d.querySelector('#catalogImport').nextElementSibling.textContent=`${new Set(boot.drivers.map(d=>d.plate)).size} placas · ${boot.drivers.length} asociaciones placa-chofer`;
      d.querySelector('#catalogFile').accept='.xlsx,.xls';
      d.querySelector('#catalogImport').textContent='Importar placas y choferes';
      d.querySelector('#catalogFile').parentElement.insertAdjacentHTML('afterend','<label>Hoja (opcional)<input id="catalogSheet" placeholder="Todas las hojas"></label>');
      const df=d.querySelector('#driverForm');df.elements.plate.oninput=()=>{df.elements.driver.value=driver(df.elements.plate.value);};
      const action=fn=>async e=>{e.preventDefault();try{await fn();await refreshBootstrap();d.close();if(current)await openSheet(hold);}catch(err){d.querySelector('[role=alert]').textContent=err.message;}};
      df.onsubmit=action(()=>api.sendJSON('PUT',`/tally/projects/${current.id}/drivers`,{plate:df.elements.plate.value,driver:df.elements.driver.value}));
      const cf=d.querySelector('#companyForm');cf.onsubmit=action(()=>api.postJSON('/tally/companies',{name:cf.elements.name.value}));
      d.querySelector('#catalogImport').onclick=action(async()=>{
        const file=d.querySelector('#catalogFile').files[0];if(!file)throw Error('Seleccione el archivo Excel.');
        const form=new FormData();form.append('file',file);const h=api.headers();delete h['Content-Type'];
        const query=new URLSearchParams();if(d.querySelector('#catalogSheet').value.trim())query.set('sheet_name',d.querySelector('#catalogSheet').value.trim());
        const resp=await fetch(`/tally/projects/${current.id}/catalog/import?${query}`,{method:'POST',headers:h,body:form});const data=await resp.json();if(!resp.ok)throw Error(typeof data.detail==='string'?data.detail:'No se pudo importar');
      });
      if(!boot.editable)d.querySelectorAll('input,button[type=submit],#catalogImport').forEach(x=>x.disabled=true);
    }
    $('#tallyProject').onchange=wrap(e=>chooseProject(e.target.value));
    const workflow=document.createElement('nav');workflow.className='cert-workflows';workflow.setAttribute('aria-label','Flujo de informes');
    workflow.innerHTML='<button type="button" data-tally-mode="create">Crear</button><button type="button" data-tally-mode="review" aria-pressed="true">Revisar</button>';
    const creation=document.createElement('section');creation.hidden=true;creation.append($('#tallyNew'));
    $('.tally-workspace h2').after(workflow,creation);
    async function tallyMode(mode) {
      if(!await flush())return;
      creation.hidden=mode!=='create';
      for(const el of $('.tally-workspace').children) {
        if(el===workflow||el===creation||el.tagName==='H2')continue;
        el.hidden=mode==='create';
      }
      workflow.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tallyMode===mode)));
      if(mode==='review')grid?.redraw?.(true);
    }
    workflow.querySelectorAll('button').forEach(b=>b.onclick=wrap(()=>tallyMode(b.dataset.tallyMode)));
    $('#tallyNew').onclick=wrap(()=>projectDialog());$('#tallySettings').onclick=wrap(()=>projectDialog(true));$('#tallyCatalog').onclick=wrap(catalogDialog);
    $('#tallyAdd').onclick=wrap(async()=>{await grid.addData(Array.from({length:20},()=>enrich(blank())),false);grid.scrollToRow(grid.getRows().at(-1),'bottom',false);});
    $('#tallyDelete').onclick=wrap(()=>deleteRows([...new Set(grid.getRanges().flatMap(r=>r.getRows()))]));
    $('#tallyResolve').onclick=wrap(async()=>{if(await reconcile(true))await flush();});
    $('#tallyReload').onclick=wrap(async()=>{settleEditor();if(dirty()||conflict){if(await reconcile(true))await flush();return;}await openSheet(hold);});
    $('#tallyDraft').onclick=()=>download(new Blob([JSON.stringify({project:current,hold,revision,rows:payloadRows(grid.getData())},null,2)],{type:'application/json'}),`Tally-${current.id}-bodega-${hold}-borrador.json`);
    $('#tallyExcel').onclick=wrap(async()=>{if(!await flush())return;const path=`/tally/projects/${current.id}/excel`;const resp=await fetch(api.url?api.url(path):path,{headers:api.headers()});if(!resp.ok)throw Error('No se pudo exportar');const disposition=resp.headers.get('Content-Disposition')||'';const encoded=disposition.match(/filename\*=UTF-8''([^;]+)/i),plain=disposition.match(/filename="([^"]+)"/i);download(await resp.blob(),encoded?decodeURIComponent(encoded[1]):plain?plain[1]:`Tally Control ${current.name}.xlsx`);});
    if(api.manageAccess){
      const button=document.createElement('button');button.textContent='Enlaces de acceso';$('.tally-toolbar .tally-actions:last-child').append(button);
      button.onclick=wrap(async()=>{
        const links=await api.getJSON('/tally/access-links');
        const d=dialog('Acceso exclusivo a Tally MCI', '<label>Usuario<input id="linkUsername" value="patricia.omier" autocomplete="off"></label><label><input type="checkbox" id="linkOnly"> Crear identidad nueva solo para enlace Tally</label><label>Nombre de la persona<input id="linkName" autocomplete="off"></label><button id="issueLink">Crear enlace (90 dias)</button><p id="newLink"></p><div id="accessLinks"></div>');
        d.querySelector('#issueLink').onclick=wrap(async()=>{
          const issue=d.querySelector('#issueLink');issue.disabled=true;
          try{
            const created=await api.postJSON('/tally/access-links',{username:d.querySelector('#linkUsername').value.trim(),create_link_only:d.querySelector('#linkOnly').checked,display_name:d.querySelector('#linkName').value.trim()});
            const a=document.createElement('a');a.href=location.origin+created.path;a.textContent=a.href;a.style.overflowWrap='anywhere';
            d.querySelector('#newLink').replaceChildren(a);
          }catch(err){issue.disabled=false;d.querySelector('[role=alert]').textContent=err.message;}
        });
        for(const link of links){
          const p=document.createElement('p');p.textContent=`${link.username} - Enlace ${link.id} - vence ${new Date(link.expires_at).toLocaleDateString()} `;
          if(!link.revoked_at){const revoke=document.createElement('button');revoke.textContent='Revocar';revoke.onclick=wrap(async()=>{await api.sendJSON('DELETE',`/tally/access-links/${link.id}`);revoke.disabled=true;revoke.textContent='Revocado';});p.append(revoke);}
          d.querySelector('#accessLinks').append(p);
        }
      });
    }
    $('#tallyHistory').onclick=wrap(async()=>{const rows=await api.getJSON(`/tally/projects/${current.id}/history`);dialog('Historial',`<table><thead><tr><th>Fecha</th><th>Usuario</th><th>Bodega</th><th>Version</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${esc(new Date(r.created_at).toLocaleString())}</td><td>${esc(r.performed_by)}</td><td>${r.hold??'Proyecto'}</td><td>${r.revision??'-'}</td></tr>`).join('')}</tbody></table>`);});
    active={destroy(){settleEditor();window.removeEventListener('focus',resume);destroyed=true;clearTimeout(timer);document.removeEventListener('visibilitychange',background);window.removeEventListener('beforeunload',unload);$('.tally-grid').removeEventListener('keydown',startTyping,true);if(grid)grid.destroy();},canLeave(){settleEditor();return !dirty()||confirm('Hay cambios pendientes. El borrador se conservara en esta pestana. Salir?');}};
    try {await refreshBootstrap();if(destroyed)return;workflow.hidden=!!boot.restricted;workflow.querySelector('[data-tally-mode="create"]').hidden=!boot.editable;projectOptions();controls();if(boot.projects.length){$('#tallyProject').value=boot.projects[0].id;await chooseProject(boot.projects[0].id);}else{$('.tally-footer').textContent='Sin proyectos';}}
    catch(err){fail(err);}
  }
  function download(blob,name) {const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  window.SOMShifts={async mount(root,api){
    root.innerHTML=`<div style="display:flex;align-items:center;flex-wrap:wrap;gap:6px 16px">
      <h2 style="margin:0;font-size:18px">Jornadas · El Surco · ${esc(api.company)}</h2>
      <select aria-label="Operación" style="width:min(100%,460px);min-width:0"></select></div>
      <p role="status">Cargando operaciones…</p>`;
    const [select,status]=root.querySelectorAll('select,p');
    let current,rows;
    try{
      const response=await fetch('/reports/shifts/operations',{headers:api.headers(),cache:'no-store'});
      if(!response.ok)throw Error(response.status===403?'Sin autorización':'No se pudieron consultar las operaciones');
      rows=await response.json();
    }catch(e){status.textContent=e.message;return;}
    if(!rows.length){
      select.disabled=true;
      status.textContent='No hay Tallies de El Surco con datos desde el SOMERSET en esta empresa.';
      return;
    }
    status.hidden=true;
    rows.forEach((p,i)=>select.add(new Option([p.name,'Servicio '+p.service_id,'Tally '+p.id].join(' · '),i)));
    let discardPrevious=()=>true;
    select.onchange=()=>{
      if(!discardPrevious()){select.value=String(rows.indexOf(current));return;}
      root.querySelector('dialog')?.remove();
      current=rows[select.value];
      const {id,name,service_id}=current,company=api.company;
      const dialog=document.createElement('dialog');
      // Keep the existing Chrome reader selector, but render in the normal page flow.
      dialog.setAttribute('role','region');
      dialog.setAttribute('aria-label','Jornadas y costos');
      dialog.style.cssText='position:static;margin:8px 0 0;padding:0;border:0;background:transparent;width:100%;max-width:100%;color:#123346';
      dialog.innerHTML=`<style>
        .shiftTools,.shiftBar,.shiftMessages{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
        .shiftTools{align-items:end}
        .shiftTools label{min-width:0;font-size:13px;font-weight:600}
        .shiftBar [data-expand]{margin-left:auto}
        .shiftMessages:empty,.shiftMessages [data-chat-list]:empty{display:none}
        .shiftMessages{font-size:14px}
        .shiftGrid {max-height:68vh;overflow:auto;border:1px solid #bdced6;background:white;scroll-padding:48px 0 0 222px}
        .shiftGrid table {width:100%;border-collapse:separate;border-spacing:0;font-size:16px;white-space:nowrap}
        .shiftGrid th{position:sticky;top:0;background:#dbefed;color:#103e43;text-align:left;padding:11px 8px;z-index:2;font-size:15px}
        .shiftGrid td{padding:5px 4px;border-bottom:1px solid #dae5e9;font-size:16px;background:inherit}
        .shiftGrid tr{background:white}
        .shiftGrid tr:nth-child(even){background:#f3f8fa}
        .shiftGrid tr:focus-within{background:#e0f6f3}
        .shiftGrid input,.shiftGrid select,.shiftGrid button{box-sizing:border-box;width:auto;min-width:0;min-height:38px;padding:6px;font:inherit;font-size:16px}
        .shiftGrid :is(th,td):first-child{position:sticky;left:0;z-index:1;box-shadow:1px 0 #bccfd4}
        .shiftGrid th:first-child{z-index:3}
        .shiftGrid input[aria-label="Persona"]{width:210px;font-weight:600}
        .shiftGrid input[aria-label="Puesto"]{width:138px}
        .shiftGrid tbody:empty:after{content:"Sin jornadas";display:table-cell;padding:22px 12px;color:#546879}
        .shiftGrid tr.invalid{background:#ffe4d7}
        .shiftSheet:fullscreen{background:white;padding:12px;overflow:auto;box-sizing:border-box;align-content:start}
        .shiftSheet:fullscreen .shiftGrid{max-height:calc(100dvh - 125px)}
        .shiftSheet [data-total]{font-size:16px;line-height:1.45}
        .shiftSheet [data-review]:empty,.shiftSheet [role=alert]:empty{display:none}
        @media(max-width:600px){
          .shiftGrid td:first-child{position:static}
          .shiftGrid th:first-child{left:auto}
          .shiftGrid{scroll-padding-left:0}
          .shiftBar [data-expand]{margin-left:0}
        }
        .shiftGrid td:nth-last-child(-n+4){text-align:right;font-variant-numeric:tabular-nums}
      </style><form class="shiftSheet" style="display:grid;grid-template-columns:minmax(0,1fr);gap:7px">
        <details open data-settings><summary style="cursor:pointer;font-weight:600">Fechas y WhatsApp</summary>
        <div class="shiftTools">
          <label>Desde<input style="display:block" type="date" name="first" required></label>
          <label>Hasta<input style="display:block" type="date" name="last" required></label>
          <label style="flex:1 1 310px">Nombre exacto del grupo de WhatsApp
            <input style="display:block;width:100%" name="chatName" value="${id===5?'INFORMACIÓN MV SOMERSET':''}" placeholder="Nombre del grupo" autocomplete="off">
          </label>
          <button type="button" data-som-chat>Consultar WhatsApp Web</button>
        </div>
        <small data-chat-status>Abra el grupo en WhatsApp Web en esta ventana de Chrome.</small>
        <details><summary>Personal interno predeterminado para importar</summary><label>Personal MSL sin costo interno (un nombre completo por línea)
        <textarea name="internal" rows="4" style="width:100%">Patricia Omier
Manfred Bolaños
Erasmo Gómez
Aarón Ávila</textarea></label></details>
        </details>
        <div class="shiftBar"><button type="button" data-add>+ Jornada</button>
        <button type="button" data-another hidden>+ Grupo de WhatsApp</button>
        <button type="submit" formnovalidate data-preview disabled>Generar planilla desde avisos</button>
        <div class="shiftMessages"><div data-chat-list></div></div>
        <button type="button" data-expand>Ampliar tabla</button></div>
        <datalist id="shiftNames"></datalist>
        <datalist id="shiftPosts"><option>Filtro</option><option>Digitación</option><option>Supervisión</option><option>Bodega</option></datalist>
        <div class="shiftGrid"><table><thead><tr>
        <th>Persona</th><th>Equipo</th><th>Puesto</th><th>Fecha inicial</th><th>Entrada</th><th>Fecha final</th><th>Salida</th><th>Tipo</th><th>Horas</th><th>Costo ₡</th><th>Venta USD</th><th></th>
        </tr></thead><tbody></tbody></table></div>
        <strong data-total aria-live="polite"></strong><div data-review></div>
        <small>USD 15 por hora-persona · Costo externo: ₡3.000/h. Revise los turnos estimados antes de exportar.</small>
        <label style="display:flex;align-items:center;gap:8px"><input type="checkbox" style="width:16px;height:16px" required> Confirmo las jornadas y los datos de esta operación.</label>
        <div role="alert" style="color:#943d27"></div>
        <div><button class="primary" type="submit">Exportar planilla Excel</button></div>
      </form>`;
      root.append(dialog);
      dialog.onclose=()=>dialog.remove();
      const form=dialog.querySelector('form');
      const settings=form.querySelector('[data-settings]'),expand=form.querySelector('[data-expand]');
      const compact=()=>{
        settings.open=false;
        settings.querySelector('summary').textContent='Fechas y WhatsApp · '+[form.elements.first.value,form.elements.last.value].filter(Boolean).join(' al ');
      };
      settings.ontoggle=()=>{if(settings.open)settings.querySelector('summary').textContent='Fechas y WhatsApp';};
      expand.hidden=!document.fullscreenEnabled;
      expand.onclick=async()=>{
        try{
          if(document.fullscreenElement===form)await document.exitFullscreen();
          else{compact();await form.requestFullscreen();form.scrollTop=0;}
        }catch{form.querySelector('[role=alert]').textContent='El navegador no permite pantalla completa.';}
      };
      form.onfullscreenchange=()=>{expand.textContent=document.fullscreenElement===form?'Salir de pantalla completa':'Ampliar tabla';};
      const tbody=form.querySelector('tbody'),total=form.querySelector('[data-total]');
      const names=form.querySelector('#shiftNames'),preview=form.querySelector('[data-preview]');
      const confirmBox=form.querySelector('[type=checkbox]');
      const norm=v=>v.normalize('NFKD').replace(/[^\x00-\x7F]/g,'').toLowerCase().trim().replace(/\s+/g,' ');
      function suggest(name){
        if(name&&![...names.options].some(o=>o.value===name))names.append(new Option(name,name));
      }
      form.elements.internal.value.split('\n').forEach(suggest);
      fetch('/reports/shifts/people',{headers:api.headers(),cache:'no-store'})
        .then(r=>r.ok?r.json():[]).then(data=>data.forEach(suggest)).catch(()=>{});
      let dirty=false,imported=false,invalid=false;
      const discard=()=>!dirty||confirm('¿Descartar las jornadas sin exportar?');
      discardPrevious=()=>!form.inert&&discard();
      const values=tr=>[...tr.querySelectorAll('input,select')].map(el=>el.value);
      const tableRows=()=>[...tbody.rows].map(tr=>{
        const [n,t,p,d,a,f,b,k]=values(tr);
        return [n,p,d+'T'+a,f+'T'+b,k,t];
      });
      const fmt=new Intl.NumberFormat('es-CR',{minimumFractionDigits:2,maximumFractionDigits:2});
      function calculate(){
        confirmBox.checked=false;
        const people=new Map(),days=new Set(),entries=tableRows();
        let seconds=0,problem='';
        const flag=(tr,message)=>{tr.classList.add('invalid');problem ||= message;};
        entries.forEach(([n,p,start,end,k,t],i)=>{
          const tr=tbody.rows[i],who=norm(n),a=Date.parse(start+'Z'),b=Date.parse(end+'Z'),s=(b-a)/1000;
          tr.classList.remove('invalid');
          const ok=s>0&&s<=86400&&start.slice(0,10)>=form.elements.first.value&&end.slice(0,10)<=form.elements.last.value;
          const billable=k==='Principal'&&ok?s:0;
          tr.cells[8].textContent=ok?fmt.format(s/3600):'—';
          tr.cells[9].textContent=fmt.format(t==='MSL'?0:billable*3000/3600);
          tr.cells[10].textContent=fmt.format(billable/240);
          if(!ok||!who||!p.trim()){flag(tr,'Revise persona, puesto y fechas dentro del período.');return;}
          if(!people.has(who))people.set(who,{t,spans:[],double:[],s:0});
          const person=people.get(who);
          if(person.t!==t)flag(tr,'La misma persona tiene equipos distintos.');
          if(k==='Doble'){person.double.push({a,b,tr});return;}
          if(person.spans.some(x=>a<x.b&&b>x.a))flag(tr,'Jornadas superpuestas para '+n);
          person.spans.push({a,b});person.s+=s;seconds+=s;
          days.add(start.slice(0,10));
        });
        let cents=0;
        for(const person of people.values()){
          if(person.t!=='MSL')cents+=Math.round(person.s*300000/3600);
          for(const x of person.double)if(!person.spans.some(y=>y.a<=x.a&&x.b<=y.b))flag(x.tr,'Cobertura doble sin jornada principal.');
        }
        invalid=!!problem;
        total.textContent=problem||[people.size+' personas',days.size+' días de ingreso',fmt.format(seconds/3600)+' horas facturables','Costo ₡'+fmt.format(cents/100),'Venta USD '+fmt.format(Math.round(seconds*100/240)/100)].join('  ·  ');
      }
      function add([n='',p='',a='',b='',k='Principal',t='Magally']=[]){
        const tr=tbody.insertRow();
        function field(title,type,value,options){
          const el=document.createElement(options?'select':'input');
          if(options)options.forEach(v=>el.add(new Option(v,v)));
          else el.type=type;
          if(type==='time')el.step=1;
          el.value=value;el.required=true;el.setAttribute('aria-label',title);
          tr.insertCell().append(el);return el;
        }
        const person=field('Persona','text',n);person.setAttribute('list','shiftNames');suggest(n);
        const team=field('Equipo','',t,['MSL','Magally']);
        person.onchange=()=>{
          suggest(person.value);
          const other=[...tbody.rows].find(r=>r!==tr&&norm(values(r)[0])===norm(person.value));
          team.value=other?values(other)[1]:form.elements.internal.value.split('\n').some(x=>norm(x)===norm(person.value))?'MSL':'Magally';
          calculate();
        };
        const post=field('Puesto','text',p);post.setAttribute('list','shiftPosts');post.size=12;
        const date=field('Fecha inicial','date',a.slice(0,10)||form.elements.first.value);
        field('Entrada','time',a.slice(11));
        const end=field('Fecha final','date',b.slice(0,10)||date.value);
        date.onchange=()=>{if(!end.value||end.value<date.value)end.value=date.value;calculate();};
        field('Salida','time',b.slice(11));
        field('Tipo','',k,['Principal','Doble']);
        for(let j=0;j<3;j++)tr.insertCell();
        const remove=document.createElement('button');remove.type='button';remove.textContent='×';remove.title='Quitar jornada';
        remove.onclick=()=>{tr.remove();dirty=true;calculate();};tr.insertCell().append(remove);
        return person;
      }
      tbody.oninput=()=>{dirty=true;calculate();};
      form.querySelector('[data-add]').onclick=()=>{add().focus();dirty=true;calculate();};
      form.onkeydown=e=>{if(e.key==='Enter'&&e.target.tagName==='INPUT')e.preventDefault();};
      calculate();
      const groups=new Map(),read=form.querySelector('[data-som-chat]');
      const chatStatus=form.querySelector('[data-chat-status]'),list=form.querySelector('[data-chat-list]');
      form.dataset.operation=[company,id,service_id,name].join(' / ');
      const chatName=form.elements.chatName;
      const another=form.querySelector('[data-another]');
      another.onclick=()=>{
        settings.open=true;
        chatName.value='';chatName.oninput();chatName.focus();
        chatStatus.textContent='Abra el grupo de la bodega en WhatsApp Web e indique el nombre exacto.';
      };
      chatName.oninput=()=>{
        form.dataset.vessel=chatName.value.trim()||name;
        read.disabled=!chatName.value.trim();
        read.textContent=groups.has(chatName.value.trim().normalize())?'Actualizar avisos':'Consultar WhatsApp Web';
      };
      chatName.oninput();
      read.onclick=()=>{chatStatus.textContent='Instale la extensión SOM - Jornadas de Tally y recargue ambas pestañas.';};
      const renderGroups=()=>{
        imported=false;calculate();
        list.replaceChildren();
        form.querySelector('[type=checkbox]').checked=false;
        preview.disabled=!groups.size;
        another.hidden=!groups.size;
        chatName.oninput();
        for(const [key,g] of groups){
          const row=document.createElement('div'),remove=document.createElement('button');
          row.textContent=key+' · '+g.count+' avisos'+(g.partial?' · Historial posiblemente incompleto':'')+' ';
          remove.type='button';remove.textContent='Quitar';
          remove.onclick=()=>{groups.delete(key);chatName.readOnly=false;renderGroups();};
          row.append(remove);list.append(row);
        }
      };
      for(const field of [form.elements.first,form.elements.last]){
        field.onchange=()=>{groups.clear();chatName.readOnly=false;renderGroups();chatStatus.textContent='Consulte el grupo para el nuevo período.';};
      }
      read.addEventListener('som-shift-notices',event=>{
        const g=JSON.parse(event.detail);
        if(!g.group||!g.text||current?.id!==id||api.company!==company)return;
        if(!chatName.value.trim()||g.group.trim().normalize()!==chatName.value.trim().normalize()){
          chatStatus.textContent='Grupo distinto: '+g.group+'. No se incorporaron los avisos. Revise el nombre exacto.';
          return;
        }
        const groupKey=g.group.trim().normalize();
        const previous=groups.get(groupKey);
        if(previous&&g.partial){
          const split=text=>text.split(/\n(?=\d{2}\/\d{2}\/\d{4}, \d\d:\d\d)/);
          const messages=new Set([...split(previous.text),...split(g.text)]);
          g.text=[...messages].join('\n');g.count=messages.size;
        }
        groups.set(groupKey,g);renderGroups();
        if(!dirty&&tbody.rows.length){
          setTimeout(()=>{if(dialog.isConnected&&!dirty&&!read.disabled&&!imported&&groups.get(groupKey)===g)form.requestSubmit(preview);},0);
        }
        chatStatus.textContent='Historial visible: '+g.oldest+' a '+g.newest+'. Solo avisos escritos.';
      });
      form.onsubmit=async event=>{
        event.preventDefault();
        const submit=form.querySelector('.primary'),msg=form.querySelector('[role=alert]');
        const loading=event.submitter===preview;
        if(loading&&(!form.elements.first.reportValidity()||!form.elements.last.reportValidity()||!discard()))return;
        if(submit.disabled)return;
        submit.disabled=true;
        form.inert=true;
        msg.textContent='';
        try{
          const body=new FormData(form);
          if(read.disabled)throw Error('Espere a que termine la lectura.');
          if(!dialog.open||current?.id!==id||api.company!==company)throw Error('Cambió la operación.');
          let fileIndex=0;
          for(const [group,g] of groups){
            const label=group.replace(/[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ ._-]/g,' ').slice(0,100);
            body.append('files',new File([g.text],(g.partial?'PARCIAL - ':'')+(++fileIndex)+' - '+label+'.txt',{type:'text/plain'}));
          }
          if(loading){
            if(!body.has('files'))throw Error('Consulte WhatsApp Web.');
            body.set('preview','true');
          }else{
            if(body.has('files')&&!imported)throw Error('Hay cambios en los grupos. Genere la planilla desde los avisos antes de exportar.');
            if(!tbody.rows.length||invalid)throw Error('Complete las jornadas antes de exportar.');
            body.set('rows',JSON.stringify(tableRows()));
          }
          body.set('company',company);body.set('service',String(service_id||''));
          const headers=new Headers(api.headers());
          headers.delete('Content-Type');
          const path='/reports/shifts/'+id;
          const response=await fetch(api.url?api.url(path):path,{method:'POST',headers,body});
          if(!response.ok){
            const detail=(await response.json().catch(()=>({}))).detail;
            throw Error(typeof detail==='string'?detail:'No se pudo generar la planilla');
          }
          if(loading){
            const data=await response.json();
            if(!data.rows.length&&tbody.rows.length)throw Error('No se detectaron nuevas jornadas. Se conserva la tabla anterior para revisión.');
            tbody.replaceChildren();
            data.rows.forEach(add);dirty=false;imported=true;calculate();
            if(data.rows.length)compact();
            form.querySelector('[data-review]').textContent=data.issues.join(' ');
            return;
          }
          if(!response.headers.get('content-type')?.includes('spreadsheetml'))throw Error('Se requiere conexión al servidor');
          if(dialog.open&&current?.id===id&&api.company===company){
            download(await response.blob(),'Jornadas '+name+' '+body.get('first')+'.xlsx');
            dirty=false;
          }
        }catch(error){msg.textContent=error.message;}
        finally{submit.disabled=false;form.inert=false;}
      };
      dialog.open=true;
    };
    select.onchange();
  }};
  window.SOMTally={mount,canLeave:()=>!active||active.canLeave(),destroy:()=>{active?.destroy();active=null;},plateKey,payloadRows,pasteValue,metrics,mergeRows};
})();
