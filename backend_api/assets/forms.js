// Recovery snapshots only. Never replay a business command or restore into an unrelated record.
(()=>{
  let session,buffer,banner,busy=false,dialog;
  const allowed=new Set(['dashboard','master_data','servicios','finanzas','hhrre','comercial','informes','portia','qa_som','admin_users']);
  let recent=new WeakMap();
  const prefix=()=>{
    if(!session)return '';
    const headers=session.headers();
    return 'som:forms:'+JSON.stringify([headers['X-User'],headers['X-Company-Code']])+':';
  };
  const encode=bytes=>{
    let s='';
    for(let i=0;i<bytes.length;i+=8192)s+=String.fromCharCode(...bytes.subarray(i,i+8192));
    return btoa(s);
  };
  const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
  const path=r=>'/som/recovery/'+r.module+'/'+r.id;
  const keyFor=r=>crypto.subtle.importKey('raw',decode(r.secret),'AES-GCM',false,['encrypt','decrypt']);
  const get=k=>JSON.parse(localStorage.getItem(k)||'null');
  function rows(){
    const p=prefix();
    if(!p)return [];
    return Object.keys(localStorage).filter(k=>k.startsWith(p)).map(k=>{
      const r=get(k);
      if(!r||!allowed.has(r.module)||!/^[-a-f0-9]{36}$/.test(r.id))return null;
      if(r.saved&&Date.now()-r.at>604800000){localStorage.removeItem(k);return null;}
      return {...r,k};
    }).filter(Boolean);
  }
  function note(error){
    if(!session)return;
    if(!banner){
      banner=document.createElement('button');
      banner.style.cssText='position:fixed;bottom:64px;right:12px;z-index:99998;background:#fff;color:#064943;border:1px solid #13736c;padding:8px;max-width:85vw';
      banner.onclick=review;
      document.body.append(banner);
    }
    let items=[];
    try{items=rows();}catch{error='Almacenamiento bloqueado';}
    const n=items.filter(r=>!r.saved).length;
    banner.hidden=!error&&!items.length;
    banner.textContent=error||(n?'Respaldos locales pendientes: '+n:'Ver respaldos de formularios ('+items.length+')');
  }
  function persist(){
    const r=buffer;
    if(!r||r.owner!==prefix())return;
    try{
      localStorage.setItem(r.owner+r.id,JSON.stringify(r));note();
    }catch{note('No se pudo guardar. No cierre la página.');}
  }
  function edit(event){
    if(!session)return;
    const el=event.target;
    if(!el?.matches)return;
    const module=session.module();
    if(!allowed.has(module)||!el.matches('input,textarea,select')||!el.closest('#content,dialog,.modal')||
       el.closest('[data-offline-bound],.som-tally,[data-no-backup]')||el.disabled||el.readOnly||
       /^(password|hidden|file|search|button|submit|reset)$/.test(el.type))return;
    const form=el.closest('form,dialog,.modal')||document.getElementById('content');
    if(!form||form.querySelector('input[type=password]'))return;
    const label=(el.labels?.[0]?.firstChild?.textContent||el.getAttribute('aria-label')||el.placeholder||el.name||el.id||el.tagName).trim().slice(0,100);
    if(/pass|clave|contrase|otp|token|pin\b|secret|cvv|iban|cuenta|banc|bank|card|tarjeta|credencial|auth|buscar|search|filter|filtro/i.test([label,el.id,el.name,el.autocomplete,form.id].join(' ')))return;
    const owner=prefix();
    const signature=JSON.stringify([owner,module,el.checked,el.value,el.selectedIndex]);
    if(event.type==='change'&&recent.get(el)===signature)return;
    if(event.type==='input')recent.set(el,signature);
    if(!buffer||buffer.owner!==owner||buffer.module!==module||buffer.form!==form){
      if(!crypto.randomUUID){note('Se necesita conexión segura para respaldar.');return;}
      buffer={owner,module,id:crypto.randomUUID(),seq:0,fields:{},secret:encode(crypto.getRandomValues(new Uint8Array(32)))};
      Object.defineProperty(buffer,'form',{value:form});
    }
    const index=Array.prototype.indexOf.call(form.querySelectorAll('input,select,textarea'),el);
    const name=(el.id||el.name||label)+' #'+index;
    const value=/^(checkbox|radio)$/.test(el.type)?el.checked:el.tagName==='SELECT'?[...el.selectedOptions].map(o=>o.textContent).join(', '):el.value;
    buffer.fields[name]={label,value};
    buffer.seq++;buffer.at=Date.now();
    if(window.SOMOffline.blocked()||buffer.pending){buffer.pending=true;persist();}
  }
  function capture(){
    if(buffer&&buffer.owner===prefix()&&buffer.form.isConnected&&buffer.seq){
      buffer.pending=true;persist();
    }
  }
  async function sync(){
    if(!session||busy)return;
    const ctx=session,owner=prefix();
    busy=true;
    try{
      for(const r of rows()){
        if(r.saved)continue;
        const key=await keyFor(r);
        const iv=new Uint8Array(12);
        const plain=new TextEncoder().encode(JSON.stringify(r.fields));
        if(plain.length>220000){note('Respaldo demasiado grande. Copia solo local.');continue;}
        // One key per form and one IV per revision, including retries.
        new DataView(iv.buffer).setBigUint64(4,BigInt(r.seq));
        const bytes=await crypto.subtle.encrypt({name:'AES-GCM',iv},key,plain);
        if(session!==ctx||owner!==prefix()||get(r.k)?.seq!==r.seq)return;
        const res=await fetch(path(r),{method:'PUT',headers:ctx.headers(),signal:AbortSignal.timeout(4500),
          body:JSON.stringify({seq:r.seq,payload:encode(new Uint8Array(bytes))})});
        if(session!==ctx||owner!==prefix())return;
        if(!res.ok){note(res.status===401?'Respaldo local. Renueve la sesión para sincronizar.':'Respaldo local pendiente: '+res.status);return;}
        const ack=await res.json();
        if(ack.id!==r.id||ack.seq!==r.seq||get(r.k)?.seq!==r.seq)continue;
        const stored=get(r.k);
        stored.payload=encode(new Uint8Array(bytes));
        delete stored.fields;
        stored.saved=true;localStorage.setItem(r.k,JSON.stringify(stored));
        if(buffer?.id===r.id&&buffer.seq===r.seq)buffer=null;
        note();
      }
    }catch{note('Respaldo local. Reintentando conexión.');}finally{busy=false;}
  }
  function review(){
    dialog=document.createElement('dialog');
    dialog.style.cssText='max-width:min(660px,92vw);max-height:75vh;overflow:auto;padding:18px';
    const d=dialog;
    const button=(parent,text,fn)=>{const b=document.createElement('button');b.textContent=text;b.onclick=fn;parent.append(b);};
    button(d,'Cerrar',()=>d.close());
    for(const r of rows()){
      const p=document.createElement('p'),out=document.createElement('pre');
      out.style.whiteSpace='pre-wrap';out.style.overflowWrap='anywhere';
      p.textContent=r.module+' · '+new Date(r.at).toLocaleString()+' · '+(r.saved?'Servidor':'Local')+' ';
      button(p,'Ver campos',async()=>{
        try{
          let fields=r.fields;
          if(!fields){
            if(!r.k.startsWith(prefix())||!session)return;
            let copy=r;
            if(navigator.onLine){
              try{
                const res=await fetch(path(r),{headers:session.headers(),cache:'no-store',signal:AbortSignal.timeout(4500)});
                const server=await res.json();
                if(res.ok&&server.seq===r.seq)copy=server;
              }catch{/* The encrypted local copy is still available. */}
            }
            const iv=new Uint8Array(12);new DataView(iv.buffer).setBigUint64(4,BigInt(r.seq));
            fields=JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({name:'AES-GCM',iv},await keyFor(r),decode(copy.payload))));
          }
          out.textContent=Object.entries(fields).map(([name,x])=>x.label+' ('+name+'): '+x.value).join('\n');
        }catch{out.textContent='No se pudo abrir el respaldo.';}
      });
      d.append(p,out);
    }
    d.onclose=()=>d.remove();document.body.append(d);d.showModal();
  }
  for(const type of ['input','change'])document.addEventListener(type,edit,true);
  window.addEventListener('offline',capture);
  window.addEventListener('online',sync);
  window.addEventListener('pageshow',sync);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)sync();});
  setInterval(sync,5000);
  window.SOMForms={
    active:()=>!!buffer&&Date.now()-buffer.at<15000,
    capture,
    switchCompany(){buffer=null;recent=new WeakMap();dialog?.remove();note();sync();},
    start(headers,module){session={headers,module};note();sync();},
    end(){session=null;buffer=null;recent=new WeakMap();dialog?.remove();banner?.remove();banner=null;}
  };
})();
