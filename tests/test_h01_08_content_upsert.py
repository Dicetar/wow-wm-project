from __future__ import annotations

import unittest
from pathlib import Path

from wm.sources.native_bridge.action_kinds import NATIVE_ACTION_KIND_BY_ID
from wm.sources.native_bridge.actions import NativeBridgeActionRequest, content_upsert_receipt
from wm.sources.native_bridge.payload_contract import validate_native_action_payload


class ContentUpsertContractTests(unittest.TestCase):
    def test_content_upsert_is_registered_and_typed(self) -> None:
        self.assertIn("content_upsert", NATIVE_ACTION_KIND_BY_ID)
        self.assertEqual(
            validate_native_action_payload(
                action_kind="content_upsert",
                payload={"table": "item_template", "entry": 810000},
            ),
            [],
        )

    def test_content_upsert_rejects_unknown_table_and_non_integer_entry(self) -> None:
        issues = validate_native_action_payload(
            action_kind="content_upsert",
            payload={"table": "item_template;DROP TABLE", "entry": "810000"},
        )
        self.assertTrue(any("table must be" in issue for issue in issues))
        self.assertTrue(any("entry must be" in issue for issue in issues))

    def test_terminal_receipts_are_never_ambiguous(self) -> None:
        for status, outcome, ok in (
            ("done", "applied", True),
            ("failed", "failed", False),
            ("rejected", "rejected", False),
            ("expired", "expired", False),
            ("uncertain", "uncertain", False),
        ):
            with self.subTest(status=status):
                request = NativeBridgeActionRequest(
                    request_id=1,
                    idempotency_key="test",
                    player_guid=5406,
                    action_kind="content_upsert",
                    payload={"table": "item_template", "entry": 810000},
                    status=status,
                    created_by="test",
                    risk_level="high",
                )
                receipt = content_upsert_receipt(request)
                self.assertEqual(receipt["outcome"], outcome)
                self.assertEqual(receipt["ok"], ok)


class ContentUpsertNativeSourceTests(unittest.TestCase):
    def test_handler_uses_typed_scope_lua_and_notice_path(self) -> None:
        source = Path("native_modules/mod-wm-bridge/src/wm_bridge_content_actions.cpp").read_text(encoding="utf-8")
        self.assertIn('registry.Register("content_upsert"', source)
        self.assertIn("ResolveScopedOnlinePlayer", source)
        self.assertIn('"rw_native"', source)
        self.assertIn('"upsert"', source)
        self.assertIn("ALE::GetLock", source)
        self.assertIn("lua_settop(state, baseTop)", source)
        self.assertIn('"RWNATIVE\\t"', source)
        self.assertIn('SendNativeNotice(player, table, entry)', source)
        self.assertLess(source.index("SendNativeNotice(player, table, entry)"), source.index('CompleteAction(requestId, "done"'))


if __name__ == "__main__":
    unittest.main()
