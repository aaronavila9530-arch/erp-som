(async()=>{
  const root=document.querySelector('main'),banner=document.querySelector('#identity');
  const token=location.hash.slice(1);
  let monitor;
  const stop=()=>{window.SOMOffline?.end();clearInterval(monitor);root.replaceChildren();root.hidden=true;banner.textContent='Enlace no disponible. Solicita un enlace nuevo al administrador.';};
  if(!/^[A-Za-z0-9_-]{43}$/.test(token))return stop();
  const request=async(path,options={})=>{
    const response=await fetch('/report-links/guest'+path,{...options,credentials:'omit',redirect:'error',cache:'no-store',
      headers:{'Content-Type':'application/json','X-Report-Token':token}});
    if(response.status===401)stop();
    return response;
  };
  const load=src=>new Promise((resolve,reject)=>{
    const script=document.createElement('script');script.src=src+'?v=portia1';script.onload=resolve;script.onerror=reject;document.head.append(script);
  });
  try{
    const response=await request('');
    if(!response.ok)return stop();
    const {link,boot}=await response.json(),[family,kind]=link.target.split(':');
    const remaining=Date.parse(link.expires_at)-Date.parse(response.headers.get('date')||new Date());
    const deadline=performance.now()+remaining;
    function check(){
      if(performance.now()>=deadline)return stop();
      setTimeout(check,Math.min(60000,deadline-performance.now()));
    }
    check();
    monitor=setInterval(()=>request('/status').catch(()=>{}),30000);
    window.addEventListener('pageshow',e=>{if(e.persisted)request('/status').catch(()=>{});});
    banner.textContent=[link.company,link.recipient,link.label,link.editable?'Edición':'Solo lectura','Vence: '+new Date(link.expires_at).toLocaleString()].join(' · ');
    const prefix='/informes/'+({cert:'certificates',mci:'mci-surveys'}[family]||family);
    const route=prefix+'/'+(family==='cert'?kind+'/':'')+link.rid;
    async function transport(url,options={}){
      const path=url.split('?')[0];
      if(path===prefix+'/bootstrap')return Response.json(boot);
      if(path===route+'/calculate'||path==='/informes/certificates/bunker/calculate')return request('/calculate',options);
      if(path===route&&['GET','PATCH'].includes(options.method||'GET'))return request('/report',options);
      return Response.json({detail:'Acción no disponible en este enlace.'},{status:403});
    }
    const api={transport,sharedId:link.rid,company:link.company,kind,user:'link-'+link.id,headers:()=>({'Content-Type':'application/json'})};
    window.SOMOffline?.start(api.headers,'guest:'+link.company+':'+link.id,transport);
    if(family==='tally'){
      for(const file of ['tabulator.min','papaparse.min','tally'])await load('/som/tally-assets/'+file+'.js');
      async function send(method,path,body){
        if(path==='/tally/bootstrap')return boot;
        const match=path.match(/^\/tally\/projects\/(\d+)\/sheets\/(\d+)$/);
        if(!match||Number(match[1])!==link.rid)throw Error('Acción no permitida.');
        const res=await request('/sheets/'+match[2],{method,body:JSON.stringify(body)});
        const data=await res.json();
        if(!res.ok)throw Error(data.detail||'No se pudo completar la operación.');
        return data;
      }
      await SOMTally.mount(root,{...api,getJSON:path=>send('GET',path),sendJSON:send,postJSON:()=>Promise.reject(Error('Acción no permitida.'))});
      return;
    }
    if(link.editable){
      await load('/som/report-portia.js');
      api.portia=body=>request('/portia-text',{method:'POST',body:JSON.stringify(body)});
    }
    if(family==='draft')await load(prefix+'/assets/draft-calculator.js');
    if(family==='mci'||family==='cert'){
      await load('/informes/certificates/assets/certificates.js');
      window.SOMPortAttachments=window.SOMLogisticsAssist=()=>{};
    }
    if(family==='mci')await load(prefix+'/editor.js');
    else if(family!=='cert')await load(prefix+'/assets/'+family+'.js');
    const editor=window[{draft:'SOMDraft',cert:'SOMCertificates',mci:'SOMMCISurveys',containers:'SOMContainers',logra:'SOMLogra'}[family]];
    await editor.mount(root,api);
  }catch(e){if(!root.hidden)banner.textContent='No se pudo abrir el informe. Verifica la conexión y vuelve a intentarlo.';}
})();
