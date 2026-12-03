#include "wm_bridge_action_registry.h"
#include "wm_bridge_action_support.h"
#include "wm_bridge_json.h"

#include "Player.h"
#include "WorldPacket.h"
#include "Chat.h"
#include "ObjectAccessor.h"
#include "SharedDefines.h"

#include "ALEIncludes.h"
#include "ALECompat.h"
#include "LuaEngine.h"

#include <string>

namespace
{
    using namespace WmBridge::detail;

    constexpr char const* kItemTable = "item_template";
    constexpr char const* kSpellTable = "spell_dbc";

    void SendNativeNotice(Player* player, std::string const& table, uint32 entry)
    {
        if (!player || !player->GetSession())
            return;

        WorldPacket packet;
        ChatHandler::BuildChatPacket(
            packet,
            CHAT_MSG_WHISPER,
            LANG_ADDON,
            player,
            player,
            "RWNATIVE\t" + table + " " + std::to_string(entry));
        player->GetSession()->SendPacket(&packet);
    }

    bool InvokeNativeUpsert(std::string const& table, uint32 entry, bool& applied, std::string& reason)
    {
        applied = false;
        reason.clear();

        if (!ALE::IsInitialized() || !ALE::GALE || !ALE::GALE->HasLuaState())
        {
            reason = "ale_unavailable";
            return false;
        }

        ALE::Guard guard(ALE::GetLock());
        lua_State* state = ALE::GALE->L;
        int baseTop = lua_gettop(state);

        auto restore = [&]() { lua_settop(state, baseTop); };
        auto fail = [&](char const* message)
        {
            reason = message;
            restore();
            return false;
        };

        lua_getglobal(state, "require");
        if (!lua_isfunction(state, -1))
            return fail("lua_require_unavailable");
        lua_pushstring(state, "rw_native");
        if (!ALE::GALE->ExecuteCall(1, 1))
            return fail("rw_native_require_failed");
        if (!lua_istable(state, -1))
            return fail("rw_native_module_missing");

        lua_getfield(state, -1, table.c_str());
        if (!lua_istable(state, -1))
            return fail("rw_native_table_missing");
        lua_getfield(state, -1, "upsert");
        if (!lua_isfunction(state, -1))
            return fail("rw_native_upsert_missing");
        lua_pushinteger(state, static_cast<lua_Integer>(entry));
        if (!ALE::GALE->ExecuteCall(1, 2))
            return fail("rw_native_upsert_failed");

        if (!lua_isboolean(state, -2) || !lua_toboolean(state, -2))
        {
            if (lua_isstring(state, -1))
                reason = lua_tostring(state, -1);
            if (reason.empty())
                reason = "rw_native_upsert_rejected";
            restore();
            return false;
        }

        applied = true;
        if (lua_isstring(state, -1))
            reason = lua_tostring(state, -1);
        restore();
        return true;
    }

    bool ExecuteContentUpsert(uint64 requestId, uint32 playerGuid, std::string const& actionKind, std::string const& payloadJson)
    {
        Player* player = nullptr;
        if (!ResolveScopedOnlinePlayer(requestId, playerGuid, actionKind, payloadJson, player))
            return false;

        std::string table = ExtractJsonStringField(payloadJson, "table");
        if (table != kItemTable && table != kSpellTable)
        {
            CompleteAction(requestId, "rejected", actionKind, ResultJson("rejected", actionKind, "unsupported_content_table"), "unsupported_content_table");
            return false;
        }

        uint32 entry = 0;
        if (!TryExtractJsonUInt32Field(payloadJson, "entry", entry) || entry == 0)
        {
            CompleteAction(requestId, "rejected", actionKind, ResultJson("rejected", actionKind, "invalid_content_entry"), "invalid_content_entry");
            return false;
        }

        bool applied = false;
        std::string reason;
        bool invoked = InvokeNativeUpsert(table, entry, applied, reason);
        if (!invoked || !applied)
        {
            std::string failure = reason.empty() ? "content_upsert_failed" : reason;
            CompleteAction(requestId, "failed", actionKind, ActionResultJson("failed", actionKind, failure, {{"table", table}}, {{"entry", entry}}), failure);
            return false;
        }

        SendNativeNotice(player, table, entry);
        CompleteAction(requestId, "done", actionKind, ActionResultJson("done", actionKind, "content_upsert_applied", {{"table", table}}, {{"entry", entry}}));
        return true;
    }
}

namespace WmBridge
{
    void RegisterWmBridgeContentActions(ActionRegistry& registry)
    {
        registry.Register("content_upsert", &ExecuteContentUpsert);
    }
}
