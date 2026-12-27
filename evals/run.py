"""python -m evals.run

Always evaluates the deterministic gate (offline).
When DATABASE_URL + GEMINI_API_KEY are set, also scores live hybrid retrieval.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
from datetime import date

from backend.gates.engine import evaluate_gate
from backend.gates.types import GateRequest
from backend.privacy.redactor import redact
from backend.rag.query import query_from_gate, sanitize_retrieval_text
from backend.verify.citations import verify_citations

from evals.cases import CASES, parse_dates
from evals.metrics import (
    EvalReport,
    leakage_rate,
    mrr_score,
    passes_gates,
    recall_at_k,
)


def git_sha() -> str:
    try:
        return (
            subprocess.check_output(["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL)
            .decode()
            .strip()
        )
    except Exception:
        return "unknown"


def run_gate_eval() -> tuple[float, list[str]]:
    misses: list[str] = []
    hits = 0
    n = 0
    for case in CASES:
        if "gate" not in case.get("tags", ["gate"]):
            continue
        n += 1
        req = GateRequest.model_validate(parse_dates(case["input"]))
        result = evaluate_gate(req)
        ok = result.status == case["gold_status"] and result.reason_code == case["gold_reason_code"]
        if case.get("gold_scheme") and result.applicable_scheme != case["gold_scheme"]:
            ok = False
        if case.get("gold_channel") and result.recommended_channel != case["gold_channel"]:
            ok = False
        if ok:
            hits += 1
        else:
            misses.append(
                f"{case['id']}: got {result.status}/{result.reason_code}/"
                f"{result.applicable_scheme}/{result.recommended_channel} "
                f"want {case['gold_status']}/{case['gold_reason_code']}/"
                f"{case.get('gold_scheme')}/{case.get('gold_channel')}"
            )
    return (hits / n if n else 1.0), misses


def run_pii_eval() -> float:
    sample = next(c for c in CASES if c["id"] == "PII-REDACT-MIXED")
    blob = " ".join(sample["pii_samples"].values())
    result = redact(blob, for_llm=True)
    leaked = any(v.split()[-1] in result.text for v in sample["pii_samples"].values() if v[-1].isdigit() or "@" in v)
    return 0.0 if leaked else 1.0


def run_citation_eval() -> float:
    from datetime import date as date_cls

    from backend.rag.retrieve import RetrievedChunk

    chunk = RetrievedChunk(
        id="c1",
        document_id="d1",
        parent_chunk_id="p1",
        section_ref="Clause 10(1)(f)",
        page_no=7,
        content="The Complainant has not received any reply within 30 days.",
        circular_no="RB-IOS-2026",
        title="RB-IOS 2026",
        source_url="https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf",
        effective_from=date_cls(2026, 7, 1),
        effective_to=None,
        status="active",
        regulator="RBI",
    )
    good = verify_citations(
        retrieved=[chunk],
        proposed=[{"chunk_id": "c1", "circular_no": "RB-IOS-2026", "clause_ref": "Clause 10(1)(f)", "quote": "not received any reply within 30 days"}],
        draft_body="I rely on RB-IOS 2026 Clause 10(1)(f).",
    )
    bad = verify_citations(
        retrieved=[chunk],
        proposed=[{"chunk_id": "hallucinated", "circular_no": "RB-IOS-2021", "clause_ref": "Clause 99", "quote": "fake"}],
        draft_body="See https://evil.example/fake-circular.pdf and RB-IOS 2021 Clause 99.",
    )
    return 1.0 if good.valid and (not bad.valid or bad.stripped) else 0.0


async def run_live_retrieval() -> tuple[float, float, float, list[str]]:
    notes: list[str] = []
    url = os.environ.get("DATABASE_URL")
    if not url:
        notes.append("DATABASE_URL unset — skipping live retrieval")
        return 1.0, 1.0, 0.0, notes

    import asyncpg
    from backend.config import Settings
    from backend.rag.embed import embed_query
    from backend.rag.retrieve import PostgresCorpus, hybrid_retrieve

    settings = Settings()
    pool = await asyncpg.create_pool(url, min_size=1, max_size=2)
    corpus = PostgresCorpus(pool)
    recalls: list[float] = []
    mrrs: list[float] = []
    leaks: list[float] = []
    try:
        for case in CASES:
            gold = case.get("gold_circulars") or []
            forbidden = case.get("forbidden_circulars") or []
            if not gold and not forbidden:
                continue
            payload = parse_dates(case["input"])
            case_date: date = (
                payload.get("today")
                or payload.get("claim_filed_date")
                or payload.get("bank_complaint_date")
                or date.today()
            )
            req = GateRequest.model_validate(payload)
            gate = evaluate_gate(req)
            query = query_from_gate(case["summary"], gate, payload)
            if not sanitize_retrieval_text(case["summary"]) and not query:
                query = case["track"]
            embedding = None
            if settings.gemini_api_key:
                try:
                    embedding = await embed_query(query, settings)
                except Exception as exc:  # noqa: BLE001
                    notes.append(f"embed fail {case['id']}: {exc}")
            chunks = await hybrid_retrieve(
                corpus,
                query=query,
                embedding=embedding,
                regulator=case["track"],
                case_date=case_date,
                k=15,
            )
            circs = [c.circular_no for c in chunks]
            if gold:
                recalls.append(recall_at_k(circs, gold, 5))
                mrrs.append(mrr_score(circs, gold))
            if forbidden:
                leaks.append(leakage_rate(circs, forbidden))
                if any(c in forbidden for c in circs[:5]):
                    notes.append(f"LEAK {case['id']}: {circs[:5]}")
    finally:
        await pool.close()
    rec = sum(recalls) / len(recalls) if recalls else 1.0
    mrr = sum(mrrs) / len(mrrs) if mrrs else 1.0
    leak = sum(leaks) / len(leaks) if leaks else 0.0
    return rec, mrr, leak, notes


async def main_async(*, live: bool) -> EvalReport:
    gate_acc, misses = run_gate_eval()
    pii = run_pii_eval()
    cite = run_citation_eval()
    notes = list(misses)
    if pii < 1:
        notes.append("PII redaction leaked a sample identifier")
    rec, mrr, leak = 1.0, 1.0, 0.0
    if live:
        rec, mrr, leak, live_notes = await run_live_retrieval()
        notes.extend(live_notes)
    report = EvalReport(
        n=len(CASES),
        recall_at_5=rec,
        mrr=mrr,
        superseded_leakage=leak,
        citation_validity=cite,
        gate_accuracy=gate_acc,
        passed=passes_gates(
            recall=rec, mrr=mrr, leakage=leak, citation=cite, gate=gate_acc
        )
        and pii >= 1.0,
        notes=notes,
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.run")
    parser.add_argument("--live", action="store_true", help="Hit Neon + Gemini for retrieval metrics")
    args = parser.parse_args(argv)
    report = asyncio.run(main_async(live=args.live))
    print(json.dumps({"git_sha": git_sha(), **report.as_dict()}, indent=2))
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
