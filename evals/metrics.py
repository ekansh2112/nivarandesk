"""Recall@5, MRR, superseded leakage, citation validity, gate accuracy."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EvalReport:
    n: int
    recall_at_5: float
    mrr: float
    superseded_leakage: float
    citation_validity: float
    gate_accuracy: float
    passed: bool
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "n": self.n,
            "recall_at_5": round(self.recall_at_5, 4),
            "mrr": round(self.mrr, 4),
            "superseded_leakage": round(self.superseded_leakage, 4),
            "citation_validity": round(self.citation_validity, 4),
            "gate_accuracy": round(self.gate_accuracy, 4),
            "passed": self.passed,
            "notes": self.notes,
        }


def recall_at_k(retrieved: list[str], gold: list[str], k: int = 5) -> float:
    if not gold:
        return 1.0
    top = set(retrieved[:k])
    hits = sum(1 for g in gold if g in top)
    return hits / len(gold)


def mrr_score(retrieved: list[str], gold: list[str]) -> float:
    gold_set = set(gold)
    if not gold_set:
        return 1.0
    for i, item in enumerate(retrieved, start=1):
        if item in gold_set:
            return 1.0 / i
    return 0.0


def leakage_rate(retrieved: list[str], forbidden: list[str]) -> float:
    if not retrieved:
        return 0.0
    bad = set(forbidden)
    leaks = sum(1 for r in retrieved if r in bad)
    return leaks / len(retrieved)


def passes_gates(
    *,
    recall: float,
    mrr: float,
    leakage: float,
    citation: float,
    gate: float,
) -> bool:
    return (
        recall >= 0.85
        and mrr >= 0.75
        and leakage <= 1e-9
        and citation >= 1.0 - 1e-9
        and gate >= 1.0 - 1e-9
    )
