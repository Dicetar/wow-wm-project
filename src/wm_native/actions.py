"""Bounded admission and result lifecycle for typed player intents on the native seam.

The broker is the WM-side owner of one client's action requests. It is not a second execution bus:
it validates typed arguments, assigns request identities, enforces scope/deadline/deduplication,
forwards through the existing receiver connection, and records the authoritative result the client
reports. Nothing here decides gameplay success.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

MAX_PENDING_ACTIONS = 16
MAX_RECENT_ACTIONS = 64
MAX_REQUEST_ID_CHARS = 64
MAX_ACTION_DETAIL_CHARS = 200
DEFAULT_ACTION_DEADLINE_S = 30
MAX_ACTION_DEADLINE_S = 300

NON_TERMINAL_STATUSES = frozenset({"accepted", "sent"})
# `launched` is a terminal action state, not gameplay success: the cast completed, but damage,
# quest progress or any other effect is not established by it.
TERMINAL_STATUSES = frozenset(
    {
        "launched",
        "succeeded",
        "failed",
        "rejected",
        "cancelled",
        "expired",
        "unsupported",
        "unknown",
    }
)
STATUSES = NON_TERMINAL_STATUSES | TERMINAL_STATUSES

# Strict typed argument tables for the permitted intents. An unknown kind or key is refused at
# admission, never forwarded as a free-form payload.
_ACTION_ARGS: dict[str, frozenset[str]] = {
    "set_target": frozenset({"guid"}),
    "attack_start": frozenset({"guid"}),
    "attack_stop": frozenset(),
    "cast": frozenset({"spell_id", "target"}),
    "cast_cancel": frozenset(),
    "interact": frozenset({"guid"}),
    "gossip_select": frozenset({"guid", "option"}),
    "use_object": frozenset({"guid"}),
    "quest_accept": frozenset({"npc", "quest"}),
    "quest_complete": frozenset({"npc", "quest"}),
    "quest_choose_reward": frozenset({"npc", "quest", "reward"}),
    "loot_take": frozenset({"source", "slot"}),
    "loot_money": frozenset({"source"}),
    "loot_release": frozenset({"source"}),
    "move_start": frozenset({"direction"}),
    "move_stop": frozenset(),
}
_MOVE_DIRECTIONS = frozenset(
    {"forward", "backward", "strafe_left", "strafe_right", "turn_left", "turn_right"}
)


class ActionAdmissionError(ValueError):
    """A request refused before any bytes are sent (a typed, caller-facing refusal)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(slots=True)
class PendingAction:
    request_id: str
    action: dict[str, Any]
    session_epoch: int
    world_generation: int
    player_guid: int
    deadline_unix_ms: int
    idempotency_key: str | None = None
    sent: bool = False
    status: str = "queued"
    detail: str | None = None
    # The typed observation facts the admission guard used, so a refusal or admission can prove
    # which accepted observation it rested on.
    guarded_by: dict[str, Any] | None = None
    # Evidence reported by the client for the correlated result (attempt identity, terminal).
    evidence: dict[str, Any] | None = None


@dataclass(slots=True)
class ActionResultRecord:
    request_id: str
    status: str
    detail: str | None
    session_epoch: int
    world_generation: int
    evidence: dict[str, Any] | None = None


@dataclass(slots=True)
class ActionStats:
    submitted: int = 0
    refused: int = 0
    sent: int = 0
    results: int = 0
    duplicates: int = 0
    expired: int = 0
    cancelled: int = 0
    connection_lost: int = 0


class ActionBroker:
    """One bounded pending set and one result history for the connected client."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: dict[str, PendingAction] = {}
        self._recent: dict[str, ActionResultRecord] = {}
        self._by_idempotency: dict[str, str] = {}
        self._stats = ActionStats()

    # -- admission -------------------------------------------------------------------------

    def submit(
        self,
        *,
        action: object,
        session_epoch: int,
        world_generation: int,
        player_guid: int,
        deadline_s: int = DEFAULT_ACTION_DEADLINE_S,
        idempotency_key: str | None = None,
        guarded_by: dict[str, Any] | None = None,
    ) -> PendingAction:
        normalized = _validate_action(action)
        _require_int(session_epoch, "session_epoch", minimum=1)
        _require_int(world_generation, "world_generation", minimum=1)
        _require_int(player_guid, "player_guid", minimum=1)
        _require_int(deadline_s, "deadline_s", minimum=1, maximum=MAX_ACTION_DEADLINE_S)
        if idempotency_key is not None and not (
            1 <= len(idempotency_key) <= 128
        ):
            raise ActionAdmissionError(
                "invalid_idempotency_key", "idempotency_key must be 1..=128 characters"
            )

        now_ms = time.time_ns() // 1_000_000
        with self._lock:
            if len(self._pending) >= MAX_PENDING_ACTIONS:
                self._stats.refused += 1
                raise ActionAdmissionError(
                    "action_queue_full", "the pending action set is full"
                )
            if idempotency_key is not None:
                existing_id = self._by_idempotency.get(idempotency_key)
                if existing_id is not None:
                    existing = self._pending.get(existing_id)
                    if existing is not None:
                        self._stats.duplicates += 1
                        return existing
                    if existing_id in self._recent:
                        self._stats.duplicates += 1
                        raise ActionAdmissionError(
                            "duplicate_resolved_action",
                            "idempotency key already has a terminal result",
                        )
                self._prune_recent()
            request_id = uuid.uuid4().hex
            pending = PendingAction(
                request_id=request_id,
                action=normalized,
                session_epoch=session_epoch,
                world_generation=world_generation,
                player_guid=player_guid,
                deadline_unix_ms=now_ms + deadline_s * 1000,
                idempotency_key=idempotency_key,
                guarded_by=guarded_by,
            )
            self._pending[request_id] = pending
            if idempotency_key is not None:
                self._by_idempotency[idempotency_key] = request_id
            self._stats.submitted += 1
            return pending

    def mark_sent(self, request_id: str) -> None:
        with self._lock:
            pending = self._pending.get(request_id)
            if pending is not None and not pending.sent:
                pending.sent = True
                pending.status = "sent"
                self._stats.sent += 1

    def payload(self, pending: PendingAction) -> dict[str, Any]:
        """The wire request for one admitted intent; scope and deadline travel with it."""
        intent = dict(pending.action)
        return {
            "type": "action_request",
            "request": {
                "request_id": pending.request_id,
                "session_epoch": pending.session_epoch,
                "world_generation": pending.world_generation,
                "player_guid": pending.player_guid,
                "deadline_unix_ms": pending.deadline_unix_ms,
                "intent": intent,
            },
        }

    # -- lifecycle -------------------------------------------------------------------------

    def on_result(self, result: Any) -> None:
        if not isinstance(result, dict):
            return
        request_id = result.get("request_id")
        status = result.get("status")
        if not isinstance(request_id, str) or not isinstance(status, str) or status not in STATUSES:
            return
        detail = result.get("detail")
        if detail is not None and (
            not isinstance(detail, str) or len(detail) > MAX_ACTION_DETAIL_CHARS
        ):
            detail = None
        evidence = _bounded_evidence(result.get("evidence"))
        request_epoch = result.get("session_epoch")
        world_generation = result.get("world_generation")
        with self._lock:
            pending = self._pending.get(request_id)
            if pending is None:
                return
            if request_epoch is not None and request_epoch != pending.session_epoch:
                return
            if world_generation is not None and world_generation != pending.world_generation:
                return
            self._stats.results += 1
            record = ActionResultRecord(
                request_id=request_id,
                status=str(status),
                detail=detail,
                session_epoch=pending.session_epoch,
                world_generation=pending.world_generation,
                evidence=evidence,
            )
            if status in TERMINAL_STATUSES:
                self._pending.pop(request_id, None)
                self._recent[request_id] = record
            else:
                pending.status = str(status)
                pending.detail = detail
                pending.evidence = evidence

    def cancel(self, request_id: str) -> bool:
        with self._lock:
            pending = self._pending.pop(request_id, None)
            if pending is None:
                return False
            self._stats.cancelled += 1
            status = "unknown" if pending.sent else "cancelled"
            detail = (
                "cancellation arrived after dispatch; the command may still execute"
                if pending.sent
                else "cancelled before dispatch"
            )
            self._recent[request_id] = ActionResultRecord(
                request_id=request_id,
                status=status,
                detail=detail,
                session_epoch=pending.session_epoch,
                world_generation=pending.world_generation,
            )
            return True

    def on_connection_closed(self) -> None:
        """A detached link cannot answer anything in flight: record the honest terminal.

        A sent intent is ``unknown`` (the command may have executed); an unsent one is
        ``cancelled`` because it never reached the link. Nothing is replayed on reconnect.
        """
        with self._lock:
            for request_id, pending in list(self._pending.items()):
                status = "unknown" if pending.sent else "cancelled"
                detail = (
                    "receiver connection ended before an authoritative result"
                    if pending.sent
                    else "receiver connection ended before dispatch"
                )
                self._recent[request_id] = ActionResultRecord(
                    request_id=request_id,
                    status=status,
                    detail=detail,
                    session_epoch=pending.session_epoch,
                    world_generation=pending.world_generation,
                    evidence=pending.evidence,
                )
                self._pending.pop(request_id, None)
                self._stats.connection_lost += 1

    def expire(self) -> None:
        now_ms = time.time_ns() // 1_000_000
        with self._lock:
            for request_id, pending in list(self._pending.items()):
                if now_ms < pending.deadline_unix_ms:
                    continue
                status = "unknown" if pending.sent else "expired"
                self._recent[request_id] = ActionResultRecord(
                    request_id=request_id,
                    status=status,
                    detail="action deadline passed without an authoritative result",
                    session_epoch=pending.session_epoch,
                    world_generation=pending.world_generation,
                    evidence=pending.evidence,
                )
                self._pending.pop(request_id, None)
                self._stats.expired += 1

    # -- diagnostics -----------------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "pending": len(self._pending),
                "capacity": MAX_PENDING_ACTIONS,
                "states": {
                    pending.request_id: pending.status
                    for pending in self._pending.values()
                },
                "recent": {
                    request_id: record.status
                    for request_id, record in list(self._recent.items())[
                        -MAX_RECENT_ACTIONS:
                    ]
                },
                "recent_evidence": {
                    request_id: record.evidence
                    for request_id, record in list(self._recent.items())[
                        -MAX_RECENT_ACTIONS:
                    ]
                    if record.evidence is not None
                },
                "stats": {
                    "submitted": self._stats.submitted,
                    "refused": self._stats.refused,
                    "sent": self._stats.sent,
                    "results": self._stats.results,
                    "duplicates": self._stats.duplicates,
                    "expired": self._stats.expired,
                    "cancelled": self._stats.cancelled,
                    "connection_lost": self._stats.connection_lost,
                },
            }

    def _prune_recent(self) -> None:
        while len(self._recent) > MAX_RECENT_ACTIONS:
            oldest = next(iter(self._recent))
            self._recent.pop(oldest, None)
        live = set(self._pending) | set(self._recent)
        for key, request_id in list(self._by_idempotency.items()):
            if request_id not in live:
                self._by_idempotency.pop(key, None)


def _bounded_evidence(value: object) -> dict[str, Any] | None:
    """Keep only the bounded, typed evidence fields a client may report."""
    if not isinstance(value, dict):
        return None
    attempt_serial = value.get("attempt_serial")
    cast_count = value.get("cast_count")
    terminal = value.get("terminal")
    correlation = value.get("correlation")
    evidence: dict[str, Any] = {
        "attempt_serial": (
            int(attempt_serial)
            if isinstance(attempt_serial, int) and not isinstance(attempt_serial, bool) and attempt_serial > 0
            else None
        ),
        "cast_count": (
            int(cast_count)
            if isinstance(cast_count, int) and not isinstance(cast_count, bool) and 0 <= cast_count <= 255
            else None
        ),
        "terminal": terminal if isinstance(terminal, str) and len(terminal) <= 33 else None,
        "correlation": correlation if isinstance(correlation, str) and len(correlation) <= 33 else None,
    }
    return evidence


def _validate_action(action: object) -> dict[str, Any]:
    if not isinstance(action, dict):
        raise ActionAdmissionError("invalid_action", "action must be an object")
    kind = action.get("kind")
    if not isinstance(kind, str) or kind not in _ACTION_ARGS:
        raise ActionAdmissionError("unsupported_action", "action kind is not supported")
    expected = _ACTION_ARGS[kind] | {"kind"}
    if set(action.keys()) != expected:
        raise ActionAdmissionError(
            "invalid_action_shape", "action arguments do not match its kind"
        )
    normalized: dict[str, Any] = {"kind": kind}
    for key, value in action.items():
        if key == "kind":
            continue
        if key == "target" and value is None:
            normalized[key] = None
            continue
        if key == "direction":
            if value not in _MOVE_DIRECTIONS:
                raise ActionAdmissionError(
                    "invalid_action_argument", "direction is not supported"
                )
            normalized[key] = value
            continue
        if key == "slot":
            _require_int(value, "slot", minimum=0, maximum=255)
            normalized[key] = int(value)
            continue
        # Menu option ids and reward-choice indices are zero-based; every other integer
        # argument names a wire identity and must be non-zero.
        minimum = 0 if key in {"option", "reward"} else 1
        _require_int(value, key, minimum=minimum, maximum=(1 << 32) - 1)
        normalized[key] = int(value)
    return normalized


def _require_int(
    value: object,
    name: str,
    *,
    minimum: int = 0,
    maximum: int = (1 << 64) - 1,
) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ActionAdmissionError("invalid_action_argument", f"{name} must be an integer")
    if value < minimum or value > maximum:
        raise ActionAdmissionError("invalid_action_argument", f"{name} is out of range")
