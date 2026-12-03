# H01-08 WM live publisher handoff

Status: PARTIAL — source complete and unit-tested; BridgeLab live proof needs the owner (DLL load).
Branch: `feat/h01-08-wm-live-publisher`. RustWrath side: `Dicetar/RustWrath` H01 (rw_native DLL,
`integrations/ale/rw_native.lua`).

## What changed on 2026-12-03 (second pass, Claude Opus 5.5)

The first pass (05:07) routed the upsert through a new `content_upsert` action in
`mod-wm-bridge`. That is C++ inside the worldserver: it would only exist after a rebuild, and the
running binary's action queue claims every pending row and fails unknown kinds as
`not_implemented`. The server is hotpatch-only, so the lane moved to ALE:

- `sql/bootstrap/wm_content_upsert.sql` — typed request table in the world DB
  (`TableName` ENUM, `Entry` INT UNSIGNED, idempotency key, status, result text).
- `ale_scripts/wm_content_upsert.lua` — polls the table every second from a `CreateLuaEvent`
  callback (ALE's global event processor, after the map update: RustWrath CONTRACT.md's safe
  slot), claims a row, calls `rw_native_apply(table, entry)` (which also sends `RWNATIVE`), writes
  `done`/`failed`. Pending rows past `ExpiresAt` become `expired`; a claim older than 60 s
  becomes `uncertain`. SQL is built from integers only.
- `src/wm/content/live_upsert.py` — `ContentUpsertClient` (submit/get/wait), receipts (`ok` only
  on `done`), `request_live_content_upsert`, and `request_live_spell_refresh`. Re-submitting a
  failed, expired or uncertain request with the same idempotency key re-arms it.
- Reverted from the first pass: the C++ handler, registry/queue lines, the action JSON entry, the
  policy seed row, the `content_upsert` action kind and its payload validator.

Spells: WM's spell publish and rollback do not write `spell_dbc`; they rewrite
`spell_linked_spell` and `spell_proc` rows for shell spells that are already in Spell.dbc, which
an insert-only `spell_dbc` upsert would refuse. Spell publish, rollback and the reaction executor
now call `request_live_spell_refresh`, which refreshes `spell_linked_spell` then `spell_proc`
through the RustWrath refresh tables of the same names (added to the DLL for this ticket).
Items still use `item_template`.

## Validation

- `tests/test_h01_08_content_upsert.py` (rewritten: lane SQL typing/escaping, refusals,
  receipts, spell refresh order and first-failure stop, schema ENUM = client tables, ALE consumer
  is deferred and builds SQL from integers only) plus the executor, item/spell rollback, spell
  live-publish and payload-contract tests: 47 passed.
- Whole suite in this environment: 1038 passed; 8 failures and 16 collection errors are missing
  local packages (`typing_extensions`, panel route deps), identical on `main`.

## Owner steps for the live proof

1. RustWrath: build and load the rw_native DLL (`integrations/native/rw_native/README.md`), copy
   `integrations/ale/rw_native.lua` to `run/lua_scripts`.
2. Apply `sql/bootstrap/wm_content_upsert.sql` to `acore_world`.
3. Copy `ale_scripts/wm_content_upsert.lua` to `run/lua_scripts`, then `.reload ALE`; the console
   prints `[wm_content_upsert] polling ...`.
4. `wm.items.live_publish --mode apply` a new managed item; the request row reaches `done`; grant
   it as a quest reward with no restart (H01-08 acceptance).
5. Publish a shell spell's link/proc rows; both refresh requests reach `done`; the behaviour
   changes in game. Roll it back the same way.
