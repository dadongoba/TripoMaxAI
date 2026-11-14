"""Native Studio asset browser; external session process, no Max WebEngine."""
import json
import os
import shutil
import sys
import time
from pathlib import Path
try:
    from PySide6 import QtCore, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtWidgets
from .help import help_row, help_heading
from .studio_text import STAGES, StudioTextWidget
from ..bridge_autoconnect import (AutoConnectPolicy, BUSY_RECHECK_SECONDS,
                                  SERVICE_COOLDOWN_SECONDS)
from ..login_scripts import LOGIN_ACTIONS
from .account_page import AccountPage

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
    "wrong_region":"当前调试页面与所选 Studio 区域不一致。","request_failed":"资产读取失败，请检查会话与网络。",
    "business_error":"Studio 拒绝了本次读取，请在官网检查账号状态。",
    "workspace_navigation_failed":"工作台未能切换，请检查网页是否有未保存编辑或页面尚未就绪。",
    "workspace_focus_failed":"工作台已处理，但窗口未能置前，请手动切换到独立 Edge。",
    "studio_page_not_unique":"请在独立调试窗口只保留一个对应区域的 Studio 页面。",
    "cdp_unavailable":"调试端口不可用，请检查会话设置。","edge_not_found":"没有找到 Microsoft Edge。",
    "session_command_failed":"会话进程执行失败。","invalid_command":"会话命令参数无效。",
    "trigger_not_found":"官网页面未找到「发送至 3D 软件」入口，请确认已登录并停留在工作台页。",
    "popover_not_ready":"官网 DCC 菜单尚未展开，请稍后重试或手动点击「发送至 3D 软件」。",
    "dcc_row_not_found":"官网 DCC 菜单中没有 3ds Max 项，官网可能已改版。",
    "switch_off_failed":"官网 3ds Max 开关未能重置，请手动在「发送至 3D 软件」中关闭再打开。",
    "invalid_background_options":"后台会话参数无效，请检查会话设置。",
    "dom_changed":"官网登录页结构已变化，已转人工登录窗口。",
    "rate_limited":"官网提示操作过于频繁，请稍后在窗口中登录。",
    "invalid_phone":"手机号格式不正确。","invalid_code_format":"请输入 6 位数字验证码。",
    "value_not_applied":"官网输入框未能接收本次输入，已转人工登录窗口。"}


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
    @staticmethod
    def _bool_setting(value,default):
        if value is None:return default
        if isinstance(value,bool):return value
        return str(value).strip().lower() in {'1','true','yes','on'}

    def __init__(self,bridge,data_root,expand,default_region='cn',parent=None,open_bridge=None):
        super().__init__(parent)
        self.bridge=bridge
        self.open_bridge=open_bridge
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
        self._export_job=None
        self._export_mode=None
        self._current_asset=None
        self.background_mode=self._bool_setting(self.preferences.value('studioSessionBackgroundMode',False),False)
        self.keep_browser=self._bool_setting(self.preferences.value('studioSessionKeepBrowser',False),False)
        self.auto_bridge_enabled=self._bool_setting(self.preferences.value('studioSessionAutoBridge',True),True)
        self._auto=AutoConnectPolicy(self.auto_bridge_enabled)
        self.auto_timer=QtCore.QTimer(self)
        self.auto_timer.setSingleShot(True)
        self.auto_timer.timeout.connect(self._auto_tick)
        self._background_snapshot=None
        self._revalidate_notified=False
        self.timeout=QtCore.QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self._timed_out)
        self._build()
        self.account_page=AccountPage(request=self._login_request,reveal=self._login_reveal,
                                      success=self._login_success,manual_open=self._login_manual_open,
                                      region=self.region.currentData())
        self.export_timer=QtCore.QTimer(self)
        self.export_timer.setInterval(8000)
        self.export_timer.timeout.connect(self._poll_export)
        self.bridge_timer=QtCore.QTimer(self)
        self.bridge_timer.setInterval(1500)
        self.bridge_timer.timeout.connect(self._bridge_status)
        self.bridge_timer.start()
        self._bridge_status()
        self._update_auto_state()

    def _build(self):
        layout=QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(5)
        layout.addWidget(help_heading('Studio','studio_text_native'))
        row=QtWidgets.QHBoxLayout()
        self.region=QtWidgets.QComboBox()
        self.region.addItem('国内 Studio','cn')
        self.region.addItem('国际 Studio · 只读会话','ov')
        selected=self.preferences.value('studioSessionRegion','cn')
        self.region.setCurrentIndex(max(0,self.region.findData(selected)))
        self.region.currentIndexChanged.connect(self._region_changed)
        row.addWidget(help_row(self.region,'studio_intl'),1)
        setup=QtWidgets.QPushButton('会话设置')
        setup.clicked.connect(self._settings)
        row.addWidget(help_row(setup,'studio_session_settings'))
        self.diagnose=QtWidgets.QPushButton('连接诊断')
        self.diagnose.clicked.connect(lambda:self._request('session.diagnose',{}))
        row.addWidget(self.diagnose)
        layout.addLayout(row)
        row=QtWidgets.QHBoxLayout()
        self.login=QtWidgets.QPushButton('登录 / 打开 Studio')
        self.login.clicked.connect(lambda:self._request('session.login' if self.background_mode else 'session.open'))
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
        self.download.clicked.connect(lambda:self._start_export('download'))
        self.send=QtWidgets.QPushButton('发送到 Max')
        self.send.setEnabled(False)
        self.send.clicked.connect(lambda:self._start_export('send'))
        actions.addWidget(help_row(self.download,'studio_session_export'),1)
        actions.addWidget(help_row(self.send,'studio_session_export'),1)
        assets_layout.addLayout(actions)
        self.export_current=QtWidgets.QPushButton('导出当前模型到 Max')
        self.export_current.clicked.connect(self._export_current_model)
        assets_layout.addWidget(help_row(self.export_current,'studio_session_export_current'))
        self.export_state=QtWidgets.QLabel('导出：未开始')
        self.export_state.setWordWrap(True)
        self.export_state.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        assets_layout.addWidget(self.export_state)
        self.open_asset=QtWidgets.QPushButton('在工作台打开选中资产')
        self.open_asset.clicked.connect(self._open_selected_workspace)
        assets_layout.addWidget(help_row(self.open_asset,'studio_workspace_entries'))
        row=QtWidgets.QHBoxLayout()
        bridge=QtWidgets.QPushButton('导入服务')
        bridge.clicked.connect(self._show_bridge)
        row.addWidget(help_row(bridge,'studio_session_bridge'),1)
        self.bridge_connect=QtWidgets.QPushButton('立即连接 3ds Max')
        self.bridge_connect.clicked.connect(self._manual_bridge_connect)
        row.addWidget(help_row(self.bridge_connect,'studio_session_bridge_connect'),1)
        self.bridge_state=QtWidgets.QLabel()
        row.addWidget(self.bridge_state)
        layout.addLayout(row)
        self.auto_state=QtWidgets.QLabel(self._auto.describe())
        self.auto_state.setWordWrap(True)
        layout.addWidget(self.auto_state)
        self.background_state=QtWidgets.QLabel('后台会话：未启用（在会话设置中开启）')
        self.background_state.setWordWrap(True)
        layout.addWidget(self.background_state)
        background_row=QtWidgets.QHBoxLayout()
        self.reveal_button=QtWidgets.QPushButton('显示窗口')
        self.reveal_button.clicked.connect(lambda:self._request('session.reveal'))
        self.background_button=QtWidgets.QPushButton('收回后台')
        self.background_button.clicked.connect(lambda:self._request('session.background'))
        self.relogin_button=QtWidgets.QPushButton('重新打开登录窗口')
        self.relogin_button.clicked.connect(lambda:self._request('session.login'))
        for button in (self.reveal_button,self.background_button,self.relogin_button):
            background_row.addWidget(button,1)
        layout.addLayout(background_row)
        self.close_browser_button=QtWidgets.QPushButton('退出后台会话（关闭隐藏的 Edge）')
        self.close_browser_button.clicked.connect(self._close_background_browser)
        layout.addWidget(help_row(self.close_browser_button,'studio_background_mode'))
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
        else:self.status.setText('国际 Studio 只读会话已就绪；点击「连接 / 刷新」读取资产。')

    def _busy(self,value):
        self.busy_bar.setVisible(value)
        self.busy_bar.setRange(0,0 if value else 100)
        self._update_controls()

    def _update_controls(self):
        busy=self._pending is not None
        cn=self.region.currentData()=='cn'
        # 会话、诊断、工作台导航与资产列表两区开放；付费生成/导出仍限国内区。
        self.region.setEnabled(not busy)
        self.diagnose.setEnabled(not busy)
        if hasattr(self,'bridge_connect'):self.bridge_connect.setEnabled(not busy and cn)
        self.owner.setEnabled(not busy)
        self.kind.setEnabled(not busy)
        self.login.setEnabled(not busy)
        self.refresh.setEnabled(not busy)
        self.work_asset.setEnabled(not busy)
        for button in self.workspace_buttons:button.setEnabled(not busy)
        self.open_asset.setEnabled(not busy and bool(self.tree.selectedItems()))
        export_ready=(not busy and cn and self._session_ready
                      and bool(self.tree.selectedItems()) and not self._export_blocking())
        self.download.setEnabled(export_ready)
        self.send.setEnabled(export_ready)
        if hasattr(self,'export_current'):
            self.export_current.setEnabled(not busy and cn and self._session_ready and not self._export_blocking())
        self.previous.setEnabled(not busy and self._offset>0)
        self.next.setEnabled(not busy and self._offset+len(self._rows)<self._total and len(self._rows)==20)
        if hasattr(self,'text_workflow'):self.text_workflow.sync_busy()
        if hasattr(self,'reveal_button'):
            enabled=self.background_mode and not busy
            for button in (self.reveal_button,self.background_button,self.relogin_button,self.close_browser_button):
                button.setEnabled(enabled)
            if not self.background_mode:
                self.background_state.setText('后台会话：未启用（在会话设置中开启）')

    def _region_changed(self,*_):
        page=getattr(self,'account_page',None)
        if page is not None:page.set_region(self.region.currentData())
        self._session_ready=False
        self._auto.login_lost()
        self._auto_schedule(None)
        self._update_auto_state()
        self._reset_export()
        self.preferences.setValue('studioSessionRegion',self.region.currentData())
        self._rows=[];self._offset=0;self._total=0
        self.tree.clear();self.work_asset.clear();self.work_asset.addItem('不指定资产 / 新建','');self.page.setText('尚未读取');self._selection_changed()
        self.status.setText('尚未连接国内 Studio' if self.region.currentData()=='cn' else '国际 Studio 只读会话：点击「连接 / 刷新」读取资产')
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
        mode=QtWidgets.QCheckBox('后台运行（窗口和任务栏都不显示）')
        mode.setChecked(self.background_mode)
        form.addRow('后台会话',help_row(mode,'studio_background_mode'))
        keep=QtWidgets.QCheckBox('退出插件后保留后台浏览器')
        keep.setChecked(self.keep_browser)
        form.addRow('保留进程',keep)
        auto=QtWidgets.QCheckBox('登录后自动连接 3ds Max（断联自动重试）')
        auto.setChecked(self.auto_bridge_enabled)
        form.addRow('自动连接',auto)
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
                was_enabled=self.background_mode
                self.preferences.setValue('studioSessionPython',str(executable))
                self.preferences.setValue('studioSessionPort',port.value())
                self.preferences.setValue('studioSessionBackgroundMode',mode.isChecked())
                self.preferences.setValue('studioSessionKeepBrowser',keep.isChecked())
                self.preferences.setValue('studioSessionAutoBridge',auto.isChecked())
                self.background_mode=mode.isChecked()
                self.keep_browser=keep.isChecked()
                self.auto_bridge_enabled=auto.isChecked()
                delay=self._auto.set_enabled(self.auto_bridge_enabled)
                self._auto_schedule(delay)
                if was_enabled and not self.background_mode:
                    # Turning the switch off must never leave an invisible window behind.
                    try:
                        from .. import studio_background as background
                        background.reveal(self.data_root)
                        background.update(self.data_root,enabled=False,shuttingDown=False)
                    except Exception:pass
                self._stop_worker()
                self._session_ready=False
                self._auto.login_lost()
                self._auto_schedule(None)
                self._update_auto_state()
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
        arguments=['-u',str(worker),'--port',str(self.preferences.value('studioSessionPort',9223)),'--data-root',str(self.data_root)]
        if self.background_mode:arguments.append('--background-mode')
        if self.keep_browser:arguments.append('--keep-browser')
        process.setArguments(arguments)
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
        if self._disposed or self._pending is not None:return
        region=self.region.currentData()
        if region not in ('cn','ov'):return
        if region=='ov' and (action.startswith('text.') or action.startswith('asset.')):
            self.status.setText('国际 Studio 暂不开放生成与导出：协议尚未完成运行时验收。')
            return
        if region=='ov' and action=='session.bridge_connect':
            self.status.setText('国际 Studio 暂不开放 Bridge 连接：仅在已验证的国内会话中启用。')
            return
        self._serial+=1
        self._pending={'id':self._serial,'region':region,'action':action,'payload':payload or {}}
        self._busy(True)
        background_messages={'session.reveal':'正在显示 Studio 窗口…','session.background':'正在收回后台…',
            'session.close_browser':'正在退出后台会话…','session.login':'正在打开登录窗口…',
            'session.attach':'正在启动后台会话…','session.background_status':'正在检查后台会话…',
            'session.login_probe':'正在核对官网登录页结构…',
            'session.login_send_code':'正在由官网页面发送验证码…',
            'session.login_verify_code':'正在由官网页面提交验证码…',
            'session.login_password':'正在由官网页面提交邮箱与密码…'}
        if action in background_messages:
            self.status.setText(background_messages[action])
        else:
            self.status.setText('正在打开 3ds Max Bridge 连接窗口…' if action=='session.bridge_connect' else '正在读取官网当前模型…' if action=='session.current_asset' else '正在诊断 Studio 连接…' if action=='session.diagnose' else '正在创建 Studio 导出…' if action=='asset.export' else '正在下载导出结果…' if action=='asset.download' else '正在执行 Studio 任务…' if action.startswith('text.') or action=='asset.query' else '正在打开 Studio 工作台…' if action in {'session.open','session.workspace','session.login'} else '正在读取 Studio 资产…')
        if not self._ensure_worker():
            self._pending=None;self._busy(False);return
        if self.process.state()==QtCore.QProcess.Running:self._send_pending()
        self.timeout.start(125000 if action in {'text.submit','text.export','asset.export'} else 180000 if action in {'text.download','asset.download'} else 45000)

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
            if result.get('event')=='background_state':
                self._on_background_state(result.get('data') or {})
                continue
            if self._pending is None or result.get('id')!=self._pending['id']:continue
            pending=self._pending;self._pending=None;self.timeout.stop();self._busy(False)
            if not result.get('ok') and (result.get('error') in {'session_unavailable','authentication_or_permission_required','wrong_region','client_unavailable','page_not_ready','cdp_port_busy','edge_opened_cdp_not_ready','workspace_connection_failed'} or pending['action']=='assets.list'):
                self._session_ready=False
                self._update_controls()
            if pending['action'] in LOGIN_ACTIONS:
                self.account_page.on_reply(pending['action'],result)
                continue
            if pending['action']=='session.diagnose' and result.get('ok'):
                info=result.get('data',{}).get('diagnostic',{})
                ready=info.get('cdpReady',False)
                if not ready:self._session_ready=False
                message='CDP：'+('可连接' if ready else '不可连接')+'\n端口：'+str(info.get('port'))+'\n'
                if not ready:message+='端口占用：'+('未占用，可启动独立 Edge' if info.get('portFree') else '已占用或无法绑定')+'\n'
                message+=('国内' if info.get('region','cn')=='cn' else '国际')+' Studio 页面数：'+str(info.get('studioPageCount',info.get('domesticPageCount',0)))+'\n'
                message+='websocket-client：'+('可用' if info.get('websocketClientAvailable') else '缺失')+'\n'
                message+='Python：'+str(info.get('pythonExecutable',''))+'\n'
                message+='登录状态请在独立 Studio 中确认，再点击连接 / 刷新。'
                self.status.setText('连接诊断：'+('CDP 可用' if ready else 'CDP 不可用'))
                self._update_controls()
                QtWidgets.QMessageBox.information(self,'Studio 连接诊断',message)
                continue
            if pending['action']=='session.current_asset':
                data=result.get('data') or {}
                pid=data.get('project_id')
                if result.get('ok') and pid:
                    self._current_asset={'project_id':pid,'from_current':True,
                        'name':'官网当前模型 · '+str(data.get('module') or '')+' · '+str(pid)[:8]}
                    QtCore.QTimer.singleShot(0,self._confirm_current_export)
                else:
                    self.status.setText(ERROR_LABELS.get(result.get('error'),
                        '未能读取官网当前模型；请先在独立 Studio 中打开一个模型工作台页面。'))
                continue
            if pending['action']=='session.bridge_connect':
                self._auto_result(bool(result.get('ok')),result.get('error') or '')
                if result.get('ok'):
                    state=result.get('data',{}).get('state')
                    self.status.setText({'already_on':'3ds Max Bridge 窗口已打开，无需重复连接。',
                        'switched_on':'已打开 3ds Max 连接开关，请查看弹出的 Bridge 窗口。',
                        'recreated':'已重新建立 3ds Max Bridge 连接窗口。'}.get(state,'3ds Max Bridge 连接已触发，请在弹出的窗口中确认。'))
                else:
                    suffix='（自动连接已暂停，请重新登录 Studio）' if self._auto.fatal else ''
                    self.status.setText(ERROR_LABELS.get(result.get('error'),'未能打开 3ds Max Bridge 连接窗口。')+suffix)
                continue
            if pending['action'].startswith('text.'):
                self.text_workflow.handle(pending['action'],result)
                self.status.setText('Studio 任务记录已更新' if result.get('ok') else 'Studio 任务未完成，详情见任务状态')
                if pending['action']=='text.jobs' and self._startup_assets:
                    self._startup_assets=False
                    QtCore.QTimer.singleShot(0,lambda:self._load(0) if not self._disposed else None)
                continue
            if pending['action'].startswith('asset.'):
                self._handle_asset(pending['action'],result)
                continue
            if not result.get('ok'):
                message=result.get('message') if result.get('error')=='session_unavailable' else ERROR_LABELS.get(result.get('error'),'Studio 会话返回异常。')
                self.status.setText(message+('（保留上次列表）' if self._rows else ''))
                continue
            if pending['action'] in {'session.open','session.workspace','session.login'}:
                state=result.get('data',{}).get('browserState')
                if state=='opened_login_manually':self._session_ready=False
                self._update_controls()
                if state=='workspace_opened':
                    self.workspace_state.setText('已打开对应 Studio 工作台')
                    self.status.setText('工作台已切换并置前，后续操作在独立 Studio 中进行。')
                    self._on_login_ready()
                elif state=='already_open':
                    self.status.setText('独立 Studio 窗口已置前。')
                    self._on_login_ready()
                elif pending['action']=='session.login':
                    self.status.setText('已打开 Studio 登录窗口；登录完成后将自动尝试连接 3ds Max。')
                    self._on_login_ready()
                else:self.status.setText('已打开独立 Edge；请手动登录后重新点击工作台功能。')
            elif pending['action']=='assets.list':self._render(result.get('data',{}),pending['payload']['offset'])

    def _load(self,offset):
        self._request('assets.list',{'type':self.kind.currentData(),'asset_type':self.owner.currentData(),'offset':offset,'size':20})

    def _render(self,data,offset):
        rows=data.get('projects')
        if not isinstance(rows,list):self._fail('资产列表格式异常。');return
        self._session_ready=True
        self._on_login_ready()
        self.account_page.on_login_confirmed()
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
        self.status.setText('已连接%s Studio · 本页 %d 项'%('国内' if self.region.currentData()=='cn' else '国际',len(rows)))
        self._selection_changed();self._update_controls()
        # A successful assets.list is the login-complete criterion: put the
        # window back into the background without waiting for another click.
        self._revalidate_notified=False
        if self.background_mode and self._background_snapshot and not self._background_snapshot.get('hidden'):
            QtCore.QTimer.singleShot(0,self._idle_background)

    def _idle_background(self):
        if not self._disposed and self._pending is None and self.background_mode:
            self._request('session.background')

    def _selection_changed(self):
        selected=self.tree.selectedItems()
        if not selected:
            self.selection.setText('未选择资产')
            if hasattr(self,'open_asset'):self.open_asset.setEnabled(False)
            if hasattr(self,'download'):self._update_controls()
            return
        asset=selected[0].data(0,QtCore.Qt.UserRole)
        if hasattr(self,'open_asset'):self.open_asset.setEnabled(self._pending is None)
        index=self.work_asset.findData(asset.get('project_id',''))
        if index>=0:self.work_asset.setCurrentIndex(index)
        labels=[label for label,key in [('智能网格','smart_mesh'),('已贴图','textured'),('已拆分','segmented'),('已绑定','rigged')] if asset.get('flags',{}).get(key)]
        self.selection.setText('项目：'+asset.get('project_id','')+(' · '+' / '.join(labels) if labels else ''))

    def _selected_asset(self):
        items=self.tree.selectedItems()
        return items[0].data(0,QtCore.Qt.UserRole) if items else None

    def _export_active(self):
        return (self._export_job or {}).get('stage') in {'submitting','submission_unknown','queued','running'}

    def _export_blocking(self):
        return (self._export_job or {}).get('stage') in {'submitting','queued','running'}

    def _render_export(self,message=None):
        job=self._export_job
        if not job:
            self.export_state.setText('导出：未开始')
            self.export_timer.stop()
            return
        lines=['导出：'+STAGES.get(job.get('stage'),job.get('stage') or '未知')]
        if job.get('project_id'):lines.append('项目：'+job['project_id'])
        ops=job.get('operations') or []
        if ops and ops[0].get('operator_id'):lines.append('操作：'+ops[0]['operator_id'])
        if job.get('local_file'):lines.append('文件：'+job['local_file'])
        if message:lines.append(message)
        self.export_state.setText('\n'.join(lines))
        if job.get('stage') in {'queued','running'}:self.export_timer.start()
        else:self.export_timer.stop()

    def _export_current_model(self):
        if self.region.currentData()!='cn':
            self.status.setText('国际 Studio 暂不开放导出到 Max 工程。');return
        self._request('session.current_asset')

    def _confirm_current_export(self):
        if self._disposed or not self._current_asset:return
        asset=self._current_asset;self._current_asset=None
        self._start_export('send',asset)

    def _start_export(self,mode,asset=None):
        if self._pending is not None:return
        if self._export_active():
            if (self._export_job or {}).get('stage')!='submission_unknown':return
            answer=QtWidgets.QMessageBox.warning(self,'Studio 导出',
                '上次导出提交结果未知。请先在 Studio 核对是否已产生导出；确认没有后，才可重置本地状态。\n\n重置本地导出状态？',
                QtWidgets.QMessageBox.Yes|QtWidgets.QMessageBox.No,QtWidgets.QMessageBox.No)
            if answer!=QtWidgets.QMessageBox.Yes:return
            self._reset_export()
        if asset is None:asset=self._selected_asset()
        if not asset:
            self.status.setText('请先选择一个资产。');return
        project=asset.get('project_id') or ''
        if not project:
            self.status.setText('该资产没有可用的项目 ID。');return
        name=asset.get('name') or '未命名资产'
        detail=('下载后由插件直接交给内置 importer 导入队列，不经过 Bridge 小窗口或 60630 连接；加入队列不等于导入成功。' if mode=='send'
                else '完成后只下载到本地，不会自动导入 Max。')
        if asset.get('from_current'):detail+='\n目标来自官网当前打开的模型工作台页。' 
        answer=QtWidgets.QMessageBox.question(self,'Studio 资产导出',
            '将为「'+name+'」创建一次真实 Studio FBX 导出，可能消耗导出额度或计费。\n'+detail+'\n\n继续？',
            QtWidgets.QMessageBox.Yes|QtWidgets.QMessageBox.No,QtWidgets.QMessageBox.No)
        if answer!=QtWidgets.QMessageBox.Yes:return
        self._export_job=None;self._export_mode=mode
        self.export_state.setText('导出：正在创建…')
        self._request('asset.export',{'project_id':project})

    def _handle_asset(self,action,result):
        data=result.get('data') or {}
        if isinstance(data.get('job'),dict):self._export_job=data['job']
        if not result.get('ok'):
            error=result.get('error')
            if error=='submission_unknown':
                message='导出提交结果未知：请先在 Studio 核对导出记录，不要重复点击；本地记录会保留该任务。'
            elif error=='invalid_command':
                message='导出参数或本地任务 ID 无效：'+(result.get('message') or '')
            else:
                message=ERROR_LABELS.get(error,result.get('message') or 'Studio 导出未完成。')
            if result.get('code') is not None:message+=' 代码：'+str(result['code'])
            if result.get('httpStatus'):message+=' HTTP：'+str(result['httpStatus'])
            self._render_export(message)
            self.status.setText('Studio 导出未完成，详情见导出状态。')
            self._update_controls();return
        job=self._export_job or {}
        stage=job.get('stage')
        if action=='asset.download' and job.get('local_file'):
            if self._export_mode=='send':
                self._import_text_result(job['local_file'])
                self.export_state.setText('导出：已下载并加入 Bridge 导入队列\n文件：'+job['local_file'])
            else:
                self.export_state.setText('导出：已下载\n文件：'+job['local_file'])
            self.status.setText('Studio 导出结果已下载。')
            self._update_controls();return
        if stage=='success':
            self.export_state.setText('导出：完成，正在下载…')
            self._request('asset.download',{'job_id':job['id']});return
        if stage=='failed':
            self._render_export('导出失败：Studio 未返回可下载结果。')
            self._update_controls();return
        self._render_export()
        self.status.setText('Studio 导出已记录，完成后自动下载。')
        self._update_controls()

    def _poll_export(self):
        if self._disposed or self._pending is not None or not self.isVisible():return
        job=self._export_job or {}
        if job.get('stage') in {'queued','running'} and job.get('id'):
            self._request('asset.query',{'job_id':job['id']})

    def _reset_export(self):
        self.export_timer.stop()
        self._export_job=None;self._export_mode=None
        if hasattr(self,'export_state'):self.export_state.setText('导出：未开始')

    def _open_workspace(self,module):
        self._request('session.workspace',{'module':module,'project_id':self.work_asset.currentData() or ''})

    def _open_selected_workspace(self):
        if not self.tree.selectedItems():return
        self._open_workspace('generate')

    def _import_text_result(self,path):
        try:
            self.bridge.import_local_result(path,self.data_root/'studio_tasks'/self.region.currentData()/'downloads')
            self.status.setText('已加入内置导入队列；实际导入结果请在 Max 中确认。')
        except Exception as exc:
            self.status.setText('导入未能加入队列：'+str(exc)[:120])

    def _on_background_state(self,data):
        if self._disposed:return
        self._background_snapshot=data
        code=data.get('state','off')
        self.background_state.setText('后台会话：'+str(data.get('label') or code))
        if data.get('needsRevalidate'):
            self._session_ready=False
            self._auto.login_lost()
            self._auto_schedule(None)
            self._update_auto_state()
            if not self._revalidate_notified:
                self._revalidate_notified=True
                self.status.setText('会话已自动恢复，正在自动重新确认登录态并重连 Bridge；进行中的生成 / 导出不会被自动重跑。')
                if self._pending is None:
                    QtCore.QTimer.singleShot(0,lambda:self._load(0) if not self._disposed else None)
        elif code in {'port_busy','restart_limit','page_not_unique'}:
            self.status.setText('后台会话：'+str(data.get('label') or code)+'，可用「重新打开登录窗口」或「连接诊断」处理。')
        self._update_controls()

    def _close_background_browser(self):
        self._session_ready=False
        self._background_snapshot=None
        self.background_state.setText('后台会话：已退出')
        self._request('session.close_browser')

    def open_studio_url(self,url):
        """Entry point used by the URL router in background mode."""
        from urllib.parse import urlsplit
        modules={'generate','segmentation','fill-parts','retopology','texture',
            'texture-edit','texture-upscale','texture-pbr','rigging'}
        parts=[x for x in (urlsplit(str(url)).path or '').split('/') if x]
        if len(parts)>=2 and parts[0]=='workspace' and parts[1] in modules:
            project=parts[2] if len(parts)>2 else ''
            import re
            if project and not re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',project):
                project=''
            self._request('session.workspace',{'module':parts[1],'project_id':project,'reveal':True})
        else:self._request('session.login')

    def _bridge_status(self):
        if self._disposed:return
        state=self.bridge.snapshot()['state']
        self.bridge_state.setText('Bridge：'+state)
        connected=state=='已连接'
        listening=state in ('已连接','等待 Studio 连接')
        delay,action=self._auto.bridge_state(connected,listening,time.monotonic())
        if action=='ensure_service':self._ensure_service()
        if action=='connected' or (action=='idle' and not self._auto.armed):
            self._auto_schedule(None)
        elif delay is not None:self._auto_schedule(delay)
        if action in {'connected','idle','needs_login','retry_disconnect'}:
            self._update_auto_state()

    def _show_bridge(self):
        """Open the Import Service page inside the SINGLE TripoMaxAI dock."""
        try:
            if callable(self.open_bridge):self.open_bridge()
            else:self.status.setText('导入服务页未挂载，请点击主面板顶部「导入服务」页签。')
        except Exception:self.status.setText('导入服务设置打开失败，请查看 Max 日志。')
        self._bridge_status()

    # ------------------------------------------------------------------
    # Auto-connect watchdog: login-gated, idempotent, backoff retry
    # ------------------------------------------------------------------

    def _update_auto_state(self):
        if not self._disposed and hasattr(self,'auto_state'):
            self.auto_state.setText(self._auto.describe())

    def _auto_schedule(self,delay):
        if self._disposed:return
        if delay is None:self.auto_timer.stop()
        else:self.auto_timer.start(max(0,int(delay*1000)))

    def _auto_session_available(self):
        """Never start a browser on our own: only reuse an existing session."""
        if self._session_ready:return True
        return self.process is not None and self.process.state()==QtCore.QProcess.Running

    def _on_login_ready(self):
        """Login / Studio session confirmed -> attempt the DCC switch now."""
        if self._disposed or self.region.currentData()!='cn':return
        delay=self._auto.login_ready()
        self._auto_schedule(delay)
        self._update_auto_state()

    # ---- Plugin-side login relay (experiment branch) ----
    def _login_request(self,action,payload):
        if action not in LOGIN_ACTIONS or self._disposed:return
        if self._pending is not None:
            self.account_page.on_busy();return
        self._request(action,payload)

    def _login_reveal(self):
        """Automatic fallback: reuse an existing window, never launch one."""
        if self._disposed:return
        if self.process is not None and self.process.state()==QtCore.QProcess.Running:
            self._request('session.reveal')
        else:
            self.status.setText('官网登录页需要人工确认；请点账号页「在窗口中手动登录」。')

    def _login_manual_open(self):
        """Explicit user action: opening the login window is allowed here."""
        if self._disposed:return
        self._request('session.login' if self.background_mode else 'session.open')

    def _login_success(self):
        if self._disposed:return
        self._session_ready=False
        QtCore.QTimer.singleShot(0,lambda:self._load(0) if not self._disposed else None)
        QtCore.QTimer.singleShot(2500,self._login_hide_window)

    def _login_hide_window(self):
        if self._disposed or self._pending is not None or not self.background_mode:return
        self._request('session.background')

    def _auto_tick(self):
        if self._disposed or self.region.currentData()!='cn':return
        if self._pending is not None:
            self._auto_schedule(BUSY_RECHECK_SECONDS)
            return
        if not self._auto_session_available():
            # No session was ever opened by the user: stay silent, no browser.
            self._auto.login_lost()
            self._update_auto_state()
            return
        if not self._auto.mark_attempt(time.monotonic()):return
        self._update_auto_state()
        self._request('session.bridge_connect',{})
        if self._pending is None:
            # Worker unavailable: do not spin a tight retry loop; wait for the
            # user's next login before the watchdog is armed again.
            delay,_=self._auto.request_result(False,'session_unavailable',time.monotonic())
            self._auto_schedule(delay)
            self._update_auto_state()

    def _auto_result(self,ok,error=''):
        delay,action=self._auto.request_result(ok,error,time.monotonic())
        self._auto_schedule(delay)
        if action=='needs_login':
            self.status.setText('自动连接已暂停：请重新登录 Studio 后点「连接 / 刷新」。')
        self._update_auto_state()

    def _manual_bridge_connect(self):
        """Manual button: bypass the watchdog's wait, keep watching after."""
        if self._disposed or self._pending is not None:return
        self._auto.manual_retry()
        self._auto_schedule(None)
        self._update_auto_state()
        self._request('session.bridge_connect',{})

    def _ensure_service(self):
        """Idempotently heal the local 60630 service; never touches the web."""
        try:self.bridge.connect()
        except Exception as exc:
            if not self._disposed:
                self.status.setText('本机导入服务自愈失败：'+str(exc)[:120])
        self._auto_schedule(SERVICE_COOLDOWN_SECONDS)

    def _fail(self,message):
        self._pending=None;self.timeout.stop();self._busy(False);self.status.setText(message)

    def _worker_error(self,*_):
        self._session_ready=False
        self._auto.login_lost();self._auto_schedule(None)
        if not self._disposed:self._fail('外部会话进程无法运行，请检查 Python 设置与依赖。')

    def _worker_finished(self,*_):
        self._session_ready=False
        self._auto.login_lost();self._auto_schedule(None)
        if self._pending is not None and not self._disposed:self._fail('外部会话进程已退出，请检查 Python 设置与依赖。')
        elif not self._disposed:self._update_controls()

    def _timed_out(self):
        self._session_ready=False
        self._auto.login_lost()
        self._auto_schedule(None)
        action=self._pending['action'] if self._pending is not None else ''
        submitting=action in {'text.submit','text.export','asset.export'}
        self._fail('提交超时，结果未知；点击任务历史核对，不要重新生成。' if submitting else '读取超时；没有重新提交请求，请检查会话后手动刷新。')
        if submitting and action.startswith('text.'):
            self.text_workflow.state.setText('提交结果未知；点击任务历史读取持久化记录，再核对 Studio 任务。')
        if submitting and action.startswith('asset.'):
            if self._export_job:self._export_job['stage']='submission_unknown'
            self._render_export('提交超时，结果未知；请先在 Studio 核对导出记录，不要重复导出。')
            self._update_controls()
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
        self.auto_timer.stop()
        self._auto.login_lost()
        self.text_workflow.dispose()
        self.account_page.dispose()
        self.export_timer.stop()
        self.bridge_timer.stop();self._stop_worker()
        if self.background_mode and not self.keep_browser:
            # Local shutdown: the worker may already be gone, so never rely on it.
            try:
                from .. import studio_background as background
                background.close_browser(self.data_root)
            except Exception:pass
