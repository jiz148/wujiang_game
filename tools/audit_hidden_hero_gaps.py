"""Read-only source freshness and fragment inventory for unlisted Excel heroes.

An unmapped fragment is an investigation lead, not proof that its behavior is
absent: an owning component may implement several source fragments together.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from tools.excel_source_freshness import source_differences  # noqa: E402

# Registry import installs exact kits before inspecting fragment ownership.
from wujiang.tactical.heroes import registry  # noqa: E402,F401
from wujiang.tactical.heroes.excel_roster import (  # noqa: E402
    EXCEL_HERO_SPECS, IMPLEMENTED_EXCEL_HERO_CODES,
    _common_skill_factory, _common_trait_factory,
)
from wujiang.tactical.heroes.hero_kit import hero_kit_for  # noqa: E402


def audit() -> dict[str, object]:
    workbook = load_workbook(ROOT / "data/武将yoo.xlsx", read_only=True, data_only=True)
    try:
        sheet = workbook.active
        heroes = []
        for spec in EXCEL_HERO_SPECS:
            code = str(spec["code"])
            if code in IMPLEMENTED_EXCEL_HERO_CODES:
                continue
            kit = hero_kit_for(code)
            unowned_skills = [fragment["fragment"] for fragment in spec["skill_fragments"]
                              if not ((kit.special_skill(fragment) if kit else None)
                                      or _common_skill_factory(fragment))]
            unowned_traits = [fragment["fragment"] for fragment in spec["trait_fragments"]
                              if not ((kit.special_trait(fragment) if kit else None)
                                      or _common_trait_factory(fragment))]
            source_row = int(spec["source_row"])
            row = tuple(sheet.cell(source_row, column).value for column in range(1, 13))
            heroes.append({
                "code": code,
                "name": spec["name"],
                "source_row": source_row,
                "source_mismatch_columns": source_differences(spec, row),
                "unmapped_skill_fragments": unowned_skills,
                "unmapped_trait_fragments": unowned_traits,
            })
    finally:
        workbook.close()
    return {
        "note": "Unmapped fragments require human review; several are implemented by another owned component or attributes.",
        "public_excel": len(IMPLEMENTED_EXCEL_HERO_CODES),
        "total_excel": len(EXCEL_HERO_SPECS),
        "heroes": heroes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write JSON inventory to this path.")
    args = parser.parse_args()
    result = audit()
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    drift = [hero["code"] for hero in result["heroes"] if hero["source_mismatch_columns"]]
    print(f"Hidden Excel heroes: {len(result['heroes'])}; source-row drift: {len(drift)}")
    if drift:
        print("Drift: " + ", ".join(drift))
    return 1 if drift else 0


if __name__ == "__main__":
    raise SystemExit(main())
