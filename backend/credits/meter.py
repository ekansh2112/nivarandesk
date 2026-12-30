"""Free-credit metering in Postgres (or in-memory for tests).

3 packs / device / calendar month, 9 / IP / month, 1 follow-up / pack.
Identifiers are stored only as SHA-256(salt || value).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol


def current_period(now: datetime | None = None) -> str:
    stamp = now or datetime.now(UTC)
    return stamp.strftime("%Y-%m")


def hash_subject(value: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{value.strip()}".encode()).hexdigest()


@dataclass
class CreditSnapshot:
    period: str
    device_packs_used: int
    ip_packs_used: int
    device_remaining: int
    ip_remaining: int
    remaining: int
    followups_per_pack: int


@dataclass
class CreditDecision:
    allowed: bool
    snapshot: CreditSnapshot
    reason: str = ""


class CreditStore(Protocol):
    async def snapshot(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> CreditSnapshot: ...

    async def consume_pack(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> CreditDecision: ...

    async def consume_followup(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> CreditDecision: ...

    async def refund_pack(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> None: ...

    async def refund_followup(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> None: ...


class InMemoryCreditStore:
    def __init__(self, *, device_limit: int = 3, ip_limit: int = 9, followup_limit: int = 1) -> None:
        self.device_limit = device_limit
        self.ip_limit = ip_limit
        self.followup_limit = followup_limit
        self._packs: dict[tuple[str, str, str], int] = {}
        self._followups: dict[tuple[str, str, str], int] = {}

    def _get(self, table: dict, key: tuple[str, str, str]) -> int:
        return table.get(key, 0)

    async def snapshot(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> CreditSnapshot:
        period = period or current_period()
        d = self._get(self._packs, (device_hash, "device", period))
        i = self._get(self._packs, (ip_hash, "ip", period))
        d_rem = max(0, self.device_limit - d)
        i_rem = max(0, self.ip_limit - i)
        return CreditSnapshot(
            period=period,
            device_packs_used=d,
            ip_packs_used=i,
            device_remaining=d_rem,
            ip_remaining=i_rem,
            remaining=min(d_rem, i_rem),
            followups_per_pack=self.followup_limit,
        )

    async def consume_pack(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> CreditDecision:
        snap = await self.snapshot(device_hash, ip_hash, period=period)
        if snap.remaining <= 0:
            return CreditDecision(
                allowed=False,
                snapshot=snap,
                reason="Free Escalation Packs for this device/network are used up this month.",
            )
        period = snap.period
        self._packs[(device_hash, "device", period)] = snap.device_packs_used + 1
        self._packs[(ip_hash, "ip", period)] = snap.ip_packs_used + 1
        snap = await self.snapshot(device_hash, ip_hash, period=period)
        return CreditDecision(allowed=True, snapshot=snap)

    async def consume_followup(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> CreditDecision:
        period = period or current_period()
        key = (device_hash, "device", period)
        used = self._followups.get(key, 0)
        # 1 follow-up per pack actually consumed this month.
        packs = self._get(self._packs, (device_hash, "device", period))
        allowed_followups = packs * self.followup_limit
        snap = await self.snapshot(device_hash, ip_hash, period=period)
        if used >= allowed_followups or allowed_followups <= 0:
            return CreditDecision(
                allowed=False,
                snapshot=snap,
                reason="No follow-up remaining for this month's packs (1 per pack).",
            )
        self._followups[key] = used + 1
        return CreditDecision(allowed=True, snapshot=snap)

    async def refund_pack(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> None:
        period = period or current_period()
        for key in ((device_hash, "device", period), (ip_hash, "ip", period)):
            self._packs[key] = max(0, self._packs.get(key, 0) - 1)

    async def refund_followup(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> None:
        key = (device_hash, "device", period or current_period())
        self._followups[key] = max(0, self._followups.get(key, 0) - 1)


class PostgresCreditStore:
    def __init__(
        self,
        pool: Any,
        *,
        device_limit: int = 3,
        ip_limit: int = 9,
        followup_limit: int = 1,
    ) -> None:
        self.pool = pool
        self.device_limit = device_limit
        self.ip_limit = ip_limit
        self.followup_limit = followup_limit

    async def snapshot(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> CreditSnapshot:
        period = period or current_period()
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT subject_type, packs_used, followups_used
                  FROM credit_usage
                 WHERE period = $1
                   AND (
                        (subject_hash = $2 AND subject_type = 'device')
                     OR (subject_hash = $3 AND subject_type = 'ip')
                   )
                """,
                period,
                device_hash,
                ip_hash,
            )
        used = {r["subject_type"]: int(r["packs_used"]) for r in rows}
        d = used.get("device", 0)
        i = used.get("ip", 0)
        d_rem = max(0, self.device_limit - d)
        i_rem = max(0, self.ip_limit - i)
        return CreditSnapshot(
            period=period,
            device_packs_used=d,
            ip_packs_used=i,
            device_remaining=d_rem,
            ip_remaining=i_rem,
            remaining=min(d_rem, i_rem),
            followups_per_pack=self.followup_limit,
        )

    async def consume_pack(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> CreditDecision:
        period = period or current_period()
        try:
            async with self.pool.acquire() as conn:
                async with conn.transaction():
                    device_ok = await _increment(
                        conn, device_hash, "device", period, self.device_limit, column="packs_used"
                    )
                    ip_ok = await _increment(
                        conn, ip_hash, "ip", period, self.ip_limit, column="packs_used"
                    )
                    if not device_ok or not ip_ok:
                        raise _Rollback()
        except _Rollback:
            snap = await self.snapshot(device_hash, ip_hash, period=period)
            return CreditDecision(
                allowed=False,
                snapshot=snap,
                reason="Free Escalation Packs for this device/network are used up this month.",
            )
        snap = await self.snapshot(device_hash, ip_hash, period=period)
        return CreditDecision(allowed=True, snapshot=snap)

    async def consume_followup(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> CreditDecision:
        period = period or current_period()
        snap = await self.snapshot(device_hash, ip_hash, period=period)
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                UPDATE credit_usage
                   SET followups_used = followups_used + 1, updated_at = now()
                 WHERE subject_hash = $1 AND subject_type = 'device' AND period = $2
                   AND followups_used < packs_used * $3
             RETURNING followups_used
                """,
                device_hash,
                period,
                self.followup_limit,
            )
        if row is None:
            return CreditDecision(
                allowed=False,
                snapshot=snap,
                reason="No follow-up remaining for this month's packs (1 per pack).",
            )
        return CreditDecision(allowed=True, snapshot=snap)


    async def refund_pack(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE credit_usage
                   SET packs_used = GREATEST(packs_used - 1, 0), updated_at = now()
                 WHERE period = $1
                   AND (
                        (subject_hash = $2 AND subject_type = 'device')
                     OR (subject_hash = $3 AND subject_type = 'ip')
                   )
                """,
                period or current_period(),
                device_hash,
                ip_hash,
            )

    async def refund_followup(
        self, device_hash: str, ip_hash: str, *, period: str | None = None
    ) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE credit_usage
                   SET followups_used = GREATEST(followups_used - 1, 0), updated_at = now()
                 WHERE subject_hash = $1 AND subject_type = 'device' AND period = $2
                """,
                device_hash,
                period or current_period(),
            )


class _Rollback(Exception):
    pass


async def _increment(
    conn: Any,
    subject_hash: str,
    subject_type: str,
    period: str,
    limit: int,
    *,
    column: str,
) -> bool:
    row = await conn.fetchrow(
        f"""
        INSERT INTO credit_usage (subject_hash, subject_type, period, packs_used, followups_used)
        VALUES ($1, $2, $3, 1, 0)
        ON CONFLICT (subject_hash, subject_type, period)
        DO UPDATE SET {column} = credit_usage.{column} + 1, updated_at = now()
        WHERE credit_usage.{column} < $4
        RETURNING {column}
        """,
        subject_hash,
        subject_type,
        period,
        limit,
    )
    return row is not None
