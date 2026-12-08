import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from classpulse import server
from classpulse.ledger import Ledger
from classpulse.recordings import RecordingCatalog

class RecordingTests(unittest.TestCase):
    def test_nested_discovery_and_symlink(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); folder=root/'private-data/recordings/nested'; folder.mkdir(parents=True)
            (folder/'sample.MP4').write_bytes(b'not decoded')
            (folder/'escape.mp4').symlink_to(Path(t).parent)
            cat=RecordingCatalog(root); self.assertEqual(cat.scan(),1)
            row=cat.list()[0]; self.assertEqual(row['authorization_status'],'pending')
            self.assertEqual(cat.get(row['id'])['filename'],'sample.MP4')
            self.assertEqual(cat.scan(),1); self.assertEqual(len(cat.list()),1)

    def test_upload_duplicate_and_locked_media(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            with patch.object(server,'ROOT',root), patch.object(server,'ledger',Ledger(root/'private-data/runtime/reports.sqlite3')), patch.object(server,'MIN_FREE_BYTES',0):
                client=TestClient(server.app)
                first=client.post('/api/recordings/upload',files={'file':('test.mp4',b'generated fixture','video/mp4')})
                self.assertEqual(first.status_code,200)
                item=first.json()['recording']; self.assertEqual(item['authorization_status'],'pending')
                again=client.post('/api/recordings/upload',files={'file':('again.mp4',b'generated fixture','video/mp4')})
                self.assertTrue(again.json()['duplicate'])
                self.assertEqual(client.get('/api/recordings/'+item['id']+'/media').status_code,403)
                self.assertEqual(client.post('/api/monitor',json={'source':'test.mp4','approved':True}).status_code,422)
                self.assertEqual(client.post('/api/recordings/upload',files={'file':('../bad.mp4',b'x','video/mp4')}).status_code,422)
                self.assertEqual(client.post('/api/recordings/upload',files={'file':('bad.txt',b'x','text/plain')}).status_code,422)

    def test_size_limit_cleans_partial(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            with patch.object(server,'ROOT',root), patch.object(server,'ledger',Ledger(root/'private-data/runtime/reports.sqlite3')), patch.object(server,'MIN_FREE_BYTES',0), patch.object(server,'MAX_RECORDING_BYTES',2):
                response=TestClient(server.app).post('/api/recordings/upload',files={'file':('a.mp4',b'123','video/mp4')})
                self.assertEqual(response.status_code,413)
                self.assertEqual(list((root/'private-data/recordings/uploads').iterdir()),[])

    def test_direct_monitor_cannot_bypass_authorization(self):
        from classpulse.monitor import Monitor
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError, 'legacy approval flag'):
                Monitor(Path(t)).start('private.mp4', 'model.json', True, 60, 'room')
