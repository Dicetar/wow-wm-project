"""Validated observation models for the WM native seam."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .constants import MAX_AURA_SLOTS, MAX_VISIBLE_GUIDS, OBSERVATION_SCHEMA_VERSION, POWER_PAIR_COUNT
from .errors import ObservationValidationError

_U64_MAX = (1 << 64) - 1
_U32_MAX = (1 << 32) - 1
_I64_MAX = (1 << 63) - 1

POSITION_KEYS = frozenset({"x", "y", "z", "orientation"})
TARGET_BASE_KEYS = frozenset({"state"})
TARGET_VALUE_KEYS = frozenset({"state", "guid"})
VISIBILITY_KEYS = frozenset({"complete", "total_guid_count", "guids"})
HEALTH_KEYS = frozenset(
    {
        "session_epoch",
        "world_generation",
        "player_guid",
        "state",
        "last_server_packet_at_unix_ms",
    }
)
SOURCE_SESSION_STATES = frozenset({"in_world", "transferring", "disconnected"})
OBSERVATION_KEYS = frozenset(
    {
        "schema_version",
        "session_epoch",
        "world_generation",
        "player_guid",
        "sequence",
        "state_revision",
        "observed_at_unix_ms",
        "exported_at_unix_ms",
        "client_uptime_ms",
        "map_id",
        "zone_id",
        "area_id",
        "position_observed_at_unix_ms",
        "position",
        "target",
        "combat",
        "resources",
        "death",
        "casting",
        "channeling",
        "last_cast_end",
        "auras",
        "visibility",
    }
)

COMBAT_KEYS = frozenset({"state"})
COMBAT_STATES = frozenset({"unknown", "out_of_combat", "in_combat"})
DEATH_KEYS = frozenset({"state"})
DEATH_STATES = frozenset({"unknown", "alive", "dead", "ghost"})
RESOURCE_KEYS = frozenset(
    {"health", "max_health", "power_type", "power", "powers", "max_powers"}
)
SPELL_TARGET_KEYS = frozenset(
    {
        "mask",
        "unit",
        "gameobject",
        "item",
        "source",
        "source_transport",
        "dest",
        "dest_transport",
        "string",
    }
)
CAST_KEYS = frozenset(
    {
        "state",
        "attempt_serial",
        "spell_id",
        "cast_count",
        "cast_item",
        "targets",
        "cast_flags",
        "ammo_display_id",
        "start_remaining_ms",
        "pushback_ms",
        "cancel_requested",
        "interruptible",
        "go_server_time_ms",
        "start_observed_at_unix_ms",
        "start_ui_now_seconds",
        "last_update_ui_now_seconds",
    }
)
CHANNEL_KEYS = frozenset(
    {
        "state",
        "spell_id",
        "duration_ms",
        "remaining_ms",
        "start_observed_at_unix_ms",
        "update_observed_at_unix_ms",
        "start_ui_now_seconds",
        "last_update_ui_now_seconds",
    }
)
LAST_CAST_END_KEYS = frozenset(
    {
        "state",
        "outcome",
        "attempt_serial",
        "spell_id",
        "cast_count",
        "cast_item",
        "target",
        "targets",
        "ended_observed_at_unix_ms",
    }
)
AURA_KEYS = frozenset(
    {
        "slot",
        "spell_id",
        "flags",
        "level",
        "charges",
        "caster_guid",
        "max_duration_ms",
        "duration_ms",
    }
)
AURAS_KEYS = frozenset({"state", "complete", "slots"})
CAST_ACTIVITY_STATES = frozenset({"unknown", "none", "active"})
TERMINAL_STATES = frozenset({"unknown", "present"})
AURA_KNOWLEDGE_STATES = frozenset({"unknown", "known"})
CAST_OUTCOMES = frozenset(
    {"unknown", "launched", "failed", "interrupted", "scope_lost"}
)


def _as_int(
    value: object,
    *,
    name: str,
    minimum: int = 0,
    maximum: int = _U64_MAX,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ObservationValidationError("invalid_type", f"{name} must be an integer")
    if value < minimum or value > maximum:
        raise ObservationValidationError("out_of_range", f"{name} is out of range")
    return value


def _as_float(value: object, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ObservationValidationError("invalid_type", f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ObservationValidationError("non_finite", f"{name} must be finite")
    return number


def _optional_int(
    value: object,
    *,
    name: str,
    minimum: int = 0,
    maximum: int = _U64_MAX,
) -> int | None:
    if value is None:
        return None
    return _as_int(value, name=name, minimum=minimum, maximum=maximum)


def _require_object(value: object, *, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ObservationValidationError("invalid_shape", f"{name} must be an object")
    return value


def _optional_float(value: object, *, name: str) -> float | None:
    if value is None:
        return None
    return _as_float(value, name=name)


def _require_exact_keys(
    value: dict[str, Any], expected: frozenset[str], *, name: str
) -> None:
    if set(value) != expected:
        raise ObservationValidationError(
            "invalid_keys", f"{name} must contain exactly {sorted(expected)}"
        )


@dataclass(frozen=True)
class Position:
    x: float
    y: float
    z: float
    orientation: float

    @classmethod
    def from_mapping(cls, raw: object) -> Position:
        value = _require_object(raw, name="position")
        _require_exact_keys(value, POSITION_KEYS, name="position")
        position = cls(
            x=_as_float(value["x"], name="position.x"),
            y=_as_float(value["y"], name="position.y"),
            z=_as_float(value["z"], name="position.z"),
            orientation=_as_float(
                value["orientation"], name="position.orientation"
            ),
        )
        position.validate()
        return position

    def validate(self) -> None:
        _as_float(self.x, name="position.x")
        _as_float(self.y, name="position.y")
        _as_float(self.z, name="position.z")
        _as_float(self.orientation, name="position.orientation")

    def to_payload(self) -> dict[str, float]:
        return {
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "orientation": self.orientation,
        }


@dataclass(frozen=True)
class TargetObservation:
    """Explicit unknown, observed-no-target, or observed-target state."""

    state: str
    guid: int | None = None

    @classmethod
    def unknown(cls) -> TargetObservation:
        return cls("unknown")

    @classmethod
    def none(cls) -> TargetObservation:
        return cls("none")

    @classmethod
    def target(cls, guid: int) -> TargetObservation:
        target = cls("target", guid)
        target.validate()
        return target

    @classmethod
    def from_mapping(cls, raw: object) -> TargetObservation:
        value = _require_object(raw, name="target")
        state = value.get("state")
        if not isinstance(state, str):
            raise ObservationValidationError(
                "invalid_target_state", "target state must be a string"
            )
        if state in {"unknown", "none"}:
            _require_exact_keys(value, TARGET_BASE_KEYS, name="target")
            target = cls(state)
        elif state == "target":
            _require_exact_keys(value, TARGET_VALUE_KEYS, name="target")
            target = cls(
                state,
                _as_int(value["guid"], name="target.guid", minimum=1),
            )
        else:
            raise ObservationValidationError(
                "invalid_target_state", "target state must be unknown, none, or target"
            )
        target.validate()
        return target

    def validate(self) -> None:
        if self.state not in {"unknown", "none", "target"}:
            raise ObservationValidationError(
                "invalid_target_state", "target state must be unknown, none, or target"
            )
        if self.state == "target":
            _as_int(self.guid, name="target.guid", minimum=1)
        elif self.guid is not None:
            raise ObservationValidationError(
                "invalid_target", "unknown/none target states must not carry a guid"
            )

    def to_payload(self) -> dict[str, Any]:
        if self.state == "target":
            return {"state": self.state, "guid": self.guid}
        return {"state": self.state}


@dataclass(frozen=True)
class CombatObservation:
    """Observed combat state; unknown is not out-of-combat."""

    state: str

    @classmethod
    def from_mapping(cls, raw: object) -> CombatObservation:
        value = _require_object(raw, name="combat")
        _require_exact_keys(value, COMBAT_KEYS, name="combat")
        state = value["state"]
        if state not in COMBAT_STATES:
            raise ObservationValidationError(
                "invalid_combat_state", "combat state is not recognized"
            )
        combat = cls(state)
        combat.validate()
        return combat

    def validate(self) -> None:
        if self.state not in COMBAT_STATES:
            raise ObservationValidationError(
                "invalid_combat_state", "combat state is not recognized"
            )

    def to_payload(self) -> dict[str, str]:
        return {"state": self.state}


@dataclass(frozen=True)
class DeathObservation:
    """Observed life state; ghost takes precedence over dead."""

    state: str

    @classmethod
    def from_mapping(cls, raw: object) -> DeathObservation:
        value = _require_object(raw, name="death")
        _require_exact_keys(value, DEATH_KEYS, name="death")
        state = value["state"]
        if state not in DEATH_STATES:
            raise ObservationValidationError(
                "invalid_death_state", "death state is not recognized"
            )
        death = cls(state)
        death.validate()
        return death

    def validate(self) -> None:
        if self.state not in DEATH_STATES:
            raise ObservationValidationError(
                "invalid_death_state", "death state is not recognized"
            )

    def to_payload(self) -> dict[str, str]:
        return {"state": self.state}


@dataclass(frozen=True)
class ResourceObservation:
    """Independently observed health and power; None is never zero.

    The flat ``power``/``power_type`` pair names the active power; ``powers`` and
    ``max_powers`` carry all seven client power pairs indexed by power type, each entry
    ``None`` when that wire word was never delivered. Both spellings of the active pair must
    agree when both are observed.
    """

    health: int | None
    max_health: int | None
    power_type: int | None
    power: int | None
    powers: tuple[int | None, ...]
    max_powers: tuple[int | None, ...]

    @classmethod
    def from_mapping(cls, raw: object) -> ResourceObservation:
        value = _require_object(raw, name="resources")
        _require_exact_keys(value, RESOURCE_KEYS, name="resources")
        powers = value["powers"]
        max_powers = value["max_powers"]
        if not isinstance(powers, list) or not isinstance(max_powers, list):
            raise ObservationValidationError(
                "invalid_type", "resources.powers must be arrays"
            )
        if len(powers) != POWER_PAIR_COUNT or len(max_powers) != POWER_PAIR_COUNT:
            raise ObservationValidationError(
                "invalid_shape",
                f"resources powers must carry exactly {POWER_PAIR_COUNT} entries",
            )
        resources = cls(
            health=_optional_int(value["health"], name="resources.health", maximum=_U32_MAX),
            max_health=_optional_int(
                value["max_health"], name="resources.max_health", maximum=_U32_MAX
            ),
            power_type=_optional_int(
                value["power_type"], name="resources.power_type", maximum=6
            ),
            power=_optional_int(value["power"], name="resources.power", maximum=_U32_MAX),
            powers=tuple(
                _optional_int(entry, name="resources.powers[]", maximum=_U32_MAX)
                for entry in powers
            ),
            max_powers=tuple(
                _optional_int(entry, name="resources.max_powers[]", maximum=_U32_MAX)
                for entry in max_powers
            ),
        )
        resources.validate()
        return resources

    def validate(self) -> None:
        if self.health is not None:
            _as_int(self.health, name="resources.health", maximum=_U32_MAX)
        if self.max_health is not None:
            _as_int(self.max_health, name="resources.max_health", maximum=_U32_MAX)
        if self.power_type is not None:
            _as_int(self.power_type, name="resources.power_type", maximum=6)
        if self.power is not None:
            _as_int(self.power, name="resources.power", maximum=_U32_MAX)
        if len(self.powers) != POWER_PAIR_COUNT or len(self.max_powers) != POWER_PAIR_COUNT:
            raise ObservationValidationError(
                "invalid_shape",
                f"resources powers must carry exactly {POWER_PAIR_COUNT} entries",
            )
        for word, max_word in zip(self.powers, self.max_powers):
            if word is not None:
                _as_int(word, name="resources.powers[]", maximum=_U32_MAX)
            if max_word is not None:
                _as_int(max_word, name="resources.max_powers[]", maximum=_U32_MAX)
            if word is not None and max_word is not None and word > max_word:
                raise ObservationValidationError(
                    "resources_power_above_max",
                    "resources.powers must not exceed resources.max_powers",
                )
        if (
            self.health is not None
            and self.max_health is not None
            and self.health > self.max_health
        ):
            raise ObservationValidationError(
                "resources_health_above_max",
                "resources.health must not exceed resources.max_health",
            )
        if self.power is not None and self.power_type is None:
            raise ObservationValidationError(
                "resources_power_without_type",
                "resources.power requires resources.power_type",
            )
        if (
            self.power is not None
            and self.power_type is not None
            and self.powers[self.power_type] is not None
            and self.powers[self.power_type] != self.power
        ):
            raise ObservationValidationError(
                "resources_power_disagreement",
                "resources.power must agree with the active powers entry",
            )

    def to_payload(self) -> dict[str, Any]:
        return {
            "health": self.health,
            "max_health": self.max_health,
            "power_type": self.power_type,
            "power": self.power,
            "powers": list(self.powers),
            "max_powers": list(self.max_powers),
        }


@dataclass(frozen=True)
class SpellTargetsObservation:
    """The complete parsed spell target block; each member independently optional."""

    mask: int
    unit: int | None
    gameobject: int | None
    item: int | None
    source: tuple[float, float, float] | None
    source_transport: int | None
    dest: tuple[float, float, float] | None
    dest_transport: int | None
    string: str | None

    @classmethod
    def from_mapping(cls, raw: object) -> SpellTargetsObservation:
        value = _require_object(raw, name="spell targets")
        _require_exact_keys(value, SPELL_TARGET_KEYS, name="spell targets")
        source = _optional_position(value["source"], name="spell targets.source")
        dest = _optional_position(value["dest"], name="spell targets.dest")
        string = value["string"]
        if string is not None and not isinstance(string, str):
            raise ObservationValidationError(
                "invalid_type", "spell targets.string must be a string"
            )
        targets = cls(
            mask=_as_int(value["mask"], name="spell targets.mask", maximum=_U32_MAX),
            unit=_optional_int(value["unit"], name="spell targets.unit", minimum=1),
            gameobject=_optional_int(
                value["gameobject"], name="spell targets.gameobject", minimum=1
            ),
            item=_optional_int(value["item"], name="spell targets.item", minimum=1),
            source=source,
            source_transport=_optional_int(
                value["source_transport"], name="spell targets.source_transport", minimum=1
            ),
            dest=dest,
            dest_transport=_optional_int(
                value["dest_transport"], name="spell targets.dest_transport", minimum=1
            ),
            string=string,
        )
        targets.validate()
        return targets

    def validate(self) -> None:
        _as_int(self.mask, name="spell targets.mask", maximum=_U32_MAX)
        if self.unit is not None:
            _as_int(self.unit, name="spell targets.unit", minimum=1)
        if self.gameobject is not None:
            _as_int(self.gameobject, name="spell targets.gameobject", minimum=1)
        if self.item is not None:
            _as_int(self.item, name="spell targets.item", minimum=1)
        for position, name in ((self.source, "spell targets.source"), (self.dest, "spell targets.dest")):
            if position is None:
                continue
            if len(position) != 3:
                raise ObservationValidationError(
                    "invalid_shape", f"{name} must carry 3 floats"
                )
            for value in position:
                _as_float(value, name=name)
        if self.source_transport is not None:
            _as_int(self.source_transport, name="spell targets.source_transport", minimum=1)
        if self.dest_transport is not None:
            _as_int(self.dest_transport, name="spell targets.dest_transport", minimum=1)
        if self.string is not None and not isinstance(self.string, str):
            raise ObservationValidationError(
                "invalid_type", "spell targets.string must be a string"
            )

    def to_payload(self) -> dict[str, Any]:
        source = list(self.source) if self.source is not None else None
        dest = list(self.dest) if self.dest is not None else None
        return {
            "mask": self.mask,
            "unit": self.unit,
            "gameobject": self.gameobject,
            "item": self.item,
            "source": source,
            "source_transport": self.source_transport,
            "dest": dest,
            "dest_transport": self.dest_transport,
            "string": self.string,
        }


def _optional_position(value: object, *, name: str) -> tuple[float, float, float] | None:
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 3:
        raise ObservationValidationError("invalid_shape", f"{name} must carry 3 floats")
    return tuple(_as_float(entry, name=name) for entry in value)


@dataclass(frozen=True)
class CastObservation:
    """The player's active cast; unknown, observed-no-cast, or one active attempt.

    Active carries the wire attempt identity (spell id, ``cast_count``, cast item), the complete
    target block, cancellation state and both clock domains. A non-active block never carries
    activity fields; ``unknown`` is knowledge the producer has not observed and is never folded
    into an observed no-cast.
    """

    state: str
    attempt_serial: int
    spell_id: int
    cast_count: int | None
    cast_item: int | None
    targets: SpellTargetsObservation | None
    cast_flags: int | None
    ammo_display_id: int | None
    start_remaining_ms: int | None
    pushback_ms: int
    cancel_requested: bool
    interruptible: bool | None
    go_server_time_ms: int | None
    start_observed_at_unix_ms: int
    start_ui_now_seconds: float | None
    last_update_ui_now_seconds: float | None

    @classmethod
    def from_mapping(cls, raw: object) -> CastObservation:
        value = _require_object(raw, name="casting")
        _require_exact_keys(value, CAST_KEYS, name="casting")
        state = value["state"]
        if state not in CAST_ACTIVITY_STATES:
            raise ObservationValidationError(
                "invalid_cast_state", "casting state is not recognized"
            )
        state_str = str(state)
        targets = value["targets"]
        targets_obj = (
            SpellTargetsObservation.from_mapping(targets) if targets is not None else None
        )
        interruptible = value["interruptible"]
        if interruptible is not None and not isinstance(interruptible, bool):
            raise ObservationValidationError(
                "invalid_type", "casting.interruptible must be a boolean"
            )
        cancel_requested = value["cancel_requested"]
        if not isinstance(cancel_requested, bool):
            raise ObservationValidationError(
                "invalid_type", "casting.cancel_requested must be a boolean"
            )
        cast = cls(
            state=state_str,
            attempt_serial=_as_int(value["attempt_serial"], name="casting.attempt_serial"),
            spell_id=_as_int(value["spell_id"], name="casting.spell_id", maximum=_U32_MAX),
            cast_count=_optional_int(value["cast_count"], name="casting.cast_count", maximum=255),
            cast_item=_optional_int(
                value["cast_item"], name="casting.cast_item", minimum=1
            ),
            targets=targets_obj,
            cast_flags=_optional_int(
                value["cast_flags"], name="casting.cast_flags", maximum=_U32_MAX
            ),
            ammo_display_id=_optional_int(
                value["ammo_display_id"], name="casting.ammo_display_id", maximum=_U32_MAX
            ),
            start_remaining_ms=_optional_int(
                value["start_remaining_ms"], name="casting.start_remaining_ms", maximum=_U32_MAX
            ),
            pushback_ms=_as_int(value["pushback_ms"], name="casting.pushback_ms", maximum=_U32_MAX),
            cancel_requested=cancel_requested,
            interruptible=interruptible,
            go_server_time_ms=_optional_int(
                value["go_server_time_ms"], name="casting.go_server_time_ms", maximum=_U32_MAX
            ),
            start_observed_at_unix_ms=_as_int(
                value["start_observed_at_unix_ms"],
                name="casting.start_observed_at_unix_ms",
                maximum=_I64_MAX,
            ),
            start_ui_now_seconds=_optional_float(
                value["start_ui_now_seconds"], name="casting.start_ui_now_seconds"
            ),
            last_update_ui_now_seconds=_optional_float(
                value["last_update_ui_now_seconds"],
                name="casting.last_update_ui_now_seconds",
            ),
        )
        cast.validate()
        return cast

    def validate(self) -> None:
        _as_int(self.attempt_serial, name="casting.attempt_serial")
        _as_int(self.spell_id, name="casting.spell_id", maximum=_U32_MAX)
        if self.cast_count is not None:
            _as_int(self.cast_count, name="casting.cast_count", maximum=255)
        if self.cast_item is not None:
            _as_int(self.cast_item, name="casting.cast_item", minimum=1)
        if self.targets is not None:
            self.targets.validate()
        if self.cast_flags is not None:
            _as_int(self.cast_flags, name="casting.cast_flags", maximum=_U32_MAX)
        if self.ammo_display_id is not None:
            _as_int(self.ammo_display_id, name="casting.ammo_display_id", maximum=_U32_MAX)
        if self.start_remaining_ms is not None:
            _as_int(self.start_remaining_ms, name="casting.start_remaining_ms", maximum=_U32_MAX)
        _as_int(self.pushback_ms, name="casting.pushback_ms", maximum=_U32_MAX)
        if self.interruptible is not None and not isinstance(self.interruptible, bool):
            raise ObservationValidationError(
                "invalid_type", "casting.interruptible must be a boolean"
            )
        if self.go_server_time_ms is not None:
            _as_int(self.go_server_time_ms, name="casting.go_server_time_ms", maximum=_U32_MAX)
            if self.go_server_time_ms >= 86_400_000:
                raise ObservationValidationError(
                    "invalid_go_server_time",
                    "cast GO server time exceeds a one-day window",
                )
        _as_int(
            self.start_observed_at_unix_ms,
            name="casting.start_observed_at_unix_ms",
            maximum=_I64_MAX,
        )
        if self.start_ui_now_seconds is not None:
            _as_float(self.start_ui_now_seconds, name="casting.start_ui_now_seconds")
        if self.last_update_ui_now_seconds is not None:
            _as_float(
                self.last_update_ui_now_seconds,
                name="casting.last_update_ui_now_seconds",
            )
        if self.start_observed_at_unix_ms < 0:
            raise ObservationValidationError(
                "negative_clock", "casting start clock must not be negative"
            )
        active = self.state == "active"
        if active:
            if self.attempt_serial == 0:
                raise ObservationValidationError(
                    "invalid_active_cast", "an active cast requires a non-zero attempt_serial"
                )
            if self.spell_id == 0:
                raise ObservationValidationError(
                    "invalid_active_cast", "an active cast requires a non-zero spell id"
                )
            if self.last_update_ui_now_seconds is not None and self.start_ui_now_seconds is None:
                raise ObservationValidationError(
                    "clock_mismatch", "a cast update clock requires a start clock"
                )
        else:
            if self.state not in CAST_ACTIVITY_STATES:
                raise ObservationValidationError(
                    "invalid_cast_state", "casting state is not recognized"
                )
            activity_fields = (
                self.attempt_serial,
                self.spell_id,
                self.cast_count,
                self.cast_item,
                self.targets,
                self.cast_flags,
                self.ammo_display_id,
                self.start_remaining_ms,
                self.pushback_ms,
                self.cancel_requested,
                self.interruptible,
                self.go_server_time_ms,
                self.start_ui_now_seconds,
                self.last_update_ui_now_seconds,
            )
            if self.start_observed_at_unix_ms != 0 or any(
                field not in (0, False, None) for field in activity_fields
            ):
                raise ObservationValidationError(
                    "non_active_cast_with_fields",
                    "a non-active cast block must not carry activity fields",
                )

    def to_payload(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "attempt_serial": self.attempt_serial,
            "spell_id": self.spell_id,
            "cast_count": self.cast_count,
            "cast_item": self.cast_item,
            "targets": self.targets.to_payload() if self.targets is not None else None,
            "cast_flags": self.cast_flags,
            "ammo_display_id": self.ammo_display_id,
            "start_remaining_ms": self.start_remaining_ms,
            "pushback_ms": self.pushback_ms,
            "cancel_requested": self.cancel_requested,
            "interruptible": self.interruptible,
            "go_server_time_ms": self.go_server_time_ms,
            "start_observed_at_unix_ms": self.start_observed_at_unix_ms,
            "start_ui_now_seconds": self.start_ui_now_seconds,
            "last_update_ui_now_seconds": self.last_update_ui_now_seconds,
        }


@dataclass(frozen=True)
class ChannelObservation:
    """The player's active channel; unknown, observed-no-channel, or one active channel."""

    state: str
    spell_id: int | None
    duration_ms: int | None
    remaining_ms: int | None
    start_observed_at_unix_ms: int | None
    update_observed_at_unix_ms: int | None
    start_ui_now_seconds: float | None
    last_update_ui_now_seconds: float | None

    @classmethod
    def from_mapping(cls, raw: object) -> ChannelObservation:
        value = _require_object(raw, name="channeling")
        _require_exact_keys(value, CHANNEL_KEYS, name="channeling")
        state = value["state"]
        if state not in CAST_ACTIVITY_STATES:
            raise ObservationValidationError(
                "invalid_channel_state", "channeling state is not recognized"
            )
        channel = cls(
            state=state,
            spell_id=_optional_int(value["spell_id"], name="channeling.spell_id", maximum=_U32_MAX),
            duration_ms=_optional_int(
                value["duration_ms"], name="channeling.duration_ms", maximum=_U32_MAX
            ),
            remaining_ms=_optional_int(
                value["remaining_ms"], name="channeling.remaining_ms", maximum=_U32_MAX
            ),
            start_observed_at_unix_ms=_optional_int(
                value["start_observed_at_unix_ms"],
                name="channeling.start_observed_at_unix_ms",
                maximum=_I64_MAX,
            ),
            update_observed_at_unix_ms=_optional_int(
                value["update_observed_at_unix_ms"],
                name="channeling.update_observed_at_unix_ms",
                maximum=_I64_MAX,
            ),
            start_ui_now_seconds=_optional_float(
                value["start_ui_now_seconds"], name="channeling.start_ui_now_seconds"
            ),
            last_update_ui_now_seconds=_optional_float(
                value["last_update_ui_now_seconds"],
                name="channeling.last_update_ui_now_seconds",
            ),
        )
        channel.validate()
        return channel

    def validate(self) -> None:
        if self.spell_id is not None:
            _as_int(self.spell_id, name="channeling.spell_id", maximum=_U32_MAX)
        if self.duration_ms is not None:
            _as_int(self.duration_ms, name="channeling.duration_ms", maximum=_U32_MAX)
        if self.remaining_ms is not None:
            _as_int(self.remaining_ms, name="channeling.remaining_ms", maximum=_U32_MAX)
        for clock, name in (
            (self.start_observed_at_unix_ms, "channeling.start_observed_at_unix_ms"),
            (self.update_observed_at_unix_ms, "channeling.update_observed_at_unix_ms"),
        ):
            if clock is not None:
                _as_int(clock, name=name, maximum=_I64_MAX)
        if self.start_ui_now_seconds is not None:
            _as_float(self.start_ui_now_seconds, name="channeling.start_ui_now_seconds")
        if self.last_update_ui_now_seconds is not None:
            _as_float(
                self.last_update_ui_now_seconds,
                name="channeling.last_update_ui_now_seconds",
            )
        active = self.state == "active"
        if active:
            if self.spell_id is None or self.spell_id == 0:
                raise ObservationValidationError(
                    "invalid_active_channel", "an active channel requires a non-zero spell id"
                )
            if self.duration_ms is None:
                raise ObservationValidationError(
                    "invalid_active_channel", "an active channel requires a duration"
                )
            if self.remaining_ms is None:
                raise ObservationValidationError(
                    "invalid_active_channel", "an active channel requires a remaining time"
                )
            if self.start_observed_at_unix_ms is None:
                raise ObservationValidationError(
                    "invalid_active_channel", "an active channel requires a start clock"
                )
            if self.update_observed_at_unix_ms is None:
                raise ObservationValidationError(
                    "invalid_active_channel", "an active channel requires an update clock"
                )
            if self.last_update_ui_now_seconds is not None and self.start_ui_now_seconds is None:
                raise ObservationValidationError(
                    "clock_mismatch", "a channel update clock requires a start clock"
                )
        else:
            if any(
                field is not None
                for field in (
                    self.spell_id,
                    self.duration_ms,
                    self.remaining_ms,
                    self.start_observed_at_unix_ms,
                    self.update_observed_at_unix_ms,
                    self.start_ui_now_seconds,
                    self.last_update_ui_now_seconds,
                )
            ):
                raise ObservationValidationError(
                    "non_active_channel_with_fields",
                    "a non-active channel block must not carry activity fields",
                )

    def to_payload(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "spell_id": self.spell_id,
            "duration_ms": self.duration_ms,
            "remaining_ms": self.remaining_ms,
            "start_observed_at_unix_ms": self.start_observed_at_unix_ms,
            "update_observed_at_unix_ms": self.update_observed_at_unix_ms,
            "start_ui_now_seconds": self.start_ui_now_seconds,
            "last_update_ui_now_seconds": self.last_update_ui_now_seconds,
        }


@dataclass(frozen=True)
class LastCastEndObservation:
    """The last terminal cast edge with its outcome; terminal distinctions are preserved."""

    state: str
    outcome: str
    attempt_serial: int | None
    spell_id: int | None
    cast_count: int | None
    cast_item: int | None
    target: int | None
    targets: SpellTargetsObservation | None
    ended_observed_at_unix_ms: int | None

    @classmethod
    def from_mapping(cls, raw: object) -> LastCastEndObservation:
        value = _require_object(raw, name="last_cast_end")
        _require_exact_keys(value, LAST_CAST_END_KEYS, name="last_cast_end")
        if value["state"] not in TERMINAL_STATES:
            raise ObservationValidationError(
                "invalid_terminal_state", "last_cast_end state is not recognized"
            )
        if value["outcome"] not in CAST_OUTCOMES:
            raise ObservationValidationError(
                "invalid_cast_outcome", "last_cast_end outcome is not recognized"
            )
        targets = value["targets"]
        targets_obj = (
            SpellTargetsObservation.from_mapping(targets) if targets is not None else None
        )
        terminal = cls(
            state=value["state"],
            outcome=value["outcome"],
            attempt_serial=_optional_int(
                value["attempt_serial"], name="last_cast_end.attempt_serial"
            ),
            spell_id=_optional_int(
                value["spell_id"], name="last_cast_end.spell_id", maximum=_U32_MAX
            ),
            cast_count=_optional_int(
                value["cast_count"], name="last_cast_end.cast_count", maximum=255
            ),
            cast_item=_optional_int(
                value["cast_item"], name="last_cast_end.cast_item", minimum=1
            ),
            target=_optional_int(value["target"], name="last_cast_end.target", minimum=1),
            targets=targets_obj,
            ended_observed_at_unix_ms=_optional_int(
                value["ended_observed_at_unix_ms"],
                name="last_cast_end.ended_observed_at_unix_ms",
                maximum=_I64_MAX,
            ),
        )
        terminal.validate()
        return terminal

    def validate(self) -> None:
        if self.attempt_serial is not None:
            _as_int(self.attempt_serial, name="last_cast_end.attempt_serial")
        if self.spell_id is not None:
            _as_int(self.spell_id, name="last_cast_end.spell_id", maximum=_U32_MAX)
        if self.cast_count is not None:
            _as_int(self.cast_count, name="last_cast_end.cast_count", maximum=255)
        if self.cast_item is not None:
            _as_int(self.cast_item, name="last_cast_end.cast_item", minimum=1)
        if self.target is not None:
            _as_int(self.target, name="last_cast_end.target", minimum=1)
        if self.targets is not None:
            self.targets.validate()
        if self.ended_observed_at_unix_ms is not None:
            if self.ended_observed_at_unix_ms < 0:
                raise ObservationValidationError(
                    "negative_clock", "terminal cast clock must not be negative"
                )
            _as_int(
                self.ended_observed_at_unix_ms,
                name="last_cast_end.ended_observed_at_unix_ms",
                maximum=_I64_MAX,
            )
        present = self.state == "present"
        if present:
            if self.outcome == "unknown":
                raise ObservationValidationError(
                    "invalid_terminal_cast", "a terminal cast edge requires an outcome"
                )
            if self.spell_id is None or self.spell_id == 0:
                raise ObservationValidationError(
                    "invalid_terminal_cast", "a terminal cast edge requires a non-zero spell id"
                )
        else:
            if self.outcome != "unknown":
                raise ObservationValidationError(
                    "non_present_terminal_with_outcome",
                    "a non-present last-cast-end must not carry an outcome",
                )
            if any(
                field is not None
                for field in (
                    self.attempt_serial,
                    self.spell_id,
                    self.cast_count,
                    self.cast_item,
                    self.target,
                    self.targets,
                    self.ended_observed_at_unix_ms,
                )
            ):
                raise ObservationValidationError(
                    "non_present_terminal_with_fields",
                    "a non-present last-cast-end must not carry attempt fields",
                )

    def to_payload(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "outcome": self.outcome,
            "attempt_serial": self.attempt_serial,
            "spell_id": self.spell_id,
            "cast_count": self.cast_count,
            "cast_item": self.cast_item,
            "target": self.target,
            "targets": self.targets.to_payload() if self.targets is not None else None,
            "ended_observed_at_unix_ms": self.ended_observed_at_unix_ms,
        }


@dataclass(frozen=True)
class AuraObservation:
    """One self aura slot exactly as the aura wire carried it; no polarity is inferred.

    ``caster_guid`` of ``0`` is the wire's own-aura marker (``AFLAG_CASTER``); a zero ``spell_id``
    is the wire's removal row, not an unknown.
    """

    slot: int
    spell_id: int
    flags: int
    level: int
    charges: int
    caster_guid: int
    max_duration_ms: int
    duration_ms: int

    @classmethod
    def from_mapping(cls, raw: object) -> AuraObservation:
        value = _require_object(raw, name="aura slot")
        _require_exact_keys(value, AURA_KEYS, name="aura slot")
        aura = cls(
            slot=_as_int(value["slot"], name="aura slot.slot", maximum=255),
            spell_id=_as_int(value["spell_id"], name="aura slot.spell_id", maximum=_U32_MAX),
            flags=_as_int(value["flags"], name="aura slot.flags", maximum=255),
            level=_as_int(value["level"], name="aura slot.level", maximum=255),
            charges=_as_int(value["charges"], name="aura slot.charges", maximum=255),
            caster_guid=_as_int(value["caster_guid"], name="aura slot.caster_guid"),
            max_duration_ms=_as_int(
                value["max_duration_ms"], name="aura slot.max_duration_ms", maximum=_U32_MAX
            ),
            duration_ms=_as_int(value["duration_ms"], name="aura slot.duration_ms", maximum=_U32_MAX),
        )
        aura.validate()
        return aura

    def validate(self) -> None:
        _as_int(self.slot, name="aura slot.slot", maximum=255)
        _as_int(self.spell_id, name="aura slot.spell_id", maximum=_U32_MAX)
        _as_int(self.flags, name="aura slot.flags", maximum=255)
        _as_int(self.level, name="aura slot.level", maximum=255)
        _as_int(self.charges, name="aura slot.charges", maximum=255)
        _as_int(self.caster_guid, name="aura slot.caster_guid")
        _as_int(self.max_duration_ms, name="aura slot.max_duration_ms", maximum=_U32_MAX)
        _as_int(self.duration_ms, name="aura slot.duration_ms", maximum=_U32_MAX)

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


@dataclass(frozen=True)
class AurasObservation:
    """The player's observed aura slot set.

    ``state`` separates "not yet observed" from "observed": ``known`` with an empty slot list is
    an observed zero-aura state and must never be presented as unknown. ``complete`` is false only
    when the export bound cut the producer's slot set.
    """

    state: str
    complete: bool
    slots: tuple[AuraObservation, ...]

    @classmethod
    def from_mapping(cls, raw: object) -> AurasObservation:
        value = _require_object(raw, name="auras")
        _require_exact_keys(value, AURAS_KEYS, name="auras")
        if value["state"] not in AURA_KNOWLEDGE_STATES:
            raise ObservationValidationError(
                "invalid_aura_state", "auras state is not recognized"
            )
        complete = value["complete"]
        if not isinstance(complete, bool):
            raise ObservationValidationError(
                "invalid_type", "auras.complete must be a boolean"
            )
        raw_slots = value["slots"]
        if not isinstance(raw_slots, list):
            raise ObservationValidationError("invalid_type", "auras.slots must be an array")
        if len(raw_slots) > MAX_AURA_SLOTS:
            raise ObservationValidationError(
                "too_many_aura_slots", f"auras.slots exceeds {MAX_AURA_SLOTS} entries"
            )
        auras = cls(
            state=value["state"],
            complete=complete,
            slots=tuple(AuraObservation.from_mapping(entry) for entry in raw_slots),
        )
        auras.validate()
        return auras

    def validate(self) -> None:
        if len(self.slots) > MAX_AURA_SLOTS:
            raise ObservationValidationError(
                "too_many_aura_slots", f"auras.slots exceeds {MAX_AURA_SLOTS} entries"
            )
        if self.complete and self.state == "unknown":
            raise ObservationValidationError(
                "inconsistent_auras", "an unknown aura state cannot claim completeness"
            )
        if self.state == "unknown" and self.slots:
            raise ObservationValidationError(
                "unknown_auras_with_slots",
                "an unobserved aura state must not carry slots",
            )
        previous: int | None = None
        for aura in self.slots:
            aura.validate()
            if previous is not None and previous >= aura.slot:
                raise ObservationValidationError(
                    "unsorted_aura_slots", "aura slots must be sorted ascending by slot"
                )
            previous = aura.slot

    def to_payload(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "complete": self.complete,
            "slots": [aura.to_payload() for aura in self.slots],
        }


@dataclass(frozen=True)
class Visibility:
    """Bounded GUID export with explicit completeness and pre-bound total."""

    complete: bool
    total_guid_count: int
    guids: tuple[int, ...]

    @classmethod
    def from_mapping(cls, raw: object) -> Visibility:
        value = _require_object(raw, name="visibility")
        _require_exact_keys(value, VISIBILITY_KEYS, name="visibility")
        complete = value["complete"]
        if not isinstance(complete, bool):
            raise ObservationValidationError(
                "invalid_type", "visibility.complete must be a boolean"
            )
        raw_guids = value["guids"]
        if not isinstance(raw_guids, list):
            raise ObservationValidationError(
                "invalid_type", "visibility.guids must be an array"
            )
        if len(raw_guids) > MAX_VISIBLE_GUIDS:
            raise ObservationValidationError(
                "too_many_visible_guids",
                f"visibility.guids exceeds {MAX_VISIBLE_GUIDS} entries",
            )
        visibility = cls(
            complete=complete,
            total_guid_count=_as_int(
                value["total_guid_count"], name="visibility.total_guid_count"
            ),
            guids=tuple(
                _as_int(guid, name="visibility.guids[]", minimum=1)
                for guid in raw_guids
            ),
        )
        visibility.validate()
        return visibility

    def validate(self) -> None:
        if not isinstance(self.complete, bool):
            raise ObservationValidationError(
                "invalid_type", "visibility.complete must be a boolean"
            )
        _as_int(self.total_guid_count, name="visibility.total_guid_count")
        if not isinstance(self.guids, tuple):
            raise ObservationValidationError(
                "invalid_type", "visibility.guids must be a tuple"
            )
        if len(self.guids) > MAX_VISIBLE_GUIDS:
            raise ObservationValidationError(
                "too_many_visible_guids",
                f"visibility.guids exceeds {MAX_VISIBLE_GUIDS} entries",
            )
        previous: int | None = None
        for guid in self.guids:
            _as_int(guid, name="visibility.guids[]", minimum=1)
            if previous is not None:
                if previous == guid:
                    raise ObservationValidationError(
                        "duplicate_visible_guid",
                        "visibility.guids contains a duplicate",
                    )
                if previous > guid:
                    raise ObservationValidationError(
                        "unsorted_visible_guids",
                        "visibility.guids must be sorted by full u64 GUID",
                    )
            previous = guid
        if self.total_guid_count < len(self.guids):
            raise ObservationValidationError(
                "invalid_visibility_total",
                "visibility.total_guid_count is smaller than the exported list",
            )
        if self.complete and self.total_guid_count != len(self.guids):
            raise ObservationValidationError(
                "inconsistent_visibility",
                "complete visibility requires total_guid_count == len(guids)",
            )

    def to_payload(self) -> dict[str, Any]:
        return {
            "complete": self.complete,
            "total_guid_count": self.total_guid_count,
            "guids": list(self.guids),
        }


@dataclass(frozen=True)
class SourceHealth:
    session_epoch: int
    world_generation: int
    player_guid: int
    state: str
    last_server_packet_at_unix_ms: int | None

    @classmethod
    def from_mapping(cls, raw: object) -> SourceHealth:
        value = _require_object(raw, name="health")
        _require_exact_keys(value, HEALTH_KEYS, name="health")
        health = cls(
            session_epoch=_as_int(
                value["session_epoch"], name="health.session_epoch", minimum=1
            ),
            world_generation=_as_int(
                value["world_generation"], name="health.world_generation", minimum=1
            ),
            player_guid=_as_int(
                value["player_guid"], name="health.player_guid", minimum=1
            ),
            state=value["state"],
            last_server_packet_at_unix_ms=_optional_int(
                value["last_server_packet_at_unix_ms"],
                name="health.last_server_packet_at_unix_ms",
                maximum=_I64_MAX,
            ),
        )
        health.validate()
        return health

    def validate(self) -> None:
        _as_int(self.session_epoch, name="health.session_epoch", minimum=1)
        _as_int(self.world_generation, name="health.world_generation", minimum=1)
        _as_int(self.player_guid, name="health.player_guid", minimum=1)
        if self.state not in SOURCE_SESSION_STATES:
            raise ObservationValidationError(
                "invalid_session_state", "health.state is not a known session state"
            )
        if self.last_server_packet_at_unix_ms is not None:
            _as_int(
                self.last_server_packet_at_unix_ms,
                name="health.last_server_packet_at_unix_ms",
                maximum=_I64_MAX,
            )

    def same_scope(self, observation: Observation) -> bool:
        return (
            self.session_epoch == observation.session_epoch
            and self.world_generation == observation.world_generation
            and self.player_guid == observation.player_guid
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "session_epoch": self.session_epoch,
            "world_generation": self.world_generation,
            "player_guid": self.player_guid,
            "state": self.state,
            "last_server_packet_at_unix_ms": self.last_server_packet_at_unix_ms,
        }


@dataclass(frozen=True)
class Observation:
    schema_version: str
    session_epoch: int
    world_generation: int
    player_guid: int
    sequence: int
    state_revision: int
    observed_at_unix_ms: int
    exported_at_unix_ms: int
    client_uptime_ms: int
    map_id: int
    zone_id: int | None
    area_id: int | None
    position_observed_at_unix_ms: int
    position: Position
    target: TargetObservation
    combat: CombatObservation
    resources: ResourceObservation
    death: DeathObservation
    casting: CastObservation
    channeling: ChannelObservation
    last_cast_end: LastCastEndObservation
    auras: AurasObservation
    visibility: Visibility

    @classmethod
    def from_mapping(cls, raw: object) -> Observation:
        value = _require_object(raw, name="observation")
        _require_exact_keys(value, OBSERVATION_KEYS, name="observation")

        schema_version = value["schema_version"]
        if not isinstance(schema_version, str):
            raise ObservationValidationError(
                "invalid_type", "schema_version must be a string"
            )

        observation = cls(
            schema_version=schema_version,
            session_epoch=_as_int(
                value["session_epoch"], name="session_epoch", minimum=1
            ),
            world_generation=_as_int(
                value["world_generation"], name="world_generation", minimum=1
            ),
            player_guid=_as_int(value["player_guid"], name="player_guid", minimum=1),
            sequence=_as_int(value["sequence"], name="sequence"),
            state_revision=_as_int(value["state_revision"], name="state_revision"),
            observed_at_unix_ms=_as_int(
                value["observed_at_unix_ms"],
                name="observed_at_unix_ms",
                maximum=_I64_MAX,
            ),
            exported_at_unix_ms=_as_int(
                value["exported_at_unix_ms"],
                name="exported_at_unix_ms",
                maximum=_I64_MAX,
            ),
            client_uptime_ms=_as_int(
                value["client_uptime_ms"], name="client_uptime_ms"
            ),
            map_id=_as_int(value["map_id"], name="map_id", maximum=_U32_MAX),
            zone_id=_optional_int(value["zone_id"], name="zone_id", maximum=_U32_MAX),
            area_id=_optional_int(value["area_id"], name="area_id", maximum=_U32_MAX),
            position_observed_at_unix_ms=_as_int(
                value["position_observed_at_unix_ms"],
                name="position_observed_at_unix_ms",
                maximum=_I64_MAX,
            ),
            position=Position.from_mapping(value["position"]),
            target=TargetObservation.from_mapping(value["target"]),
            combat=CombatObservation.from_mapping(value["combat"]),
            resources=ResourceObservation.from_mapping(value["resources"]),
            death=DeathObservation.from_mapping(value["death"]),
            casting=CastObservation.from_mapping(value["casting"]),
            channeling=ChannelObservation.from_mapping(value["channeling"]),
            last_cast_end=LastCastEndObservation.from_mapping(value["last_cast_end"]),
            auras=AurasObservation.from_mapping(value["auras"]),
            visibility=Visibility.from_mapping(value["visibility"]),
        )
        observation.validate()
        return observation

    def validate(self) -> None:
        if self.schema_version != OBSERVATION_SCHEMA_VERSION:
            raise ObservationValidationError(
                "unsupported_schema", "unsupported observation schema_version"
            )
        _as_int(self.session_epoch, name="session_epoch", minimum=1)
        _as_int(self.world_generation, name="world_generation", minimum=1)
        _as_int(self.player_guid, name="player_guid", minimum=1)
        _as_int(self.sequence, name="sequence")
        _as_int(self.state_revision, name="state_revision")
        _as_int(
            self.observed_at_unix_ms,
            name="observed_at_unix_ms",
            maximum=_I64_MAX,
        )
        _as_int(
            self.exported_at_unix_ms,
            name="exported_at_unix_ms",
            maximum=_I64_MAX,
        )
        if self.exported_at_unix_ms < self.observed_at_unix_ms:
            raise ObservationValidationError(
                "export_before_observation",
                "exported_at_unix_ms must not precede observed_at_unix_ms",
            )
        _as_int(
            self.position_observed_at_unix_ms,
            name="position_observed_at_unix_ms",
            maximum=_I64_MAX,
        )
        if self.position_observed_at_unix_ms > self.observed_at_unix_ms:
            raise ObservationValidationError(
                "position_after_observation",
                "position_observed_at_unix_ms must not follow observed_at_unix_ms",
            )
        _as_int(self.client_uptime_ms, name="client_uptime_ms")
        _as_int(self.map_id, name="map_id", maximum=_U32_MAX)
        if self.zone_id is not None:
            _as_int(self.zone_id, name="zone_id", maximum=_U32_MAX)
        if self.area_id is not None:
            _as_int(self.area_id, name="area_id", maximum=_U32_MAX)
        if not isinstance(self.position, Position):
            raise ObservationValidationError(
                "invalid_type", "position must be a Position"
            )
        self.position.validate()
        if not isinstance(self.target, TargetObservation):
            raise ObservationValidationError(
                "invalid_type", "target must be a TargetObservation"
            )
        self.target.validate()
        if not isinstance(self.combat, CombatObservation):
            raise ObservationValidationError(
                "invalid_type", "combat must be a CombatObservation"
            )
        self.combat.validate()
        if not isinstance(self.resources, ResourceObservation):
            raise ObservationValidationError(
                "invalid_type", "resources must be a ResourceObservation"
            )
        self.resources.validate()
        if not isinstance(self.death, DeathObservation):
            raise ObservationValidationError(
                "invalid_type", "death must be a DeathObservation"
            )
        self.death.validate()
        if not isinstance(self.casting, CastObservation):
            raise ObservationValidationError(
                "invalid_type", "casting must be a CastObservation"
            )
        self.casting.validate()
        if not isinstance(self.channeling, ChannelObservation):
            raise ObservationValidationError(
                "invalid_type", "channeling must be a ChannelObservation"
            )
        self.channeling.validate()
        if not isinstance(self.last_cast_end, LastCastEndObservation):
            raise ObservationValidationError(
                "invalid_type", "last_cast_end must be a LastCastEndObservation"
            )
        self.last_cast_end.validate()
        if not isinstance(self.auras, AurasObservation):
            raise ObservationValidationError(
                "invalid_type", "auras must be an AurasObservation"
            )
        self.auras.validate()
        if not isinstance(self.visibility, Visibility):
            raise ObservationValidationError(
                "invalid_type", "visibility must be a Visibility"
            )
        self.visibility.validate()
        if self.player_guid in self.visibility.guids:
            raise ObservationValidationError(
                "player_in_visibility",
                "visibility must exclude the player's own guid",
            )

    def same_state(self, other: Observation) -> bool:
        """Compare source state, excluding export ordering and timestamps."""
        return (
            self.schema_version == other.schema_version
            and self.session_epoch == other.session_epoch
            and self.world_generation == other.world_generation
            and self.player_guid == other.player_guid
            and self.map_id == other.map_id
            and self.zone_id == other.zone_id
            and self.area_id == other.area_id
            and self.position_observed_at_unix_ms
            == other.position_observed_at_unix_ms
            and self.position == other.position
            and self.target == other.target
            and self.combat == other.combat
            and self.resources == other.resources
            and self.death == other.death
            and self.casting == other.casting
            and self.channeling == other.channeling
            and self.last_cast_end == other.last_cast_end
            and self.auras == other.auras
            and self.visibility == other.visibility
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "session_epoch": self.session_epoch,
            "world_generation": self.world_generation,
            "player_guid": self.player_guid,
            "sequence": self.sequence,
            "state_revision": self.state_revision,
            "observed_at_unix_ms": self.observed_at_unix_ms,
            "exported_at_unix_ms": self.exported_at_unix_ms,
            "client_uptime_ms": self.client_uptime_ms,
            "map_id": self.map_id,
            "zone_id": self.zone_id,
            "area_id": self.area_id,
            "position_observed_at_unix_ms": self.position_observed_at_unix_ms,
            "position": self.position.to_payload(),
            "target": self.target.to_payload(),
            "combat": self.combat.to_payload(),
            "resources": self.resources.to_payload(),
            "death": self.death.to_payload(),
            "casting": self.casting.to_payload(),
            "channeling": self.channeling.to_payload(),
            "last_cast_end": self.last_cast_end.to_payload(),
            "auras": self.auras.to_payload(),
            "visibility": self.visibility.to_payload(),
        }
