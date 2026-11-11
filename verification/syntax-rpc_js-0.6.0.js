(async()=>{
if(location.hostname!=='studio.tripo3d.com')return {ok:false,error:'wrong_region'};
let app;try{app=window.useNuxtApp?.()}catch{return {ok:false,error:'page_not_ready'}};
if(typeof app?.$request!=='function')return {ok:false,error:'client_unavailable'};
const c={};
try{
const raw=await app.$request(c.path,{method:c.method,body:c.body,retry:false});
if(raw&&typeof raw.code==='number'&&raw.code!==0)return {ok:false,error:'business_error',code:raw.code};
const data=raw&&Object.hasOwn(raw,'data')?raw.data:raw;
const keys=new Set(['project_id','operator_id','operation_id','task_id','status','progress','left_time','cache_hit','accepted','index','variations','model_url']);
const clean=(x,d=0)=>{if(d>4)return null;if(Array.isArray(x))return x.slice(0,20).map(v=>clean(v,d+1));if(x&&typeof x==='object')return Object.fromEntries(Object.entries(x).filter(([k])=>keys.has(k)).map(([k,v])=>[k,clean(v,d+1)]));return ['string','number','boolean'].includes(typeof x)?x:null};
return {ok:true,data:clean(data)};
}catch(e){const status=Number(e?.statusCode??e?.response?.status??0);return {ok:false,error:status===401||status===403?'authentication_or_permission_required':'request_failed',httpStatus:status,code:typeof e?.data?.code==='number'?e.data.code:null,fields:['model_version','prompt','face_limit','quad','texture_alignment','texture_quality','visibility','generate_parts','smart_poly'].filter(k=>String(e?.data?.message||e?.data?.msg||'').includes(k)),uncertain:status===0||status>=500};}
})()