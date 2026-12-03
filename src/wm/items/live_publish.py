from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
import sys
from typing import Any

from wm.config import Settings
from wm.content.live_upsert import content_idempotency_key, request_live_content_upsert
from wm.db.mysql_cli import MysqlCliClient
from wm.items.publish import ItemPublisher, _demo_draft, load_managed_item_draft
from wm.runtime_sync import RuntimeSyncResult, sync_runtime_after_publish


@dataclass(slots=True)
class LiveItemPublishResult:
    mode: str
    publish: dict[str, Any]
    runtime_sync: dict[str, Any]
    restart_recommended: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sync_runtime(*, settings: Settings, mode: str, runtime_sync_mode: str, soap_commands: list[str]) -> RuntimeSyncResult:
    return sync_runtime_after_publish(
        settings=settings,
        mode=mode,
        runtime_sync_mode=runtime_sync_mode,
        soap_commands=soap_commands,
        no_sync_note=(
            "Item rows were published to the live DB. "
            "No runtime reload command was sent; use your server-specific item reload flow or restart worldserver."
        ),
        synced_note=(
            "Managed item rows were published and the supplied runtime command(s) were sent. "
            "Because item reload behavior is repack/module-specific, restart worldserver if the client or server state stays stale."
        ),
    )


def _render_summary(result: LiveItemPublishResult) -> str:
    publish = result.publish
    runtime_sync = result.runtime_sync
    lines = [
        f"mode: {result.mode}",
        f"applied: {str(bool(publish.get('applied', False))).lower()}",
        f"validation.ok: {str(bool(publish.get('validation', {}).get('ok', False))).lower()}",
        f"preflight.ok: {str(bool(publish.get('preflight', {}).get('ok', False))).lower()}",
        f"runtime_sync.enabled: {str(bool(runtime_sync.get('enabled', False))).lower()}",
        f"runtime_sync.protocol: {runtime_sync.get('protocol')}",
        f"runtime_sync.overall_ok: {str(bool(runtime_sync.get('overall_ok', False))).lower()}",
        f"restart_recommended: {str(bool(result.restart_recommended)).lower()}",
        "",
        "issues:",
    ]
    issues = publish.get("preflight", {}).get("issues", [])
    if not issues:
        lines.append("- none")
    else:
        for issue in issues:
            lines.append(f"- {issue.get('path')} | {issue.get('severity')} | {issue.get('message')}")
    lines.extend(["", "runtime_commands:"])
    commands = runtime_sync.get("commands", [])
    if not commands:
        lines.append("- none")
    else:
        for command in commands:
            if command.get("ok"):
                preview = str(command.get("result") or "").strip().splitlines()
                preview_text = preview[0] if preview else "ok"
                lines.append(f"- ok | {command.get('command')} | {preview_text}")
            else:
                lines.append(
                    f"- fail | {command.get('command')} | {command.get('fault_string') or command.get('fault_code')}"
                )
    if runtime_sync.get("note"):
        lines.extend(["", f"note: {runtime_sync.get('note')}"])
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m wm.items.live_publish")
    parser.add_argument("--draft-json", type=Path, help="Path to a managed item draft JSON file.")
    parser.add_argument("--mode", choices=["dry-run", "apply"], default="dry-run")
    parser.add_argument("--runtime-sync", choices=["auto", "off", "soap"], default="auto")
    parser.add_argument(
        "--soap-command",
        action="append",
        default=[],
        help="SOAP command to send after apply. Repeat for multiple commands.",
    )
    parser.add_argument("--demo", action="store_true", help="Use the built-in managed item demo draft.")
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--output-json", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if not args.demo and args.draft_json is None:
        parser.error("Provide --draft-json PATH or use --demo.")

    draft = _demo_draft() if args.demo else load_managed_item_draft(args.draft_json)
    settings = Settings.from_env()
    client = MysqlCliClient()
    publisher = ItemPublisher(client=client, settings=settings)
    publish_result = publisher.publish(draft=draft, mode=args.mode)
    publish_payload = publish_result.to_dict()
    if args.mode == "apply" and publish_result.applied:
        native_receipt = request_live_content_upsert(
            client=client,
            settings=settings,
            mode=args.mode,
            table="item_template",
            entry=int(draft.item_entry),
            idempotency_key=content_idempotency_key(operation="item.publish", table="item_template", entry=draft.item_entry, version=str(publish_result.snapshot_preview.get("existing_item_template", []))),
        )
        publish_payload["native_receipt"] = native_receipt
        publish_payload["applied"] = bool(native_receipt.get("ok"))
    runtime_sync_result = _sync_runtime(
        settings=settings,
        mode=args.mode,
        runtime_sync_mode=args.runtime_sync,
        soap_commands=[str(command) for command in args.soap_command],
    )
    result = LiveItemPublishResult(
        mode=args.mode,
        publish=publish_payload,
        runtime_sync=runtime_sync_result.to_dict(),
        restart_recommended=bool(runtime_sync_result.restart_recommended),
    )
    raw = json.dumps(result.to_dict(), indent=2, ensure_ascii=False)
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(raw, encoding="utf-8")
    if args.summary or args.output_json is not None:
        print(_render_summary(result))
        if args.output_json is not None:
            print("")
            print(f"output_json: {args.output_json}")
    else:
        print(raw)
    publish_ok = bool(publish_payload.get("preflight", {}).get("ok", False) and publish_payload.get("validation", {}).get("ok", False))
    if args.mode == "apply":
        publish_ok = publish_ok and bool(publish_payload.get("applied", False))
    runtime_ok = bool(runtime_sync_result.overall_ok)
    return 0 if publish_ok and runtime_ok else 2


if __name__ == "__main__":
    sys.exit(main())
