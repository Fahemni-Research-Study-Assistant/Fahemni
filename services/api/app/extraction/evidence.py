"""Paper-local evidence selection; no persistent index or cross-paper cache."""
import re
from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from threading import RLock
from types import SimpleNamespace

from app.concepts.prompt import build_user_prompt

CHUNK_SIZE = 1000
OVERLAP = 150
TOP_K = 3


_model_lock = RLock()


@lru_cache(maxsize=1)
def _embedding_model():
    from sentence_transformers import SentenceTransformer

    from app.rag.retrieval_prototype import MODEL_NAME

    return SentenceTransformer(MODEL_NAME)


def _new_retriever():
    from app.rag.retrieval_prototype import SemanticRetriever

    with _model_lock:
        return SemanticRetriever(model=_embedding_model(), encode_lock=_model_lock)


@dataclass
class Selection:
    passages: list[dict]
    partial: bool


# Keep decimals, grouped digits, signed values, exponents and percent suffixes intact.
NUMERIC_VALUE = re.compile(
    r"[+−-]?(?:\d+(?:[, .]\d{3})+|\d+)(?:[.,]\d+)?"
    r"(?:[eE][+−-]?\d+)?(?:[^\S\n]*[%‰])?|[+−-]?[.,]\d+(?:[^\S\n]*[%‰])?"
)


def _safe_boundary(text: str, position: int, *, right: bool) -> int:
    """Move a cut out of a numeric value and its surrounding non-space token."""
    for match in NUMERIC_VALUE.finditer(text):
        if match.start() < position < match.end():
            position = match.end() if right else match.start()
            break
    while 0 < position < len(text) and not (
        text[position - 1].isspace() or text[position].isspace()
    ):
        position += 1 if right else -1
    return position


def _windows(text: str):
    for nominal in range(0, len(text), CHUNK_SIZE - OVERLAP):
        start = _safe_boundary(text, nominal, right=False)
        end = _safe_boundary(text, min(nominal + CHUNK_SIZE, len(text)), right=True)
        yield text[start:end]
        if end == len(text):
            break


def select_evidence(paper: dict, fields: list[dict], budget: int, *,
                    retriever_factory=None, top_k: int = TOP_K) -> Selection:
    """Index once per paper, rank per field, interleave ranks for fair coverage.

    Short papers bypass inference. Long passages are windowed, retaining real
    database IDs for quote validation. No index survives this invocation.
    """
    if top_k < 1:
        raise ValueError("top_k must be positive")
    paper_id = str(paper['paper_id'])
    sources = [p for p in paper['passages'] if p['text'].strip()]
    if any(str(p.get('paper_id', paper_id)) != paper_id for p in sources):
        raise ValueError('Foreign paper passage in extraction input')
    packed = build_user_prompt(sources, limit=budget)
    if not packed.skipped and not packed.truncated:
        return Selection(sources, False)

    if retriever_factory is None:
        retriever_factory = _new_retriever

    windows = {}
    vectors = []
    for source in sources:
        fingerprints = set()
        text = source['text']
        for chunk in _windows(text):
            fingerprint = chunk.strip()
            if chunk.strip() and fingerprint not in fingerprints:
                fingerprints.add(fingerprint)
                key = str(len(vectors))
                windows[key] = {**source, 'text': chunk}
                vectors.append(SimpleNamespace(
                    paper_id=paper_id, passage_id=key, text=chunk,
                    page_number=source['page_number'], source_id=source.get('source_id'),
                    section_title=source.get('section_title'), start_offset=None, end_offset=None,
                ))
    retriever = retriever_factory()
    retriever.build_index(vectors)
    queues = []
    for field in fields:
        query = f"{field['field_id']}: {field['description']}"
        hits = retriever.search(
            query, top_k=len(vectors), paper_id=paper_id
        )
        if any(str(hit['paper_id']) != paper_id for hit in hits):
            raise ValueError('Foreign paper retrieval result')
        terms = set(re.findall(r"[a-z0-9]+", query.lower()))
        terms -= {"the", "a", "an", "of", "in", "on", "for"}

        def relevance(hit, terms=terms):
            words = set(re.findall(
                r"[a-z0-9]+",
                windows[hit["passage_id"]]["text"].lower(),
            ))
            lexical = len(terms & words) / max(len(terms), 1)
            return float(hit.get("score", 0)) + lexical

        ranked = sorted(hits, key=relevance, reverse=True)
        diverse = []
        deferred = []
        seen_sources = set()

        for hit in ranked:
            key = hit["passage_id"]
            source_id = windows[key]["passage_id"]
            if source_id in seen_sources:
                deferred.append(key)
            else:
                seen_sources.add(source_id)
                diverse.append(key)

        queues.append(deque((diverse + deferred)[:top_k]))
    selected = []
    fallback = None
    seen = set()
    # Round-robin across fields; do not let the first field monopolize context.
    while any(queues):
        for queue in queues:
            if not queue:
                continue
            key = queue.popleft()
            if key in seen:
                continue

            seen.add(key)
            candidate = windows[key]
            trial = build_user_prompt(
                selected + [candidate], limit=budget
            )

            if trial.skipped or trial.truncated:
                if fallback is None and not selected and trial.passages:
                    fallback = []
                    for passage in trial.passages.values():
                        original = candidate['text'].strip()
                        end = _safe_boundary(original, len(passage['text']), right=False)
                        if end:
                            fallback.append({**passage, 'text': original[:end]})
                continue

            selected.append(candidate)
    if not selected and fallback:
        selected = fallback
    if not selected:
        raise ValueError('No evidence retrieved for extraction')
    return Selection(selected, True)
