"""Lazy embedded Studio with persistent, region-separated WebEngine profiles.

Remote pages use only the original Studio Bridge. No Python/Max WebChannel is
exposed, and no API credential is passed into the browser.
"""
from pathlib import Path
import importlib
try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets
from .help import help_row, HelpButton

# 国内站 /zh/workspace/generate 实测返回 404；两区统一不带语言前缀。
# 证据：verification/studio-landing-paths-0.6.2.json
STUDIO_URLS = {"cn": "https://studio.tripo3d.com/workspace/generate",
               "ov": "https://studio.tripo3d.ai/workspace/generate"}

class StudioWebWidget(QtWidgets.QWidget):
    def __init__(self, bridge, data_root, expand, default_region="ov", parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self.data_root = Path(data_root) / "studio_browser"
        self.preferences = QtCore.QSettings("TripoMaxAI", "Workspace")
        self.expand = expand
        self._views = {}
        self._profiles = {}
        self._popups = []
        self._web = None
        self._disposed = False
        self._activated = False
        self._bridge_error = ""
        self._load_error = ""
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(4)
        toolbar = QtWidgets.QHBoxLayout()
        toolbar.setSpacing(4)
        self.region = QtWidgets.QComboBox()
        self.region.addItem("国内 Studio", "cn")
        self.region.addItem("国际 Studio", "ov")
        selected = self.preferences.value("studioRegion", default_region)
        self.region.setCurrentIndex(max(0,self.region.findData(selected)))
        toolbar.addWidget(self.region)
        for label, action in (("后退",self.back),("前进",self.forward),("原网页",self.restore_original),("刷新",self.reload),("放大",self.expand)):
            toolbar.addWidget(self._button(label,action))
        layout.addLayout(toolbar)
        tools = QtWidgets.QHBoxLayout()
        tools.setSpacing(4)
        tools.addWidget(self._button("在浏览器打开",self.open_external))
        tools.addWidget(self._button("导入服务设置",self.bridge.show_bridge_panel))
        self.zoom = QtWidgets.QComboBox()
        for percent in (60,75,90,100,110,125):
            self.zoom.addItem(str(percent)+"%",percent/100)
        self.zoom.setCurrentIndex(3)
        self.zoom.currentIndexChanged.connect(self._zoom_changed)
        tools.addWidget(self.zoom)
        self.focus_mode = QtWidgets.QCheckBox("精简显示")
        self.focus_mode.setChecked(self.preferences.value("studioFocusDisplayV2",False,type=bool))
        self.focus_mode.toggled.connect(self._focus_changed)
        tools.addWidget(self.focus_mode)
        tools.addWidget(HelpButton("studio_focus"))
        tools.addStretch()
        tools.addWidget(HelpButton("embedded_studio"))
        layout.addLayout(tools)
        self.address = QtWidgets.QLineEdit()
        self.address.setReadOnly(True)
        self.address.setPlaceholderText(STUDIO_URLS[self.region.currentData()])
        layout.addWidget(self.address)
        self.load_progress = QtWidgets.QProgressBar()
        self.load_progress.setRange(0,100)
        self.load_progress.setTextVisible(False)
        self.load_progress.setFixedHeight(3)
        layout.addWidget(self.load_progress)
        self.browser_stack = QtWidgets.QStackedWidget()
        self.placeholder = QtWidgets.QLabel("进入 Studio 模式后加载官网")
        self.placeholder.setAlignment(QtCore.Qt.AlignCenter)
        self.placeholder.setWordWrap(True)
        self.browser_stack.addWidget(self.placeholder)
        layout.addWidget(self.browser_stack,1)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        layout.addWidget(self.status)
        self.bridge_status = QtWidgets.QLabel("Bridge 尚未连接")
        self.bridge_status.setWordWrap(True)
        layout.addWidget(self.bridge_status)
        self.transfer = QtWidgets.QProgressBar()
        self.transfer.setRange(0,100)
        self.transfer.setTextVisible(False)
        self.transfer.setFixedHeight(3)
        layout.addWidget(self.transfer)
        self.region.currentIndexChanged.connect(self._region_changed)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh_bridge)
        self.timer.start()

    def _button(self,label,action):
        button = QtWidgets.QPushButton(label)
        button.clicked.connect(lambda:self._guard(action))
        return button

    def _guard(self,action):
        try:
            action()
        except Exception as exc:
            self.status.setText(str(exc))
            QtWidgets.QMessageBox.warning(self,"Studio 模式",str(exc))

    def _web_types(self):
        if self._web is not None:
            return self._web
        # Never mix PySide2 and PySide6 modules in the Max process.
        binding = QtCore.__name__.split(".")[0]
        widgets = importlib.import_module(binding + ".QtWebEngineWidgets")
        core = importlib.import_module(binding + ".QtWebEngineCore")
        page_type = widgets.QWebEnginePage if hasattr(widgets,"QWebEnginePage") else core.QWebEnginePage
        profile_type = widgets.QWebEngineProfile if hasattr(widgets,"QWebEngineProfile") else core.QWebEngineProfile
        settings_type = widgets.QWebEngineSettings if hasattr(widgets,"QWebEngineSettings") else core.QWebEngineSettings
        self._script_type = widgets.QWebEngineScript if hasattr(widgets,"QWebEngineScript") else core.QWebEngineScript
        owner = self
        class StudioPage(page_type):
            def createWindow(self,window_type):
                return owner.new_popup(self.profile())

            def acceptNavigationRequest(self,url,navigation_type,is_main_frame):
                # HTTPS logins and about:blank popups stay within the browser.
                # Local Bridge uses its original WebSocket protocol, not page navigation.
                scheme = url.scheme().lower()
                if scheme in {"https","about","blob"}:
                    return True
                if scheme == "http" and url.host() in {"localhost","127.0.0.1","::1"}:
                    return True
                owner.status.setText("已阻止非网页导航：" + scheme)
                return False
        self._web = widgets.QWebEngineView, StudioPage, profile_type, settings_type
        return self._web

    def activate(self):
        if self._disposed:
            return
        self._activated = True
        self._bridge_error = ""
        try:
            self.bridge.connect()
        except Exception as exc:
            self._bridge_error = str(exc)
        try:
            self._ensure_browser()
        except Exception as exc:
            self._load_error = "内嵌 Studio 初始化失败：" + str(exc)
            self.placeholder.setText(self._load_error)
            self.browser_stack.setCurrentWidget(self.placeholder)
            self.status.setText(self._load_error)
        self.refresh_bridge()

    def _ensure_browser(self):
        region = self.region.currentData()
        if region not in self._views:
            view_type,page_type,profile_type,settings_type = self._web_types()
            storage = self.data_root / region
            storage.mkdir(parents=True,exist_ok=True)
            profile = self._profiles.get(region)
            if profile is None:
                profile = profile_type("TripoMaxAI-Studio-"+region,self)
                profile.setPersistentStoragePath(str(storage/"storage"))
                profile.setCachePath(str(storage/"cache"))
                profile.setPersistentCookiesPolicy(profile_type.ForcePersistentCookies)
                profile.downloadRequested.connect(self.download_requested)
                self._profiles[region] = profile
            view = view_type(self.browser_stack)
            page = page_type(profile,view)
            view.setPage(page)
            self._install_focus_script(page)
            page.settings().setAttribute(settings_type.WebGLEnabled,True)
            page.renderProcessTerminated.connect(lambda *args,r=region:self._render_terminated(r))
            view.loadStarted.connect(lambda r=region:self._load_started(r))
            view.loadProgress.connect(lambda value,r=region:self._load_progress(r,value))
            view.loadFinished.connect(lambda ok,r=region:self._load_finished(r,ok))
            view.urlChanged.connect(lambda url,r=region:self._url_changed(r,url))
            self._views[region] = view
            self.browser_stack.addWidget(view)
            view.setZoomFactor(float(self.zoom.currentData()))
            view.load(QtCore.QUrl(STUDIO_URLS[region]))
        view = self._views[region]
        self.browser_stack.setCurrentWidget(view)
        self.address.setText(view.url().toString() or STUDIO_URLS[region])
        self._load_error = ""

    def _install_focus_script(self,page):
        script_type = self._script_type
        script = script_type()
        script.setName("TripoMaxAI.StudioFocusDisplay")
        script.setInjectionPoint(script_type.DocumentReady)
        script.setWorldId(script_type.ApplicationWorld)
        script.setRunsOnSubFrames(False)
        source = Path(__file__).with_name("studio_focus.js").read_text(encoding="utf-8-sig")
        script.setSourceCode(source.replace("__DEFAULT_FOCUS__","true" if self.focus_mode.isChecked() else "false"))
        collection = page.scripts()
        previous = collection.findScript("TripoMaxAI.StudioFocusDisplay")
        if not previous.isNull():
            collection.remove(previous)
        collection.insert(script)

    def _focus_changed(self,checked):
        self.preferences.setValue("studioFocusDisplayV2",bool(checked))
        for region,view in self._views.items():
            self._install_focus_script(view.page())
            self._apply_focus(region)

    def _apply_focus(self,region):
        view = self._views.get(region)
        if self._disposed or view is None:
            return
        enabled = "true" if self.focus_mode.isChecked() else "false"
        code = "window.__tripoMaxFocusDisplay ? window.__tripoMaxFocusDisplay.setEnabled(" + enabled + ") : {ready:false}"
        view.page().runJavaScript(code,self._script_type.ApplicationWorld,
                                  lambda result,r=region:self._focus_result(r,result))

    def _focus_result(self,region,result):
        if self._disposed or region != self.region.currentData() or not isinstance(result,dict):
            return
        if result.get("reason") == "structure_changed":
            self.status.setText("官网结构尚未匹配精简规则，已保留完整网页；可关闭精简显示后继续使用")
        elif result.get("active"):
            self.status.setText("仅隐藏指定区域，保留官网原始布局；窄窗口可点击放大")
        elif result.get("reason") == "full_view":
            self.status.setText("已恢复完整网页")

    def current_view(self):
        return self._views.get(self.region.currentData())

    def _region_changed(self,*_):
        self.preferences.setValue("studioRegion",self.region.currentData())
        if self._activated:
            self.activate()

    def _zoom_changed(self,*_):
        view = self.current_view()
        if view is not None:
            view.setZoomFactor(float(self.zoom.currentData()))

    def _load_started(self,region):
        if region == self.region.currentData():
            self.load_progress.setValue(0)
            self.status.setText("正在加载 Tripo Studio…")

    def _load_progress(self,region,value):
        if region == self.region.currentData():
            self.load_progress.setValue(value)

    def _load_finished(self,region,ok):
        if self._disposed or region != self.region.currentData():
            return
        self._load_error = "" if ok else "Studio 页面加载失败，请检查网络并刷新；内嵌浏览器兼容性仍需确认"
        self.status.setText(self._load_error or "网页已加载；在 Studio 中连接 DCC Bridge，完成后发送到 3ds Max")
        if ok:
            self._apply_focus(region)

    def _url_changed(self,region,url):
        if region == self.region.currentData():
            self.address.setText(url.toString())
            self._apply_focus(region)

    def _render_terminated(self,region):
        if not self._disposed and region == self.region.currentData():
            self.status.setText("内嵌网页进程已结束，可点击刷新重新加载；API 模式仍可使用")

    def refresh_bridge(self):
        if self._disposed:
            return
        try:
            state = self.bridge.snapshot()
            self.bridge_status.setText(self._bridge_error or ("Bridge："+state["state"]+" · "+state["message"]))
            self.transfer.setValue(state["progress"])
        except Exception as exc:
            self.bridge_status.setText(str(exc))

    def new_popup(self,profile):
        view_type,page_type,_,_ = self._web_types()
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Tripo Studio 登录 / 网页窗口")
        dialog.setAttribute(QtCore.Qt.WA_DeleteOnClose,True)
        dialog.resize(860,720)
        layout = QtWidgets.QVBoxLayout(dialog)
        layout.setContentsMargins(0,0,0,0)
        view = view_type(dialog)
        page = page_type(profile,view)
        view.setPage(page)
        layout.addWidget(view)
        page.windowCloseRequested.connect(dialog.close)
        self._popups.append((dialog,view,page))
        dialog.finished.connect(lambda result:self._forget_popup(dialog))
        dialog.show()
        return page

    def _forget_popup(self,dialog):
        self._popups = [item for item in self._popups if item[0] is not dialog]

    def download_requested(self,download):
        try:
            if download.url().scheme() not in {"https","blob"}:
                download.cancel()
                self.status.setText("下载地址不是 HTTPS 或网页 Blob，已取消")
                return
            name = download.downloadFileName() if hasattr(download,"downloadFileName") else download.suggestedFileName()
            filename,_ = QtWidgets.QFileDialog.getSaveFileName(self,"保存 Studio 下载文件",Path(name or "studio-download").name)
            if not filename:
                download.cancel()
                return
            if hasattr(download,"setDownloadDirectory"):
                download.setDownloadDirectory(str(Path(filename).parent))
                download.setDownloadFileName(Path(filename).name)
            else:
                download.setPath(filename)
            download.accept()
            self.status.setText("开始下载："+filename+"；此下载不自动导入 Max，模型直传请使用 DCC Bridge")
        except Exception as exc:
            download.cancel()
            self.status.setText("下载未开始："+str(exc))

    def back(self):
        if self.current_view() is not None:
            self.current_view().back()

    def forward(self):
        if self.current_view() is not None:
            self.current_view().forward()

    def restore_original(self):
        self.focus_mode.setChecked(False)
        self.zoom.setCurrentIndex(self.zoom.findData(1.0))
        for region in self._views:
            self._apply_focus(region)
        self.status.setText("已恢复官网原始布局与 100% 缩放；可点击放大查看完整网页")

    def home(self):
        self.activate()
        view = self.current_view()
        if view is not None:
            view.load(QtCore.QUrl(STUDIO_URLS[self.region.currentData()]))

    def reload(self):
        if self.current_view() is None:
            self.activate()
        else:
            self.current_view().reload()

    def open_external(self):
        # Explicit user choice; failure never silently replaces the embedded page.
        from .studio_url_router import open_studio_url
        open_studio_url(STUDIO_URLS[self.region.currentData()], self)

    def dispose(self):
        self._disposed = True
        self.timer.stop()
        for dialog,view,page in list(self._popups):
            view.stop()
            dialog.close()
            page.deleteLater()
        self._popups.clear()
        for view in self._views.values():
            view.stop()
            view.page().deleteLater()
            view.deleteLater()
        self._views.clear()
        # Queue profile deletion after its pages to allow cookie flush and orderly teardown.
        for profile in self._profiles.values():
            profile.deleteLater()
        self._profiles.clear()
