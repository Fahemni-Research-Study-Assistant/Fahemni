"""Held-out evaluation metrics; lexical proxies are not semantic judgments."""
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
