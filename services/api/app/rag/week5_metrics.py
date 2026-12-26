"""Offline evaluation primitives; no model or database imports."""
import math
import re
from collections import Counter
from dataclasses import asdict


def tokens(text):
    return re.findall(r'\w+', text.casefold())


class BM25Retriever:
    def __init__(self, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.passages = []

    def build_index(self, passages):
        if not passages:
            raise ValueError('Empty corpus')
        self.passages = list(passages)
        self.indexes = {}
        for scope in {None, *(p.paper_id for p in self.passages)}:
            corpus = [p for p in self.passages if scope is None or p.paper_id == scope]
            counts = [Counter(tokens(p.text)) for p in corpus]
            avg = sum(sum(c.values()) for c in counts) / len(counts) or 1
            df = Counter(t for c in counts for t in c)
            norms = [self.k1 * (1 - self.b + self.b * sum(c.values()) / avg) for c in counts]
            self.indexes[scope] = corpus, counts, df, norms

    def search(self, query, top_k=5, paper_id=None):
        if not query.strip() or top_k < 1 or not self.passages:
            raise ValueError('Invalid search or empty index')
        if paper_id not in self.indexes:
            return []
        corpus, counts, df, norms = self.indexes[paper_id]
        terms = sorted(set(tokens(query)))
        results = []
        for p, c, norm in zip(corpus, counts, norms):
            score = sum(math.log1p((len(corpus)-df[t]+0.5)/(df[t]+0.5))
                        * c[t]*(self.k1+1)/(c[t]+norm) for t in terms if c[t])
            # Monotonic mapping to the production schema's [0, 1] score range.
            results.append({**asdict(p), 'score': score / (1 + score)})
        return sorted(results, key=lambda r: (-r['score'], r['passage_id']))[:top_k]


def retrieval_metrics(ranked, relevant, k=5):
    gold = set(relevant)
    if not gold:
        return None
    hits = len(set(ranked[:k]) & gold)
    return {'hit_at_5': float(hits > 0), 'recall_at_5': hits / len(gold)}


def answer_metrics(answer, cited, retrieved, relevant, expected, abstained):
    cited, retrieved, relevant = set(cited), set(retrieved), set(relevant)
    actual = ' ' + ' '.join(tokens(answer)) + ' '
    match = all(' ' + ' '.join(tokens(x)) + ' ' in actual for x in expected)
    return {
        'answer_match': float((match and not abstained) if expected else abstained),
        'citation_validity': len(cited & retrieved)/len(cited) if cited else (0.0 if relevant else None),
        'citation_precision': len(cited & relevant)/len(cited) if cited else (0.0 if relevant else None),
        'citation_recall': len(cited & relevant)/len(relevant) if relevant else None,
        'abstention_correct': float(abstained == (not expected)),
    }
