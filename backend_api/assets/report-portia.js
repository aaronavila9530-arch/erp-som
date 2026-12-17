(()=>{
  const node=(tag,parent,text)=>{
    const el=document.createElement(tag);
    if(text!==undefined)el.textContent=text;
    parent.append(el);return el;
  };
  function button(parent,text,fn){
    const b=node('button',parent,text);b.type='button';b.onclick=fn;return b;
  }
  function fields(root,selector){
    return [...root.querySelectorAll(selector)].filter(el=>!el.readOnly&&!el.matches(':disabled')).map(el=>({
      el,label:el.dataset.block?el.closest('section').querySelector('h3').textContent+' · '+(Number(el.dataset.index)+1):
        el.closest('label')?.firstChild?.textContent?.trim()||el.name,
      read:()=>el.value,limit:el.maxLength,
      write:value=>{el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));}
    }));
  }
  function mount(bar,api,collect,after=()=>{}){
    if(!bar||bar.querySelector('[data-portia-all]')||(api.sharedId&&!api.portia))return;
    const open=single=>{
      const blocks=collect().map(f=>({...f,source:f.read()||''})).filter(f=>f.source.trim()&&!/^https?:\/\/\S+$/i.test(f.source.trim()));
      const dialog=node('dialog',document.body);
      dialog.style.cssText='width:min(860px,94vw);max-height:88vh;overflow:auto;box-sizing:border-box;border:1px solid #aac3cc;border-radius:6px;color:#142e45;padding:18px;font:14px/1.45 system-ui';
      dialog.innerHTML='<style>dialog .pt-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:8px 0}dialog .pt-row :is(button,select){padding:7px 10px;color:#143854;background:white;border:1px solid #aac3cc;border-radius:4px;cursor:pointer}dialog .pt-row button.pt-main{background:#006b70;color:white}dialog .pt-row button:disabled{opacity:.55;cursor:default}dialog .pt-block{border-top:1px solid #cbdce2;padding:12px 0}dialog .pt-block label{display:flex;align-items:center;gap:8px;font-weight:600}dialog .pt-block input{width:16px;height:16px}dialog .pt-block p{white-space:pre-wrap;overflow-wrap:anywhere;margin:5px 0}dialog .pt-block textarea{width:100%;box-sizing:border-box;min-height:100px;padding:8px;font:inherit;color:inherit;border:1px solid #86a5b5}</style>';
      const top=node('div',dialog);top.className='pt-row';
      node('strong',top,'PORTIA · Textos del informe').style.flex='1';
      button(top,'Cerrar',()=>dialog.close());
      const controls=node('div',dialog);controls.className='pt-row';
      controls.innerHTML='<select aria-label="Acción"><option value="translate">Traducir</option><option value="edit">Mejorar redacción</option></select><select aria-label="Idioma de destino"><option value="EN">A inglés</option><option value="ES">A español</option></select><select aria-label="Estilo"><option value="direct">Versión directa</option><option value="formal">Versión formal</option></select>';
      const [mode,language,style]=controls.querySelectorAll('select');
      const status=node('p',dialog);status.setAttribute('role','status');
      const list=node('div',dialog);
      const actions=node('div',dialog);actions.className='pt-row';
      actions.style.cssText='position:sticky;bottom:0;background:white;padding:8px 0;border-top:1px solid #abc';
      let busy=false;
      const selected=()=>blocks.filter(f=>f.check.checked);
      const versions=new Map();
      const refresh=()=>{
        const choices=selected();
        generate.disabled=busy||!choices.length;
        apply.disabled=busy||!choices.length||choices.some(f=>!f.result||f.lang!==language.value);
        if(!busy)status.textContent=blocks.length?choices.length+' de '+blocks.length+' textos seleccionados.':'No hay textos para procesar. Escriba primero en el informe.';
      };
      for(const f of blocks){
        const row=node('div',list);row.className='pt-block';
        const label=node('label',row);
        f.check=node('input',label);f.check.type='checkbox';f.check.checked=!single||single===f.el;
        f.check.onchange=refresh;node('span',label,f.label);node('p',row,f.source);
        f.area=node('div',row);
      }
      function display(index){
        for(const f of blocks){
          if(f.result)f.current.value=f.result.value;
          f.area.replaceChildren();f.result=null;
          const item=versions.get(index);
          const v=item?.results.get(f);
          if(!v)continue;
          f.current=v;f.lang=item.language;
          node('strong',f.area,item.name);
          f.result=node('textarea',f.area);f.result.value=v.value;f.result.setAttribute('aria-label','Propuesta: '+f.label);
          f.result.rows=Math.min(14,Math.max(3,Math.ceil(v.value.length/85)));
        }
        refresh();
      }
      button(controls,'Todo el informe',()=>{blocks.forEach(f=>f.check.checked=true);refresh();});
      button(controls,'Ninguno',()=>{blocks.forEach(f=>f.check.checked=false);refresh();});
      language.onchange=refresh;
      const history=node('select',actions);history.hidden=true;history.setAttribute('aria-label','Propuestas');
      history.onchange=()=>{language.value=versions.get(history.value).language;display(history.value);};
      const generate=button(actions,'Generar propuesta',async()=>{
        const chosen=selected(),jobs=[],results=new Map();
        for(const f of chosen){
          results.set(f,{value:''});
          for(const part of f.source.match(/[\s\S]{1,7800}(?:\s+|$)|[\s\S]{1,7800}/g)){
            const text=part.trim();
            if(!text){results.get(f).value+=part;continue;}
            let batch=jobs.at(-1);
            if(!batch||batch.length>=60||batch.reduce((n,x)=>n+x.text.length,0)+text.length>8500){batch=[];jobs.push(batch);}
            batch.push({f,text,part});
          }
        }
        busy=true;refresh();
        const toggles=dialog.querySelectorAll('.pt-block input,.pt-row select,.pt-row button:not(:first-child)');
        for(const el of toggles)el.disabled=true;
        top.querySelector('button').disabled=false;
        let error='';
        try{
          for(const [i,batch] of jobs.entries()){
            if(!dialog.open||!bar.isConnected)return;
            status.textContent='PORTIA · Procesando grupo '+(i+1)+' de '+jobs.length+'…';
            const body={mode:mode.value,language:language.value,style:style.value,texts:batch.map(x=>x.text)};
            const res=api.portia?await api.portia(body):await fetch('/informes/certificates/portia-text',{method:'POST',headers:{...api.headers(),'Content-Type':'application/json'},body:JSON.stringify(body)});
            const data=await res.json();
            if(!res.ok||data.texts?.length!==batch.length)throw Error(typeof data.detail==='string'?data.detail:'No se pudo generar una propuesta completa.');
            batch.forEach(({f,part,text},j)=>results.get(f).value+=part.replace(text,()=>data.texts[j]));
          }
          const index=String(versions.size+1),name='V'+index+' · '+style.selectedOptions[0].text+' · '+language.value;
          versions.set(index,{results,language:language.value,name});
          history.add(new Option(name,index));history.hidden=false;history.value=index;display(index);
          generate.textContent='Otra propuesta';
          style.value=style.value==='direct'?'formal':'direct';
        }catch(e){error=e.message;}
        finally{
          busy=false;for(const el of toggles)el.disabled=false;
          refresh();if(error)status.textContent=error;
        }
      });
      const apply=button(actions,'Aplicar selección',()=>{
        const chosen=selected();
        if(!bar.isConnected||chosen.some(f=>f.read()!==f.source||f.el&&!f.el.isConnected)){
          status.textContent='El informe cambió. Cierre PORTIA y vuelva a revisar los textos.';return;
        }
        if(chosen.some(f=>!f.result?.value.trim()||f.limit>0&&f.result.value.length>f.limit)){
          status.textContent='Revise la longitud de las propuestas. No se aplicó ningún cambio.';return;
        }
        for(const f of chosen)f.write(f.result.value);
        after(chosen.length===blocks.length?language.value:null);
        dialog.close();
      });
      apply.className='pt-main';
      dialog.onclose=()=>dialog.remove();dialog.showModal();refresh();
      if(single)blocks.find(f=>f.el===single)?.check.scrollIntoView({block:'nearest'});
    };
    button(bar,'PORTIA · Traducir o mejorar',()=>open()).dataset.portiaAll='1';
    return open;
  }
  function scratch(bar,api){
    if(!bar||bar.querySelector('[data-portia-scratch]'))return;
    button(bar,'PORTIA · Texto libre',()=>{
      const panel=node('dialog',document.body);
      panel.style.cssText='width:min(620px,90vw);border:1px solid #abc;padding:18px';
      node('strong',panel,'PORTIA · Texto libre');
      const input=node('textarea',panel);
      input.placeholder='Escriba o pegue el texto';input.rows=10;
      input.style.cssText='display:block;width:100%;margin:12px 0;box-sizing:border-box';
      const actions=node('div',panel);
      mount(actions,api,()=>[{el:input,label:'Texto libre',read:()=>input.value,write:value=>input.value=value}]);
      button(actions,'Copiar',async()=>{input.select();try{await navigator.clipboard.writeText(input.value);}catch{document.execCommand('copy');}});
      button(actions,'Cerrar',()=>panel.close());
      panel.onclose=()=>panel.remove();panel.showModal();
    }).dataset.portiaScratch='1';
  }
  window.SOMReportPortia={mount,fields,scratch};
})();
