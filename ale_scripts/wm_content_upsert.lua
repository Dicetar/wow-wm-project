--[[
WM live content upsert consumer (H01-08).

WM inserts typed requests into the world table `wm_content_upsert_request`
(sql/bootstrap/wm_content_upsert.sql): a table name from a fixed list and a positive entry. This
script claims them and makes the row live through RustWrath's rw_native bridge
(integrations/ale/rw_native_bridge.lua in RustWrath, global `rw_native_apply`), which also sends the
RWNATIVE client notice. It writes the outcome back for WM to read: done, failed, expired or
uncertain.

Why ALE and not mod-wm-bridge: the native upsert must run outside a map update, from ALE's world
update (RustWrath CONTRACT.md, "Thread and timing"), and the server is hotpatch-only. A
CreateLuaEvent callback runs in ALE's global event processor after the map update, and this file
loads with .reload ALE; a C++ handler would need a worldserver rebuild.

Install: copy to the server's run/lua_scripts, after sql/bootstrap/wm_content_upsert.sql is
applied to the world DB and RustWrath's rw_native_bridge.lua is installed; then .reload ALE. Without the
table this file only prints a line. Without the rw_native module, requests fail with a reason.

Every statement is built from integers read from the table (RequestID, Entry) and the fixed table
list below; nothing from a request is spliced into SQL or Lua.
]]

local POLL_MS = 1000
local MAX_PER_TICK = 4            -- bounds the world-thread time one tick can spend
local STALE_CLAIM_SECONDS = 60
local TABLE = "wm_content_upsert_request"
local ALLOWED = {
    item_template = true,
    spell_proc = true,
    spell_linked_spell = true,
}

if not WorldDBQuery("SHOW TABLES LIKE '" .. TABLE .. "'") then
    print("[wm_content_upsert] world table " .. TABLE .. " is missing; apply sql/bootstrap/wm_content_upsert.sql, then .reload ALE")
    return
end

local function sql_text(value)
    local text = tostring(value or "")
    if #text > 250 then
        text = text:sub(1, 250)
    end
    text = text:gsub("\\", "\\\\")
    text = text:gsub("'", "''")
    return "'" .. text .. "'"
end

local function finish(request_id, status, text)
    WorldDBQuery(string.format(
        "UPDATE %s SET Status = '%s', ResultText = %s, ProcessedAt = NOW() WHERE RequestID = %d AND Status = 'claimed'",
        TABLE, status, sql_text(text), request_id))
end

local function describe(info)
    if type(info) ~= "table" then
        return "applied"
    end
    local parts = { tostring(info.action or "applied") }
    if info.name and info.name ~= "" then
        parts[#parts + 1] = tostring(info.name)
    end
    if info.entries ~= nil then
        parts[#parts + 1] = "entries=" .. tostring(info.entries)
    end
    return table.concat(parts, " ")
end

local function process_one()
    local query = WorldDBQuery(
        "SELECT RequestID, TableName, Entry FROM " .. TABLE ..
        " WHERE Status = 'pending' AND (ExpiresAt IS NULL OR ExpiresAt > NOW()) ORDER BY RequestID LIMIT 1")
    if not query then
        return false
    end

    local request_id = query:GetUInt32(0)
    local table_name = query:GetString(1)
    local entry = query:GetUInt32(2)

    WorldDBQuery(string.format(
        "UPDATE %s SET Status = 'claimed', ClaimedAt = NOW() WHERE RequestID = %d AND Status = 'pending'",
        TABLE, request_id))

    if not ALLOWED[table_name] then
        finish(request_id, "failed", "unsupported table")
        return true
    end
    if type(rw_native_apply) ~= "function" then
        finish(request_id, "failed", "rw_native bridge is not loaded (install the DLL and rw_native_bridge.lua, then .reload ALE)")
        return true
    end

    local called, applied, info = pcall(rw_native_apply, table_name, entry)
    if not called then
        finish(request_id, "failed", "rw_native_apply raised: " .. tostring(applied))
    elseif applied then
        finish(request_id, "done", describe(info))
    else
        finish(request_id, "failed", info)
    end
    return true
end

local function tick()
    WorldDBQuery("UPDATE " .. TABLE .. " SET Status = 'expired', ProcessedAt = NOW(), " ..
        "ResultText = 'expired before the server claimed it' " ..
        "WHERE Status = 'pending' AND ExpiresAt IS NOT NULL AND ExpiresAt <= NOW()")
    -- A claim and its outcome are written in the same tick; a claim left behind means the
    -- server stopped in between, so the outcome is unknown.
    WorldDBQuery(string.format("UPDATE %s SET Status = 'uncertain', ProcessedAt = NOW(), " ..
        "ResultText = 'claimed but no outcome was recorded' " ..
        "WHERE Status = 'claimed' AND ClaimedAt <= DATE_SUB(NOW(), INTERVAL %d SECOND)",
        TABLE, STALE_CLAIM_SECONDS))

    for _ = 1, MAX_PER_TICK do
        if not process_one() then
            break
        end
    end
end

CreateLuaEvent(tick, POLL_MS, 0)
print("[wm_content_upsert] polling " .. TABLE .. " every " .. POLL_MS .. " ms")
