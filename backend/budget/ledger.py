"""Hard monthly LLM spend cap with reserved / settled / released ledger rows."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from backend.credits.meter import current_period


class BudgetExceeded(Exception):
    def __init__(self, spent: float, cap: float) -> None:
        self.spent = spent
        self.cap = cap
        super().__init__(
            "Free packs for this month are used up; the free eligibility check and "
            "circular references still work."
        )


@dataclass
class BudgetSnapshot:
    period: str
    cap_inr: float
    reserved_inr: float
    settled_inr: float
    spent_inr: float
    remaining_inr: float
    ratio: float
    warning_80: bool
    exhausted: bool


class BudgetStore(Protocol):
    async def snapshot(self, *, period: str | None = None) -> BudgetSnapshot: ...

    async def reserve(
        self, *, endpoint: str, model: str, cost_inr: float, period: str | None = None
    ) -> str: ...

    async def settle(
        self, reservation_id: str, *, input_tokens: int, output_tokens: int, cost_inr: float
    ) -> None: ...

    async def release(self, reservation_id: str) -> None: ...


class InMemoryBudgetStore:
    def __init__(self, cap_inr: float = 750.0) -> None:
        self.cap_inr = cap_inr
        self.rows: dict[str, dict] = {}

    async def snapshot(self, *, period: str | None = None) -> BudgetSnapshot:
        period = period or current_period()
        reserved = settled = 0.0
        for row in self.rows.values():
            if row["period"] != period:
                continue
            if row["status"] == "reserved":
                reserved += row["cost_inr"]
            elif row["status"] == "settled":
                settled += row["cost_inr"]
        spent = reserved + settled
        remaining = max(0.0, self.cap_inr - spent)
        ratio = spent / self.cap_inr if self.cap_inr else 1.0
        return BudgetSnapshot(
            period=period,
            cap_inr=self.cap_inr,
            reserved_inr=round(reserved, 6),
            settled_inr=round(settled, 6),
            spent_inr=round(spent, 6),
            remaining_inr=round(remaining, 6),
            ratio=ratio,
            warning_80=ratio >= 0.80,
            exhausted=spent >= self.cap_inr - 1e-9,
        )

    async def reserve(
        self, *, endpoint: str, model: str, cost_inr: float, period: str | None = None
    ) -> str:
        snap = await self.snapshot(period=period)
        # Zero-cost (free-tier) rows are bookkeeping only and are never refused.
        if cost_inr > 0 and snap.spent_inr + cost_inr > self.cap_inr + 1e-9:
            raise BudgetExceeded(snap.spent_inr, self.cap_inr)
        rid = str(uuid.uuid4())
        self.rows[rid] = {
            "id": rid,
            "period": period or current_period(),
            "endpoint": endpoint,
            "model": model,
            "input_tokens": 0,
            "output_tokens": 0,
            "cost_inr": cost_inr,
            "status": "reserved",
            "created_at": datetime.now(UTC),
        }
        return rid

    async def settle(
        self, reservation_id: str, *, input_tokens: int, output_tokens: int, cost_inr: float
    ) -> None:
        row = self.rows.get(reservation_id)
        if not row or row["status"] != "reserved":
            return
        row["status"] = "settled"
        row["input_tokens"] = input_tokens
        row["output_tokens"] = output_tokens
        row["cost_inr"] = cost_inr

    async def release(self, reservation_id: str) -> None:
        row = self.rows.get(reservation_id)
        if not row or row["status"] != "reserved":
            return
        row["status"] = "released"


class PostgresBudgetStore:
    def __init__(self, pool: Any, cap_inr: float = 750.0) -> None:
        self.pool = pool
        self.cap_inr = cap_inr

    async def snapshot(self, *, period: str | None = None) -> BudgetSnapshot:
        period = period or current_period()
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                  COALESCE(SUM(cost_inr) FILTER (WHERE status = 'reserved'), 0) AS reserved,
                  COALESCE(SUM(cost_inr) FILTER (WHERE status = 'settled'), 0) AS settled
                  FROM llm_spend_ledger
                 WHERE period = $1
                """,
                period,
            )
        reserved = float(row["reserved"])
        settled = float(row["settled"])
        spent = reserved + settled
        remaining = max(0.0, self.cap_inr - spent)
        ratio = spent / self.cap_inr if self.cap_inr else 1.0
        return BudgetSnapshot(
            period=period,
            cap_inr=self.cap_inr,
            reserved_inr=round(reserved, 6),
            settled_inr=round(settled, 6),
            spent_inr=round(spent, 6),
            remaining_inr=round(remaining, 6),
            ratio=ratio,
            warning_80=ratio >= 0.80,
            exhausted=spent >= self.cap_inr - 1e-9,
        )

    async def reserve(
        self, *, endpoint: str, model: str, cost_inr: float, period: str | None = None
    ) -> str:
        period = period or current_period()
        rid = str(uuid.uuid4())
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT
                      COALESCE(SUM(cost_inr) FILTER (
                        WHERE status IN ('reserved', 'settled')
                      ), 0) AS spent
                      FROM llm_spend_ledger
                     WHERE period = $1
                    """,
                    period,
                )
                spent = float(row["spent"])
                if cost_inr > 0 and spent + cost_inr > self.cap_inr + 1e-9:
                    raise BudgetExceeded(spent, self.cap_inr)
                await conn.execute(
                    """
                    INSERT INTO llm_spend_ledger
                      (id, period, endpoint, model, input_tokens, output_tokens, cost_inr, status)
                    VALUES ($1, $2, $3, $4, 0, 0, $5, 'reserved')
                    """,
                    rid,
                    period,
                    endpoint,
                    model,
                    cost_inr,
                )
        return rid

    async def settle(
        self, reservation_id: str, *, input_tokens: int, output_tokens: int, cost_inr: float
    ) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE llm_spend_ledger
                   SET status = 'settled',
                       input_tokens = $2,
                       output_tokens = $3,
                       cost_inr = $4
                 WHERE id = $1 AND status = 'reserved'
                """,
                reservation_id,
                input_tokens,
                output_tokens,
                cost_inr,
            )

    async def release(self, reservation_id: str) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE llm_spend_ledger
                   SET status = 'released'
                 WHERE id = $1 AND status = 'reserved'
                """,
                reservation_id,
            )
