"""Held-out evaluation metrics; lexical proxies are not semantic judgments."""
import hashlib
import re


def normalize(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


def matches(text, phrase):
    return f' {normalize(phrase)} ' in f' {normalize(text)} '


def retrieval_metrics(ranked, gold):
    if not gold:
        return None
    found = set(ranked) & set(gold)
    return {'hit': int(bool(found)), 'recall': len(found) / len(set(gold)),
            'mrr': next((1 / i for i, item in enumerate(ranked, 1) if item in gold), 0)}


def coverage(text, groups):
    if not groups:
        raise ValueError('Missing reference points')
    return sum(any(matches(text, phrase) for phrase in group) for group in groups) / len(groups)


def citation_metrics(ids, gold):
    ids, gold = set(ids), set(gold)
    return {'precision': len(ids & gold) / len(ids) if ids else 0,
            'recall': len(ids & gold) / len(gold) if gold else None}


EXPECTED_MANIFEST_SHA256 = 'f4dfec5a4173e36b256665c172a2d09d199085cc93dad9381008af1669b3d2f2'


def manifest_fingerprint(raw: bytes) -> str:
    """Hash manifest bytes with LF line endings; preserve all other bytes."""
    return hashlib.sha256(raw.replace(b'\r\n', b'\n').replace(b'\r', b'\n')).hexdigest()


def verify_manifest_fingerprint(raw: bytes) -> str:
    actual = manifest_fingerprint(raw)
    if actual != EXPECTED_MANIFEST_SHA256:
        raise ValueError(
            f'Manifest fingerprint mismatch: expected {EXPECTED_MANIFEST_SHA256}, got {actual}'
        )
    return actual
