"""Typed interpretation of accepted native observations for WM owners.

This module is the single place where a raw v2.3 observation payload becomes decision-shaped
facts. It follows the observation contract instead of guessing:

- Only an accepted, fresh, in-scope observation is interpreted. Missing, stale, disconnected or
  scope-mismatched snapshots produce an explicit unavailable state; a retained snapshot is never
  presented as current truth.
- Unknown is never folded into none: casting/channelling ``unknown`` stays distinct from an
  observed ``none``, and an aura ``unknown`` stays distinct from an observed empty slot set.
- The interpretation never invents what the wire does not carry: affordability, aura polarity,
  interruptibility and server permissions are always reported as unknown.
- Player, session epoch, world generation, state revision and observation age travel with every
  fact, so a consumer can prove which observation a decision or refusal was based on.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .constants import MAX_AURA_SLOTS, OBSERVATION_SCHEMA_VERSION

# Facts no native observation can establish. Consumers must treat them as unknown instead of
# deriving a guess from another field.
UNKNOWN_FACTS: tuple[str, ...] = (
    "affordability",
    "aura_polarity",
    "interruptibility",
    "server_permission",
)

_LIFELESS_STATES = frozenset({"dead", "ghost"})
_ACTIVE_STATE = "active"
_NONE_STATE = "none"

# Intents that start something and must not be admitted against a known-dead player. Stop and
# selection intents stay admissible: they cannot conflict with the death state.
_DEATH_GUARDED_INTENTS = frozenset(
    {
        "attack_start",
        "cast",
        "cast_cancel",
        "gossip_select",
        "interact",
        "loot_money",
        "loot_release",
        "loot_take",
        "quest_accept",
        "quest_choose_reward",
        "quest_complete",
        "use_object",
    }
)


@dataclass(frozen=True, slots=True)
class NativeActivity:
    """One cast or channel fact, exactly as the observation states it."""

    state: str = "unknown"
    spell_id: int | None = None
    attempt_serial: int | None = None
    cancel_requested: bool | None = None
    duration_ms: int | None = None
    remaining_ms: int | None = None
    start_observed_at_unix_ms: int | None = None

    def active(self) -> bool:
        return self.state == _ACTIVE_STATE

    def observed_none(self) -> bool:
        return self.state == _NONE_STATE

    def to_payload(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "spell_id": self.spell_id,
            "attempt_serial": self.attempt_serial,
            "cancel_requested": self.cancel_requested,
            "duration_ms": self.duration_ms,
            "remaining_ms": self.remaining_ms,
            "start_observed_at_unix_ms": self.start_observed_at_unix_ms,
        }


@dataclass(frozen=True, slots=True)
class NativeTerminal:
    """The last terminal cast edge, retaining its outcome distinction."""

    state: str = "unknown"
    outcome: str = "unknown"
    spell_id: int | None = None
    attempt_serial: int | None = None
    ended_observed_at_unix_ms: int | None = None

    def present(self) -> bool:
        return self.state == "present"

    def to_payload(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "outcome": self.outcome,
            "spell_id": self.spell_id,
            "attempt_serial": self.attempt_serial,
            "ended_observed_at_unix_ms": self.ended_observed_at_unix_ms,
        }


@dataclass(frozen=True, slots=True)
class NativeAura:
    """One observed aura slot; the raw wire values are preserved without classification."""

    slot: int
    spell_id: int
    flags: int
    level: int
    charges: int
    caster_guid: int
    max_duration_ms: int
    duration_ms: int

    def to_payload(self) -> dict[str, int]:
        return {
            "slot": self.slot,
            "spell_id": self.spell_id,
            "flags": self.flags,
            "level": self.level,
            "charges": self.charges,
            "caster_guid": self.caster_guid,
            "max_duration_ms": self.max_duration_ms,
            "duration_ms": self.duration_ms,
        }


@dataclass(frozen=True, slots=True)
class NativeSelfState:
    """The typed, decision-shaped view of one accepted native observation."""

    available: bool = False
    reason: str | None = None
    player_guid: int | None = None
    session_epoch: int | None = None
    world_generation: int | None = None
    state_revision: int | None = None
    observed_at_unix_ms: int | None = None
    received_at_unix_ms: int | None = None
    age_ms: int | None = None
    position_age_ms: int | None = None
    health: int | None = None
    max_health: int | None = None
    power_type: int | None = None
    power: int | None = None
    powers: tuple[int | None, ...] = ()
    max_powers: tuple[int | None, ...] = ()
    combat: str = "unknown"
    death: str = "unknown"
    casting: NativeActivity = field(default_factory=NativeActivity)
    channeling: NativeActivity = field(default_factory=NativeActivity)
    last_cast_end: NativeTerminal = field(default_factory=NativeTerminal)
    auras_state: str = "unknown"
    auras_complete: bool = False
    auras: tuple[NativeAura, ...] = ()
    unknowns: tuple[str, ...] = UNKNOWN_FACTS

    def busy(self) -> bool:
        return self.casting.active() or self.channeling.active()

    def lifeless(self) -> bool | None:
        """True when the observation positively reports a dead/ghost player, else None."""
        if not self.available:
            return None
        if self.death in _LIFELESS_STATES:
            return True
        if self.death == "unknown":
            return None
        return False

    def conflict_for(self, action: object) -> tuple[str, str] | None:
        """Refuse an intent that the current observation positively conflicts with.

        Returns ``(code, message)`` or ``None``. Only observed facts cause a refusal; unknown or
        unavailable facts never block (the client still answers the request authoritatively).
        """
        if not self.available:
            return None
        kind = action.get("kind") if isinstance(action, Mapping) else None
        if not isinstance(kind, str):
            return None
        if kind in _DEATH_GUARDED_INTENTS and self.death in _LIFELESS_STATES:
            return (
                "observed_dead",
                f"the accepted observation reports the player {self.death}; refusing {kind} "
                "until a fresh observation reports alive",
            )
        if kind == "cast":
            if self.casting.active():
                return (
                    "observed_busy_casting",
                    f"the observed player is already casting spell {self.casting.spell_id}; "
                    "wait for its terminal edge or cancel it",
                )
            if self.channeling.active():
                return (
                    "observed_busy_channeling",
                    f"the observed player is channelling spell {self.channeling.spell_id}",
                )
        if (
            kind == "cast_cancel"
            and self.casting.observed_none()
            and self.channeling.observed_none()
        ):
            return (
                "observed_no_active_cast",
                "the accepted observation reports no active cast or channel to cancel",
            )
        return None

    def provenance(self) -> dict[str, Any]:
        """Everything a consumer needs to prove which observation a decision rests on."""
        return {
            "available": self.available,
            "reason": self.reason,
            "player_guid": self.player_guid,
            "session_epoch": self.session_epoch,
            "world_generation": self.world_generation,
            "state_revision": self.state_revision,
            "observed_at_unix_ms": self.observed_at_unix_ms,
            "received_at_unix_ms": self.received_at_unix_ms,
            "age_ms": self.age_ms,
            "position_age_ms": self.position_age_ms,
        }

    def to_payload(self) -> dict[str, Any]:
        """A bounded, JSON-ready projection for context packs and health status."""
        return {
            **self.provenance(),
            "health": self.health,
            "max_health": self.max_health,
            "power_type": self.power_type,
            "power": self.power,
            "powers": list(self.powers) if self.available else [],
            "max_powers": list(self.max_powers) if self.available else [],
            "combat": self.combat,
            "death": self.death,
            "busy": self.busy(),
            "casting": self.casting.to_payload(),
            "channeling": self.channeling.to_payload(),
            "last_cast_end": self.last_cast_end.to_payload(),
            "auras": {
                "state": self.auras_state,
                "complete": self.auras_complete,
                "slots": [aura.to_payload() for aura in self.auras],
            },
            "unknowns": list(self.unknowns),
        }


def interpret_payload(
    payload: Mapping[str, Any],
    *,
    received_at_unix_ms: int | None = None,
) -> NativeSelfState:
    """Interpret one validated v2.3 observation payload. Never raises on missing fields."""
    if payload.get("schema_version") != OBSERVATION_SCHEMA_VERSION:
        return NativeSelfState(
            available=False, reason="unsupported_schema", received_at_unix_ms=received_at_unix_ms
        )
    snapshot_state = payload.get("snapshot_state")
    if snapshot_state is not None and snapshot_state != "valid":
        return NativeSelfState(
            available=False,
            reason=f"snapshot_{snapshot_state}",
            received_at_unix_ms=received_at_unix_ms,
        )

    resources = _mapping(payload.get("resources"))
    casting = _mapping(payload.get("casting"))
    channeling = _mapping(payload.get("channeling"))
    terminal = _mapping(payload.get("last_cast_end"))
    auras = _mapping(payload.get("auras"))
    death = _mapping(payload.get("death"))
    combat = _mapping(payload.get("combat"))

    powers = _power_pairs(resources.get("powers"))
    max_powers = _power_pairs(resources.get("max_powers"))
    slots = auras.get("slots")
    aura_slots: list[NativeAura] = []
    if isinstance(slots, list):
        for raw in slots[:MAX_AURA_SLOTS]:
            aura = _aura(raw)
            if aura is not None:
                aura_slots.append(aura)

    cast_cancel_requested = casting.get("cancel_requested")
    return NativeSelfState(
        available=True,
        player_guid=_positive_int(payload.get("player_guid")),
        session_epoch=_positive_int(payload.get("session_epoch")),
        world_generation=_positive_int(payload.get("world_generation")),
        state_revision=_positive_int(payload.get("state_revision")),
        observed_at_unix_ms=_nonnegative_int(payload.get("observed_at_unix_ms")),
        received_at_unix_ms=_nonnegative_int(
            payload.get("received_at_unix_ms", received_at_unix_ms)
        ),
        age_ms=_nonnegative_int(payload.get("age_ms")),
        position_age_ms=_nonnegative_int(payload.get("position_age_ms")),
        health=_nonnegative_int(resources.get("health")),
        max_health=_nonnegative_int(resources.get("max_health")),
        power_type=_nonnegative_int(resources.get("power_type"), maximum=6),
        power=_nonnegative_int(resources.get("power")),
        powers=powers,
        max_powers=max_powers,
        combat=_state(combat.get("state"), default="unknown"),
        death=_state(death.get("state"), default="unknown"),
        casting=NativeActivity(
            state=_state(casting.get("state")),
            spell_id=_positive_int(casting.get("spell_id")),
            attempt_serial=_positive_int(casting.get("attempt_serial")),
            cancel_requested=(
                bool(cast_cancel_requested)
                if isinstance(cast_cancel_requested, bool)
                else None
            ),
            duration_ms=None,
            remaining_ms=_nonnegative_int(casting.get("start_remaining_ms")),
            start_observed_at_unix_ms=_nonnegative_int(
                casting.get("start_observed_at_unix_ms")
            ),
        ),
        channeling=NativeActivity(
            state=_state(channeling.get("state")),
            spell_id=_positive_int(channeling.get("spell_id")),
            duration_ms=_nonnegative_int(channeling.get("duration_ms")),
            remaining_ms=_nonnegative_int(channeling.get("remaining_ms")),
            start_observed_at_unix_ms=_nonnegative_int(
                channeling.get("start_observed_at_unix_ms")
            ),
        ),
        last_cast_end=NativeTerminal(
            state=_state(terminal.get("state"), default="unknown"),
            outcome=_state(terminal.get("outcome"), default="unknown"),
            spell_id=_positive_int(terminal.get("spell_id")),
            attempt_serial=_positive_int(terminal.get("attempt_serial")),
            ended_observed_at_unix_ms=_nonnegative_int(
                terminal.get("ended_observed_at_unix_ms")
            ),
        ),
        auras_state=_state(auras.get("state"), default="unknown"),
        auras_complete=bool(auras.get("complete")),
        auras=tuple(aura_slots),
    )


def interpret_snapshot(snapshot: object) -> NativeSelfState | None:
    """Interpret a WM context snapshot envelope produced by the native context adapter.

    Returns ``None`` when the object is not a native-client observation envelope (for example the
    DB fallback snapshot), so callers can degrade explicitness instead of inventing state.
    """
    envelope = _mapping(snapshot)
    payload = envelope.get("payload")
    if not isinstance(payload, Mapping):
        return None
    if payload.get("schema_version") != OBSERVATION_SCHEMA_VERSION:
        return None
    if envelope.get("context_kind") not in (None, "native_client_observation"):
        return None
    return interpret_payload(payload)


def interpret_store(store: object, player_guid: int | None) -> NativeSelfState:
    """Interpret the store's fresh accepted observation, or explain why none is available."""
    guid = _positive_int(player_guid)
    if guid is None:
        return NativeSelfState(available=False, reason="no_player_scope")
    status_for = getattr(store, "status_for", None)
    if not callable(status_for):
        return NativeSelfState(available=False, reason="no_store")
    status = status_for(guid)
    if getattr(status, "state", None) != "valid" or getattr(status, "observation", None) is None:
        return NativeSelfState(
            available=False,
            reason=f"observation_{getattr(status, 'state', 'unknown')}",
            player_guid=guid,
        )
    stored = status.observation
    from .context_adapter import observation_payload

    stats = store.stats()
    payload = observation_payload(
        stored.observation,
        stored,
        source_session_state=getattr(stats, "source_session_state", None),
        health_age_ms=getattr(stats, "health_age_ms", None),
    )
    return interpret_payload(payload, received_at_unix_ms=stored.received_at_unix_ms)


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _state(value: object, *, default: str = "unknown") -> str:
    return value if isinstance(value, str) else default


def _positive_int(value: object, *, maximum: int = (1 << 64) - 1) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value <= 0 or value > maximum:
        return None
    return int(value)


def _nonnegative_int(value: object, *, maximum: int = (1 << 64) - 1) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if value < 0 or value > maximum:
        return None
    return int(value)


def _power_pairs(value: object) -> tuple[int | None, ...]:
    if not isinstance(value, list) or len(value) != 7:
        return ()
    pairs: list[int | None] = []
    for item in value:
        pairs.append(_nonnegative_int(item, maximum=(1 << 32) - 1))
    return tuple(pairs)


def _aura(value: object) -> NativeAura | None:
    raw = _mapping(value)
    slot = _nonnegative_int(raw.get("slot"), maximum=255)
    spell_id = _nonnegative_int(raw.get("spell_id"), maximum=(1 << 32) - 1)
    if slot is None or spell_id is None:
        return None
    return NativeAura(
        slot=slot,
        spell_id=spell_id,
        flags=_nonnegative_int(raw.get("flags"), maximum=255) or 0,
        level=_nonnegative_int(raw.get("level"), maximum=255) or 0,
        charges=_nonnegative_int(raw.get("charges"), maximum=255) or 0,
        caster_guid=_nonnegative_int(raw.get("caster_guid")) or 0,
        max_duration_ms=_nonnegative_int(raw.get("max_duration_ms"), maximum=(1 << 32) - 1)
        or 0,
        duration_ms=_nonnegative_int(raw.get("duration_ms"), maximum=(1 << 32) - 1) or 0,
    )
