from pathlib import Path
from unittest.mock import AsyncMock
from app.routers import paper_lookup


def test_remote_import_and_upload_share_identity(client, monkeypatch):
    data = (Path(__file__).parents[1] / 'fixtures/sample_single_page.pdf').read_bytes()
    monkeypatch.setattr(paper_lookup, 'lookup_doi', AsyncMock(return_value={
        'title': 'Recovered research', 'pdf_url': 'https://example.org/paper.pdf'}))
    acquire = AsyncMock(return_value=data)
    monkeypatch.setattr(paper_lookup, 'acquire_pdf', acquire)
    first = client.post('/papers/import', json={'doi': 'https://doi.org/10.1234/TEST'})
    assert first.status_code == 200, first.text
    second = client.post('/papers/import', json={'doi': '10.1234/test'})
    assert second.json()['status'] == 'duplicate'
    assert second.json()['paper_id'] == first.json()['paper_id']
    assert acquire.await_count == 1
    upload = client.post('/papers', files={'file': ('same.pdf', data, 'application/pdf')})
    assert upload.json()['paper_id'] == first.json()['paper_id']
    assert upload.json()['status'] == 'duplicate'


def test_legacy_arxiv_route(client, monkeypatch):
    lookup = AsyncMock(return_value={'arxiv_id': 'hep-th/9901001'})
    monkeypatch.setattr(paper_lookup, 'lookup_arxiv', lookup)
    response = client.get('/papers/lookup/arxiv/hep-th/9901001')
    assert response.status_code == 200
    lookup.assert_awaited_once_with('hep-th/9901001')


def test_metadata_attaches_to_previously_uploaded_pdf(client, monkeypatch):
    data = (Path(__file__).parents[1] / 'fixtures/sample_single_page.pdf').read_bytes()
    first = client.post('/papers', files={'file': ('first.pdf', data, 'application/pdf')})
    lookup = AsyncMock(return_value={'pdf_url': 'https://example.org/paper.pdf'})
    monkeypatch.setattr(paper_lookup, 'lookup_doi', lookup)
    monkeypatch.setattr(paper_lookup, 'acquire_pdf', AsyncMock(return_value=data))
    remote = client.post('/papers/import', json={'doi': '10.1234/attached'})
    assert remote.status_code == 200, remote.text
    assert remote.json()['paper_id'] == first.json()['paper_id']
    repeated = client.post('/papers/import', json={'doi': '10.1234/attached'})
    assert repeated.json()['paper_id'] == first.json()['paper_id']
    assert lookup.await_count == 1


import http.client
import pytest


@pytest.mark.parametrize('endpoint,method', [
    ('/papers/fulltext/check', 'check_fulltext'), ('/papers/import', 'acquire_pdf'),
])
@pytest.mark.parametrize('error', [
    http.client.BadStatusLine('malformed'), http.client.IncompleteRead(b'partial', 20),
    http.client.HTTPException('invalid headers'), TimeoutError('deadline'),
])
def test_upstream_transport_failures_are_controlled(client, monkeypatch, endpoint, method, error):
    monkeypatch.setattr(paper_lookup, method, AsyncMock(side_effect=error))
    response = client.post(endpoint, json={'url': 'https://example.org/paper.pdf'})
    assert response.status_code == 502
    assert 'failed' in response.json()['detail']
