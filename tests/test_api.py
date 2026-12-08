import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from classpulse import server
from classpulse.server import app
from classpulse.ledger import Ledger


class ApiTests(unittest.TestCase):
    def test_dashboard(self):
        client=TestClient(app)
        assert client.get('/').status_code==200
        assert 'ClassPulse' in client.get('/').text
        assert client.get('/api/demo').json()['mode']=='SIMULATED DEMO'

    def test_actual_session_endpoint_returns_session_not_calibration(self):
        with TemporaryDirectory() as tmp, patch.object(server, 'ROOT', Path(tmp)):
            runtime = Path(tmp) / 'private-data' / 'runtime'
            runtime.mkdir(parents=True)
            expected = {'session_id':'s-1','lifecycle':'COMPLETED','source_mode':'recorded_neural',
                        'frame':{'teacher_present':'UNCERTAIN','confidence':None},'intervals':[]}
            (runtime/'latest.json').write_text(json.dumps(expected))
            response = TestClient(server.app).get('/api/session')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), expected)

    def test_actual_session_endpoint_explains_corrupt_snapshot(self):
        with TemporaryDirectory() as tmp, patch.object(server, 'ROOT', Path(tmp)):
            runtime = Path(tmp) / 'private-data' / 'runtime'
            runtime.mkdir(parents=True)
            (runtime/'latest.json').write_text('{broken')
            response = TestClient(server.app).get('/api/session')
            self.assertEqual(response.status_code, 500)
            self.assertIn('Stored session snapshot is unreadable', response.json()['detail'])

    def test_startup_health_reports_selected_checkpoint_without_loading_model(self):
        with TestClient(app) as client:
            response=client.get('/api/health')
        self.assertEqual(response.status_code,200)
        health=response.json()
        self.assertEqual(health['status'],'ready')
        self.assertEqual(health['selected_model'],'teacher_yolo11n_E02_recovered_v1')
        self.assertEqual(health['checkpoint_sha256'],'2b5dbf4791f83221f20dce8f89aa91618feb9059396236d69db445e46ba30515')
        self.assertTrue(health['database_initialized'])
        self.assertIn('not loaded during startup',health['actual_device'])

    def test_report_export_preserves_session_lecture_mode_and_publication(self):
        with TemporaryDirectory() as tmp, patch.object(server,'ledger',Ledger(Path(tmp)/'reports.sqlite3')):
            record=server.ledger.sync('session-9',[{'type':'Class Start Report','status':'Late start',
                'event_at':400,'confirmed_at':402,'generated_at':402}],
                lecture_id='lecture-9',source_mode='recorded_neural')[0]
            response=TestClient(app).get(f"/api/reports/{record['report_id']}/export?format=csv")
            self.assertEqual(response.status_code,200)
            self.assertIn('session-9,lecture-9,recorded_neural',response.text)
            self.assertIn('402,402,',response.text)
            self.assertIn('Published UTC',response.text)
