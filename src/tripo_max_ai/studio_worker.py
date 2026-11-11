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
from tripo_max_ai.studio_browser_transport import StudioBrowserTransport
from tripo_max_ai.studio_channel import StudioUnavailable


WORKSPACE_MODULES = frozenset({'generate','segmentation','fill-parts','retopology',
    'texture','texture-edit','texture-upscale','texture-pbr','rigging'})


def workspace_path(payload):
    if not isinstance(payload,dict) or set(payload)-{'module','project_id'}:
        raise ValueError('Invalid workspace payload')
    module=payload.get('module','generate')
    if module not in WORKSPACE_MODULES:raise ValueError('Unknown workspace module')
    project_id=payload.get('project_id') or ''
    if project_id and (not isinstance(project_id,str) or not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',project_id)):
        raise ValueError('Invalid project ID')
    return '/workspace/'+module+('/'+project_id if project_id else '')


def focus_workspace(page,port,path=None):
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
            expression="(async()=>{if(location.hostname!=='studio.tripo3d.com')return false;try{const app=window.useNuxtApp?.();if(typeof app?.$router?.push!=='function')return false;await app.$router.push("+json.dumps(path)+");return location.pathname==="+json.dumps(path)+";}catch{return false}})()"
            reply=call(1,'Runtime.evaluate',{'expression':expression,'returnByValue':True,'awaitPromise':True,'timeout':30000})
            if reply.get('error') or reply.get('result',{}).get('result',{}).get('value') is not True:
                return {'ok':False,'error':'workspace_navigation_failed'}
        reply=call(2,'Page.bringToFront')
        if reply.get('error'):return {'ok':False,'error':'workspace_focus_failed'}
        return {'ok':True,'data':{'browserState':'workspace_opened' if path else 'already_open','workspacePath':path}}
    finally:ws.close()


def open_studio_browser(port,path=None):
    from tripo_max_ai.studio_session_bootstrap import open_studio_session
    return open_studio_session(port,path,focus_workspace)


def dispatch(transport, command, workflow=None):
    if not isinstance(command,dict) or set(command)-{'id','action','region','payload'}:
        raise ValueError('Invalid command')
    action=command.get('action')
    region=command.get('region','cn')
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
    if action=='session.diagnose':
        if region!='cn' or command.get('payload') not in (None,{}):raise ValueError('诊断参数无效')
        from tripo_max_ai.studio_session_bootstrap import diagnose
        return diagnose(transport.port)
    if action=='session.open':
        if region!='cn' or command.get('payload') not in (None,{}):raise ValueError('Unsupported browser command')
        return open_studio_browser(transport.port)
    if action=='session.workspace':
        if region!='cn':raise ValueError('Unsupported region')
        return open_studio_browser(transport.port,workspace_path(command.get('payload') or {}))
    return transport.call(region,action,command.get('payload'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=9223)
    parser.add_argument('--inspect-assets',action='store_true')
    parser.add_argument('--data-root',type=Path)
    args=parser.parse_args()
    transport=StudioBrowserTransport(args.port)
    if args.inspect_assets:
        result=transport.call('cn','assets.list',{'type':'all','asset_type':'mine','offset':0,'size':20})
        data=result.get('data',{})
        print(json.dumps({'ok':result.get('ok'),'error':result.get('error'),'httpStatus':result.get('httpStatus'),
            'returnedAssetCount':len(data.get('projects',[])),
            'projectFields':sorted(data['projects'][0]) if data.get('projects') else [],
            'credentialAccessed':False,'generationSubmitted':False}))
        return
    from tripo_max_ai.studio_text_workflow import StudioTextWorkflow
    workflow=StudioTextWorkflow(transport,args.data_root or Path(tempfile.gettempdir())/'TripoMaxAI-session-data')
    print(json.dumps({'event':'ready','explicitSubmissionOnly':True}),flush=True)
    while True:
        line=sys.stdin.buffer.readline(32769)
        if not line:break
        command_id=None
        try:
            if len(line)>32768:raise ValueError('Command too large')
            command=json.loads(line)
            if isinstance(command,dict) and type(command.get('id')) is int:command_id=command['id']
            result=dispatch(transport,command,workflow)
        except StudioUnavailable as exc:
            result={'ok':False,'error':'session_unavailable','message':str(exc)}
        except ValueError as exc:
            result={'ok':False,'error':'invalid_command','message':str(exc)[:200]}
        except TypeError:
            result={'ok':False,'error':'invalid_command'}
        except Exception:
            result={'ok':False,'error':'session_command_failed'}
        print(json.dumps({'id':command_id,**result},ensure_ascii=True),flush=True)

if __name__=='__main__':main()
