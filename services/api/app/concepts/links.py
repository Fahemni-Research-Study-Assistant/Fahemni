"""Check prerequisite links against the paper's own sentences. No model needed.

Small models name plausible links that the paper never makes, and sometimes turn a
link around. Only sentences that name both concepts count, and of those:
- a sentence that denies the relationship ("X is unrelated to Y") supports no link. A link
  without any other sentence is dropped;
- an explicit statement decides the direction, whichever concept is named first:
  "derivatives are required for gradients", "gradients require derivatives";
- without one, a definition does ("The gradient is the list of all partial derivatives"),
  unless another sentence starts with the other concept;
- otherwise the model's direction is kept.

The statements are recognised by their wording, so unusual sentences can be missed.
"""

import re

from app.concepts.grounding import normalize

Link = tuple[str, str]  # (prerequisite, dependent), as concept IDs

# The patterns below are matched against words from _words(): lower case, without a plural s
# ("requires" -> "require", "does" -> "doe"), and with "|" for a comma or another pause.
_DENIED = (
    r"(?:not|never|t) (?!only)(?:\w+ ){0,2}(?:relat\w*|connected|linked|relevant|need\w*|requir\w*|"
    r"depend\w*|necessary|essential|prerequisite|use|used|based|built|build|rely)"
    r"|no (?:\w+ ){0,2}(?:relation\w*|connection|link|dependenc\w*)"
    r"|nothing (?:to do with|in common)|unrelated|irrelevant|independent(?:ly)?(?: of| from)?|without"
)
# The concept named first needs the one named second.
_FIRST_NEEDS_SECOND = (
    r"(?:cannot|not|never|impossible) (?:\w+ ){0,4}without|not independent of"
    r"|(?:require|need|use|using|follow|apply|employ)"
    r"|(?:depend|rely|relie|build|built|based) (?:up)?on"
    r"|(?:built|computed|calculated|derived|obtained|made|formed|constructed|composed|defined) "
    r"(?:up of|from|of|with|using|by)"
    r"|consist of"
)
# The concept named first is needed for the one named second. The verb after "to" belongs to
# the statement: "needed to use gradients" says nothing about what the first concept uses.
_FIRST_IS_NEEDED = (
    r"(?:required|needed|necessary|essential|used) (?:to|for|by|in|when)(?: \w+)?"
    r"|prerequisite (?:to|for|of)"
    r"|(?:basi|foundation|building block|ingredient|component|part) (?:of|for|in)"
    r"|(?:learned|learnt|studied|understood|known|introduced|taught) (?:first )?before"
)
_STATEMENT = re.compile(
    rf"\b(?:(?P<needs>{_FIRST_NEEDS_SECOND})|(?P<denied>{_DENIED})|(?P<needed>{_FIRST_IS_NEEDED}))\b")
_NEW_CLAUSE = re.compile(r"\||\b(?:but|however|while|whereas)\b")
_BOTH_DENIED = re.compile(  # "X and Y ...": "are unrelated", "do not depend on each other"
    rf"(?:is|are|were|do|doe|have) (?:\w+ )?(?:{_DENIED})"
    r"(?: (?:to|on|from|of|with))?(?: each other| one another)?(?: \||$)")
_PURPOSE = re.compile(r"(?:^|\| )(?:in order )?(?:to|for) (?:\w+ ){0,3}$")  # "To compute X, ..."
_IS_REQUIRED = re.compile(r"(?:is|are) (?P<denied>not )?(?:\w+ )?(?:required|needed|necessary|essential)\b")
_DEFINITION = re.compile(r"(?:is|are) (?:the|a|an|all|one)\b[^|]*\b(?:of|that|which|with|from)\b[^|]*$")
_ARTICLES = r"(?:the |a |an )?"


def _words(text: str) -> list[str]:
    """Lower-case words without a plural s, so 'Derivatives' matches 'derivative'."""
    words = re.findall(r"[^\W_]+|\|", normalize(text.replace("-", " "))[0])
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in words]


def _positions(name: list[str], sentence: list[str]) -> list[tuple[int, int]]:
    return [(i, i + len(name)) for i in range(len(sentence) - len(name) + 1)
            if name and sentence[i:i + len(name)] == name]


def _statement(before: str, between: str, after: str) -> str | None:
    """What a sentence says about the concepts it names first and second.

    "needs": the first needs the second; "needed": the other way round; "denied": they are
    not related; None: nothing explicit.
    """
    if re.fullmatch(r"(?:and|or) " + _ARTICLES, between):
        if (re.search(rf"\bno (?:\w+ ){{0,2}}(?:relation\w*|connection|link) between {_ARTICLES}$", before)
                or _BOTH_DENIED.match(after)):
            return "denied"
        return None
    if (re.fullmatch(r"\| " + _ARTICLES, between) and _PURPOSE.search(before)
            and (found := _IS_REQUIRED.match(after))):
        return "denied" if found["denied"] else "needs"
    if (re.search(rf"\bprerequisite (?:to|for|of) {_ARTICLES}$", before)
            and (found := re.match(r"(?:is|are) (not )?", between))):
        return "denied" if found[1] else "needs"
    last = None
    for last in _STATEMENT.finditer(between):
        pass  # the statement nearest to the second concept counts
    if last is None:
        return None
    if last.lastgroup == "denied" and _NEW_CLAUSE.search(between, last.end()):
        return None  # "does not need labels, but ... Y" denies something else
    return last.lastgroup


class LinkChecker:
    def __init__(self, labels: dict[str, str], texts: list[str]):
        """`labels`: concept ID -> name. `texts`: the passages that were sent."""
        self.sentences = []
        for text in texts:
            text = re.sub(r"[-\u00ad\u2010\u2011]\s*\n\s*", "", text)  # "de-\nscent"
            text = re.sub(r"\s+", " ", text.replace("|", " "))
            for sentence in re.split(r"(?<=[.!?])\s+(?=[^\Wa-z_])", text):
                self.sentences.append(_words(re.sub(r"[,;:()\u2013\u2014]", " | ", sentence)))
        full = {key: [w for w in _words(label) if w != "|"] for key, label in labels.items()}
        self.names = {}
        for key, name in full.items():
            self.names[key] = [name]
            # "current" may stand for "electric current", unless another concept has it too.
            last = name[-1:]
            if len(name) > 1 and sum(last[0] in other for other in full.values()) == 1:
                self.names[key].append(last)

    def _mentions(self, key: str, sentence: list[str]) -> list[tuple[int, int]]:
        return [place for name in self.names[key] for place in _positions(name, sentence)]

    def _read(self, sentence: list[str], a: str, b: str) -> tuple[str | None, bool, bool]:
        """(statement seen from `a`, `a` is defined with `b`, the sentence starts with `a`)."""
        in_a, in_b = self._mentions(a, sentence), self._mentions(b, sentence)
        # "gradient" inside "gradient descent" is not a mention of the gradient.
        only_a = [p for p in in_a if not any(q[0] <= p[0] and p[1] <= q[1] for q in in_b)]
        only_b = [q for q in in_b if not any(p[0] <= q[0] and q[1] <= p[1] for p in in_a)]
        pairs = [(max(p, q)[0] - min(p, q)[1], p, q) for p in only_a for q in only_b]
        pairs = [pair for pair in pairs if pair[0] >= 0]
        if not pairs:
            return None, False, False
        _, p, q = min(pairs)
        first, second = sorted((p, q))
        between = " ".join(sentence[first[1]:second[0]]) + " "
        statement = _statement(" ".join(sentence[:first[0]]) + " ", between,
                               " ".join(sentence[second[1]:]))
        if first != p and statement in ("needs", "needed"):
            statement = "needed" if statement == "needs" else "needs"
        starts = first == p and sentence[:first[0]] in ([], ["the"], ["a"], ["an"])
        return statement, starts and bool(_DEFINITION.match(between)), starts

    def check(self, link: Link) -> Link | None:
        """The link as the paper supports it: unchanged, turned around, or None."""
        prerequisite, dependent = link
        found = [(self._read(s, dependent, prerequisite), self._read(s, prerequisite, dependent))
                 for s in self.sentences
                 if self._mentions(prerequisite, s) and self._mentions(dependent, s)]
        found = [pair for pair in found if pair[0][0] != "denied"]
        if not found:
            return None
        statements = {seen[0] for seen, _ in found}
        if statements & {"needs", "needed"}:
            return link if "needs" in statements else (dependent, prerequisite)
        if any(opposite[1] for _, opposite in found) and not any(seen[2] for seen, _ in found):
            return dependent, prerequisite
        return link
