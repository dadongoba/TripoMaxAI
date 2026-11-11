"""Native Studio text-model controls; explicit submit, query, export and import."""
from pathlib import Path
try:
    from PySide6 import QtCore,QtWidgets
except ImportError:
    from PySide2 import QtCore,QtWidgets
from .help import help_row,help_heading
from ..studio_text_workflow import MODEL_LABELS,validate_model

STAGES={'submitting':'提交中','submission_unknown':'提交结果未知','queued':'排队中','running':'处理中',
        'success':'完成','failed':'失败','expired':'已过期','banned':'受限','cancelled':'已取消'}


class StudioTextWidget(QtWidgets.QWidget):
    def __init__(self,request,import_result,is_busy,is_ready=None,parent=None):
        super().__init__(parent)
        self.request=request;self.import_result=import_result;self.is_busy=is_busy
        self.is_ready=is_ready or (lambda:False)
        self.jobs={};self.current=None;self._submitting=False
        self._build()
        self.poll=QtCore.QTimer(self)
        self.poll.setInterval(6000)
        self.poll.timeout.connect(self._poll)
        self.poll.start()

    def _combo(self,items):
        c=QtWidgets.QComboBox()
        for label,value in items:c.addItem(label,value)
        return c

    def _build(self):
        root=QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0,0,0,0);root.setSpacing(5)
        scroll=QtWidgets.QScrollArea();scroll.setWidgetResizable(True)
        content=QtWidgets.QWidget();layout=QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(0,0,0,0);layout.setSpacing(5);layout.setAlignment(QtCore.Qt.AlignTop)
        layout.addWidget(help_heading('Studio · 文生模型','studio_text_native'))
        self.family=QtWidgets.QTabBar();self.family.setObjectName('TripoGenerationTypes');self.family.setExpanding(True)
        self.family.addTab('高精度模型');self.family.addTab('智能拓扑网格')
        self.family.currentChanged.connect(self._family_changed)
        layout.addWidget(self.family)
        self.prompt=QtWidgets.QPlainTextEdit();self.prompt.setFixedHeight(86)
        self.prompt.setPlaceholderText('描述要生成的模型：主体、外观、材质、风格…')
        layout.addWidget(self.prompt)
        options=QtWidgets.QGroupBox('生成设置');form=QtWidgets.QFormLayout(options)
        self.version=QtWidgets.QComboBox();form.addRow('模型版本',help_row(self.version,'studio_text_native'))
        self.faces=QtWidgets.QSpinBox();self.faces.setRange(0,2000000);self.faces.setSpecialValueText('自适应')
        form.addRow('目标面数',self.faces)
        self.quad=QtWidgets.QCheckBox('四边面');form.addRow(self.quad)
        self.texture=QtWidgets.QCheckBox('生成贴图');self.texture.setChecked(True)
        self.pbr=QtWidgets.QCheckBox('生成 PBR');self.pbr.setChecked(True)
        self.pbr.toggled.connect(lambda value:self.texture.setChecked(True) if value else None)
        self.texture.toggled.connect(lambda value:self.pbr.setChecked(False) if not value else None)
        self.quality=self._combo([('标准','standard'),('精细','detailed'),('8K','extreme')])
        self.geometry=self._combo([('标准','standard'),('超清','detailed')])
        self.visibility=self._combo([('私有','private'),('公开','public')])
        self.parts=QtWidgets.QCheckBox('分部件生成');self.smart=QtWidgets.QCheckBox('智能低模')
        form.addRow(self.texture);form.addRow(self.pbr);form.addRow('贴图质量',self.quality)
        form.addRow('几何质量',self.geometry);form.addRow(self.parts);form.addRow(self.smart)
        form.addRow('模型可见性',help_row(self.visibility,'studio_text_native'))
        layout.addWidget(options)
        self._family_changed()
        self.version.currentIndexChanged.connect(self._version_changed)
        scroll.setWidget(content);root.addWidget(scroll,1)
        self.submit=QtWidgets.QPushButton('生成模型 · Studio')
        self.submit.setProperty('primary',True);self.submit.setMinimumHeight(36)
        self.submit.clicked.connect(self._submit)
        root.addWidget(help_row(self.submit,'studio_text_native'))
        self.connection_state=QtWidgets.QLabel('Studio 会话：未连接')
        root.addWidget(self.connection_state)
        history=QtWidgets.QHBoxLayout()
        self.history=QtWidgets.QComboBox();self.history.currentIndexChanged.connect(self._select_job)
        history.addWidget(self.history,1)
        self.reload=QtWidgets.QPushButton('任务历史');self.reload.clicked.connect(lambda:self.request('text.jobs',{}))
        history.addWidget(self.reload);root.addLayout(history)
        actions=QtWidgets.QGridLayout();actions.setSpacing(4)
        self.query=QtWidgets.QPushButton('查询进度');self.query.clicked.connect(lambda:self._action('text.query'))
        self.export=QtWidgets.QPushButton('创建 FBX 导出');self.export.clicked.connect(lambda:self._action('text.export'))
        self.download=QtWidgets.QPushButton('下载结果');self.download.clicked.connect(lambda:self._action('text.download'))
        self.import_button=QtWidgets.QPushButton('导入 Max');self.import_button.clicked.connect(self._import)
        self.recover=QtWidgets.QPushButton('接回任务 ID');self.recover.clicked.connect(self._recover)
        actions.addWidget(self.query,0,0);actions.addWidget(help_row(self.export,'studio_text_export'),0,1)
        actions.addWidget(self.download,1,0);actions.addWidget(self.import_button,1,1)
        actions.addWidget(help_row(self.recover,'studio_text_recover'),2,0,1,2)
        root.addLayout(actions)
        self.state=QtWidgets.QLabel('尚无 Studio 文生模型任务');self.state.setWordWrap(True)
        self.state.setTextFormat(QtCore.Qt.PlainText);self.state.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        root.addWidget(self.state)
        self.progress=QtWidgets.QProgressBar();self.progress.setFixedHeight(3);self.progress.setTextVisible(False)
        root.addWidget(self.progress)
        self.sync_busy()

    def _family_changed(self,*_):
        old=self.version.currentData() if hasattr(self,'version') else None
        self.version.clear()
        p=self.family.currentIndex()==1
        for version,label in MODEL_LABELS.items():
            if version.startswith('Nexus-')==p:self.version.addItem(label,version)
        self.version.setCurrentIndex(max(0,self.version.findData(old)))
        self._version_changed()

    def _version_changed(self,*_):
        p=self.family.currentIndex()==1
        for widget in (self.texture,self.pbr,self.quality,self.geometry,self.parts,self.smart):widget.setEnabled(not p)
        self.geometry.setEnabled(self.version.currentData()=='v3.1-20260211')
        if self.version.currentData()=='Nexus-v1.0-20260214':self.quad.setChecked(False);self.quad.setEnabled(False)
        else:self.quad.setEnabled(True)

    def _submit(self):
        if self.is_busy():return
        if not self.is_ready():
            self.state.setText('Studio 会话未连接，请先登录并连接会话。');return
        payload={'prompt':self.prompt.toPlainText().strip(),'model_version':self.version.currentData(),
            'face_limit':self.faces.value(),'quad':self.quad.isChecked(),'texture':self.texture.isChecked(),
            'pbr':self.pbr.isChecked(),'texture_quality':self.quality.currentData(),'geometry_quality':self.geometry.currentData(),
            'generate_parts':self.parts.isChecked(),'smart_poly':self.smart.isChecked(),'visibility':self.visibility.currentData()}
        try:validate_model(payload)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self,'Studio 参数',str(exc));return
        self.state.setText('正在提交到 Studio；请勿重复点击。')
        self.request('text.submit',payload)

    def _select_job(self,*_):
        self.current=self.jobs.get(self.history.currentData())
        self._render_job()

    def _render_job(self):
        job=self.current
        if job:
            ops=job.get('operations',[])
            self.state.setText(('文生模型' if job['kind']=='model' else 'FBX 导出')+' · '+STAGES.get(job['stage'],job['stage'])+
                '\n项目：'+(job.get('project_id') or '尚未取得')+
                ('\n操作：'+str(ops[0]['operator_id']) if ops else '')+
                ('\n服务进度：'+str(ops[0].get('progress')) if ops and ops[0].get('progress') is not None else '')+
                ('\n文件：'+job['local_file'] if job.get('local_file') else ''))
            waiting=job['stage'] in {'queued','running','submitting'}
            self.progress.setRange(0,0 if waiting else 100)
            if not waiting:self.progress.setValue(100 if job['stage']=='success' else 0)
        self.sync_busy()

    def sync_busy(self):
        busy=self.is_busy();ready=self.is_ready();job=self.current or {}
        self.connection_state.setText('Studio 会话：已连接' if ready else 'Studio 会话：未连接')
        self.submit.setEnabled(not busy and ready);self.reload.setEnabled(not busy)
        self.history.setEnabled(not busy)
        self.query.setEnabled(not busy and ready and bool(job.get('operations')))
        self.export.setEnabled(not busy and ready and job.get('kind')=='model' and job.get('stage')=='success')
        self.download.setEnabled(not busy and ready and job.get('kind')=='export' and job.get('stage')=='success')
        self.import_button.setEnabled(not busy and bool(job.get('local_file')))
        self.recover.setEnabled(not busy and ready and job.get('stage')=='submission_unknown')

    def _action(self,action):
        if self.current and not self.is_busy():self.request(action,{'job_id':self.current['id']})

    def handle(self,action,result):
        data=result.get('data') or {}
        selected=self.history.currentData()
        if 'jobs' in data:self.jobs={j['id']:j for j in data['jobs']}
        if 'job' in data:
            job=data['job'];self.jobs[job['id']]=job;selected=job['id']
        self.history.blockSignals(True);self.history.clear()
        for job in sorted(self.jobs.values(),key=lambda j:j['created_at'],reverse=True):
            self.history.addItem(('模型' if job['kind']=='model' else '导出')+' · '+STAGES.get(job['stage'],job['stage'])+' · '+job['id'][:8],job['id'])
        self.history.setCurrentIndex(max(0,self.history.findData(selected)));self.history.blockSignals(False)
        self._select_job()
        if not result.get('ok'):
            message=result.get('message') or {'submission_unknown':'提交结果未知，先核对 Studio 历史，再接回 ID；不要重新提交。',
                'authentication_or_permission_required':'登录已过期或权限不足，请检查 Studio 会话。',
                'business_error':'Studio 拒绝请求，请核对参数和账号权限。',
                'client_unavailable':'Studio 页面客户端尚未就绪，请加载并登录后连接 / 刷新。',
                'page_not_ready':'Studio 页面尚未就绪，请稍后连接 / 刷新。'}.get(result.get('error'),'Studio 请求未完成，请检查会话。')
            if result.get('code') is not None:message+=' 代码：'+str(result['code'])
            if result.get('httpStatus'):message+=' HTTP：'+str(result['httpStatus'])
            if result.get('fields'):message+=' 相关参数：'+', '.join(result['fields'])
            self.state.setText(message)
        self.sync_busy()

    def _poll(self):
        if self.isVisible() and self.is_ready() and not self.is_busy() and self.current and self.current['stage'] in {'queued','running'}:
            self._action('text.query')

    def _import(self):
        if self.current and self.current.get('local_file'):self.import_result(self.current['local_file'])

    def _recover(self):
        if not self.current or self.is_busy():return
        dialog=QtWidgets.QDialog(self);dialog.setWindowTitle('接回 Studio 任务')
        form=QtWidgets.QFormLayout(dialog)
        project=QtWidgets.QLineEdit(self.current.get('project_id') or '')
        operator=QtWidgets.QLineEdit()
        form.addRow('project_id',project);form.addRow('operator_id',operator)
        buttons=QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok|QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);form.addRow(buttons)
        accepted=dialog.exec_() if hasattr(dialog,'exec_') else dialog.exec()
        if accepted:self.request('text.recover',{'job_id':self.current['id'],'project_id':project.text().strip(),'operator_id':operator.text().strip()})
        dialog.deleteLater()

    def dispose(self):self.poll.stop()
