"""Offline regression checks: every browser, network and socket operation is mocked."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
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

if __name__=='__main__':unittest.main()
