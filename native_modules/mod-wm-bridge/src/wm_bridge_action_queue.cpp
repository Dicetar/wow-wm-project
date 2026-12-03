#include "wm_bridge_action_queue.h"

#include "DatabaseEnv.h"
#include "QueryResult.h"
#include "wm_bridge_action_registry.h"
#include "wm_bridge_action_support.h"
#include "wm_bridge_common.h"

#include <algorithm>
#include <string>

namespace
{
    uint32 gActionPollTimer = 0;

    using namespace WmBridge::detail;

    WmBridge::ActionRegistry const& GetActionRegistry()
    {
        static WmBridge::ActionRegistry registry = []
        {
            WmBridge::ActionRegistry r;
            WmBridge::RegisterWmBridgeDebugActions(r);
            WmBridge::RegisterWmBridgeContentActions(r);
            WmBridge::RegisterWmBridgeEnvironmentActions(r);
            WmBridge::RegisterWmBridgeQuestActions(r);
            WmBridge::RegisterWmBridgePlayerActions(r);
            WmBridge::RegisterWmBridgeInventoryActions(r);
            WmBridge::RegisterWmBridgeCreatureActions(r);
            WmBridge::RegisterWmBridgeCompanionActions(r);
            WmBridge::RegisterWmBridgeGameObjectActions(r);
            WmBridge::RegisterWmBridgeSpawnActions(r);
            WmBridge::RegisterWmBridgeGossipActions(r);
            return r;
        }();

        return registry;
    }

    void ExecuteClaimedAction(
        uint64 requestId,
        uint32 playerGuid,
        std::string const& actionKind,
        std::string const& payloadJson,
        std::string const& riskLevel,
        std::string const& createdBy)
    {
        if (!WmBridge::IsPlayerGuidAllowed(playerGuid))
        {
            CompleteAction(requestId, "rejected", actionKind, ResultJson("rejected", actionKind, "player_not_scoped"), "player_not_scoped");
            return;
        }

        std::string rejectReason;
        if (!ActionPolicyAllows(requestId, playerGuid, actionKind, riskLevel, createdBy, rejectReason))
        {
            CompleteAction(requestId, "rejected", actionKind, ResultJson("rejected", actionKind, rejectReason), rejectReason);
            return;
        }

        // Phase 0C: table-driven dispatch. Pre-checks above are unchanged;
        // the not-implemented fallback below is the same. Only the
        // selection mechanism changed (26-branch if-chain -> O(1) lookup).
        if (WmBridge::ActionHandler handler = GetActionRegistry().Find(actionKind))
        {
            handler(requestId, playerGuid, actionKind, payloadJson);
            return;
        }

        CompleteAction(requestId, "failed", actionKind, ResultJson("failed", actionKind, "not_implemented"), "not_implemented");
    }

    void RecoverExpiredClaims()
    {
        WorldDatabase.Execute(
            "UPDATE wm_bridge_action_request "
            "SET Status = 'pending', ClaimedAt = NULL, ClaimExpiresAt = NULL, ClaimToken = NULL, ErrorText = 'claim_expired_requeued', UpdatedAt = CURRENT_TIMESTAMP "
            "WHERE Status = 'claimed' AND ClaimExpiresAt IS NOT NULL AND ClaimExpiresAt <= NOW() "
            "AND AttemptCount < MaxAttempts AND ActionKind IN ('debug_ping', 'debug_echo', 'debug_fail')");

        WorldDatabase.Execute(
            "UPDATE wm_bridge_action_request "
            "SET Status = 'uncertain', ClaimExpiresAt = NULL, ErrorText = 'claim_expired_outcome_unknown', UpdatedAt = CURRENT_TIMESTAMP "
            "WHERE Status = 'claimed' AND ClaimExpiresAt IS NOT NULL AND ClaimExpiresAt <= NOW()");
    }

    void ExpireBlockedSequenceRows()
    {
        WorldDatabase.Execute(
            "UPDATE wm_bridge_action_request req "
            "JOIN wm_bridge_action_request prior "
            "ON prior.SequenceID = req.SequenceID "
            "AND prior.SequenceOrder < req.SequenceOrder "
            "AND prior.Status IN ('failed', 'rejected', 'expired') "
            "SET req.Status = 'failed', req.ProcessedAt = NOW(), req.ResultJSON = {}, req.ErrorText = 'sequence_prior_failed', req.UpdatedAt = CURRENT_TIMESTAMP "
            "WHERE req.Status = 'pending' AND req.WaitForPrior <> 0 AND req.SequenceID IS NOT NULL",
            SqlString(ResultJson("failed", "action_queue", "sequence_prior_failed")));
    }
}

namespace WmBridge
{
    void PollActionQueue(uint32 diff)
    {
        BridgeConfig const& config = GetConfig();
        if (!config.enabled || !config.actionQueueEnabled)
        {
            return;
        }

        if (gActionPollTimer > diff)
        {
            gActionPollTimer -= diff;
            return;
        }

        gActionPollTimer = config.actionPollIntervalMs;
        WorldDatabase.Execute(
            "UPDATE wm_bridge_action_request "
            "SET Status = 'expired', ProcessedAt = NOW(), ErrorText = 'expired', UpdatedAt = CURRENT_TIMESTAMP "
            "WHERE Status = 'pending' AND ExpiresAt IS NOT NULL AND ExpiresAt <= NOW()");
        RecoverExpiredClaims();
        ExpireBlockedSequenceRows();

        QueryResult result = WorldDatabase.Query(
            "SELECT RequestID, PlayerGUID, ActionKind, PayloadJSON, RiskLevel, CreatedBy "
            "FROM wm_bridge_action_request req "
            "WHERE req.Status = 'pending' AND (req.ExpiresAt IS NULL OR req.ExpiresAt > NOW()) "
            "AND (req.WaitForPrior = 0 OR req.SequenceID IS NULL OR NOT EXISTS ("
            "SELECT 1 FROM wm_bridge_action_request prior "
            "WHERE prior.SequenceID = req.SequenceID "
            "AND prior.SequenceOrder < req.SequenceOrder "
            "AND prior.Status <> 'done')) "
            "ORDER BY req.Priority ASC, COALESCE(req.SequenceID, ''), req.SequenceOrder ASC, req.RequestID ASC LIMIT 1");

        if (!result)
        {
            return;
        }

        Field* fields = result->Fetch();
        uint64 requestId = fields[0].Get<uint64>();
        uint32 playerGuid = fields[1].Get<uint32>();
        std::string actionKind = fields[2].Get<std::string>();
        std::string payloadJson = fields[3].Get<std::string>();
        std::string riskLevel = fields[4].Get<std::string>();
        std::string createdBy = fields[5].Get<std::string>();

        QueryResult tokenResult = WorldDatabase.Query("SELECT UUID()");
        if (!tokenResult)
        {
            return;
        }
        std::string claimToken = tokenResult->Fetch()[0].Get<std::string>();

        WorldDatabase.DirectExecute(
            "UPDATE wm_bridge_action_request "
            "SET Status = 'claimed', ClaimedAt = NOW(), ClaimToken = {}, "
            "ClaimExpiresAt = DATE_ADD(NOW(), INTERVAL {} MICROSECOND), "
            "AttemptCount = AttemptCount + 1, UpdatedAt = CURRENT_TIMESTAMP "
            "WHERE RequestID = {} AND Status = 'pending'",
            SqlString(claimToken),
            std::max<uint32>(config.actionPollIntervalMs * 3, 5000) * 1000,
            requestId);

        QueryResult ownedClaim = WorldDatabase.Query(
            "SELECT RequestID FROM wm_bridge_action_request "
            "WHERE RequestID = {} AND Status = 'claimed' AND ClaimToken = {}",
            requestId, SqlString(claimToken));
        if (!ownedClaim)
        {
            return;
        }

        ExecuteClaimedAction(requestId, playerGuid, actionKind, payloadJson, riskLevel, createdBy);
    }
}
