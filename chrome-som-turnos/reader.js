// Read rendered messages only. No account storage, internal APIs or message composer.
const normalize=s=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const clean=s=>s.replace(/[\u200e\u200f\u202a-\u202e]/g,'').replace(/[\u202f\xa0]/g,' ').trim();
const header=()=>document.querySelector('#main header');
const title=()=>clean(header()?.querySelector('span[title][dir], span[dir="auto"][title]')?.title ||
  header()?.querySelector('span[dir="auto"]')?.innerText || '');
const stamp=/^\[(\d{1,2}):(\d{2})(:\d\d)?\s*([ap]\.?\s*m\.?)?,?\s+(\d{1,2})[\/.-](\d{1,2})[\/.-](\d{2,4})\]\s*(.+?):\s*$/i;
function parse(node) {
  const match=clean(node.getAttribute('data-pre-plain-text')).match(stamp);
  if(!match)return null;
  const [,hh,mm,seconds='',amp,d,m,y,name]=match;
  const hour=amp?Number(hh)%12+(/^p/i.test(amp)?12:0):Number(hh);
  const pad=x=>String(x).padStart(2,'0');
  const date=[y.length===2?'20'+y:y,pad(m),pad(d)].join('-');
  if(+m>12||+m<1||+d<1||+d>31||hour>23||+mm>59)return null;
  const text=clean(node.querySelector('span.selectable-text')?.innerText || '');
  const relevant=/entrada|ingreso|salida|salgo|puesto|bodega|turno|filtro|digit|relevo|paro|reinic|descarga|\bb\s*\d|escotilla|tolva|finaliza|entreg[ao]|sin camiones|acaba de llegar/.test(normalize(text));
  return {date,line:relevant?pad(d)+'/'+pad(m)+'/'+date.slice(0,4)+', '+pad(hour)+':'+mm+seconds+' - '+name+': '+text:''};
}
function inspect(query) {
  const tokens=normalize(query).split(/[^a-z0-9]+/).filter(t=>t.length>2);
  const suggestions=[...document.querySelectorAll('#pane-side span[title]')].map(n=>n.title)
    .filter(t=>tokens.some(k=>normalize(t).includes(k)) || /^bodega\s*\d/i.test(t));
  return {group:title(),suggestions:[...new Set(suggestions)].slice(0,10)};
}
let reading=false;
async function collect({group,first,last}) {
  if(reading)throw Error('Ya hay una lectura en curso.');
  if(!group||title()!==group)throw Error('El chat cambió. Vuelva a consultar.');
  const head=header(), main=document.querySelector('#main');
  if(!main || !head)throw Error('Abra el grupo en WhatsApp Web.');
  let pane=main.querySelector('[data-pre-plain-text]')?.parentElement;
  while(pane && pane!==main && !(/auto|scroll/.test(getComputedStyle(pane).overflowY)&&pane.scrollHeight>pane.clientHeight))pane=pane.parentElement;
  if(!pane)throw Error('No se encontraron mensajes de texto. Abra el grupo y espere a que cargue.');
  if(pane===main)pane=null;
  const check=()=>{
    if(!head.isConnected || title()!==group || (pane&&!pane.isConnected))
      throw Error('La conversación cambió durante la lectura. Se descartaron los datos.');
  };
  const wait=()=>new Promise(resolve=>setTimeout(resolve,430));
  const lines=new Set();
  let oldest='',newest='',lastStamp='',stalled=0,unknown=false,bytes=0;
  reading=true;
  try {
    if(pane){pane.scrollTop=pane.scrollHeight;await wait();}
    for(let i=0;i<110;i++){
      check();
      const nodes=[...main.querySelectorAll('[data-pre-plain-text]')];
      for(const node of nodes){
        const entry=parse(node);
        if(!entry){unknown=true;continue;}
        const {date,line}=entry;
        if(!oldest||date<oldest)oldest=date;
        if(date>newest)newest=date;
        if(line&&date>=first&&date<=last&&!lines.has(line)){
          lines.add(line);bytes+=line.length;
          if(bytes>1000000)throw Error('Demasiados mensajes. Reduzca las fechas.');
        }
      }
      if(!pane||(oldest&&oldest<first))break;
      const marker=nodes[0]?.getAttribute('data-pre-plain-text')+':'+pane.scrollTop;
      stalled=marker===lastStamp?stalled+1:0;
      if(stalled>=5)break;
      lastStamp=marker;
      pane.scrollTop=Math.max(0,pane.scrollTop-pane.clientHeight*0.72);
      await wait();
    }
    check();
    if(!oldest)throw Error('No se reconocieron las fechas. Se requiere WhatsApp Web en formato día/mes/año.');
    if(!lines.size)throw Error('No hay avisos reconocibles en el intervalo cargado. Revise las fechas.');
    return {group,oldest,newest,count:lines.size,text:[...lines].join('\n'),partial:unknown||oldest>=first||newest<last};
  } finally {reading=false;}
}
chrome.runtime.onMessage.addListener((req,sender,reply)=>{
  if(sender.id!==chrome.runtime.id)return;
  if(req.action==='inspect'){reply(inspect(req.query));return;}
  if(req.action!=='read')return;
  collect(req).then(reply,e=>reply({error:e.message}));
  return true;
});
