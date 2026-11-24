"""Keep a locked new-hero design in the JSON and workbook archives."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
COLUMNS = (
    "batch", "source_row", "code", "name", "baseline_method", "baseline_locked_at",
    "player_fantasy", "battlefield_role", "design_intent", "core_decisions",
    "operation_sequence", "resource_cadence", "skill_synergy", "strengths", "weaknesses",
    "counterplay", "ai_policy", "ai_priorities", "ai_prohibited_behaviors",
    "general_ai_lesson", "key_rules", "interaction_boundaries", "unresolved_ambiguities",
    "expected_signals", "risk_patterns", "source_alignment_note", "review_status",
    "unresolved_ambiguities",
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("locked_design", type=Path)
    parser.add_argument("--status", help="Update the archived review status after acceptance")
    parser.add_argument("--evidence", help="Acceptance report path")
    parser.add_argument("--refresh-locked", action="store_true",
                        help="Correct a still-locked design in both archives")
    parser.add_argument("--correct-accepted", action="store_true",
                        help="Correct an accepted design in both archives with review evidence")
    args = parser.parse_args()
    if sum(bool(value) for value in (args.status, args.refresh_locked, args.correct_accepted)) > 1:
        parser.error("Status finalization and design corrections are separate operations")
    if args.correct_accepted and not args.evidence:
        parser.error("An accepted-design correction needs an evidence path")
    locked = json.loads(args.locked_design.read_text(encoding="utf-8"))
    code = locked["code"]

    archive_path = ROOT / "docs/武将设计思想.json"
    archive = json.loads(archive_path.read_text(encoding="utf-8"))
    book_path = ROOT / "docs/武将实现问题清单.xlsx"
    book = load_workbook(book_path)
    sheet = book["武将设计思想"]
    rows = [row for row in range(2, sheet.max_row + 1) if sheet.cell(row, 3).value == code]
    matches = [index for index, hero in enumerate(archive["heroes"])
               if hero["code"] == code]
    if args.status or args.refresh_locked or args.correct_accepted:
        if len(matches) != 1 or len(rows) != 1:
            parser.error(f"Expected one locked entry in each archive for {code}")
    elif matches or rows:
        parser.error(f"Design for {code} is already locked")
    if args.refresh_locked and not archive["heroes"][matches[0]].get("review_status", "源设计已锁定").startswith(
        ("源设计已锁定", "源设计明确部分已锁定", "部分设计已锁定", "明确部分设计已锁定", "明确部分已锁定", "明确部分已实现")
    ):
        parser.error(f"Cannot refresh accepted design for {code}")
    if args.correct_accepted and archive["heroes"][matches[0]].get("review_status") != "已验收":
        parser.error(f"Only an accepted design can use --correct-accepted: {code}")

    if args.status:
        archive["heroes"][matches[0]]["review_status"] = args.status
        archive["heroes"][matches[0]]["review_evidence"] = args.evidence or ""
        sheet.cell(rows[0], 27, args.status)
    elif args.refresh_locked or args.correct_accepted:
        corrected = dict(locked)
        if args.correct_accepted:
            corrected["review_status"] = "已验收"
            corrected["review_evidence"] = args.evidence
        archive["heroes"][matches[0]] = corrected
        for column, key in enumerate(COLUMNS, 1):
            value = corrected.get(key)
            sheet.cell(rows[0], column, "；".join(value) if isinstance(value, list) else value)
    else:
        archive["heroes"].append(locked)
        values = [locked.get(key) for key in COLUMNS]
        sheet.append(["；".join(value) if isinstance(value, list) else value for value in values])
    archive["updated_at"] = locked["baseline_locked_at"]
    archive_path.write_text(json.dumps(archive, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    book.save(book_path)


if __name__ == "__main__":
    main()
