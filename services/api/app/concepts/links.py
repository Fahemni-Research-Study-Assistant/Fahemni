"""Check prerequisite links against the paper's own sentences. No model needed.

Small models name plausible links that the paper never makes, and sometimes turn a
link around. Two rules, both based only on the text that was sent to the model:
- a link is kept only if one sentence names both concepts;
- if a sentence explains the prerequisite with the dependent ("The gradient is built
  from derivatives") and none does the opposite, the link is turned around.
"""

import re

from app.concepts.grounding import normalize

Link = tuple[str, str]  # (prerequisite, dependent), as concept IDs


def _words(text: str) -> list[str]:
    """Lower-case words without a plural s, so 'Derivatives' matches 'derivative'."""
    words = re.findall(r"[^\W_]+", normalize(text.replace("-", " "))[0])
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in words]


def _find(name: list[str], sentence: list[str]) -> bool:
    return any(sentence[i:i + len(name)] == name for i in range(len(sentence) - len(name) + 1))


class LinkChecker:
    def __init__(self, labels: dict[str, str], texts: list[str]):
        """`labels`: concept ID -> name. `texts`: the passages that were sent."""
        self.sentences = []
        for text in texts:
            text = re.sub(r"[-\u00ad\u2010\u2011]\s*\n\s*", "", text)  # "de-\nscent"
            text = re.sub(r"\s+", " ", text)
            self.sentences += [
                _words(s) for s in re.split(r"(?<=[.!?])\s+(?=[^\Wa-z_])", text)]
        full = {key: _words(label) for key, label in labels.items()}
        self.names = {}
        for key, name in full.items():
            self.names[key] = [name]
            # "current" may stand for "electric current", unless another concept has it too.
            last = name[-1:]
            if len(name) > 1 and sum(last[0] in other for other in full.values()) == 1:
                self.names[key].append(last)

    def _names(self, key: str, sentence: list[str]) -> bool:
        return any(name and _find(name, sentence) for name in self.names[key])

    def _explained_with(self, key: str, other: str) -> bool:
        """A sentence starts with the concept and mentions the other one."""
        name = self.names[key][0]
        for sentence in self.sentences:
            start = 1 if sentence[:1] and sentence[0] in ("the", "a", "an") else 0
            if name and sentence[start:start + len(name)] == name and self._names(other, sentence):
                return True
        return False

    def check(self, link: Link) -> Link | None:
        """The link as the paper supports it: unchanged, turned around, or None."""
        prerequisite, dependent = link
        if not any(self._names(prerequisite, s) and self._names(dependent, s)
                   for s in self.sentences):
            return None
        if (self._explained_with(prerequisite, dependent)
                and not self._explained_with(dependent, prerequisite)):
            return dependent, prerequisite
        return link
