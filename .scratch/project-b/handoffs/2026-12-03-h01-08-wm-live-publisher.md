# H01-08 WM live publisher handoff

Status: PARTIAL — source implementation complete; BridgeLab/live proof remains owner-only.

## Implemented

- Added the typed `content_upsert` native action for `item_template` and `spell_dbc` with positive integer entry validation.
- Added the default action-policy seed row at high risk, with player scoping and the existing action queue policy gate.
- Added `wm_bridge_content_actions.cpp` and registered it through the existing action registry.
- The native handler resolves the existing scoped online player, invokes `require("rw_native").<table>.upsert(entry)` through ALE, restores the Lua stack on every path, propagates the native result to the durable action receipt, and emits `RWNATIVE\t<table> <entry>` only after native success.
- Added Python submit-and-wait handling for `done`, `failed`, `rejected`, `expired`, and `uncertain` terminal statuses.
- Wired item and spell live publish entry points, reaction execution, and item/spell rollback to require a completed native receipt before reporting apply/ok success.
- Added idempotency keys that distinguish publish and rollback operations and include the relevant snapshot context.
- Added focused contract, receipt, source-structure, publish, rollback, and event-executor tests.

## Validation

Passed from this worktree:

- `python -m compileall -q src tests`
- JSON validation for `control/actions/native/native_bridge_action.json`
- `git diff --check`
- `test_h01_08_content_upsert.py`
- `test_native_payload_contract.py`
- `test_item_rollback.py`
- `test_spell_rollback.py`
- `test_spell_live_publish.py`
- `test_event_executor.py`

The broader native bridge test module could not be imported in this environment because the installed Python dependencies lack `typing_extensions`, which is required by `pydantic`.

## Owner-only proof still required

- Build the synchronized native module/DLL in BridgeLab with the verified H01-03 implementation and H01-05 spell capability when available.
- Load the DLL in the running worldserver and verify a scoped `content_upsert` item request reaches `done`.
- Verify the new item can be received as a quest reward without restart or `.reload item_template`.
- Verify the item can be used, traded, mailed, and displays the expected tooltip.
- Verify the `RWNATIVE` client notification and H01-07 cache refresh path.
- Verify spell publication only after H01-05 provides `rw_native.spell_dbc.upsert`; until then spell requests must fail explicitly at the native capability boundary.

No BridgeLab files, binaries, PDBs, database rows, server state, or live runtime state were changed by this task.
