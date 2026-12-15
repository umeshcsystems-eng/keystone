"""
Step 8.1 · Grading a detector against the answer key.

Two questions, the same ones a project manager would ask:

    Did it flag the right jobs?     precision  = flagged jobs that really were at risk
                                    recall     = at-risk jobs that got flagged
                                    F1         = one number balancing the two
    Did it say why correctly?       cause hit  = flagged at-risk jobs where one named
                                                 cause matches a true cause

Scores are also split by phase, because a job that hasn't released its design
yet carries little evidence: nobody, human or agent, should be expected to
call those reliably.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .key import Truth


@dataclass
class Score:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    cause_hits: int = 0
    rows: list[dict] = field(default_factory=list)

    @property
    def n(self) -> int:
        return self.tp + self.fp + self.fn + self.tn

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    @property
    def cause_accuracy(self) -> float:
        return self.cause_hits / self.tp if self.tp else 0.0

    def add(self, other: "Score") -> "Score":
        return Score(self.tp + other.tp, self.fp + other.fp, self.fn + other.fn, self.tn + other.tn,
                     self.cause_hits + other.cause_hits, self.rows + other.rows)

    def line(self) -> str:
        return (f"n={self.n:<4} precision {self.precision:5.0%}  recall {self.recall:5.0%}  "
                f"F1 {self.f1:4.2f}  cause hit {self.cause_accuracy:5.0%}  "
                f"(TP {self.tp}, FP {self.fp}, FN {self.fn}, TN {self.tn})")


def grade(detections: dict, key: dict[str, Truth], phase: str | None = None) -> Score:
    """Compare one detector run with the answer key. Jobs the detector skipped count as 'not flagged'."""
    s = Score()
    for job, truth in sorted(key.items()):
        if phase and truth.phase != phase:
            continue
        d = detections["jobs"].get(job, {"at_risk": False, "causes": []})
        flagged, actual = bool(d.get("at_risk")), truth.at_risk
        hit = flagged and actual and bool(set(d.get("causes") or []) & truth.causes())
        if flagged and actual:
            s.tp += 1
            s.cause_hits += hit
        elif flagged:
            s.fp += 1
        elif actual:
            s.fn += 1
        else:
            s.tn += 1
        s.rows.append({"as_of": detections["as_of"], "job": job, "phase": truth.phase, "stage": truth.stage,
                       "truth": truth.at_risk, "true_causes": sorted(truth.causes()),
                       "flagged": flagged, "causes": d.get("causes") or [], "cause_hit": hit,
                       "evidence": d.get("evidence") or [],
                       "ship_days_vs_promise": truth.ship_days_vs_promise,
                       "cost_overrun_pct": truth.cost_overrun_pct})
    return s
