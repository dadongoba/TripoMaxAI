"""Narrow read-only CDP transport using Studio's own authenticated request client.

Run outside Max with websocket-client installed. Does not access auth storage,
read a token, inject headers, copy cookies, or accept caller-provided JS/URLs.
"""
import json
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler
from .studio_channel import StudioUnavailable
from .login_scripts import (LOGIN_PROBE_JS, LOGIN_ACTIONS, LOGIN_OPEN_JS,
                            argument_for, declaration_for)
from . import login_scripts_intl

ASSET_FILTERS = {"all", "rigged", "smart_mesh", "textured", "untextured"}
READ_ACTIONS = {"session.status", "assets.list", "project.history", "task.get", "asset.export_limits",
                "prompt.enhance"}

# Fixed, parameter-free UI script for the official DCC Bridge toggle.
# It only clicks the site's own "3ds Max" switch; the site creates its own
# WebSocket to 127.0.0.1:60630 and renders the popup. No $request, no URL,
# no credentials and no caller-provided JavaScript ever reach the page.
BRIDGE_CONNECT_JS = r"""(async () => {
  const host = __HOST__, recreate = __RECREATE__, dryRun = __DRY__;
  if (location.hostname !== host) return {ok:false,error:'wrong_region'};
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const norm = s => String(s || '').replace(/\s+/g, '');
  const trigger = [].slice.call(document.querySelectorAll('button'))
    .find(b => norm(b.innerText).indexOf('发送至3D软件') >= 0);
  if (!trigger) return {ok:false,error:'trigger_not_found'};
  const findContent = () => document.querySelector('[id^="reka-popover-content"][data-state="open"]')
    || document.querySelector('[id^="reka-popover-content"]');
  let content = trigger.getAttribute('aria-expanded') === 'true' ? findContent() : null;
  if (!content && dryRun) content = findContent();
  if (!content && !dryRun) { trigger.click(); await wait(350); content = findContent(); }
  if (!content) return {ok:false,error:'popover_not_ready'};
  const row = [].slice.call(content.querySelectorAll('div')).find(d => {
    const label = [].slice.call(d.children)
      .find(c => c.tagName === 'P' && (c.innerText || '').trim() === '3ds Max');
    return label && d.querySelector('button[role="switch"]');
  });
  if (!row) return {ok:false,error:'dcc_row_not_found'};
  const sw = row.querySelector('button[role="switch"]');
  const isOn = () => sw.getAttribute('aria-checked') === 'true';
  const before = isOn();
  if (dryRun) return {ok:true,data:{state:'dry_run',checked:before,
    trigger:trigger.id || '',content:content.id || '',recreate:!!recreate}};
  if (before && !recreate) return {ok:true,data:{state:'already_on',checked:true}};
  if (before) { sw.click(); await wait(300); if (isOn()) return {ok:false,error:'switch_off_failed'}; }
  sw.click(); await wait(300);
  return {ok:true,data:{state:before ? 'recreated' : 'switched_on',checked:isOn()}};
})()"""

# Fixed read-only script: which model is currently open in the official Studio
# workspace. No $request/API call, no credentials, no popup and no clicking.
CURRENT_ASSET_JS = r"""(async () => {
  const host = __HOST__, region = __REGION__;
  if (location.hostname !== host) return {ok:false,error:'wrong_region'};
  const m = location.pathname.match(/^\/(?:[a-z]{2}\/)?workspace\/([A-Za-z0-9_-]+)\/([A-Za-z0-9_-]{1,128})/);
  if (!m) return {ok:false,error:'not_a_project_page',path:location.pathname.slice(0,120)};
  return {ok:true,data:{project_id:m[2],module:m[1],region:region,
    title:String(document.title||'').slice(0,120),href:location.href.slice(0,180)}};
})()"""

# 国际站与国内站使用同一套 Nuxt / $request / /v2/studio/* 客户端接口面，
# 证据见 verification/studio-intl-readonly-0.6.2.json（公开前端静态比对）。
# 业务主机不同：cn=api-cn.tripo3d.com，ov=api.tripo3d.ai，但由页面自身决定，
# 本模块只负责在正确的官网页面里调用它自己的请求客户端。
STUDIO_HOSTS = {"cn": "studio.tripo3d.com", "ov": "studio.tripo3d.ai"}

# Executed only on the user-selected official Studio page. All auth stays in $request.
DISPATCH_JS = r"""(async () => {
const command = __COMMAND__;
if (location.hostname !== __HOST__) return {ok:false,error:'wrong_region'};
let app;
try { app = window.useNuxtApp?.(); } catch { return {ok:false,error:'page_not_ready'}; }
if (typeof app?.$request !== 'function') return {ok:false,error:'client_unavailable'};
if (command.action === 'session.status') return {ok:true,data:{clientAvailable:true,region:__REGION__,authentication:'not_probed'}};
const p = command.payload;
const specs = {
 'assets.list': ['/v2/studio/assets/v2',{method:'GET',query:p}],
 'project.history': ['/v2/studio/project/history/'+encodeURIComponent(p.project_id),{method:'GET'}],
 'task.get': ['/v2/studio/progress',{method:'POST',body:{ids:p.ids}}],
 'asset.export_limits': ['/v2/studio/marketing/export-limit',{method:'GET'}],
 // 官方免费 GET：在页面自身的 $request 会话里调用，不带任何凭据出页面。
 'prompt.enhance': ['/v2/studio/task/prompt/crazy',{method:'GET',query:{prompt:p.prompt}}]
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
 if (command.action === 'prompt.enhance') {
  // 官方返回字段未经采样（真机目前返回 400/2005），这里宽松归一化：
  // 字符串本体或常见的几个文本字段都认，认不出就明确报错而不是塞空串给前端。
  const str = v => typeof v === 'string' ? v.trim() : '';
  let enhanced = str(data);
  if (!enhanced && data && typeof data === 'object') {
   for (const k of ['prompt','crazy_prompt','enhanced_prompt','result','text','content','data']) {
    enhanced = str(data[k]); if (enhanced) break;
   }
  }
  if (!enhanced) return {ok:false,error:'response_schema_changed'};
  return {ok:true,data:{prompt:enhanced.slice(0,1024)}};
 }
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
    if action=="prompt.enhance":
        if set(p)!={'prompt'}: raise ValueError("prompt required")
        v=p['prompt']
        if not isinstance(v,str) or not v.strip() or len(v.strip())>1024:
            raise ValueError("Invalid prompt")
        return {"prompt":v.strip()}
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
        if region not in STUDIO_HOSTS: raise StudioUnavailable("未知的 Studio 区域")
        if action not in READ_ACTIONS: raise StudioUnavailable("当前会话适配器只开放已梳理的读取操作")
        p=_payload(action,payload)
        expression=(DISPATCH_JS
            .replace('__COMMAND__',json.dumps({'action':action,'payload':p},ensure_ascii=True))
            .replace('__HOST__',json.dumps(STUDIO_HOSTS[region],ensure_ascii=True))
            .replace('__REGION__',json.dumps(region,ensure_ascii=True)))
        return self._evaluate(expression,host=STUDIO_HOSTS[region])

    def bridge_popup_present(self):
        """True while the official Bridge console popup target still exists."""
        try:
            http=build_opener(ProxyHandler({}))
            with http.open('http://127.0.0.1:%d/json/list'%self.port,timeout=5) as response:
                pages=json.load(response)
            return any(p.get('type')=='page' and p.get('url')=='about:blank' for p in pages)
        except Exception:
            return False

    def connect_bridge(self):
        """Open the official 3ds Max Bridge console through the site's own switch.

        Never constructs a second WebSocket client: the upstream server keeps
        exactly one, so duplicating it would evict the user's live session.
        """
        recreate=not self.bridge_popup_present()
        expression=(BRIDGE_CONNECT_JS
            .replace('__HOST__',json.dumps(STUDIO_HOSTS['cn'],ensure_ascii=True))
            .replace('__RECREATE__',json.dumps(bool(recreate)))
            .replace('__DRY__',json.dumps(False)))
        return self._evaluate(expression,host=STUDIO_HOSTS['cn'])

    def current_asset(self, region='cn'):
        """Read the model id currently open in the official Studio workspace.

        Fixed read-only script: no $request/API call, no credentials, no popup
        interaction and no paid action. Only pre-fills the export target.
        """
        host=STUDIO_HOSTS.get(region)
        if not host:raise StudioUnavailable('未知的 Studio 区域')
        expression=(CURRENT_ASSET_JS
            .replace('__HOST__',json.dumps(host,ensure_ascii=True))
            .replace('__REGION__',json.dumps(region,ensure_ascii=True)))
        reply=self._evaluate(expression,host=host)
        pid=(reply.get('data') or {}).get('project_id')
        if reply.get('ok'):
            try:_id(pid)
            except ValueError:return {'ok':False,'error':'invalid_project_id'}
        return reply

    def login_probe(self, region='cn'):
        """Read-only structure check of the official login modal."""
        host = STUDIO_HOSTS.get(region)
        if not host:
            raise StudioUnavailable("未知的 Studio 区域")
        if region == 'cn':
            return self._evaluate(LOGIN_PROBE_JS, host=host)
        return self._evaluate(login_scripts_intl.LOGIN_PROBE_JS, host=host)

    def login_action(self, action, payload, region='cn'):
        """Run one fixed login script; values travel as CDP arguments."""
        host = STUDIO_HOSTS.get(region)
        if not host:
            raise StudioUnavailable("未知的 Studio 区域")
        if region == 'cn':
            if action not in LOGIN_ACTIONS or action == 'session.login_password':
                raise StudioUnavailable("国内站未提供密码登录入口")
            if action == 'session.login_open':
                # 无参数：只是点开官网自己的「注册/登录」按钮，等表单真的出现。
                return self._evaluate(LOGIN_OPEN_JS, host=host)
            return self._call_with_arguments(declaration_for(action),
                                             argument_for(action, payload), host)
        if action not in login_scripts_intl.LOGIN_ACTIONS:
            raise StudioUnavailable("国际站不支持该登录动作")
        return self._call_with_arguments(
            login_scripts_intl.declaration_for(action),
            login_scripts_intl.argument_for(action, payload), host)

    @staticmethod
    def _ensure_active(w, budget=3.0):
        """解冻标签页，并确认页面的异步任务真的在跑。

        **为什么必须做**：隐藏窗口（插件自己的后台 Edge）里的 Chromium 会把标签页
        冻结（Page Lifecycle frozen）。冻结后同步 ``Runtime.evaluate`` 仍能返回，
        于是所有健康检查都显示"页面正常"；但 ``setTimeout`` / ``fetch`` 的 Promise
        永远不 settle —— assets.list、发码、导出全部挂死到 socket 超时，界面表现为
        「Studio 页面未就绪」这类假阴性。

        ``Page.setWebLifecycleState('active')`` 不需要显示窗口，毫秒级。先解冻再用
        一个 0ms 定时器探针验证：探针不通就快速失败（约 3s），不要干等 35s。
        """
        probe = "(async()=>{await new Promise(r=>setTimeout(r,0));return true})()"
        for attempt in (1, 2):
            try:
                w.send(json.dumps({'id': 0, 'method': 'Page.setWebLifecycleState',
                                   'params': {'state': 'active'}}))
            except Exception:
                pass
            try:
                w.settimeout(budget)
                w.send(json.dumps({'id': -1, 'method': 'Runtime.evaluate',
                                   'params': {'expression': probe, 'returnByValue': True,
                                              'awaitPromise': True, 'timeout': int(budget * 1000)}}))
                while True:
                    msg = json.loads(w.recv())
                    if msg.get('id') == -1:
                        return True
            except Exception:
                if attempt == 2:
                    raise StudioUnavailable(
                        "Studio 页面处于冻结状态（后台标签页被浏览器挂起），已尝试唤醒仍无响应"
                    ) from None
        return False

    def _call_with_arguments(self, declaration, value, host, timeout_ms=30000):
        """Runtime.callFunctionOn with arguments: no value enters JS source."""
        values = list(value) if isinstance(value, (list, tuple)) else [value]
        try:
            import websocket
        except ImportError:
            raise StudioUnavailable("外部会话 Python 缺少 websocket-client；不要在 Max 中安装或混用依赖") from None
        try:
            http = build_opener(ProxyHandler({}))
            with http.open('http://127.0.0.1:%d/json/list' % self.port, timeout=5) as response:
                targets = json.load(response)
            pages = [x for x in targets if x.get('type') == 'page'
                     and urlsplit(x.get('url', '')).hostname == host]
            if len(pages) != 1:
                raise StudioUnavailable("需要唯一的 %s 调试页面" % host)
            target = urlsplit(pages[0]['webSocketDebuggerUrl'])
            if target.scheme != 'ws' or target.hostname not in {'localhost', '127.0.0.1', '::1'} or target.port != self.port:
                raise StudioUnavailable("仅允许连接指定本机 CDP 端口")
            w = websocket.create_connection(pages[0]['webSocketDebuggerUrl'],
                timeout=timeout_ms / 1000 + 5, suppress_origin=True,
                http_no_proxy=['localhost', '127.0.0.1'])
            try:
                self._ensure_active(w)
                w.settimeout(timeout_ms / 1000 + 5)
                def call(identifier, method, params):
                    w.send(json.dumps({'id': identifier, 'method': method, 'params': params}))
                    while True:
                        msg = json.loads(w.recv())
                        if msg.get('id') == identifier:
                            return msg
                handle = call(1, 'Runtime.evaluate',
                              {'expression': 'globalThis', 'returnByValue': False})
                object_id = (handle.get('result', {}).get('result', {}) or {}).get('objectId')
                if handle.get('error') or not object_id:
                    raise StudioUnavailable("Studio 页面执行环境不可用")
                reply = call(2, 'Runtime.callFunctionOn', {
                    'objectId': object_id, 'functionDeclaration': declaration,
                    'arguments': [{'value': v} for v in values], 'returnByValue': True,
                    'awaitPromise': True})
                result = reply.get('result', {})
                if reply.get('error') or result.get('exceptionDetails'):
                    raise StudioUnavailable("Studio 页面执行环境不可用")
                value_obj = result.get('result', {}).get('value')
                if not isinstance(value_obj, dict):
                    raise StudioUnavailable("Studio 页面未返回有效结果")
                return value_obj
            finally:
                w.close()
        except StudioUnavailable:
            raise
        except Exception:
            raise StudioUnavailable("本机会话执行中断；没有重试任何登录动作") from None

    def _evaluate(self, expression, timeout_ms=30000, host='studio.tripo3d.com'):
        """Internal fixed-code operations only; never exposed as a JSON command."""
        try:
            import websocket
        except ImportError:
            raise StudioUnavailable("外部会话 Python 缺少 websocket-client；不要在 Max 中安装或混用依赖") from None
        try:
            http=build_opener(ProxyHandler({}))
            with http.open('http://127.0.0.1:%d/json/list'%self.port,timeout=5) as response:
                targets=json.load(response)
            pages=[x for x in targets if x.get('type')=='page' and urlsplit(x.get('url','')).hostname==host]
            if len(pages)!=1: raise StudioUnavailable("需要唯一的 %s 调试页面" % host)
            target=urlsplit(pages[0]['webSocketDebuggerUrl'])
            if target.scheme!='ws' or target.hostname not in {'localhost','127.0.0.1','::1'} or target.port!=self.port:
                raise StudioUnavailable("仅允许连接指定本机 CDP 端口")
            w=websocket.create_connection(pages[0]['webSocketDebuggerUrl'],timeout=timeout_ms/1000+5,suppress_origin=True,http_no_proxy=['localhost','127.0.0.1'])
            try:
                self._ensure_active(w)
                w.settimeout(timeout_ms/1000+5)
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


def create_readonly_studio_channel(port=9223,region="cn"):
    """Read-only channel. CN has a sampled runtime session; OV has static
    frontend evidence only, so its capability stays verified=False.
    """
    if region not in STUDIO_HOSTS: raise ValueError("未知的 Studio 区域")
    from .studio_channel import StudioCapability, StudioChannel
    if region=="cn":
        capability=StudioCapability(action="assets.list",region="cn",
            evidence="verification/studio-session-readonly.json",verified=True)
    else:
        capability=StudioCapability(action="assets.list",region="ov",
            evidence="verification/studio-intl-readonly-0.6.2.json",verified=False)
    return StudioChannel(region=region,transport=StudioBrowserTransport(port),capabilities=[capability])
