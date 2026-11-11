"""Native Studio asset browser; external session process, no Max WebEngine."""
import json
import os
import shutil
import sys
from pathlib import Path
try:
    from PySide6 import QtCore, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtWidgets
from .help import help_row, help_heading
from .studio_text import StudioTextWidget

STATUS_LABELS={"success":"完成","running":"处理中","queued":"排队","prepare":"准备中",
    "failed":"失败","expired":"已过期","cancelled":"已取消","banned":"受限","unknown":"未知"}
ERROR_LABELS={
    'cdp_port_busy':'调试端口已被占用，但没有响应 Edge CDP；请在会话设置中换一个空闲端口。',
    'edge_launch_failed':'独立 Edge 启动失败，请检查 Edge 安装与会话诊断。',
    'edge_opened_cdp_not_ready':'Edge 已请求启动，但调试端口尚未就绪。请检查是否有相同独立配置的后台 Edge 会话，再查看连接诊断。',
    'studio_page_create_failed':'CDP 已连接，但创建 Studio 页面失败。',
    'websocket_dependency_missing':'会话 Python 缺少 websocket-client，请检查会话设置中的 Python。',
    'workspace_connection_failed':'Edge 调试连接未成功，请查看连接诊断。',"authentication_or_permission_required":"登录已过期或权限不足，请在会话窗口中检查后重试。",
    "client_unavailable":"官网请求客户端尚未就绪，请完成页面加载后重试。",
    "page_not_ready":"Studio 页面尚未就绪。","response_schema_changed":"Studio 返回格式已改变，需更新适配器。",
    "wrong_region":"当前调试页面不是国内 Studio。","request_failed":"资产读取失败，请检查会话与网络。",
    "business_error":"Studio 拒绝了本次读取，请在官网检查账号状态。",
    "workspace_navigation_failed":"工作台未能切换，请检查网页是否有未保存编辑或页面尚未就绪。",
    "workspace_focus_failed":"工作台已处理，但窗口未能置前，请手动切换到独立 Edge。",
    "studio_page_not_unique":"请在独立调试窗口保留一个国内 Studio 页面。",
    "cdp_unavailable":"调试端口不可用，请检查会话设置。","edge_not_found":"没有找到 Microsoft Edge。",
    "session_command_failed":"会话进程执行失败。","invalid_command":"会话命令参数无效。"}


def find_external_python():
    configured=os.environ.get('TRIPOMAXAI_STUDIO_PYTHON','')
    if configured and Path(configured).is_file():return configured
    if os.name=='nt':
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
                for version in ('3.13','3.12','3.11','3.10'):
                    try:
                        with winreg.OpenKey(hive,'Software\\Python\\PythonCore\\'+version+'\\InstallPath') as key:
                            base=winreg.QueryValue(key,None)
                        executable=Path(base)/'python.exe'
                        if executable.is_file():return str(executable)
                    except OSError:pass
        except ImportError:pass
    if Path(sys.executable).name.lower() in {'python.exe','pythonw.exe','python','python3'}:
        return sys.executable
    candidate=shutil.which('python')
    if candidate and 'windowsapps' not in candidate.lower():return candidate
    return ''


class StudioSessionWidget(QtWidgets.QWidget):
    def __init__(self,bridge,data_root,expand,default_region='cn',parent=None):
        super().__init__(parent)
        self.bridge=bridge
        self.data_root=Path(data_root)
        self._startup_assets=False
        self._session_ready=False
        self.expand=expand
        self.preferences=QtCore.QSettings('TripoMaxAI','Workspace')
        self.process=None
        self._buffer=b''
        self._pending=None
        self._serial=0
        self._disposed=False
        self._activated=False
        self._offset=0
        self._total=0
        self._rows=[]
        self.timeout=QtCore.QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self._timed_out)
        self._build()
        self.bridge_timer=QtCore.QTimer(self)
        self.bridge_timer.setInterval(1500)
        self.bridge_timer.timeout.connect(self._bridge_status)
        self.bridge_timer.start()
        self._bridge_status()

    def _build(self):
        layout=QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(5)
        layout.addWidget(help_heading('Studio','studio_text_native'))
        row=QtWidgets.QHBoxLayout()
        self.region=QtWidgets.QComboBox()
        self.region.addItem('国内 Studio','cn')
        self.region.addItem('国际 Studio · 待接入','ov')
        selected=self.preferences.value('studioSessionRegion','cn')
        self.region.setCurrentIndex(max(0,self.region.findData(selected)))
        self.region.currentIndexChanged.connect(self._region_changed)
        row.addWidget(self.region,1)
        setup=QtWidgets.QPushButton('会话设置')
        setup.clicked.connect(self._settings)
        row.addWidget(help_row(setup,'studio_session_settings'))
        self.diagnose=QtWidgets.QPushButton('连接诊断')
        self.diagnose.clicked.connect(lambda:self._request('session.diagnose',{}))
        row.addWidget(self.diagnose)
        layout.addLayout(row)
        row=QtWidgets.QHBoxLayout()
        self.login=QtWidgets.QPushButton('登录 / 打开 Studio')
        self.login.clicked.connect(lambda:self._request('session.open'))
        row.addWidget(help_row(self.login,'studio_session_login'),1)
        self.refresh=QtWidgets.QPushButton('连接 / 刷新')
        self.refresh.setProperty('primary',True)
        self.refresh.clicked.connect(lambda:self._load(0))
        row.addWidget(help_row(self.refresh,'studio_session_assets'),1)
        layout.addLayout(row)
        self.section_tabs=QtWidgets.QTabBar()
        self.section_tabs.setExpanding(True)
        self.section_tabs.addTab('AI 创建')
        self.section_tabs.addTab('资产')
        self.section_tabs.addTab('官网工具')
        layout.addWidget(self.section_tabs)
        self.sections=QtWidgets.QStackedWidget()
        layout.addWidget(self.sections,1)
        workbench=QtWidgets.QWidget()
        work_layout=QtWidgets.QVBoxLayout(workbench)
        work_layout.setContentsMargins(0,0,0,0)
        work_layout.setSpacing(5)
        target=QtWidgets.QHBoxLayout()
        target.addWidget(QtWidgets.QLabel('工作资产'))
        self.work_asset=QtWidgets.QComboBox()
        self.work_asset.addItem('不指定资产 / 新建','')
        target.addWidget(self.work_asset,1)
        work_layout.addLayout(target)
        grid=QtWidgets.QGridLayout()
        grid.setSpacing(5)
        self.workspace_buttons=[]
        for index,(label,module) in enumerate([
            ('模型创建','generate'),('部件拆分','segmentation'),('部件补全','fill-parts'),
            ('重拓扑','retopology'),('贴图','texture'),('局部重绘','texture-edit'),
            ('纹理放大','texture-upscale'),('PBR','texture-pbr'),('绑定 / 动画','rigging')]):
            button=QtWidgets.QPushButton(label)
            button.setMinimumHeight(38)
            button.clicked.connect(lambda _checked=False,module=module:self._open_workspace(module))
            self.workspace_buttons.append(button)
            grid.addWidget(help_row(button,'studio_workspace_entries'),index//3,index%3)
        work_layout.addLayout(grid)
        pending=QtWidgets.QHBoxLayout()
        for label in ('独立图片页','展UV'):
            button=QtWidgets.QPushButton(label+' · 待确认')
            button.setEnabled(False)
            pending.addWidget(help_row(button,'studio_workspace_pending'),1)
        work_layout.addLayout(pending)
        self.workspace_state=QtWidgets.QLabel('选择功能进入独立 Studio 工作台')
        self.workspace_state.setWordWrap(True)
        work_layout.addWidget(self.workspace_state)
        work_layout.addStretch()
        self.text_workflow=StudioTextWidget(self._request,self._import_text_result,
            lambda:self._pending is not None or self.region.currentData()!='cn',
            is_ready=lambda:self._session_ready and self.region.currentData()=='cn')
        self.sections.addWidget(self.text_workflow)
        assets_page=QtWidgets.QWidget()
        assets_layout=QtWidgets.QVBoxLayout(assets_page)
        assets_layout.setContentsMargins(0,0,0,0)
        assets_layout.setSpacing(5)
        self.sections.addWidget(assets_page)
        self.sections.addWidget(workbench)
        self.section_tabs.currentChanged.connect(self.sections.setCurrentIndex)
        filters=QtWidgets.QHBoxLayout()
        self.owner=QtWidgets.QComboBox()
        self.owner.addItem('我的资产','mine')
        self.owner.addItem('收藏资产','collected')
        self.kind=QtWidgets.QComboBox()
        for label,value in [('全部模型','all'),('智能网格','smart_mesh'),('已有贴图','textured'),('无贴图','untextured'),('已绑定','rigged')]:
            self.kind.addItem(label,value)
        self.owner.currentIndexChanged.connect(self._filter_changed)
        self.kind.currentIndexChanged.connect(self._filter_changed)
        filters.addWidget(self.owner,1)
        filters.addWidget(self.kind,1)
        assets_layout.addLayout(filters)
        self.tree=QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(['资产名称','模型版本','状态'])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tree.itemSelectionChanged.connect(self._selection_changed)
        self.tree.itemDoubleClicked.connect(lambda *_:self._open_selected_workspace())
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0,QtWidgets.QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1,QtWidgets.QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(2,QtWidgets.QHeaderView.ResizeToContents)
        assets_layout.addWidget(self.tree,1)
        pager=QtWidgets.QHBoxLayout()
        self.previous=QtWidgets.QPushButton('上一页')
        self.previous.clicked.connect(lambda:self._load(max(0,self._offset-20)))
        self.page=QtWidgets.QLabel('尚未读取')
        self.next=QtWidgets.QPushButton('下一页')
        self.next.clicked.connect(lambda:self._load(self._offset+20))
        pager.addWidget(self.previous)
        pager.addWidget(self.page,1)
        pager.addWidget(self.next)
        assets_layout.addLayout(pager)
        self.selection=QtWidgets.QLabel('未选择资产')
        self.selection.setWordWrap(True)
        self.selection.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        assets_layout.addWidget(self.selection)
        actions=QtWidgets.QHBoxLayout()
        self.download=QtWidgets.QPushButton('下载模型')
        self.download.setEnabled(False)
        self.send=QtWidgets.QPushButton('发送到 Max')
        self.send.setEnabled(False)
        actions.addWidget(help_row(self.download,'studio_session_export'),1)
        actions.addWidget(help_row(self.send,'studio_session_export'),1)
        assets_layout.addLayout(actions)
        self.open_asset=QtWidgets.QPushButton('在工作台打开选中资产')
        self.open_asset.clicked.connect(self._open_selected_workspace)
        assets_layout.addWidget(help_row(self.open_asset,'studio_workspace_entries'))
        row=QtWidgets.QHBoxLayout()
        bridge=QtWidgets.QPushButton('Bridge 状态与设置')
        bridge.clicked.connect(self._show_bridge)
        row.addWidget(help_row(bridge,'studio_session_bridge'),1)
        self.bridge_state=QtWidgets.QLabel()
        row.addWidget(self.bridge_state)
        layout.addLayout(row)
        self.status=QtWidgets.QLabel('尚未连接 Studio 会话')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.busy_bar=QtWidgets.QProgressBar()
        self.busy_bar.setFixedHeight(3)
        self.busy_bar.setTextVisible(False)
        self.busy_bar.hide()
        layout.addWidget(self.busy_bar)
        self._update_controls()

    def activate(self):
        if self._disposed or self._activated:return
        self._activated=True
        if self.region.currentData()=='cn':
            self._startup_assets=True
            self._request('text.jobs',{})
        else:self.status.setText('国际 Studio 会话尚未接入')

    def _busy(self,value):
        self.busy_bar.setVisible(value)
        self.busy_bar.setRange(0,0 if value else 100)
        self._update_controls()

    def _update_controls(self):
        busy=self._pending is not None
        cn=self.region.currentData()=='cn'
        self.region.setEnabled(not busy)
        self.diagnose.setEnabled(not busy and cn)
        self.owner.setEnabled(not busy and cn)
        self.kind.setEnabled(not busy and cn)
        self.login.setEnabled(not busy and cn)
        self.refresh.setEnabled(not busy and cn)
        self.work_asset.setEnabled(not busy and cn)
        for button in self.workspace_buttons:button.setEnabled(not busy and cn)
        self.open_asset.setEnabled(not busy and cn and bool(self.tree.selectedItems()))
        self.previous.setEnabled(not busy and cn and self._offset>0)
        self.next.setEnabled(not busy and cn and self._offset+len(self._rows)<self._total and len(self._rows)==20)
        if hasattr(self,'text_workflow'):self.text_workflow.sync_busy()

    def _region_changed(self,*_):
        self._session_ready=False
        self.preferences.setValue('studioSessionRegion',self.region.currentData())
        self._rows=[];self._offset=0;self._total=0
        self.tree.clear();self.work_asset.clear();self.work_asset.addItem('不指定资产 / 新建','');self.page.setText('尚未读取');self._selection_changed()
        self.status.setText('尚未连接国内 Studio' if self.region.currentData()=='cn' else '国际 Studio 会话尚未接入')
        self._update_controls()

    def _filter_changed(self,*_):
        if self._activated and self._pending is None:
            self._rows=[];self._offset=0;self._total=0
            self.tree.clear();self.page.setText('尚未读取');self._selection_changed()
            self._load(0)

    def _settings(self):
        if self._pending is not None:return
        dialog=QtWidgets.QDialog(self)
        dialog.setWindowTitle('Studio 会话设置')
        form=QtWidgets.QFormLayout(dialog)
        python=QtWidgets.QLineEdit(self.preferences.value('studioSessionPython',find_external_python()))
        chooser=QtWidgets.QWidget()
        row=QtWidgets.QHBoxLayout(chooser)
        row.setContentsMargins(0,0,0,0)
        row.addWidget(python,1)
        browse=QtWidgets.QPushButton('选择…')
        def choose():
            path,_=QtWidgets.QFileDialog.getOpenFileName(dialog,'选择外部 Python',python.text(),'Python (python.exe pythonw.exe);;所有文件 (*)')
            if path:python.setText(path)
        browse.clicked.connect(choose)
        row.addWidget(browse)
        form.addRow('外部 Python',help_row(chooser,'studio_session_settings'))
        port=QtWidgets.QSpinBox()
        port.setRange(1024,65535)
        port.setValue(int(self.preferences.value('studioSessionPort',9223)))
        form.addRow('本机 CDP 端口',port)
        buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save|QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        result=dialog.exec_() if hasattr(dialog,'exec_') else dialog.exec()
        if result:
            executable=Path(python.text().strip())
            if not executable.is_file() or executable.name.lower() not in {'python.exe','pythonw.exe','python','python3'}:
                QtWidgets.QMessageBox.warning(self,'Studio 会话设置','请选择有效的外部 Python 可执行文件。')
            else:
                self.preferences.setValue('studioSessionPython',str(executable))
                self.preferences.setValue('studioSessionPort',port.value())
                self._stop_worker()
                self._session_ready=False
                self._update_controls()
                self.status.setText('会话设置已保存，点击连接 / 刷新资产。')
        dialog.deleteLater()

    def _ensure_worker(self):
        if self.process is not None and self.process.state()!=QtCore.QProcess.NotRunning:return True
        if self.process is not None:self._stop_worker()
        executable=self.preferences.value('studioSessionPython',find_external_python())
        if not executable or not Path(executable).is_file():
            self.status.setText('没有找到外部 Python，请在会话设置中选择。')
            return False
        worker=Path(__file__).resolve().parents[1]/'studio_worker.py'
        process=QtCore.QProcess(self)
        process.setProgram(executable)
        process.setArguments(['-u',str(worker),'--port',str(self.preferences.value('studioSessionPort',9223)),'--data-root',str(self.data_root)])
        process.readyReadStandardOutput.connect(self._read_worker)
        # Do not display upstream tracebacks: they may contain signed URLs.
        process.readyReadStandardError.connect(lambda:process.readAllStandardError())
        process.errorOccurred.connect(self._worker_error)
        process.finished.connect(self._worker_finished)
        self.process=process
        self._buffer=b''
        process.started.connect(self._send_pending)
        process.start()
        return True

    def _request(self,action,payload=None):
        if self._disposed or self._pending is not None or self.region.currentData()!='cn':return
        self._serial+=1
        self._pending={'id':self._serial,'region':'cn','action':action,'payload':payload or {}}
        self._busy(True)
        self.status.setText('正在诊断 Studio 连接…' if action=='session.diagnose' else '正在执行 Studio 任务…' if action.startswith('text.') else '正在打开 Studio 工作台…' if action in {'session.open','session.workspace'} else '正在读取 Studio 资产…')
        if not self._ensure_worker():
            self._pending=None;self._busy(False);return
        if self.process.state()==QtCore.QProcess.Running:self._send_pending()
        self.timeout.start(125000 if action in {'text.submit','text.export'} else 180000 if action=='text.download' else 45000)

    def _send_pending(self):
        if self.process is None or self._pending is None or self._pending.get('_sent'):return
        command={k:v for k,v in self._pending.items() if k!='_sent'}
        self._pending['_sent']=True
        self.process.write((json.dumps(command,ensure_ascii=True)+'\n').encode('utf-8'))

    def _read_worker(self):
        if self.process is None:return
        self._buffer+=bytes(self.process.readAllStandardOutput())
        if len(self._buffer)>2*1024*1024:
            self._fail('会话返回数据过大。');self._stop_worker();return
        while b'\n' in self._buffer:
            line,self._buffer=self._buffer.split(b'\n',1)
            try:result=json.loads(line)
            except (ValueError,UnicodeError):continue
            if not isinstance(result,dict) or result.get('event')=='ready':continue
            if self._pending is None or result.get('id')!=self._pending['id']:continue
            pending=self._pending;self._pending=None;self.timeout.stop();self._busy(False)
            if not result.get('ok') and (result.get('error') in {'session_unavailable','authentication_or_permission_required','wrong_region','client_unavailable','page_not_ready','cdp_port_busy','edge_opened_cdp_not_ready','workspace_connection_failed'} or pending['action']=='assets.list'):
                self._session_ready=False
                self._update_controls()
            if pending['action']=='session.diagnose' and result.get('ok'):
                info=result.get('data',{}).get('diagnostic',{})
                ready=info.get('cdpReady',False)
                if not ready:self._session_ready=False
                message='CDP：'+('可连接' if ready else '不可连接')+'\n端口：'+str(info.get('port'))+'\n'
                if not ready:message+='端口占用：'+('未占用，可启动独立 Edge' if info.get('portFree') else '已占用或无法绑定')+'\n'
                message+='国内 Studio 页面数：'+str(info.get('domesticPageCount',0))+'\n'
                message+='websocket-client：'+('可用' if info.get('websocketClientAvailable') else '缺失')+'\n'
                message+='Python：'+str(info.get('pythonExecutable',''))+'\n'
                message+='登录状态请在独立 Studio 中确认，再点击连接 / 刷新。'
                self.status.setText('连接诊断：'+('CDP 可用' if ready else 'CDP 不可用'))
                self._update_controls()
                QtWidgets.QMessageBox.information(self,'Studio 连接诊断',message)
                continue
            if pending['action'].startswith('text.'):
                self.text_workflow.handle(pending['action'],result)
                self.status.setText('Studio 任务记录已更新' if result.get('ok') else 'Studio 任务未完成，详情见任务状态')
                if pending['action']=='text.jobs' and self._startup_assets:
                    self._startup_assets=False
                    QtCore.QTimer.singleShot(0,lambda:self._load(0) if not self._disposed else None)
                continue
            if not result.get('ok'):
                message=result.get('message') if result.get('error')=='session_unavailable' else ERROR_LABELS.get(result.get('error'),'Studio 会话返回异常。')
                self.status.setText(message+('（保留上次列表）' if self._rows else ''))
                continue
            if pending['action'] in {'session.open','session.workspace'}:
                if result.get('data',{}).get('browserState')=='opened_login_manually':self._session_ready=False
                self._update_controls()
                state=result.get('data',{}).get('browserState')
                if state=='workspace_opened':
                    self.workspace_state.setText('已打开对应 Studio 工作台')
                    self.status.setText('工作台已切换并置前，后续操作在独立 Studio 中进行。')
                elif state=='already_open':self.status.setText('独立 Studio 窗口已置前。')
                else:self.status.setText('已打开独立 Edge；请手动登录后重新点击工作台功能。')
            elif pending['action']=='assets.list':self._render(result.get('data',{}),pending['payload']['offset'])

    def _load(self,offset):
        self._request('assets.list',{'type':self.kind.currentData(),'asset_type':self.owner.currentData(),'offset':offset,'size':20})

    def _render(self,data,offset):
        rows=data.get('projects')
        if not isinstance(rows,list):self._fail('资产列表格式异常。');return
        self._session_ready=True
        self._rows=rows;self._offset=offset
        total=data.get('total')
        self._total=int(total) if isinstance(total,(int,float)) and total>=0 else offset+len(rows)
        self.tree.clear()
        old_asset=self.work_asset.currentData()
        self.work_asset.clear();self.work_asset.addItem('不指定资产 / 新建','')
        for asset in rows:
            self.work_asset.addItem(asset.get('name') or '未命名资产',asset.get('project_id',''))
            op=asset.get('operator') or {}
            version=op.get('model_version') or '—'
            version={'Nexus-v2.0-20260801':'P2','Nexus-v1.0-20260214':'P1','v3.1-20260211':'H3.1','v3.0-20250812':'H3.0'}.get(version,version)
            item=QtWidgets.QTreeWidgetItem([asset.get('name') or '未命名资产',version,STATUS_LABELS.get(op.get('status'),op.get('status') or '—')])
            item.setData(0,QtCore.Qt.UserRole,asset)
            self.tree.addTopLevelItem(item)
        self.work_asset.setCurrentIndex(max(0,self.work_asset.findData(old_asset)))
        self.page.setText('%d–%d / %d'%(offset+1 if rows else 0,offset+len(rows),self._total))
        self.status.setText('已连接国内 Studio · 本页 %d 项'%len(rows))
        self._selection_changed();self._update_controls()

    def _selection_changed(self):
        selected=self.tree.selectedItems()
        if not selected:
            self.selection.setText('未选择资产')
            if hasattr(self,'open_asset'):self.open_asset.setEnabled(False)
            return
        asset=selected[0].data(0,QtCore.Qt.UserRole)
        if hasattr(self,'open_asset'):self.open_asset.setEnabled(self._pending is None and self.region.currentData()=='cn')
        index=self.work_asset.findData(asset.get('project_id',''))
        if index>=0:self.work_asset.setCurrentIndex(index)
        labels=[label for label,key in [('智能网格','smart_mesh'),('已贴图','textured'),('已拆分','segmented'),('已绑定','rigged')] if asset.get('flags',{}).get(key)]
        self.selection.setText('项目：'+asset.get('project_id','')+(' · '+' / '.join(labels) if labels else ''))

    def _open_workspace(self,module):
        self._request('session.workspace',{'module':module,'project_id':self.work_asset.currentData() or ''})

    def _open_selected_workspace(self):
        if not self.tree.selectedItems():return
        self._open_workspace('generate')

    def _import_text_result(self,path):
        try:
            self.bridge.import_local_result(path,self.data_root/'studio_tasks'/'cn'/'downloads')
            self.status.setText('已加入原版 Bridge 导入队列；实际导入结果请在 Max 中确认。')
        except Exception:
            self.status.setText('导入未能加入队列，请检查下载文件及 Bridge 状态。')

    def _bridge_status(self):
        if not self._disposed:self.bridge_state.setText('Bridge：'+self.bridge.snapshot()['state'])

    def _show_bridge(self):
        try:self.bridge.show_original_panel()
        except Exception:self.status.setText('Bridge 设置打开失败，请查看 Max 日志。')
        self._bridge_status()

    def _fail(self,message):
        self._pending=None;self.timeout.stop();self._busy(False);self.status.setText(message)

    def _worker_error(self,*_):
        self._session_ready=False
        if not self._disposed:self._fail('外部会话进程无法运行，请检查 Python 设置与依赖。')

    def _worker_finished(self,*_):
        self._session_ready=False
        if self._pending is not None and not self._disposed:self._fail('外部会话进程已退出，请检查 Python 设置与依赖。')
        elif not self._disposed:self._update_controls()

    def _timed_out(self):
        self._session_ready=False
        submitting=self._pending is not None and self._pending['action'] in {'text.submit','text.export'}
        self._fail('提交超时，结果未知；点击任务历史核对，不要重新生成。' if submitting else '读取超时；没有重新提交请求，请检查会话后手动刷新。')
        if submitting:self.text_workflow.state.setText('提交结果未知；点击任务历史读取持久化记录，再核对 Studio 任务。')
        self._stop_worker()

    def _stop_worker(self):
        self.timeout.stop()
        if self.process is not None:
            process=self.process;self.process=None
            for signal in (process.started,process.finished,process.errorOccurred,process.readyReadStandardOutput,process.readyReadStandardError):
                try:signal.disconnect()
                except (RuntimeError,TypeError):pass
            if process.state()!=QtCore.QProcess.NotRunning:process.kill()
            process.finished.connect(lambda *_:process.deleteLater())
            if process.state()==QtCore.QProcess.NotRunning:process.deleteLater()
        self._buffer=b''

    def dispose(self):
        self._disposed=True;self._pending=None
        self.text_workflow.dispose()
        self.bridge_timer.stop();self._stop_worker()
