"""Explicit Edge/CDP startup and non-sensitive connection diagnostics."""
import importlib.util
import json
import os
import socket
import sys
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit,quote
from urllib.request import Request,build_opener,ProxyHandler
from . import studio_window_manager as windows
from . import studio_background as background


def validate_port(port):
    if type(port) is not int or not 1024<=port<=65535:raise ValueError('无效的本机调试端口')
    return port


def port_is_free(port):
    """Check ownership independently of HTTP error text and firewall timeout codes."""
    validate_port(port)
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            sock.bind(('127.0.0.1',port))
        return True
    except OSError:return False


def probe_cdp(port,timeout=1.5):
    validate_port(port)
    http=build_opener(ProxyHandler({}))
    try:
        with http.open('http://127.0.0.1:%d/json/version'%port,timeout=timeout) as response:
            version=json.load(response)
        browser=version.get('Browser','') if isinstance(version,dict) else ''
        if not isinstance(browser,str) or not browser.startswith(('Edg/','Chrome/','Chromium/')):
            return {'ready':False,'reason':'cdp_not_browser'}
        with http.open('http://127.0.0.1:%d/json/list'%port,timeout=timeout) as response:pages=json.load(response)
        if not isinstance(pages,list):return {'ready':False,'reason':'cdp_invalid_response'}
        return {'ready':True,'browser':browser,'pages':pages}
    except Exception as exc:
        reason=getattr(exc,'reason',exc)
        return {'ready':False,'reason':'cdp_timeout' if isinstance(reason,(TimeoutError,socket.timeout)) else 'cdp_unreachable'}


def edge_executable():
    for base in (os.environ.get('ProgramFiles(x86)','C:/Program Files (x86)'),os.environ.get('ProgramFiles','C:/Program Files')):
        path=Path(base)/'Microsoft/Edge/Application/msedge.exe'
        if path.is_file():return str(path)
    return None


# Chromium throttles hidden/occluded windows to minute-level timers. The official
# Bridge heartbeat is 5s (pong timeout 10s) and export polling is 8s, so these
# flags are mandatory whenever the isolated Edge window is kept hidden.
ANTI_THROTTLE_FLAGS=('--disable-background-timer-throttling',
    '--disable-backgrounding-occluded-windows','--disable-renderer-backgrounding',
    '--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling')

_SESSION_LOCK=threading.RLock()
_SESSION_PROCESS=None


def browser_profile_dir(data_root=None,port=9223):
    """Persistent plugin-owned profile; the temp path is kept for legacy callers."""
    if data_root is not None:
        base=Path(data_root)
        return base/'studio_browser_profile' if port==9223 else base/('studio_browser_profile_%d'%port)
    return Path(tempfile.gettempdir())/('TripoMaxAI-Edge-Studio-CDP-%d'%port)


STUDIO_HOSTS={'cn':'studio.tripo3d.com','ov':'studio.tripo3d.ai'}
# 实测：国内站 /zh/ 与 /en/ 前缀均返回 Nuxt 404，只有不带语言前缀的
# /workspace/generate 可用；国际站两种写法均 200，但直连不可达需走插件代理。
# 因此两区统一使用语言中立路径，证据见 verification/studio-landing-paths-0.6.2.json。
STUDIO_LANDING='/workspace/generate'


def studio_pages(probe,region='cn'):
    host=STUDIO_HOSTS.get(region)
    return [p for p in probe.get('pages',[]) if p.get('type')=='page'
            and urlsplit(p.get('url','')).hostname==host]


def domestic_pages(probe,region='cn'):
    """兼容既有调用点；按区域筛选官网页面。"""
    return studio_pages(probe,region)


def new_studio_page(port,path,region='cn'):
    # Called only after an explicit open request, never during diagnostics/submit.
    if region not in STUDIO_HOSTS:raise ValueError('Unsupported region')
    url='https://'+STUDIO_HOSTS[region]+(path or STUDIO_LANDING)
    request=Request('http://127.0.0.1:%d/json/new?'%port+url,method='PUT')
    with build_opener(ProxyHandler({})).open(request,timeout=5) as response:
        page=json.load(response)
    if not isinstance(page,dict) or page.get('type')!='page':raise ValueError('CDP 未返回新页面')
    return page


def diagnose(port,region='cn'):
    if region not in STUDIO_HOSTS:raise ValueError('Unsupported region')
    probe=probe_cdp(port)
    count=len(studio_pages(probe,region))
    data={'port':port,'region':region,'cdpReady':probe.get('ready',False),'reason':probe.get('reason'),
          'pythonExecutable':sys.executable,'pythonVersion':sys.version.split()[0],
          'websocketClientAvailable':importlib.util.find_spec('websocket') is not None,
          'studioPageCount':count,'domesticPageCount':count,'browser':probe.get('browser')}
    if not probe.get('ready'):data['portFree']=port_is_free(port)
    return {'ok':True,'data':{'diagnostic':data}}


def _noop_focus(page,port,path=None,region='cn'):
    """Watchdog recovery: attach to the page without any show/activate command."""
    return {'ok':True,'data':{'browserState':'attached'}}


def _remember_start(data_root,process,port,region,profile,hidden,login_pending,keep_on_exit,enabled):
    global _SESSION_PROCESS
    with _SESSION_LOCK:
        _SESSION_PROCESS=process
        if data_root is not None and enabled:
            background.note_start(data_root,process.pid,port,region,profile,
                hidden,login_pending,keep_on_exit)


def _apply_visibility(data_root,pid,reveal,background_mode):
    """Only ever touches windows owned by our own recorded PID."""
    if not background_mode or not windows.is_supported() or not pid:return False
    if reveal:
        hwnd=windows.show_main(pid)
        shown=hwnd is not None
        if data_root is not None:background.update(data_root,hidden=not shown,loginPending=True)
        return shown
    windows.hide_all(pid)
    if data_root is not None:background.update(data_root,hidden=True,loginPending=False)
    return True


def open_studio_session(port,path=None,focus=None,region='cn',data_root=None,
                        background=False,reveal=True,keep_on_exit=False):
    """Start or reuse one isolated Edge. Never kills unrelated browser processes.

    background=True enables hidden-window mode: anti-throttling flags, a
    persistent profile, a recorded PID and immediate SW_HIDE unless reveal=True
    (login / user-requested front-end). All new arguments are optional, so the
    legacy visible behaviour is byte-for-byte unchanged when they are omitted.
    """
    validate_port(port)
    if region not in STUDIO_HOSTS:return {'ok':False,'error':'unsupported_region'}
    if not all(type(v) is bool for v in (background,reveal,keep_on_exit)):
        return {'ok':False,'error':'invalid_background_options'}
    background_mode=background
    if focus is None and background_mode:focus=_noop_focus
    with _SESSION_LOCK:
        probe=probe_cdp(port)
        if probe.get('ready'):
            pages=studio_pages(probe,region)
            if len(pages)>1:return {'ok':False,'error':'studio_page_not_unique'}
            try:page=pages[0] if pages else new_studio_page(port,path,region)
            except Exception:return {'ok':False,'error':'studio_page_create_failed'}
            if focus is None:return {'ok':False,'error':'workspace_focus_failed'}
            try:
                # 旧版把带语言前缀的落地页写进会话；国内站该路径实测为 Nuxt 404。
                # 复用这类标签页时用官网路由修回工作台，不强制重载、不影响正常页面。
                repair=None
                if pages and path is None:
                    existing=urlsplit(pages[0].get('url','')).path
                    if existing.startswith(('/zh/','/en/')):repair=STUDIO_LANDING
                result=focus(page,port,(path or repair) if pages else None,region)
                if result.get('ok'):result.setdefault('data',{})['cdpReady']=True
                if background_mode:
                    state=background.read_state(data_root) if data_root is not None else {}
                    pid=state.get('pid',0)
                    if pid:_apply_visibility(data_root,pid,reveal,True)
                    result.setdefault('data',{})['backgroundMode']=True
                return result
            except ImportError:return {'ok':False,'error':'websocket_dependency_missing'}
            except Exception:return {'ok':False,'error':'workspace_connection_failed'}
        # A timeout alone says nothing about port ownership. A successful exclusive
        # bind proves this port is available, so a new isolated instance can start.
        if not port_is_free(port):return {'ok':False,'error':'cdp_port_busy','data':{'reason':probe.get('reason')}}
        edge=edge_executable()
        if edge is None:return {'ok':False,'error':'edge_not_found'}
        profile=browser_profile_dir(data_root,port)
        try:
            args=[edge,'--remote-debugging-address=127.0.0.1','--remote-debugging-port=%d'%port,
                '--user-data-dir='+str(profile),'--no-first-run','--no-default-browser-check','--new-window']
            if background_mode:args.extend(ANTI_THROTTLE_FLAGS)
            args.append('https://'+STUDIO_HOSTS[region]+(path or STUDIO_LANDING))
            process=subprocess.Popen(args,
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except OSError:return {'ok':False,'error':'edge_launch_failed'}
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            ready=probe_cdp(port,timeout=0.7)
            if ready.get('ready'):
                hidden=bool(background_mode and not reveal)
                _remember_start(data_root,process,port,region,profile,hidden,
                    bool(background_mode and reveal),keep_on_exit,background_mode)
                if background_mode:_apply_visibility(data_root,process.pid,reveal,True)
                return {'ok':True,'data':{'browserState':'opened_login_manually','cdpReady':True,
                    'workspacePath':path,'pid':process.pid,'backgroundMode':background_mode,
                    'windowHidden':hidden}}
            if ready.get('reason')=='cdp_not_browser':return {'ok':False,'error':'cdp_port_busy'}
            time.sleep(0.25)
        return {'ok':False,'error':'edge_opened_cdp_not_ready',
            'data':{'browserOpened':True,'cdpReady':False,'port':port,'launcherExited':process.poll() is not None}}


def reveal_session(data_root):
    """Show the login / interactive front-end; never creates a second tab."""
    return {'ok':True,'data':{'revealed':background.reveal(data_root)}}


def background_session(data_root):
    return {'ok':True,'data':{'hidden':background.background(data_root)}}


def hide_session_popups(data_root):
    return {'ok':True,'data':{'hiddenWindows':background.hide_popups(data_root)}}


def session_snapshot(data_root,region='cn'):
    return {'ok':True,'data':background.snapshot(data_root,region)}


def close_studio_session(data_root):
    """Close only the Edge recorded in our own state file."""
    return background.close_browser(data_root)
