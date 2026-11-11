/* Display-only adapter for the observed Tripo Studio workspace DOM.
 * No network, credential access, form submission, DOM reparenting or canvas deletion.
 * Loaded in Qt's isolated ApplicationWorld, top-level pages only.
 */
(function () {
  'use strict';
  var KEY = '__tripoMaxFocusDisplay';
  var ATTR = 'data-tripo-max-focus';
  var FLAG = 'data-tripo-max-focus-enabled';
  var DEFAULT_ENABLED = __DEFAULT_FOCUS__;
  if (window[KEY]) return window[KEY].setEnabled(DEFAULT_ENABLED);
  var enabled = DEFAULT_ENABLED;
  var timer = null;
  var tracked = new Set();
  var style = document.createElement('style');
  style.id = 'tripo-max-workspace-focus-style';
  // Never override site dimensions, flex/grid layout, backgrounds or image sizing.
  style.textContent = `
html[${FLAG}] [${ATTR}="canvas"],
html[${FLAG}] [${ATTR}="hide"] { display:none !important; }
`;

  (document.head || document.documentElement).appendChild(style);
  function mark(el, role) {
    if (!el) return;
    if (el.getAttribute(ATTR) !== role) el.setAttribute(ATTR, role);
    tracked.add(el);
  }
  function clear() {
    document.documentElement.removeAttribute(FLAG);
    tracked.forEach(function (el) { el.removeAttribute(ATTR); });
    tracked.clear();
  }
  function text(el) { return (el.textContent || '').replace(/\s+/g, ' ').trim(); }
  function allowedLocation() {
    return /^studio\.tripo3d\.(ai|com)$/.test(location.hostname) && /^(?:\/(?:zh|en))?\/workspace(?:\/|$)/.test(location.pathname);
  }
  function apply() {
    if (!enabled || !allowedLocation()) {
      clear();
      return {enabled:enabled, active:false, reason:enabled ? 'outside_workspace' : 'full_view'};
    }
    var viewer = document.querySelector('.viewer-background');
    var workspace = viewer && viewer.parentElement;
    var siblings = workspace ? Array.from(workspace.children) : [];
    var workbench = siblings.find(function (el) { return el !== viewer && el.querySelector('a[href*="/workspace/generate"]'); });
    var history = siblings.find(function (el) { return el !== viewer && el !== workbench && el.querySelector('[role="tablist"]'); });
    var main = workspace && workspace.closest('main');
    var header = main && main.querySelector('header');
    // Fail open on a changed site: never replace the full page with an empty fragment.
    if (!viewer || !workbench || !history || !main || !header) {
      clear();
      return {enabled:true,active:false,reason:'structure_changed'};
    }
    clear();
    mark(viewer, 'canvas');
    // Keep the original DOM, sizing, viewport, header and asset panel unchanged.
    var panels = Array.from(workbench.children);
    if (panels.length === 2) {
      Array.from(panels[0].children).forEach(function (el) { if (text(el) === 'App') mark(el, 'hide'); });
    }
    var nav = header.querySelector('nav');
    if (nav) {
      Array.from(nav.children).forEach(function (el) {
        if (!/3D\s*(工作台|Workspace|Workbench)/i.test(text(el))) mark(el, 'hide');
      });
    }
    var actions = Array.from(header.children).find(function (el) { return el !== nav; });
    if (actions) {
      var first = actions.firstElementChild; // observed login/account slot; keep avatar after login
      Array.from(actions.children).forEach(function (el) {
        var label = text(el);
        if (el !== first && !/(DCC\s*Bridge|注册|登录|Sign\s*(in|up)|Log\s*in)/i.test(label)) mark(el, 'hide');
      });
    }
    document.documentElement.setAttribute(FLAG,'true');
    return {enabled:true,active:true,reason:'applied'};
  }
  function schedule() {
    if (timer !== null) return;
    timer = setTimeout(function () { timer=null; apply(); },120);
  }
  var observer = new MutationObserver(schedule);
  observer.observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['class','data-state']});
  window.addEventListener('popstate',schedule);
  window[KEY] = {setEnabled:function (value) {enabled=!!value;return apply();},apply:apply};
  return apply();
})();
