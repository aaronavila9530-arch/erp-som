window.reportLinks=async function(send,headers,company){
  const call=async(path='',method='GET',body)=>{
    const response=await send('/report-links/admin'+path,{method,cache:'no-store',headers:{...headers,'Content-Type':'application/json'},body:JSON.stringify(body)});
    const data=await response.json();
    if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'No se pudo completar la operación.');
    return data;
  };
  let data;
  try{data=await call();}catch(e){alert(e.message);return;}
  const dialog=document.createElement('dialog');
  dialog.id='shareReports';
  dialog.innerHTML=`<style>
  #shareReports{width:min(920px,94vw);max-height:90vh;border:1px solid #bbcdd3;border-radius:8px;padding:20px;color:#153348;background:white;font:14px system-ui}
  #shareReports::backdrop{background:#102d4070}
  #shareReports form{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(235px,100%),1fr));gap:14px}
  #shareReports label{display:grid;gap:5px;min-width:0}
  #shareReports input,#shareReports select,#shareReports button{background:white;color:#153348;border:1px solid #adc3ca;border-radius:4px;padding:8px;min-width:0;max-width:100%;font:inherit}
  #shareReports button{cursor:pointer}#shareReports button:hover{background:#edf6f5}
  #shareReports button[type=submit]{background:#007374;color:white}
  #shareReports article{padding:12px 0;border-top:1px solid #d5e1e5;overflow-wrap:anywhere}
  #shareReports article button{margin:6px 6px 0 0}#shareReports .full{grid-column:1/-1}
  </style><button id="close" style="float:right">Cerrar</button><h2>Enlaces de informes · <span></span></h2>
  <form><label>Tipo de informe<select id="kind"></select></label>
  <label>Buscar informe<input id="q" maxlength="150" placeholder="Número, buque o nombre"></label>
  <div style="align-self:end"><button type="button" id="prev">Anterior</button> <button type="button" id="next">Siguiente</button></div>
  <label class="full">Informe específico<select id="rid" required></select></label>
  <button id="prepare" type="button" hidden>Crear borrador</button>
  <label>Tipo de destinatario<select id="category"><option>Empleado</option><option>Proveedor</option><option>Surveyor</option></select></label>
  <label>Buscar por nombre o código<input id="filterRecipient" autocomplete="off" type="search"></label>
  <label>Destinatario<select id="recipient" required></select></label>
  <label>Permiso<select id="mode"><option value="read">Solo lectura</option><option value="edit">Lectura y edición</option></select></label>
  <label>Vigencia<select id="unit"><option value="3600000">Horas</option><option value="86400000">Días</option><option value="0">Fecha y hora local</option></select></label>
  <label id="duration">Cantidad<input id="hours" type="number" min="1" value="8" required></label>
  <label id="date" style="display:none">Vence el<input id="until" type="datetime-local" disabled required></label>
  <button type="submit" style="align-self:end">Crear enlace</button></form>
  <p>Quien reciba el enlace podrá usarlo sin iniciar sesión. Compártelo solo con el destinatario.</p>
  <div id="out" hidden><input readonly style="width:75%" aria-label="Enlace generado"> <button>Copiar enlace</button></div>
  <p role="alert" style="color:#a42726"></p><h3>Enlaces e historial</h3><section></section>`;
  document.body.append(dialog);dialog.showModal();
  const $=s=>dialog.querySelector(s),fail=e=>$('[role=alert]').textContent=e.message;
  $('h2 span').textContent=company;
  $('#close').onclick=()=>dialog.close();dialog.onclose=()=>dialog.remove();
  for(const [key,title] of Object.entries(data.types))$('#kind').add(new Option(title,key));
  let offset=0,seq=0,timer;
  let people=[],generation=0;
  const normalize=value=>value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
  function filterPeople(){
    const query=normalize($('#filterRecipient').value);
    const hits=people.filter(r=>normalize(r.name+' '+r.code).includes(query));
    $('#recipient').replaceChildren(new Option(hits.length?'Selecciona un destinatario':'Sin coincidencias',''));
    for(const r of hits)$('#recipient').add(new Option(r.name+' · '+r.code,r.code));
    $('#out').hidden=true;
  }
  async function loadPeople(){
    const current=++generation;
    people=[];$('#filterRecipient').value='';$('#filterRecipient').disabled=true;
    $('#out').hidden=true;
    $('#recipient').replaceChildren(new Option('Cargando Master Data…',''));
    try{
      const rows=await call('/recipients?category='+encodeURIComponent($('#category').value));
      if(current!==generation)return;
      people=rows;$('#filterRecipient').disabled=false;filterPeople();
    }catch(e){
      if(current!==generation)return;
      $('#recipient').replaceChildren(new Option('No se pudo cargar el catálogo',''));fail(e);
    }
  }
  $('#category').onchange=loadPeople;
  $('#filterRecipient').oninput=filterPeople;
  $('form').addEventListener('input',()=>$('#out').hidden=true);
  const prepare=$('#prepare'),submit=$('button[type=submit]');
  let pending=new Map();
  async function request(url,method='GET',body){
    const res=await send(url,{method,headers:{...headers,'Content-Type':'application/json'},body:JSON.stringify(body)});
    const payload=await res.json();
    if(!res.ok)throw Error(typeof payload.detail==='string'?payload.detail:'No se pudo preparar el informe.');
    return payload;
  }
  function selection(){
    const service=pending.get($('#rid').value);
    prepare.hidden=!service;
    prepare.textContent=service?.num_informe?'Crear borrador':'Iniciar servicio';
    submit.disabled=!!service&&!service.num_informe;
    submit.textContent=service?.num_informe?'Crear borrador y enlace':'Crear enlace';
    $('#out').hidden=true;
  }
  $('#rid').onchange=selection;
  const createCargo=v=>request('/informes/mci-surveys','POST',{kind:'cargo',service_id:v.consec,content:{hierarchy_version:2,report_status:'Draft',sections:{}}});
  prepare.onclick=async()=>{
    const v=pending.get($('#rid').value);
    if(!v||$('#kind').value!=='mci:cargo')return;
    dialog.inert=true;
    try{
      let row;
      if(!v.num_informe){
        if(!await window.SOMMCISurveys.startCargo(v,request))return;
      }else{
        if(!confirm('¿Crear el borrador Cargo Condition para '+v.buque_contenedor+' · '+v.num_informe+'?'))return;
        row=await createCargo(v);
      }
      offset=0;$('#q').value=row?v.num_informe:v.buque_contenedor;
      await search();
      $('#rid').value=row?String(row.data.id):'service:'+v.consec;
      selection();
    }catch(e){fail(e);}finally{dialog.inert=false;}
  };
  async function search(){
    const id=++seq;
    pending.clear();prepare.hidden=true;submit.disabled=false;
    $('#rid').replaceChildren(new Option('Selecciona un informe',''));
    $('#prev').disabled=$('#next').disabled=true;
    try{
      const rows=await call('/search?'+new URLSearchParams({target:$('#kind').value,q:$('#q').value,offset}));
      if(id!==seq)return;
      rows.forEach(r=>$('#rid').add(new Option(r.label,r.id)));
      let more=false;
      if($('#kind').value==='mci:cargo'){
        const services=await request('/informes/certificates/services?'+new URLSearchParams({kind:'cargo',q:$('#q').value,offset}));
        if(id!==seq)return;
        more=services.more;
        for(const v of services.data){
          const key='service:'+v.consec;
          pending.set(key,v);
          $('#rid').add(new Option([v.num_informe||'Confirmado',v.buque_contenedor,v.cliente,v.operacion,'Sin informe'].join(' · '),key));
        }
      }
      if(!rows.length&&!pending.size)$('#rid').options[0].textContent='Sin resultados';
      $('#prev').disabled=!offset;$('#next').disabled=!more&&rows.length<50;
    }catch(e){fail(e);}
  }
  $('#kind').onchange=$('#q').oninput=()=>{seq++;offset=0;$('#rid').replaceChildren();selection();clearTimeout(timer);timer=setTimeout(search,200);};
  $('#prev').onclick=()=>{offset=Math.max(0,offset-50);search();};
  $('#next').onclick=()=>{offset+=50;search();};
  $('#unit').onchange=()=>{
    const fixed=$('#unit').value==='0';
    $('#duration').style.display=fixed?'none':'grid';$('#date').style.display=fixed?'grid':'none';
    $('#hours').disabled=fixed;$('#until').disabled=!fixed;
  };
  function render(rows){
    $('section').replaceChildren();
    for(const r of rows){
      const item=document.createElement('article'),name=document.createElement('strong'),info=document.createElement('div');
      name.textContent=r.recipient+' · '+r.category+' · '+r.label;
      info.textContent=[r.editable?'Edición':'Lectura',r.revoked_at?'Revocado':r.active?'Activo':'Vencido','Vence: '+new Date(r.expires_at).toLocaleString(),'Creado por '+r.issuer].join(' · ');
      item.append(name,info);
      const history=document.createElement('button'),log=document.createElement('div');
      history.textContent='Actividad';
      history.onclick=async()=>{try{const events=await call('/'+r.id+'/events');log.style.whiteSpace='pre-line';log.textContent=events.map(e=>new Date(e.occurred_at).toLocaleString()+' · '+e.action).join('\n')||'Sin actividad';}catch(e){fail(e);}};
      item.append(history);
      if(r.active){
        const revoke=document.createElement('button');revoke.textContent='Revocar';
        revoke.onclick=async()=>{if(confirm('¿Revocar el enlace de '+name.textContent+'?'))try{await call('/'+r.id,'DELETE');$('#out').hidden=true;render((await call()).links);}catch(e){fail(e);}};
        item.append(revoke);
      }
      item.append(log);$('section').append(item);
    }
  }
  $('#out button').onclick=async()=>{try{await navigator.clipboard.writeText($('#out input').value);$('#out button').textContent='Copiado';}catch{$('#out input').select();}};
  $('form').onsubmit=async e=>{
    e.preventDefault();if(dialog.inert||submit.disabled)return;
    const service=pending.get($('#rid').value);
    if(service&&(!service.num_informe||$('#kind').value!=='mci:cargo'))return;
    dialog.inert=true;submit.disabled=true;$('[role=alert]').textContent='';$('#out').hidden=true;
    try{
      const unit=Number($('#unit').value),end=unit?new Date(Date.now()+unit*Number($('#hours').value)):new Date($('#until').value);
      if(!(end.getTime()>Date.now()))throw Error('Revise la fecha de vencimiento.');
      if(service){
        submit.textContent='Creando borrador…';
        const row=await createCargo(service);
        if(!row.data?.id||row.data.report_number!==service.num_informe)throw Error('Verifique el informe antes de compartirlo.');
        offset=0;$('#q').value=service.num_informe;
        $('#rid').replaceChildren(new Option(service.num_informe+' · '+service.buque_contenedor+' · '+service.cliente+' · Draft',row.data.id));
        pending.clear();prepare.hidden=true;
      }
      submit.textContent='Creando enlace…';
      const result=await call('','POST',{target:$('#kind').value,q:$('#q').value,offset,rid:Number($('#rid').value),category:$('#category').value,recipient_code:$('#recipient').value,editable:$('#mode').value==='edit',expires_at:end.toISOString()});
      $('#out input').value=location.origin+result.path;$('#out').hidden=false;$('#out button').textContent='Copiar enlace';
      render((await call()).links);
    }catch(e){fail(e);}finally{
      dialog.inert=false;submit.disabled=false;
      submit.textContent=pending.has($('#rid').value)?'Crear borrador y enlace':'Crear enlace';
    }
  };
  render(data.links);search();loadPeople();
};
