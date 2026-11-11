"""Record Studio request structures through explicitly enabled loopback CDP.
Never persists headers, cookies, query values, request/response values or WS payloads.
"""
import argparse
import base64
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl
from urllib.request import build_opener, ProxyHandler
import websocket

KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
STATIC = re.compile(r"\.(?:js|css|png|jpg|jpeg|webp|svg|ico|woff2?|ttf|map)$", re.I)

def key(value):
    return value if isinstance(value,str) and KEY.fullmatch(value) else "{key}"

def shape(value, depth=0):
    if depth >= 6: return "nested"
    if isinstance(value,dict): return {key(k):shape(v,depth+1) for k,v in list(value.items())[:80]}
    if isinstance(value,list): return {"type":"array","item":shape(value[0],depth+1) if value else None}
    if value is None: return "null"
    if isinstance(value,bool): return "boolean"
    if isinstance(value,(int,float)): return "number"
    return "string"

def endpoint(raw):
    try:
        u=urlsplit(raw)
        host=(u.hostname or "").lower()
    except ValueError: return None
    official=any(host==h or host.endswith("."+h) for h in ("tripo3d.com","tripo3d.ai"))
    bridge=host in {"localhost","127.0.0.1","::1"} and u.port==60630
    if not official and not bridge: return None
    if STATIC.search(u.path): return None
    segments=[]
    for part in u.path.split("/"):
        if not part: continue
        if re.fullmatch(r"[a-z][a-z_-]{0,30}|v[0-9]{1,2}",part):
            segments.append(part)
        else: segments.append("{id}")
    return {"host":host,"path":"/"+"/".join(segments),
            "queryFields":sorted({key(k) for k,v in parse_qsl(u.query)}),"bridge":bridge}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",required=True,type=Path)
    ap.add_argument("--status",required=True,type=Path)
    ap.add_argument("--stop",required=True,type=Path)
    ap.add_argument("--seconds",type=int,default=1800)
    args=ap.parse_args()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    if args.output.exists(): raise SystemExit("Refusing to overwrite an existing capture")
    http=build_opener(ProxyHandler({}))
    with http.open("http://127.0.0.1:9223/json/list",timeout=5) as response:
        targets=json.load(response)
    targets=[t for t in targets if t.get("type")=="page" and
             urlsplit(t.get("url","")).hostname=="studio.tripo3d.com"]
    if len(targets)!=1: raise SystemExit("Expected exactly one domestic Studio page")
    ws=websocket.create_connection(targets[0]["webSocketDebuggerUrl"],timeout=1,suppress_origin=True,http_no_proxy=["127.0.0.1","localhost"])
    seq=0
    pending={}
    requests={}
    sockets={}
    count=0
    start=time.monotonic()
    last_status=0
    def status(state):
        nonlocal last_status
        args.status.write_text(json.dumps({"state":state,"records":count,"elapsedSeconds":round(time.monotonic()-start),"credentialsRecorded":False}),encoding="utf-8")
        last_status=time.monotonic()
    def send(method,params=None,context=None):
        nonlocal seq
        seq+=1
        pending[seq]=(method,context)
        ws.send(json.dumps({"id":seq,"method":method,"params":params or {}}))
    try:
        with args.output.open("x",encoding="utf-8") as out:
            def write(kind, **fields):
                nonlocal count
                out.write(json.dumps({"kind":kind,"elapsedSeconds":round(time.monotonic()-start,2),**fields},ensure_ascii=False)+"\n")
                out.flush()
                count+=1
            send("Network.enable",{"maxTotalBufferSize":8388608,"maxResourceBufferSize":1048576,"maxPostDataSize":65536})
            status("connecting")
            while time.monotonic()-start<args.seconds and not args.stop.exists():
                if time.monotonic()-last_status>2: status("recording")
                try: msg=json.loads(ws.recv())
                except websocket.WebSocketTimeoutException: continue
                except (websocket.WebSocketConnectionClosedException,ValueError): break
                if "id" in msg:
                    method,context=pending.pop(msg["id"],("",None))
                    if method=="Network.enable":
                        if "error" in msg: status("network_enable_failed"); return
                        status("recording")
                    if method=="Network.getResponseBody" and "result" in msg:
                        result=msg["result"]
                        raw=result.get("body","")
                        if len(raw)<=1048576:
                            try:
                                if result.get("base64Encoded"): raw=base64.b64decode(raw).decode("utf-8")
                                write("responseShape",request=context,shape=shape(json.loads(raw)))
                            except (ValueError,TypeError,UnicodeError): pass
                    continue
                method=msg.get("method","")
                data=msg.get("params",{})
                rid=data.get("requestId")
                if method=="Network.requestWillBeSent":
                    req=data.get("request",{})
                    route=endpoint(req.get("url",""))
                    if not route: continue
                    body=None
                    if req.get("postData"):
                        try: body=shape(json.loads(req["postData"]))
                        except (ValueError,TypeError): body="non_json_omitted"
                    if len(requests)>3000: requests.clear()
                    requests[rid]={"route":route,"type":data.get("type"),"mime":""}
                    verb=req.get("method","")
                    write("request",request=rid,route=route,method=verb if verb in {"GET","POST","PUT","PATCH","DELETE","OPTIONS","HEAD"} else "OTHER",shape=body)
                elif method=="Network.responseReceived" and rid in requests:
                    response=data.get("response",{})
                    requests[rid]["mime"]=response.get("mimeType","")
                    write("response",request=rid,status=response.get("status"),json="json" in requests[rid]["mime"].lower())
                elif method=="Network.loadingFinished" and rid in requests:
                    item=requests.pop(rid)
                    if "json" in item["mime"].lower() and data.get("encodedDataLength",0)<=1048576:
                        send("Network.getResponseBody",{"requestId":rid},rid)
                elif method=="Network.loadingFailed" and rid in requests:
                    requests.pop(rid,None)
                    write("requestFailed",request=rid,canceled=bool(data.get("canceled")))
                elif method=="Network.webSocketCreated":
                    route=endpoint(data.get("url",""))
                    if route:
                        sockets[rid]=route
                        write("websocketCreated",request=rid,route=route)
                elif method in {"Network.webSocketFrameSent","Network.webSocketFrameReceived"} and rid in sockets:
                    frame=data.get("response",{})
                    text=frame.get("payloadData","")
                    # Never decode or retain file chunks, WS binary contents or model data.
                    frame_shape=None
                    message_type=None
                    if frame.get("opcode")==1 and len(text)<65536:
                        try:
                            value=json.loads(text)
                            frame_shape=shape(value)
                            if isinstance(value,dict) and value.get("type") in {"handshake","ping","pong","file_transfer","file_transfer_ack","error"}:
                                message_type=value["type"]
                        except (ValueError,TypeError): pass
                    write("websocketFrame",request=rid,direction="sent" if method.endswith("Sent") else "received",opcode=frame.get("opcode"),payloadLength=len(text),messageType=message_type,shape=frame_shape)
                elif method=="Network.webSocketClosed" and rid in sockets:
                    sockets.pop(rid,None)
                    write("websocketClosed",request=rid)
            status("stopped")
    except Exception:
        # Avoid exception messages which can contain server payloads or signed URLs.
        status("recorder_error")
        raise SystemExit("Recorder failed; sensitive exception details omitted")
    finally: ws.close()

if __name__=="__main__": main()
