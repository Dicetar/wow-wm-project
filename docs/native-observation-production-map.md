# Native observation → production WM map

Status of the native-client observation chain as built. Three columns are kept apart on purpose:

- **source-connected**: the native client actually produces and exports the fact.
- **receiver-accepted**: the WM receiver validates and stores it.
- **demonstrated through production WM**: the fact reaches an existing WM owner that acts on it,
  with evidence retained.

Live end-to-end demonstration needs a running BridgeLab pair plus a WOW_WRATH client session; it
is **not** claimed here. The rows below describe code-connected production paths.

## Chain

```
observation                 wm_native.models.Observation (schema wm.native.observation.v2.3)
    ↓                       receiver.py validates every frame; store.py admits one latest,
    ↓                       fresh, in-scope observation per player
interpretation              wm_native.interpretation.NativeSelfState
    ↓                       typed, provenance-attached; unknown ≠ none; no invented facts
decision / admission        wm.context.pack.build_session_context_pack
    ↓                       pack.native_self_state + generation_input.native_self_state
    ↓                       wm.autoplay.world_context / wm.autonomy.decision_context
    ↓                       wm_native.runtime.submit_action observation guard
dispatch                    ActionBroker → receiver writer → client ActionRequest
    ↓                       (client: wrath_wm_action_intake → existing ClientCommand owners)
correlated result           client ActionResult (status ladder + evidence: attempt_serial,
    ↓                       cast_count, terminal, correlation) → ActionBroker.on_result
lifecycle cleanup           store/scope invalidation, broker close/expire/cancel,
                            client fail_all on transfer/session end, feed-gap mirror resync
```

## Facts

| fact | source-connected | receiver-accepted | demonstrated through production WM |
| --- | --- | --- | --- |
| resources (health, 7 power pairs) | yes (net authority, session.rs) | yes (v2.3 + round-trip) | `native_self_state` in context/decision packs and health status; admission never infers affordability |
| casting (attempt, targets, flags, cancel, pushback) | yes (`NativeCastState`) | yes | typed `native_self_state.casting`; `submit_action` refuses a conflicting cast; the client binds the attempt and resolves the WM request on its terminal edge |
| channeling (anchors) | yes | yes | typed `native_self_state.channeling`; conflicting cast refused; a channel cancel resolves on the observed channel end |
| last_cast_end (launch/fail/interrupt/scope) | yes | yes | terminal cast evidence carried in `ActionResult.evidence`; `launched` is distinct from a confirmed gameplay outcome |
| auras (raw slots, own marker) | yes | yes | typed `native_self_state.auras` with `state`/`complete`; polarity intentionally never inferred |
| death/combat | yes | yes | admission refuses initiating intents on the observed dead state |
| provenance (player/session/world/revision/age) | yes | yes | `guarded_by` on every admitted action; `self_state` in health; context packs carry it |

## Action result ladder

`queued` (broker, pre-dispatch) → `sent` (broker frame written) → `accepted` (client command
owner) → `sent`/`launched` (client observed the attempt begin / complete) → terminal
`succeeded`/`failed`/`rejected`/`launched`/`cancelled`/`expired`/`unknown`.

A cast completion is `launched`; it never claims damage, quest progress or any other gameplay
outcome. Terminal casts correlate on the client's attempt identity; a terminal observed without a
START falls back to per-spell wire order, never to "the latest edge".

## Lifecycle

- transfer / logout / disconnect: store invalidation, client `fail_all` → `unknown`, no replay.
- reconnect: new connection begins a new ordering scope; unsent intents become `cancelled`.
- shutdown: runtime close invalidates the store and stops the receiver.
- bounded queues: the client presentation feed reports dropped resolved edges and resynchronizes
  its mirror; the WM receiver's bounded action queue reports `sent=False` and the intent expires.
