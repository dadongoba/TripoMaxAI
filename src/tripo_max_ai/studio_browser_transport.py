"""Narrow read-only CDP transport using Studio's own authenticated request client.

Run outside Max with websocket-client installed. Does not access auth storage,
read a token, inject headers, copy cookies, or accept caller-provided JS/URLs.
"""
import json
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler
from .studio_channel import StudioUnavailable

ASSET_FILTERS = {"all", "rigged", "smart_mesh", "textured", "untextured"}
READ_ACTIONS = {"session.status", "assets.list", "project.history", "task.get", "asset.export_limits"}

# Executed only on the user-selected official Studio page. All auth stays in $request.
DISPATCH_JS = r"""(async () => {
const command = __COMMAND__;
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
})()"""


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("Invalid paging value")
    return value


def _id(value):
    if not isinstance(value,str) or not value or len(value)>128 or not all(c.isascii() and (c.isalnum() or c in '_-') for c in value):
        raise ValueError("Invalid Studio ID")
    return value


def _payload(action, payload):
    p=dict(payload or {})
    if action=="assets.list":
        if set(p)-{"type","asset_type","offset","size"}: raise ValueError("Unknown asset-list field")
        p={"type":p.get("type","all"),"asset_type":p.get("asset_type","mine"),
           "offset":_integer(p.get("offset",0),0,1000000),"size":_integer(p.get("size",20),1,20)}
        if p['asset_type'] not in {'mine','collected'} or p['type'] not in ASSET_FILTERS: raise ValueError("Unsupported asset filter")
        return p
    if action=="project.history":
        if set(p)!={"project_id"}: raise ValueError("project_id required")
        return {"project_id":_id(p['project_id'])}
    if action=="task.get":
        if set(p)!={"ids"} or not isinstance(p['ids'],list) or not 1<=len(p['ids'])<=20: raise ValueError("1-20 task IDs required")
        return {"ids":[_id(x) for x in p['ids']]}
    if p: raise ValueError("This action takes no parameters")
    return {}


class StudioBrowserTransport:
    """Explicit existing-session connection. Never launches a browser or Max."""
    def __init__(self, port=9223):
        if type(port) is not int or not 1024<=port<=65535: raise ValueError("Invalid local port")
        self.port=port

    def call(self, region, action, payload=None):
        if region!='cn': raise StudioUnavailable("国际 Studio 客户端尚未确认")
        if action not in READ_ACTIONS: raise StudioUnavailable("当前会话适配器只开放已梳理的读取操作")
        p=_payload(action,payload)
        expression=DISPATCH_JS.replace('__COMMAND__',json.dumps({'action':action,'payload':p},ensure_ascii=True))
        return self._evaluate(expression)

    def _evaluate(self, expression, timeout_ms=30000):
        """Internal fixed-code operations only; never exposed as a JSON command."""
        try:
            import websocket
        except ImportError:
            raise StudioUnavailable("外部会话 Python 缺少 websocket-client；不要在 Max 中安装或混用依赖") from None
        try:
            http=build_opener(ProxyHandler({}))
            with http.open('http://127.0.0.1:%d/json/list'%self.port,timeout=5) as response:
                targets=json.load(response)
            pages=[x for x in targets if x.get('type')=='page' and urlsplit(x.get('url','')).hostname=='studio.tripo3d.com']
            if len(pages)!=1: raise StudioUnavailable("需要唯一的国内 Studio 调试页面")
            target=urlsplit(pages[0]['webSocketDebuggerUrl'])
            if target.scheme!='ws' or target.hostname not in {'localhost','127.0.0.1','::1'} or target.port!=self.port:
                raise StudioUnavailable("仅允许连接指定本机 CDP 端口")
            w=websocket.create_connection(pages[0]['webSocketDebuggerUrl'],timeout=timeout_ms/1000+5,suppress_origin=True,http_no_proxy=['localhost','127.0.0.1'])
            try:
                w.send(json.dumps({'id':1,'method':'Runtime.evaluate','params':{'expression':expression,'returnByValue':True,'awaitPromise':True,'timeout':timeout_ms}}))
                while True:
                    msg=json.loads(w.recv())
                    if msg.get('id')==1:break
                result=msg.get('result',{})
                if msg.get('error') or result.get('exceptionDetails'): raise StudioUnavailable("Studio 页面执行环境不可用")
                value=result.get('result',{}).get('value')
                if not isinstance(value,dict): raise StudioUnavailable("Studio 页面未返回有效结果")
                return value
            finally:w.close()
        except StudioUnavailable:raise
        except Exception:raise StudioUnavailable("本机会话执行中断；若正在提交请核对任务，不能自动重试") from None


def create_readonly_studio_channel(port=9223):
    """Explicitly construct the one capability observed in the current CN session.

    Other read routes remain unavailable through the unified channel until sampled.
    Current session readiness is checked at every dispatch, not persisted as login.
    """
    from .studio_channel import StudioCapability, StudioChannel
    return StudioChannel(region="cn",transport=StudioBrowserTransport(port),capabilities=[
        StudioCapability(action="assets.list",region="cn",
            evidence="verification/studio-session-readonly.json",verified=True)])
