# H01-08 WM live publisher handoff

Status: WORKING — accepted live on BridgeLab (2026-12-03): publish, quest reward, spell link refresh.
Branch: `feat/h01-08-wm-live-publisher`. RustWrath side: `Dicetar/RustWrath` H01 (rw_native DLL,
`integrations/ale/rw_native_bridge.lua`).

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

## Live proof (BridgeLab, 2026-12-03, owner present)

Installed: RustWrath rw_native v5 + `rw_native_bridge.lua`; `wm_content_upsert_request` in
`acore_world`; `ale_scripts/wm_content_upsert.lua` in `run/lua_scripts`.

- WORKING: `request_live_content_upsert(item_template, 810900)` through `ContentUpsertClient`:
  request 1 claimed and `done` within 1 s ("replace H01 Test Blade").
- WORKING: `request_live_spell_refresh(857501)`: `spell_linked_spell` and `spell_proc` refresh
  requests both `done` (`entries=0`; the test spell has no rows).
- Note: WM's own `.env` says `WM_WORLD_DB_PORT=3306`; BridgeLab's MySQL is 33307 and the
  BridgeLab launchers (`.wm-bootstrap/state/launcher/*.bat`) set it. Run WM with those.

- WORKING: `wm.items.live_publish --mode apply` of item 910016 (slot from
  `wm.reserved.commands allocate`) went live through the lane (request 4, "insert Lens of the
  Live Upsert") and the item was given to Firna with no restart.
- WORKING: a `spell_linked_spell` row (857500 -> 857501, cast link) refreshed through
  `request_live_spell_refresh` changed behaviour in game: the bolt applied the burn on a level 17
  creature. Deleting the row and refreshing again removed it.

- WORKING (quest reward): WM republished Night Watcher's Lens (910006) from its own draft
  (`control/examples/items/night_watchers_lens.json`, content unchanged) with `live_publish
  --mode apply`; the lane request reached `done` ("replace Night Watcher's Lens") and quest
  910021 ("Bounty: Nightbane Dark Runner"), which rewards that slot, gave Firna the item with no
  restart.

Limit: quest_template is startup-only, so a quest can only reward a live-published item if it
already pointed at that slot when the server started (WM's pre-seeded slots work that way). `live_publish --summary` still prints "restart recommended" and the
runtime-sync note after a lane upsert; it should report the native receipt instead.
