// Only a real click in the admin dialog can initiate a read.
document.addEventListener('click',async event=>{
  const button=event.target.closest?.('button[data-som-chat]');
  if(!button || !event.isTrusted)return;
  const form=button.closest('dialog[open] form[data-operation]');
  if(!form)return;
  event.preventDefault();
  event.stopImmediatePropagation();
  const status=form.querySelector('[data-chat-status]');
  const first=form.elements.first.value,last=form.elements.last.value,operation=form.dataset.operation;
  if(!first||!last||first>last){status.textContent='Indique el período de la operación.';return;}
  const valid=()=>form.isConnected&&form.dataset.operation===operation&&form.elements.first.value===first&&form.elements.last.value===last;
  button.disabled=true;
  try {
    const info=await chrome.runtime.sendMessage({action:'inspect',query:form.dataset.vessel});
    if(!valid())return;
    if(info.error)throw Error(info.error);
    status.textContent='Coincidencias visibles: '+(info.suggestions.join(', ')||'ninguna')+'. Abra el grupo en WhatsApp y vuelva a consultar.';
    if(!info.group)return;
    if(!confirm('Operación: '+operation+'\nChat abierto: '+info.group+'\n'+first+' al '+last+' (día/mes/año en WhatsApp)\n\n¿Leer los avisos de este grupo para SOM? Se desplazará el historial. Al generar Excel, los avisos se procesarán en el servidor de SOM.'))return;
    status.textContent='Leyendo '+info.group+'. Mantenga abierto el grupo.';
    const result=await chrome.runtime.sendMessage({action:'read',tab:info.tab,group:info.group,first,last});
    if(!valid())return;
    if(result.error)throw Error(result.error);
    button.dispatchEvent(new CustomEvent('som-shift-notices',{bubbles:true,detail:JSON.stringify(result)}));
  } catch(e){status.textContent=e.message;}
  finally {button.disabled=false;}
},true);
