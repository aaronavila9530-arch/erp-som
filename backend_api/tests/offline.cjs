const assert=require('node:assert/strict');
const events={},data={},requests=[];
let tick,available=false,status=200,company='MCI',value='a',apply=0;
const element=()=>({dataset:{},isConnected:true,append(){},remove(){},setAttribute(){},style:{},addEventListener(){}});
global.document={body:element(),createElement:element,addEventListener(){}};
global.localStorage=Object.assign(Object.create({
  getItem:k=>data[k]??null,setItem(k,v){this[k]=data[k]=v;},removeItem(k){delete this[k];delete data[k];}
}));
Object.defineProperty(global,'navigator',{value:{onLine:true}});
global.crypto=require('node:crypto').webcrypto;
global.setInterval=(fn,ms)=>{assert.equal(ms,5000);tick=fn;};
global.window={addEventListener:(k,f)=>events[k]=f,fetch:async(path,opts)=>{
  if(!available)throw Error('offline');
  if(path==='/som/web-version')return Response.json({asset_version:'test'});
  requests.push(JSON.parse(opts.body));
  return Response.json({revision:'v2'},{status});
}};
require('../assets/offline.js');
const api=window.SOMOffline,headers=()=>({'X-User':'test','X-Company-Code':company});
function bind(path,submit=false){
  let dirty=true;
  api.bind(element(),path,()=>({revision:'v1',value,submit}),()=>dirty,()=>{dirty=false;apply++;},()=>false);
}
(async()=>{
  api.start(headers);
  bind('/informes/draft/1');
  await tick();
  value='b';api.changed();
  assert.equal(Object.keys(data).length,1);
  api.end();available=true;company='MSL';await api.start(headers);
  await tick();assert.equal(requests.length,0);
  company='MCI';await tick();await tick();
  assert.deepEqual(requests,[{revision:'v1',value:'b',submit:false}]);
  assert.equal(Object.keys(data).length,0);
  events.offline();bind('/informes/containers/2',true);api.changed();
  assert.equal(Object.keys(data).length,0);
  bind('/informes/containers/2');api.changed();await tick();
  assert.equal(apply,1);
  events.offline();bind('/informes/mci-surveys/3');api.changed();
  status=409;await tick();await tick();
  assert.equal(requests.length,3);
  assert.ok(JSON.parse(Object.values(data)[0]).blocked);
  assert.equal(apply,1);
  console.log('offline tests passed');
})();
