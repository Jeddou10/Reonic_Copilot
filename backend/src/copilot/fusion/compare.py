"""Compare methods from `contracts/topics.json` -> `compareMethods`. Decide whether two facts agree."""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from copilot.fusion.models import Fact
from copilot.fusion.normalize import norm_enum, norm_id, norm_text
from copilot.fusion.topics import Topic

TextJudge = Callable[[str, str, Topic], "bool | None"]
"""Optional judge for `text` topics (the only place a model may be asked). Return None when unsure."""


def id_readings(fact: Fact) -> set[str]:
    vals = [fact.value, *(fact.candidates or [])]
    return {norm_id(v) for v in vals if v is not None}


def _is_absent(fact: Fact) -> bool:
    return fact.kind == "absent_observed"


def _as_bool(fact: Fact) -> bool | None:
    if _is_absent(fact):
        return False
    return fact.value if isinstance(fact.value, bool) else None


def agree(topic: Topic, a: Fact, b: Fact, text_judge: TextJudge | None = None) -> bool:
    """True if the two facts state compatible values for this topic."""
    if topic.value_type == "bool" or topic.compare == "presence":
        return _as_bool(a) == _as_bool(b)
    if _is_absent(a) or _is_absent(b):
        return _is_absent(a) and _is_absent(b) and _same(a.value, b.value)
    if a.value is None or b.value is None:
        return False

    if topic.compare == "exact_id":
        if topic.value_type == "number":
            tol = topic.tolerance or 0
            return abs(int(float(a.value)) - int(float(b.value))) <= tol
        return bool(id_readings(a) & id_readings(b))

    if topic.value_type == "number":
        if isinstance(a.value, str) or isinstance(b.value, str):
            return a.value == b.value
        within = abs(float(a.value) - float(b.value)) <= (topic.tolerance or 0)
        return within and topic.bucket_of(a.value) == topic.bucket_of(b.value)

    if topic.compare == "text" or topic.value_type == "text":
        ta, tb = norm_text(str(a.value)), norm_text(str(b.value))
        if ta == tb:
            return True
        # "Vaillant" vs "Vaillant ecoTEC" agree; "in the basement" vs "not in the basement" do not. Containment is
        # by whole words, so "insulated" is not inside "uninsulated" (prefix negations un-, in-, non- disagree)
        short, long_ = sorted((ta, tb), key=len)
        hit = re.search(r"(?<![\w'])" + re.escape(short) + r"(?![\w'])", long_)
        if hit and not _negates(long_[:hit.start()] + " " + long_[hit.end():], short):
            return True
        verdict = text_judge(str(a.value), str(b.value), topic) if text_judge else None
        return bool(verdict)

    return _same(a.value, b.value)


NEGATIONS = {"no", "not", "none", "never", "without", "nothing", "nowhere", "nobody", "neither", "nor", "cannot",
             "cant", "kein", "keine", "keinen", "nicht", "ohne", "nie", "niemals", "nein", "weder", "noch"}
"""Any word ending in "n't" (isn't, can't, won't, didn't, ...) is a negation too."""


def _negates(extra: str, short: str) -> bool:
    """True when the longer text adds a negation the shorter one does not have."""
    def negations(s: str) -> set[str]:
        return {w for w in re.findall(r"[\w']+", s) if w in NEGATIONS or w.endswith("n't")}
    return bool(negations(extra) - negations(short))


def _same(x: Any, y: Any) -> bool:
    if isinstance(x, list) or isinstance(y, list):
        xs = {norm_enum(v) for v in (x if isinstance(x, list) else [x])}
        ys = {norm_enum(v) for v in (y if isinstance(y, list) else [y])}
        return xs == ys
    if x is None or y is None:
        return x is None and y is None
    return norm_enum(x) == norm_enum(y)
