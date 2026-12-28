from pathlib import Path

import pytest
from app.rag.week7_metrics import (
    EXPECTED_MANIFEST_SHA256,
    citation_metrics,
    coverage,
    manifest_fingerprint,
    matches,
    retrieval_metrics,
    verify_manifest_fingerprint,
)


def test_phrase_boundary():
    assert matches('120 samples', '120')
    assert not matches('1200 samples', '120')


def test_retrieval():
    assert retrieval_metrics(['x', 'a', 'b'], ['a', 'c']) == {
        'hit': 1, 'recall': 0.5, 'mrr': 0.5}
    assert retrieval_metrics(['x'], ['a']) == {'hit': 0, 'recall': 0, 'mrr': 0}
    assert retrieval_metrics(['x'], []) is None


def test_coverage():
    assert coverage('Ten samples', [['ten', '10'], ['baseline']]) == 0.5


def test_citations():
    assert citation_metrics(['a', 'a', 'x'], ['a', 'b']) == {'precision': 0.5, 'recall': 0.5}
    assert citation_metrics([], ['a']) == {'precision': 0, 'recall': 0}


def test_manifest_line_endings():
    raw = (Path(__file__).resolve().parents[2] / 'evaluation/week7-rag/manifest.json').read_bytes()
    lf = raw.replace(b'\r\n', b'\n')
    crlf = lf.replace(b'\n', b'\r\n')
    assert manifest_fingerprint(lf) == manifest_fingerprint(crlf) == EXPECTED_MANIFEST_SHA256
    assert verify_manifest_fingerprint(lf) == verify_manifest_fingerprint(crlf)


def test_manifest_content_change_rejected():
    raw = (Path(__file__).resolve().parents[2] / 'evaluation/week7-rag/manifest.json').read_bytes()
    with pytest.raises(ValueError, match='Manifest fingerprint mismatch'):
        verify_manifest_fingerprint(raw + b' ')


def test_manifest_fingerprint_preserves_other_bytes():
    assert manifest_fingerprint(b'a\nb') != manifest_fingerprint(b'a\nb ')
    assert manifest_fingerprint(b'a\nb') != manifest_fingerprint(b'\xef\xbb\xbfa\nb')
