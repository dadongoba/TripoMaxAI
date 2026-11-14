"""Studio text-to-model BFF: durable jobs, no retries, explicit export/download."""
import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from .studio_channel import StudioUnavailable

MODEL_LABELS={'v3.1-20260211':'H3.1','v3.0-20250812':'H3.0',
    'Nexus-v2.0-20260801':'P2','Nexus-v1.0-20260214':'P1'}
TERMINAL={'success','failed','expired','banned','cancelled'}
UUID_RE=re.compile(r'^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$')

RPC_JS=r"""(async()=>{
if(location.hostname!=='studio.tripo3d.com')return {ok:false,error:'wrong_region'};
let app;try{app=window.useNuxtApp?.()}catch{return {ok:false,error:'page_not_ready'}};
if(typeof app?.$request!=='function')return {ok:false,error:'client_unavailable'};
const c=__COMMAND__;
try{
const raw=await app.$request(c.path,{method:c.method,body:c.body,retry:false});
if(raw&&typeof raw.code==='number'&&raw.code!==0)return {ok:false,error:'business_error',code:raw.code};
const data=raw&&Object.hasOwn(raw,'data')?raw.data:raw;
const keys=new Set(['project_id','operator_id','operation_id','task_id','status','progress','left_time','cache_hit','accepted','index','variations','model_url']);
const clean=(x,d=0)=>{if(d>4)return null;if(Array.isArray(x))return x.slice(0,20).map(v=>clean(v,d+1));if(x&&typeof x==='object')return Object.fromEntries(Object.entries(x).filter(([k])=>keys.has(k)).map(([k,v])=>[k,clean(v,d+1)]));return ['string','number','boolean'].includes(typeof x)?x:null};
return {ok:true,data:clean(data)};
}catch(e){const status=Number(e?.statusCode??e?.response?.status??0);return {ok:false,error:status===401||status===403?'authentication_or_permission_required':'request_failed',httpStatus:status,code:typeof e?.data?.code==='number'?e.data.code:null,fields:['model_version','prompt','face_limit','quad','texture_alignment','texture_quality','visibility','generate_parts','smart_poly'].filter(k=>String(e?.data?.message||e?.data?.msg||'').includes(k)),uncertain:status===0||status>=500};}
})()"""


def valid_id(value):
    if not isinstance(value,str) or not UUID_RE.fullmatch(value):raise ValueError('Studio ID 格式无效')
    return value


def validate_model(payload):
    if not isinstance(payload,dict) or set(payload)-{'prompt','model_version','face_limit','quad','texture','pbr','texture_quality','geometry_quality','visibility','generate_parts','smart_poly'}:
        raise ValueError('模型参数不受支持')
    prompt=payload.get('prompt','').strip()
    if not 1<=len(prompt)<=1024:raise ValueError('模型描述需要 1–1024 字符')
    version=payload.get('model_version','v3.1-20260211')
    if version not in MODEL_LABELS:raise ValueError('模型版本不受支持')
    for key in ('quad','texture','pbr','generate_parts','smart_poly'):
        if key in payload and type(payload[key]) is not bool:raise ValueError('模型开关参数无效')
    face=payload.get('face_limit',0)
    quad=payload.get('quad',False)
    p_series=version.startswith('Nexus-')
    if version.startswith('Nexus-v1') and quad:raise ValueError('P1 不支持四边面')
    upper=25000 if p_series and quad else 50000 if p_series else 150000 if quad else (2000000 if payload.get('geometry_quality')=='detailed' else 1500000 if version=='v3.1-20260211' else 1000000)
    lower=48 if p_series else 1
    if type(face) is not int or face!=0 and not lower<=face<=upper:raise ValueError('目标面数超出所选模型范围')
    visibility=payload.get('visibility','private')
    if visibility not in {'private','public'}:raise ValueError('模型可见性无效')
    body={'prompt':prompt,'model_version':version,'face_limit':face,'quad':quad,'visibility':visibility,
          'gen_image_model_version':'flux.1_dev','sketch_to_render':False,'t_pose':False}
    if not p_series:
        texture=payload.get('texture',True);parts=payload.get('generate_parts',False);smart=payload.get('smart_poly',False)
        if parts and (texture or quad or smart):raise ValueError('分部件生成需要关闭贴图、四边面和智能低模')
        if smart and face!=0 and not 500<=face<=(10000 if quad else 20000):raise ValueError('智能低模目标面数超出范围')
        body.update(texture=texture,generate_parts=parts,smart_poly=smart)
        if parts:body['segmentation_granularity']='balanced'
        if texture:
            quality=payload.get('texture_quality','standard')
            if quality not in {'standard','detailed','extreme'}:raise ValueError('贴图质量无效')
            body.update(pbr=payload.get('pbr',True),texture_quality=quality,texture_alignment='original_image',delight=True)
        if version=='v3.1-20260211':
            quality=payload.get('geometry_quality','standard')
            if quality not in {'standard','detailed'}:raise ValueError('几何质量无效')
            body['geometry_quality']=quality
    return body


def export_body(project,name):
    """FBX export payload shared by text-model jobs and asset-browser exports."""
    return {'animate_in_place':False,'animations':[],'bake_animation_frame':0,'enable_bake_animation':False,
            'model_version':'default','name':name,'pack_uv':False,
            'pivot_to_center_bottom':True,'project_id':project,'texture_size':2048,'with_animation':True,
            'export_vertex_colors':False,'fbx_preset':'3dsmax','format':'fbx','texture_packaging':'zip'}


def allowed_download(url):
    u=urlsplit(url)
    host=(u.hostname or '').lower()
    families=('tripo3d.com','tripo3d.ai','bcebos.com','baidubce.com','amazonaws.com')
    return u.scheme=='https' and not u.username and not u.password and any(host==h or host.endswith('.'+h) for h in families)


class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed_download(newurl):raise ValueError('下载重定向地址不受支持')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


# 同一项目重复导出是纯浪费：Studio 侧要重新烘焙 FBX（真机实测同项目 45s-146s 波动），
# CDN 再拉几十 MB。本地已有成功导出文件时直接复用（24h 内），秒回且零网络请求。
# 在官网改过模型需要新导出时，超 24h 自动失效；要立即强制重导，删掉 runtime 下
# studio_tasks/cn/<job>.json 即可。复用的任务带 reused=True 标记，前端会明确提示。
EXPORT_REUSE_MAX_AGE = 24 * 3600.0


class StudioTextWorkflow:
    def __init__(self,transport,root):
        self.transport=transport
        self.root=Path(root)/'studio_tasks'/'cn'
        self.root.mkdir(parents=True,exist_ok=True)

    def _path(self,job_id):
        if not isinstance(job_id,str) or not re.fullmatch('[0-9a-f]{32}',job_id):raise ValueError('本地任务 ID 无效')
        return self.root/(job_id+'.json')

    def _save(self,job):
        job['updated_at']=time.time()
        path=self._path(job['id']);temp=path.with_suffix('.tmp')
        temp.write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,path)
        return job

    def _get(self,job_id):
        path=self._path(job_id)
        # 不存在时给明确原因：裸 FileNotFoundError 在 oneshot 里只会剩一个类名，
        # 排查时看不出是「任务不存在」还是「目录配错了」。
        if not path.is_file():raise ValueError('本地任务不存在：'+job_id[:8])
        job=json.loads(path.read_text(encoding='utf-8'))
        # A killed worker cannot infer whether a pending POST reached the server.
        if job['stage']=='submitting':job['stage']='submission_unknown';self._save(job)
        return job

    def list(self):
        result=[]
        for p in sorted(self.root.glob('*.json'),key=lambda x:x.stat().st_mtime,reverse=True)[:100]:
            try:result.append(self._get(p.stem))
            except (OSError,ValueError,KeyError):continue
        return {'ok':True,'data':{'jobs':result}}

    def _rpc(self,path,body):
        if path not in {'/v2/studio/operation/text_to_model','/v2/studio/operation/export','/v2/studio/operation/download_with_name'}:
            raise ValueError('不允许的 Studio 请求')
        expression=RPC_JS.replace('__COMMAND__',json.dumps({'path':path,'method':'POST','body':body},ensure_ascii=True))
        return self.transport._evaluate(expression,timeout_ms=90000)

    def _new(self,kind,body,project_id='',source_job=None):
        fingerprint=hashlib.sha256(json.dumps({'kind':kind,'body':body},sort_keys=True,ensure_ascii=True).encode()).hexdigest()
        for old in self.list()['data']['jobs']:
            if old.get('request_hash')==fingerprint and old['stage']=='submission_unknown':
                raise ValueError('同一请求已有提交结果未知任务；请先在 Studio 核对并接回任务 ID')
        # Missing browser/client is a definite pre-submit failure, not an unknown job.
        ready=self.transport.call('cn','session.status',{})
        if not ready.get('ok'):return ready
        job={'id':uuid.uuid4().hex,'kind':kind,'stage':'submitting','region':'cn','created_at':time.time(),
            'request_hash':fingerprint,'project_id':project_id,'operations':[],'source_job':source_job,
            'model_version':body.get('model_version'),'prompt':body.get('prompt') if kind=='model' else None,
            'local_file':None}
        self._save(job)  # Durable intent exists before the first cloud POST.
        try:reply=self._rpc('/v2/studio/operation/'+('text_to_model' if kind=='model' else 'export'),body)
        except StudioUnavailable:
            job['stage']='submission_unknown';self._save(job)
            return {'ok':False,'error':'submission_unknown','data':{'job':job}}
        if not reply.get('ok'):
            job['stage']='submission_unknown' if reply.get('uncertain') else 'failed'
            job['error_code']=reply.get('code');job['http_status']=reply.get('httpStatus');self._save(job)
            return {'ok':False,'error':job['stage'] if job['stage']=='submission_unknown' else reply.get('error','request_failed'),'code':reply.get('code'),'httpStatus':reply.get('httpStatus'),'fields':reply.get('fields',[]),'data':{'job':job}}
        data=reply.get('data') or {}
        variants=data.get('variations') if isinstance(data,dict) else None
        variants=variants if isinstance(variants,list) else [data]
        for item in variants:
            if not isinstance(item,dict) or item.get('accepted') is False:continue
            operator=item.get('operator_id')
            project=item.get('project_id') or project_id
            if operator and isinstance(operator,str):
                job['operations'].append({'operator_id':operator,'operation_id':item.get('operation_id'),
                    'project_id':project,'status':'queued','progress':None})
        if job['operations']:
            job['stage']='queued';job['project_id']=job['operations'][0].get('project_id') or project_id
        else:job['stage']='submission_unknown'
        self._save(job)
        return {'ok':job['stage']!='submission_unknown','error':None if job['stage']!='submission_unknown' else 'submission_unknown','data':{'job':job}}

    def submit(self,payload):return self._new('model',validate_model(payload))

    def query(self,job_id):
        job=self._get(job_id)
        if not job['operations'] or job['stage'] in TERMINAL:return {'ok':True,'data':{'job':job}}
        reply=self.transport.call('cn','task.get',{'ids':[x['operator_id'] for x in job['operations']]})
        if not reply.get('ok'):return reply
        tasks=reply.get('data',{}).get('tasks',[])
        # Match by identity; never assign another task's state by array position.
        for op in job['operations']:
            task=next((t for t in tasks if op['operator_id'] in {t.get('operator_id'),t.get('id')}),None)
            if task:op.update(status=task.get('status') or 'unknown',progress=task.get('progress'))
        states=[x['status'] for x in job['operations']]
        if all(s=='success' for s in states):job['stage']='success'
        elif any(s in TERMINAL-{'success'} for s in states):job['stage']='failed'
        elif any(s=='running' for s in states):job['stage']='running'
        else:job['stage']='queued'
        self._save(job)
        return {'ok':True,'data':{'job':job}}

    def _reusable_export(self,project):
        """找一份 24h 内、文件还在磁盘上的成功导出（最新优先）。

        list() 已按 mtime 倒序，这里再按 updated_at 兜一道，避免时钟漂移。
        只认 stage=success 且 local_file 真实存在：烘焙没完成的记录不能复用。
        """
        now=time.time()
        found=[]
        for old in self.list()['data']['jobs']:
            if old.get('kind')!='export' or old.get('stage')!='success':continue
            if old.get('project_id')!=project:continue
            local=old.get('local_file')
            if not local or not Path(local).is_file():continue
            if now-(old.get('updated_at') or 0)>EXPORT_REUSE_MAX_AGE:continue
            found.append(old)
        if not found:return None
        return max(found,key=lambda x:x.get('updated_at') or 0)

    def export(self,source_id):
        source=self._get(source_id)
        if source['kind']!='model' or source['stage']!='success':raise ValueError('请选择已完成的文生模型任务')
        project=valid_id(source['project_id'])
        ready=self._reusable_export(project)
        if ready is not None:
            ready['reused']=True;self._save(ready)
            return {'ok':True,'data':{'job':ready}}
        return self._new('export',export_body(project,'TripoMaxAI_'+source['id'][:8]),project,source_id)

    def export_asset(self,project_id):
        """Explicit export from the asset browser; listing an asset never triggers it."""
        project=valid_id(project_id)
        ready=self._reusable_export(project)
        if ready is not None:
            ready['reused']=True;self._save(ready)
            return {'ok':True,'data':{'job':ready}}
        return self._new('export',export_body(project,'TripoMaxAI_'+project[:8]),project,None)

    def recover(self,payload):
        if set(payload)-{'job_id','operator_id','project_id'}:raise ValueError('接回参数无效')
        job=self._get(payload.get('job_id'))
        if job['stage']!='submission_unknown':raise ValueError('只有提交结果未知任务需要接回')
        operator=valid_id(payload.get('operator_id'))
        project=valid_id(payload.get('project_id') or job.get('project_id'))
        job['operations']=[{'operator_id':operator,'operation_id':None,'project_id':project,'status':'queued','progress':None}]
        job['project_id']=project;job['stage']='queued';self._save(job)
        return self.query(job['id'])

    def download(self,job_id):
        job=self._get(job_id)
        if job['kind']!='export' or job['stage']!='success':raise ValueError('请选择已完成的 FBX 导出任务')
        # 已有本地结果就别再打 CDN：接回/复用/重试点第二次都走这里，零请求秒回。
        local=job.get('local_file')
        if local and Path(local).is_file():
            job['reused']=True;self._save(job)
            return {'ok':True,'data':{'job':job}}
        operator=job['operations'][0]['operator_id']
        reply=self._rpc('/v2/studio/operation/download_with_name',{'file_name':'TripoMaxAI_'+job['id'][:8],'operator_id':operator})
        if not reply.get('ok'):return reply
        url=reply.get('data',{}).get('model_url')
        if not isinstance(url,str) or not allowed_download(url):raise ValueError('下载地址格式或域名不受支持')
        folder=self.root/'downloads'/job['id'];folder.mkdir(parents=True,exist_ok=True)
        temp=folder/'result.part'
        last_error=None
        # 下载零费用、不触发任何提交，允许原地重试：CDN 瞬断/代理抖动一次就放弃，
        # 用户就得走「接回」再点一次。上限 3 次，间隔递增。
        for attempt in range(3):
            if attempt:
                time.sleep(1.5*attempt)
            try:
                with build_opener(SafeRedirect()).open(Request(url),timeout=90) as response,temp.open('wb') as out:
                    total=0;header=b''
                    while True:
                        chunk=response.read(1024*1024)
                        if not chunk:break
                        if not header:header=chunk[:32]
                        total+=len(chunk)
                        if total>2*1024*1024*1024:raise ValueError('下载结果超过 2 GB 限制')
                        out.write(chunk)
                if total==0 or not (header.startswith(b'PK\x03\x04') or header.startswith(b'Kaydara FBX Binary') or b'FBX' in header):
                    raise ValueError('下载结果不是预期的 FBX / ZIP 文件（收到 %d 字节，头 %s）'%(total,header[:8].hex()))
                target=folder/('result.zip' if header.startswith(b'PK\x03\x04') else 'result.fbx')
                os.replace(temp,target)
                break
            except Exception as exc:
                last_error=exc
                if temp.exists():temp.unlink()
        else:
            # 真实原因必须带出去：上一版 from None 把异常吞了，真机排查时只能看到
            # 一句「下载失败」，连是网络断了还是格式不对都分不清。
            raise ValueError('结果下载失败（%s: %s）；不会重新创建导出任务'%(
                last_error.__class__.__name__,str(last_error)[:160])) from None
        job['local_file']=str(target);self._save(job)
        return {'ok':True,'data':{'job':job}}
