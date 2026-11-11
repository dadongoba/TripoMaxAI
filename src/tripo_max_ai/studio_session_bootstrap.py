"""Explicit Edge/CDP startup and non-sensitive connection diagnostics."""
import importlib.util
import json
import os
import socket
import sys
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit,quote
from urllib.request import Request,build_opener,ProxyHandler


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


def domestic_pages(probe):
    return [p for p in probe.get('pages',[]) if p.get('type')=='page' and urlsplit(p.get('url','')).hostname=='studio.tripo3d.com']


def new_studio_page(port,path):
    # Called only after an explicit open request, never during diagnostics/submit.
    url='https://studio.tripo3d.com'+(path or '/zh/workspace/generate')
    request=Request('http://127.0.0.1:%d/json/new?'%port+url,method='PUT')
    with build_opener(ProxyHandler({})).open(request,timeout=5) as response:
        page=json.load(response)
    if not isinstance(page,dict) or page.get('type')!='page':raise ValueError('CDP 未返回新页面')
    return page


def diagnose(port):
    probe=probe_cdp(port)
    data={'port':port,'cdpReady':probe.get('ready',False),'reason':probe.get('reason'),
          'pythonExecutable':sys.executable,'pythonVersion':sys.version.split()[0],
          'websocketClientAvailable':importlib.util.find_spec('websocket') is not None,
          'domesticPageCount':len(domestic_pages(probe)),'browser':probe.get('browser')}
    if not probe.get('ready'):data['portFree']=port_is_free(port)
    return {'ok':True,'data':{'diagnostic':data}}


def open_studio_session(port,path=None,focus=None):
    """Do not kill browser processes, reconfigure security or automate login."""
    validate_port(port)
    probe=probe_cdp(port)
    if probe.get('ready'):
        pages=domestic_pages(probe)
        if len(pages)>1:return {'ok':False,'error':'studio_page_not_unique'}
        try:page=pages[0] if pages else new_studio_page(port,path)
        except Exception:return {'ok':False,'error':'studio_page_create_failed'}
        if focus is None:return {'ok':False,'error':'workspace_focus_failed'}
        try:
            result=focus(page,port,path if pages else None)
            if result.get('ok'):result.setdefault('data',{})['cdpReady']=True
            return result
        except ImportError:return {'ok':False,'error':'websocket_dependency_missing'}
        except Exception:return {'ok':False,'error':'workspace_connection_failed'}
    # A timeout alone says nothing about port ownership. A successful exclusive
    # bind proves this port is available, so a new isolated instance can start.
    if not port_is_free(port):return {'ok':False,'error':'cdp_port_busy','data':{'reason':probe.get('reason')}}
    edge=edge_executable()
    if edge is None:return {'ok':False,'error':'edge_not_found'}
    profile=Path(tempfile.gettempdir())/('TripoMaxAI-Edge-Studio-CDP-%d'%port)
    try:
        process=subprocess.Popen([edge,'--remote-debugging-address=127.0.0.1','--remote-debugging-port=%d'%port,
            '--user-data-dir='+str(profile),'--no-first-run','--no-default-browser-check','--new-window',
            'https://studio.tripo3d.com'+(path or '/zh/workspace/generate')],
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except OSError:return {'ok':False,'error':'edge_launch_failed'}
    deadline=time.monotonic()+12
    while time.monotonic()<deadline:
        ready=probe_cdp(port,timeout=0.7)
        if ready.get('ready'):
            return {'ok':True,'data':{'browserState':'opened_login_manually','cdpReady':True,'workspacePath':path}}
        if ready.get('reason')=='cdp_not_browser':return {'ok':False,'error':'cdp_port_busy'}
        time.sleep(0.25)
    return {'ok':False,'error':'edge_opened_cdp_not_ready',
        'data':{'browserOpened':True,'cdpReady':False,'port':port,'launcherExited':process.poll() is not None}}
