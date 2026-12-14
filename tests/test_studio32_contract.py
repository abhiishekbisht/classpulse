"""Studio public contracts; no destructive setup or production database access."""
from unittest.mock import patch
from fastapi.testclient import TestClient
from classpulse import server


def test_retired_routes_remain_absent():
    client = TestClient(server.app)
    for path in ('/legacy', '/api/timetable', '/api/webcam', '/api/reports'):
        assert client.get(path).status_code == 404


def test_postgres_unavailability_is_actionable():
    with patch.object(server, 'get_engine', side_effect=RuntimeError('offline')):
        response = TestClient(server.app).get('/api/health')
    assert response.status_code == 503
    assert 'PostgreSQL' in response.json()['detail']


def test_restricted_checksum_cannot_be_confirmed_as_local_test(tmp_path):
    from classpulse.recording_authorization import recording_access
    folder = tmp_path / 'private-data/recording-authorizations'
    folder.mkdir(parents=True)
    digest = 'a' * 64
    (folder / 'previously-restricted.sha256').write_text(digest)
    result = recording_access(tmp_path, dict(checksum=digest, source='uploaded', source_category='local_test_permitted'))
    assert not result.allows_lecture
    assert result.status == 'pending'
