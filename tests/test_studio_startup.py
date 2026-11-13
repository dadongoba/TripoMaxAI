"""Offline regression checks: every browser, network and socket operation is mocked."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch,Mock,MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from tripo_max_ai import studio_session_bootstrap as startup

class StudioStartupRegression(unittest.TestCase):
    def test_timeout_on_free_port_still_launches_edge(self):
        with patch.object(startup,'probe_cdp',side_effect=[{'ready':False,'reason':'cdp_timeout'},{'ready':True,'pages':[]}]), \
             patch.object(startup,'port_is_free',return_value=True), \
             patch.object(startup,'edge_executable',return_value='edge.exe'), \
             patch.object(startup.subprocess,'Popen') as launch:
            result=startup.open_studio_session(9223)
        self.assertTrue(result['ok']);self.assertTrue(result['data']['cdpReady'])
        launch.assert_called_once()

    def test_busy_unresponsive_port_never_starts_or_replaces_process(self):
        with patch.object(startup,'probe_cdp',return_value={'ready':False,'reason':'cdp_timeout'}), \
             patch.object(startup,'port_is_free',return_value=False), \
             patch.object(startup.subprocess,'Popen') as launch:
            result=startup.open_studio_session(9223)
        self.assertEqual(result['error'],'cdp_port_busy');launch.assert_not_called()

    def test_healthy_existing_session_is_reused(self):
        page={'type':'page','url':'https://studio.tripo3d.com/workspace/generate','id':'test'}
        focus=Mock(return_value={'ok':True,'data':{'browserState':'already_open'}})
        with patch.object(startup,'probe_cdp',return_value={'ready':True,'pages':[page]}), \
             patch.object(startup.subprocess,'Popen') as launch:
            result=startup.open_studio_session(9223,focus=focus)
        self.assertTrue(result['ok']);launch.assert_not_called();focus.assert_called_once()

    def test_no_studio_tab_creates_one_only_after_explicit_open(self):
        page={'type':'page','url':'https://studio.tripo3d.com/workspace/generate'}
        focus=Mock(return_value={'ok':True,'data':{}})
        with patch.object(startup,'probe_cdp',return_value={'ready':True,'pages':[]}), \
             patch.object(startup,'new_studio_page',return_value=page) as create, \
             patch.object(startup.subprocess,'Popen') as launch:
            result=startup.open_studio_session(9223,focus=focus)
        self.assertTrue(result['ok']);create.assert_called_once();launch.assert_not_called()

    def test_start_request_is_not_reported_ready_without_cdp(self):
        with patch.object(startup,'probe_cdp',return_value={'ready':False,'reason':'cdp_timeout'}), \
             patch.object(startup,'port_is_free',return_value=True), \
             patch.object(startup,'edge_executable',return_value='edge.exe'), \
             patch.object(startup.subprocess,'Popen'), \
             patch.object(startup.time,'monotonic',side_effect=[0,13]):
            result=startup.open_studio_session(9223)
        self.assertFalse(result['ok']);self.assertEqual(result['error'],'edge_opened_cdp_not_ready')

    def test_landing_path_is_language_neutral(self):
        self.assertEqual(startup.STUDIO_LANDING,'/workspace/generate')
        self.assertNotIn('/zh/',startup.STUDIO_LANDING)
        for region,host in startup.STUDIO_HOSTS.items():
            response=MagicMock()
            response.__enter__.return_value.read.return_value=b'{"type":"page"}'
            opener=Mock()
            opener.open.return_value=response
            with patch.object(startup,'build_opener',return_value=opener):
                startup.new_studio_page(9223,None,region)
            request=opener.open.call_args[0][0]
            self.assertEqual(request.full_url,
                'http://127.0.0.1:9223/json/new?https://'+host+'/workspace/generate')
            self.assertNotIn('/zh/',request.full_url)

    def test_embedded_studio_urls_are_language_neutral(self):
        import ast
        source=(Path(__file__).resolve().parents[1]/'src'/'tripo_max_ai'/'ui'/'studio_web.py').read_text(encoding='utf-8-sig')
        urls=None
        for node in ast.parse(source).body:
            if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='STUDIO_URLS' for t in node.targets):
                urls=ast.literal_eval(node.value)
        self.assertEqual(set(urls or {}),{'cn','ov'})
        for url in urls.values():
            self.assertTrue(url.endswith('/workspace/generate'),url)
            self.assertNotIn('/zh/',url)
            self.assertNotIn('/en/',url)

    def test_existing_bad_landing_tab_is_repaired(self):
        page={'type':'page','url':'https://studio.tripo3d.com/zh/workspace/generate','id':'bad'}
        focus=Mock(return_value={'ok':True,'data':{'browserState':'workspace_opened'}})
        with patch.object(startup,'probe_cdp',return_value={'ready':True,'pages':[page]}), \
             patch.object(startup.subprocess,'Popen') as launch:
            result=startup.open_studio_session(9223,focus=focus)
        self.assertTrue(result['ok']);launch.assert_not_called()
        self.assertEqual(focus.call_args[0][2],'/workspace/generate')

    def test_existing_good_landing_tab_is_not_navigated(self):
        page={'type':'page','url':'https://studio.tripo3d.com/workspace/generate','id':'good'}
        focus=Mock(return_value={'ok':True,'data':{'browserState':'already_open'}})
        with patch.object(startup,'probe_cdp',return_value={'ready':True,'pages':[page]}):
            result=startup.open_studio_session(9223,focus=focus)
        self.assertTrue(result['ok']);self.assertIsNone(focus.call_args[0][2])

if __name__=='__main__':unittest.main()
