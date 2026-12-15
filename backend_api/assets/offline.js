// Only versioned, existing report drafts are eligible for automatic replay.
// No stored session headers, financial commands, submissions or approvals.
(()=>{
  'use strict';
  const native=window.fetch.bind(window);
  const route=/^\/informes\/(?:draft|containers|logra|mci-surveys|certificates\/[a-z_]+)\/[1-9]\d*$/;
  let session,editor,notice,offline=!navigator.onLine,checking=false,sending=false,storageError=false;
  const uuid=()=>crypto.randomUUID?.()||crypto.getRandomValues(new Uint32Array(4)).join('-');
  function identity(headers){
    const h=new Headers(headers);
    const user=h.get('X-User'),company=h.get('X-Company-Code');
    return user&&company?JSON.stringify([user,company]):'';
  }
  function scope(){
    return session?(session.guest||identity(session.headers())):'';
  }
  function entries(){
    const prefix='som:outbox:'+scope()+':';
    if(!scope())return [];
    try{return Object.keys(localStorage).filter(k=>k.startsWith(prefix)).map(key=>({...JSON.parse(localStorage.getItem(key)),key})).filter(item=>route.test(item.path)&&item.body&&valid(item.path,item.body));}
    catch{storageError=true;return [];}
  }
  function valid(path,body){
    return route.test(path)&&body&&!body.submit&&(body.version||body.revision);
  }
  function show(message){
    if(!session||!document.body)return;
    if(!notice){
      notice=document.createElement('aside');
      notice.setAttribute('role','status');
      notice.style.cssText='position:fixed;bottom:10px;right:10px;max-width:min(420px,92vw);z-index:99999;background:#173b40;color:white;padding:10px 14px;border-radius:5px;font:14px system-ui;box-shadow:0 2px 9px #0002';
      document.body.append(notice);
    }
    const rows=entries(),locked=rows.filter(x=>x.blocked);
    const text=storageError?'Sin espacio o almacenamiento bloqueado. No cierre esta página.':
      locked.length?'Hay borradores sin sincronizar. Revise la versión y los permisos.':
      message||(offline?'Sin conexión. Mantenga abierta esta página.':'');
    notice.hidden=!text&&!rows.length;
    notice.textContent=[text,rows.length?rows.length+' borrador(es) locales pendientes.':''].filter(Boolean).join(' ');
    if(rows.length){
      const button=document.createElement('button');button.textContent='Ver pendientes';
      button.onclick=()=>review();notice.append(' ',button);
    }
  }
  function review(){
    const dialog=document.createElement('dialog');
    dialog.style.cssText='max-width:94vw;max-height:75vh;color:#153348;border:1px solid #abc;padding:16px';
    const close=document.createElement('button');close.textContent='Cerrar';close.onclick=()=>dialog.close();dialog.append(close);
    for(const row of entries()){
      const p=document.createElement('p');
      p.textContent=row.path+' · '+new Date(row.at).toLocaleString()+' · '+(row.blocked||'Pendiente')+' ';
      const a=document.createElement('a');a.textContent='Descargar copia';a.download='Borrador-'+row.at+'.json';
      a.href=URL.createObjectURL(new Blob([JSON.stringify(row,null,2)],{type:'application/json'}));
      p.append(a);
      if(row.blocked){
        const discard=document.createElement('button');discard.textContent='Descartar copia local';
        discard.onclick=()=>{if(confirm('¿Eliminar esta copia local sin enviarla?')){remove(row);dialog.close();show();}};
        p.append(' ',discard);
      }
      dialog.append(p);
    }
    dialog.onclose=()=>{dialog.querySelectorAll('a').forEach(a=>URL.revokeObjectURL(a.href));dialog.remove();};
    document.body.append(dialog);dialog.showModal();
  }
  const live=e=>e&&e===editor&&e.element.isConnected&&e.owner===scope();
  function remove(row){
    if(JSON.parse(localStorage.getItem(row.key)||'null')?.nonce===row.nonce)localStorage.removeItem(row.key);
  }
  function capture(e=editor){
    if(!live(e)||e.busy()&&!e.dirty())return;
    try{
      if(!e.dirty()){
        if(e.changed&&e.pending&&!e.busy())localStorage.removeItem(e.key);
        return;
      }
      const body=e.snapshot();
      if(!valid(e.path,body))return;
      const prior=JSON.parse(localStorage.getItem(e.key)||'null');
      const row={path:e.path,body,at:Date.now(),nonce:uuid(),blocked:prior?.blocked};
      localStorage.setItem(e.key,JSON.stringify(row));storageError=false;
    }catch{storageError=true;}
    show();
  }
  function changed(){
    const e=editor;
    if(!live(e))return;
    e.changed=true;
    if(offline||!navigator.onLine||e.pending){e.pending=true;capture(e);}
  }
  function disconnected(){
    offline=true;
    window.SOMForms?.capture();
    if(live(editor)){editor.pending=true;capture();}
    show();
  }
  function bind(element,path,snapshot,dirty,apply,busy){
    if(!scope()||!element||!route.test(path))return;
    const owner=scope();
    editor={element,path,snapshot,dirty,apply,busy,owner,key:'som:outbox:'+owner+':'+uuid(),pending:offline};
    if(element.dataset.offlineBound)return;
    element.dataset.offlineBound='1';
    element.addEventListener('input',()=>queueMicrotask(changed));
    element.addEventListener('change',()=>queueMicrotask(changed));
  }
  async function send(row,owner,context){
    if(scope()!==owner||context!==session||row.blocked)return;
    const e=live(editor)&&editor.path===row.path?editor:null;
    if(e&&(e.busy()||(e.dirty()&&e.key!==row.key)))return;
    if(JSON.parse(localStorage.getItem(row.key)||'null')?.nonce!==row.nonce)return;
    const transport=context.transport||native;
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),90000);
    try{
      const response=await transport(row.path,{method:'PATCH',headers:context.headers(),body:JSON.stringify(row.body),signal:controller.signal});
      if(!response.ok){
        if(response.status>=500||[408,429].includes(response.status))return;
        const existing=JSON.parse(localStorage.getItem(row.key)||'null');
        if(existing?.nonce===row.nonce)localStorage.setItem(row.key,JSON.stringify({...existing,blocked:response.status===409?'Conflicto de versión':'Revisar ('+response.status+')'}));
        return;
      }
      const result=await response.json();
      if(!result.version&&!result.revision)return;
      const same=JSON.parse(localStorage.getItem(row.key)||'null')?.nonce===row.nonce;
      remove(row);
      if(live(e)&&same&&!e.busy()&&(!e.dirty()||JSON.stringify(e.snapshot())===JSON.stringify(row.body))){
        e.apply(result);
      }
      if(scope()===owner)show('Borrador sincronizado.');
    }catch{offline=true;}finally{clearTimeout(timer);}
  }
  async function tick(){
    if(!session||checking||sending)return;
    const context=session,owner=scope();
    if(!owner)return;
    if(!offline&&navigator.onLine&&!live(editor)&&!window.SOMForms?.active()&&!entries().some(r=>!r.blocked))return;
    checking=true;
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),4200);
    try{
      const ping=await native('/som/web-version',{cache:'no-store',signal:controller.signal});
      if(!ping.ok||!(await ping.json()).asset_version)throw Error();
      if(context!==session||owner!==scope())return;
      offline=false;
      if(live(editor)&&!entries().some(row=>row.key===editor.key))editor.pending=false;
      sending=true;
      for(const row of entries().sort((a,b)=>a.at-b.at)){
        if(offline)break;
        await send(row,owner,context);
      }
      show();
    }catch{if(context===session&&owner===scope())disconnected();}finally{clearTimeout(timeout);checking=false;sending=false;}
  }
  // A normal manual save supersedes its own offline copy only after success.
  async function transport(path,options={}){
    const e=editor;
    const save=options.method==='PATCH'&&live(e)&&path===e.path;
    let prior;
    try{if(save)prior=JSON.parse(localStorage.getItem(e.key));}catch{storageError=true;}
    try{
      const res=await (session?.transport||native)(path,options);
      if(save&&live(e)&&res.ok){
        try{if(prior)remove({...prior,key:e.key});e.pending=!!localStorage.getItem(e.key);}catch{storageError=true;}
        show();
      }
      if(save&&res.status>=500)disconnected();
      return res;
    }catch(err){if(save&&live(e))disconnected();throw err;}
  }
  window.addEventListener('offline',disconnected);
  window.addEventListener('online',tick);
  window.addEventListener('pagehide',()=>{if(offline)capture();});
  window.addEventListener('pageshow',tick);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)tick();else if(offline)capture();});
  setInterval(tick,5000);
  window.SOMOffline={bind,changed,transport,disconnected,blocked:()=>offline||!navigator.onLine,
    start(headers,guest,transport){session={headers,guest,transport};show();return tick();},
    end(){session=null;editor=null;notice?.remove();notice=null;}};
})();
