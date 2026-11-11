(async () => {
const command = {};
if (location.hostname !== 'studio.tripo3d.com') return {ok:false,error:'wrong_region'};
let app;
try { app = window.useNuxtApp?.(); } catch { return {ok:false,error:'page_not_ready'}; }
if (typeof app?.$request !== 'function') return {ok:false,error:'client_unavailable'};
if (command.action === 'session.status') return {ok:true,data:{clientAvailable:true,region:'cn',authentication:'not_probed'}};
const p = command.payload;
const specs = {
 'assets.list': ['/v2/studio/assets/v2',{method:'GET',query:p}],
 'project.history': ['/v2/studio/project/history/'+encodeURIComponent(p.project_id),{method:'GET'}],
 'task.get': ['/v2/studio/progress',{method:'POST',body:{ids:p.ids}}],
 'asset.export_limits': ['/v2/studio/marketing/export-limit',{method:'GET'}]
};
const spec = specs[command.action];
if (!spec) return {ok:false,error:'action_not_allowed'};
try {
 const raw = await app.$request(spec[0],{...spec[1],retry:false});
 if (raw && typeof raw.code === 'number' && raw.code !== 0) return {ok:false,error:'business_error',code:raw.code};
 const data = raw && Object.hasOwn(raw,'data') ? raw.data : raw;
 const text = v => typeof v === 'string' ? v : '';
 const number = v => typeof v === 'number' && Number.isFinite(v) ? v : null;
 const flag = v => typeof v === 'boolean' ? v : null;
 const op = x => ({operator_id:text(x?.operator_id),status:text(x?.status),type:text(x?.type),model_version:text(x?.model_version)});
 if (command.action === 'assets.list') {
  if (!data || !Array.isArray(data.projects)) return {ok:false,error:'response_schema_changed'};
  return {ok:true,data:{total:number(data.total),max_assets:number(data.max_assets),projects:data.projects.map(x=>({
   project_id:text(x.id),name:text(x.project_name),is_owner:flag(x.is_owner),operator:op(x.operator),rig_type:text(x.operator?.rigging?.type),
   flags:{rigged:flag(x.operator?.is_rigged),segmented:flag(x.operator?.is_segmented),textured:flag(x.operator?.is_textured),smart_mesh:flag(x.operator?.is_nexus_mesh)}
  }))}};
 }
 if (command.action === 'task.get') {
  if (!Array.isArray(data)) return {ok:false,error:'response_schema_changed'};
  return {ok:true,data:{tasks:data.map(x=>({...op(x),id:text(x.id),progress:number(x.progress),left_time:number(x.left_time)}))}};
 }
 if (command.action === 'asset.export_limits') {
  const x=data?.export_limit;
  if (!x) return {ok:false,error:'response_schema_changed'};
  return {ok:true,data:{total_count:number(x.total_count),used_count:number(x.used_count),is_valid:flag(x.is_valid)}};
 }
 // Project-history response shape has not been sampled: return structure only.
 function structure(x,depth=0) {
  if(depth>=5)return 'nested';
  if(Array.isArray(x))return {type:'array',item:x.length?structure(x[0],depth+1):null};
  if(x&&typeof x==='object')return Object.fromEntries(Object.entries(x).slice(0,80).map(([k,v])=>[/^[a-zA-Z_][a-zA-Z0-9_.-]{0,63}$/.test(k)?k:'{key}',structure(v,depth+1)]));
  return x===null?'null':typeof x;
 }
 return {ok:true,data:{structureOnly:true,shape:structure(data)}};
} catch(e) {
 const status = Number(e?.statusCode ?? e?.response?.status ?? 0);
 return {ok:false,error:status===401||status===403?'authentication_or_permission_required':'request_failed',httpStatus:Number.isFinite(status)?status:0,businessCode:typeof e?.data?.code==='number'?e.data.code:null,serverFieldMentions:['asset_type','offset','size','type','token','authorization','device','query','parameter','required','invalid','missing'].filter(x=>String(e?.data?.message||e?.data?.msg||'').toLowerCase().includes(x)),errorClass:['TypeError','ReferenceError','FetchError','Error'].includes(e?.name)?e.name:'other',diagnosticFlags:['Cannot read','Failed to fetch','instance unavailable','context','CORS','fetch failed','Failed to execute'].filter(x=>String(e?.message||'').includes(x))};
}
})()