"""External Studio session process. Business JSON only; no arbitrary JS/URL input."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler
from urllib.error import URLError

# Works both from the local project and from the installed user-scripts package.
if __package__ in {None,""}:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tripo_max_ai.studio_browser_transport import StudioBrowserTransport, STUDIO_HOSTS
from tripo_max_ai.studio_channel import StudioUnavailable
from tripo_max_ai.login_scripts import LOGIN_ACTIONS
from tripo_max_ai.login_regions import automatic


WORKSPACE_MODULES = frozenset({'generate','segmentation','fill-parts','retopology',
    'texture','texture-edit','texture-upscale','texture-pbr','rigging'})


def workspace_path(payload):
    if not isinstance(payload,dict) or set(payload)-{'module','project_id','reveal'}:
        raise ValueError('Invalid workspace payload')
    if 'reveal' in payload and type(payload['reveal']) is not bool:
        raise ValueError('Invalid reveal flag')
    module=payload.get('module','generate')
    if module not in WORKSPACE_MODULES:raise ValueError('Unknown workspace module')
    project_id=payload.get('project_id') or ''
    if project_id and (not isinstance(project_id,str) or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',project_id)):
        raise ValueError('Invalid project ID')
    return '/workspace/'+module+('/'+project_id if project_id else '')


def focus_workspace(page,port,path=None,region='cn',bring_to_front=True):
    import websocket
    target=urlsplit(page['webSocketDebuggerUrl'])
    if target.scheme!='ws' or target.hostname not in {'127.0.0.1','localhost','::1'} or target.port!=port:
        return {'ok':False,'error':'cdp_unavailable'}
    ws=websocket.create_connection(page['webSocketDebuggerUrl'],timeout=35,suppress_origin=True,http_no_proxy=['127.0.0.1','localhost'])
    def call(identifier,method,params=None):
        ws.send(json.dumps({'id':identifier,'method':method,'params':params or {}}))
        while True:
            msg=json.loads(ws.recv())
            if msg.get('id')==identifier:return msg
    try:
        if path:
            # Use the site's router so its own navigation guards remain in effect.
            expression="(async()=>{if(location.hostname!=="+json.dumps(STUDIO_HOSTS[region])+")return false;try{const app=window.useNuxtApp?.();if(typeof app?.$router?.push!=='function')return false;await app.$router.push("+json.dumps(path)+");return location.pathname==="+json.dumps(path)+";}catch{return false}})()"
            reply=call(1,'Runtime.evaluate',{'expression':expression,'returnByValue':True,'awaitPromise':True,'timeout':30000})
            if reply.get('error') or reply.get('result',{}).get('result',{}).get('value') is not True:
                return {'ok':False,'error':'workspace_navigation_failed'}
        if bring_to_front:
            reply=call(2,'Page.bringToFront')
            if reply.get('error'):return {'ok':False,'error':'workspace_focus_failed'}
        return {'ok':True,'data':{'browserState':'workspace_opened' if path else 'already_open',
            'workspacePath':path,'broughtToFront':bool(bring_to_front)}}
    finally:ws.close()


def make_focus(reveal):
    """Keep the legacy focus(page,port,path,region) signature for bootstrap."""
    def focus(page,port,path=None,region='cn'):
        return focus_workspace(page,port,path,region,bring_to_front=reveal)
    return focus


def open_studio_browser(port,path=None,region='cn',context=None,reveal=True):
    from tripo_max_ai.studio_session_bootstrap import open_studio_session
    ctx=context if isinstance(context,dict) else {}
    return open_studio_session(port,path,make_focus(reveal),region,
        data_root=ctx.get('data_root'),background=bool(ctx.get('background')),
        reveal=bool(reveal),keep_on_exit=bool(ctx.get('keep_on_exit')))


def dispatch(transport, command, workflow=None, context=None):
    if not isinstance(command,dict) or set(command)-{'id','action','region','payload'}:
        raise ValueError('Invalid command')
    action=command.get('action')
    region=command.get('region','cn')
    if region not in STUDIO_HOSTS:raise ValueError('Unsupported region')
    if action.startswith('text.'):
        if region!='cn' or workflow is None:raise ValueError('国内 Studio 文生流程不可用')
        payload=command.get('payload') or {}
        if not isinstance(payload,dict):raise ValueError('任务参数无效')
        if action=='text.submit':return workflow.submit(payload)
        if action=='text.jobs':
            if payload:raise ValueError('任务列表无需参数')
            return workflow.list()
        if action in {'text.query','text.export','text.download'}:
            if set(payload)!={'job_id'}:raise ValueError('需要本地任务 ID')
            return getattr(workflow,{'text.query':'query','text.export':'export','text.download':'download'}[action])(payload['job_id'])
        if action=='text.recover':return workflow.recover(payload)
        raise ValueError('不支持的任务操作')
    if action.startswith('asset.'):
        if region!='cn' or workflow is None:raise ValueError('国内 Studio 资产流程不可用')
        payload=command.get('payload') or {}
        if not isinstance(payload,dict):raise ValueError('资产参数无效')
        if action=='asset.export':
            if set(payload)!={'project_id'}:raise ValueError('需要项目 ID')
            return workflow.export_asset(payload['project_id'])
        if action in {'asset.query','asset.download'}:
            if set(payload)!={'job_id'}:raise ValueError('需要本地任务 ID')
            return (workflow.query if action=='asset.query' else workflow.download)(payload['job_id'])
        raise ValueError('不支持的资产操作')
    ctx=context if isinstance(context,dict) else {}
    if action in LOGIN_ACTIONS:
        if region not in STUDIO_HOSTS:raise ValueError('未知的 Studio 区域')
        if not automatic(region,action):raise ValueError('该区域未提供此登录方式')
        payload=command.get('payload') or {}
        if not isinstance(payload,dict):raise ValueError('登录参数无效')
        if action in ('session.login_probe','session.login_open'):
            if payload:raise ValueError('该登录动作无需参数')
            if action=='session.login_probe':return transport.login_probe(region)
            return transport.login_action(action,{},region)
        return transport.login_action(action,payload,region)
    if action=='session.current_asset':
        if command.get('payload') not in (None,{}):raise ValueError('读取当前模型无需参数')
        return transport.current_asset(region)
    if action=='session.bridge_connect':
        if command.get('payload') not in (None,{}):raise ValueError('Bridge 连接无需参数')
        if region!='cn':raise ValueError('国际 Studio 暂不开放 Bridge 连接')
        result=transport.connect_bridge()
        # The official DCC popup is a new top-level window; hide it, never close it.
        if result.get('ok') and ctx.get('background') and ctx.get('data_root') is not None:
            from tripo_max_ai import studio_session_bootstrap as startup
            startup.hide_session_popups(ctx['data_root'])
        return result
    if action=='session.diagnose':
        if command.get('payload') not in (None,{}):raise ValueError('诊断参数无效')
        from tripo_max_ai.studio_session_bootstrap import diagnose
        return diagnose(transport.port,region)
    if action=='session.background_status':
        if command.get('payload') not in (None,{}):raise ValueError('状态查询无需参数')
        from tripo_max_ai import studio_session_bootstrap as startup
        return startup.session_snapshot(ctx.get('data_root'),region)
    if action=='session.reveal':
        if command.get('payload') not in (None,{}):raise ValueError('显示窗口无需参数')
        from tripo_max_ai import studio_session_bootstrap as startup
        return startup.reveal_session(ctx.get('data_root'))
    if action=='session.background':
        if command.get('payload') not in (None,{}):raise ValueError('收回后台无需参数')
        from tripo_max_ai import studio_session_bootstrap as startup
        return startup.background_session(ctx.get('data_root'))
    if action=='session.close_browser':
        if command.get('payload') not in (None,{}):raise ValueError('退出后台会话无需参数')
        from tripo_max_ai import studio_session_bootstrap as startup
        return startup.close_studio_session(ctx.get('data_root'))
    if action in {'session.open','session.login','session.attach'}:
        payload=command.get('payload') or {}
        if set(payload)-{'reveal'}:raise ValueError('Unsupported browser command')
        if 'reveal' in payload and type(payload['reveal']) is not bool:raise ValueError('Invalid reveal flag')
        reveal=payload.get('reveal',action!='session.attach')
        return open_studio_browser(transport.port,None,region,ctx,reveal)
    if action=='session.workspace':
        payload=dict(command.get('payload') or {})
        reveal=payload.pop('reveal',True)
        if type(reveal) is not bool:raise ValueError('Invalid reveal flag')
        return open_studio_browser(transport.port,workspace_path(payload),region,ctx,reveal)
    return transport.call(region,action,command.get('payload'))


def _emit(payload):
    """Single-write stdout line, safe for the watchdog thread and main loop."""
    sys.stdout.write(json.dumps(payload,ensure_ascii=True)+'\n')
    sys.stdout.flush()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=9223)
    parser.add_argument('--inspect-assets',action='store_true')
    parser.add_argument('--data-root',type=Path)
    parser.add_argument('--region',choices=('cn','ov'),default='cn')
    parser.add_argument('--background-mode',action='store_true')
    parser.add_argument('--keep-browser',action='store_true')
    parser.add_argument('--oneshot',action='store_true',
        help='Read one JSON command from stdin, dispatch it, print one JSON line, exit.')
    args=parser.parse_args()
    transport=StudioBrowserTransport(args.port)
    if args.oneshot:
        # Single-shot bridge for callers that live where `websocket-client` cannot be
        # installed (notably 3ds Max's embedded Python). Same dispatch table as the
        # long-lived worker, so the two cannot drift apart.
        # workflow 是 asset.export / asset.download 的必需品（任务记录落在 data_root），
        # 缺它 dispatch 会统一判「流程不可用」——不是权限问题，是漏了构造。
        from tripo_max_ai.studio_text_workflow import StudioTextWorkflow
        data_root=args.data_root or Path(tempfile.gettempdir())/'TripoMaxAI-session-data'
        workflow=StudioTextWorkflow(transport,data_root)
        line=sys.stdin.buffer.readline(32769)
        command_id=None
        try:
            if len(line)>32768:raise ValueError('Command too large')
            command=json.loads(line)
            if isinstance(command,dict) and type(command.get('id')) is int:command_id=command['id']
            result=dispatch(transport,command,workflow,{'data_root':data_root,'region':args.region})
        except StudioUnavailable as exc:
            result={'ok':False,'error':'session_unavailable','message':str(exc)}
        except ValueError as exc:
            result={'ok':False,'error':'invalid_command','message':str(exc)[:200]}
        except TypeError:
            result={'ok':False,'error':'invalid_command'}
        except Exception as exc:
            result={'ok':False,'error':'session_command_failed','message':type(exc).__name__}
        _emit({'id':command_id,**result})
        return
    if args.inspect_assets:
        result=transport.call(args.region,'assets.list',{'type':'all','asset_type':'mine','offset':0,'size':20})
        data=result.get('data',{})
        print(json.dumps({'ok':result.get('ok'),'error':result.get('error'),'httpStatus':result.get('httpStatus'),
            'returnedAssetCount':len(data.get('projects',[])),
            'projectFields':sorted(data['projects'][0]) if data.get('projects') else [],
            'credentialAccessed':False,'generationSubmitted':False}))
        return
    from tripo_max_ai.studio_text_workflow import StudioTextWorkflow
    data_root=args.data_root or Path(tempfile.gettempdir())/'TripoMaxAI-session-data'
    workflow=StudioTextWorkflow(transport,data_root)
    context={'data_root':data_root,'background':bool(args.background_mode),
        'keep_on_exit':bool(args.keep_browser),'region':args.region}
    print(json.dumps({'event':'ready','explicitSubmissionOnly':True}),flush=True)
    stop_event=None
    if args.background_mode:
        import threading
        from tripo_max_ai import studio_background as background
        stop_event=threading.Event()
        watcher=threading.Thread(target=background.watchdog_loop,
            args=(data_root,args.region,lambda data:_emit({'event':'background_state','data':data}),stop_event),
            name='StudioBackgroundWatchdog',daemon=True)
        watcher.start()
    while True:
        line=sys.stdin.buffer.readline(32769)
        if not line:break
        command_id=None
        try:
            if len(line)>32768:raise ValueError('Command too large')
            command=json.loads(line)
            if isinstance(command,dict) and type(command.get('id')) is int:command_id=command['id']
            result=dispatch(transport,command,workflow,context)
        except StudioUnavailable as exc:
            result={'ok':False,'error':'session_unavailable','message':str(exc)}
        except ValueError as exc:
            result={'ok':False,'error':'invalid_command','message':str(exc)[:200]}
        except TypeError:
            result={'ok':False,'error':'invalid_command'}
        except Exception:
            result={'ok':False,'error':'session_command_failed'}
        _emit({'id':command_id,**result})
    if stop_event is not None:stop_event.set()

if __name__=='__main__':main()
