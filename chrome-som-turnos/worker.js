chrome.runtime.onMessage.addListener((request, sender, reply) => {
  if (!sender.tab || sender.frameId !== 0 ||
      sender.origin !== 'https://api-som-fastapi-production-e66d.up.railway.app' ||
      !['inspect','read'].includes(request.action)) return;
  (async () => {
    const tabs = await chrome.tabs.query({url:'https://web.whatsapp.com/*',windowId:sender.tab.windowId});
    if (tabs.length !== 1) throw Error('Deje una sola pestaña de WhatsApp Web en esta misma ventana de Chrome.');
    if (request.action === 'read' && tabs[0].id !== request.tab)
      throw Error('Cambió la pestaña de WhatsApp. Consulte otra vez.');
    const data = await chrome.tabs.sendMessage(tabs[0].id,request,{frameId:0});
    reply({...data,tab:tabs[0].id});
  })().catch(e=>reply({error:e.message.includes('Receiving end')?'Recargue WhatsApp Web y SOM.':e.message}));
  return true;
});
