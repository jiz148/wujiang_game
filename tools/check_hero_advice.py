"""Check hand-written tactical advice against the live public roster (no room needed)."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADVICE = ROOT / "static" / "tactical" / "advice"
REVIEW = ROOT / "docs" / "武将提示核对.json"


def read_entries():
    # Each JS line is also a Python literal. Check duplicate keys before the
    # browser can silently overwrite a hero in a merged object.
    entries = {}
    phrases = {}
    for name in ("core", "early", "middle", "late", "final"):
        source = (ADVICE / (name + ".js")).read_text(encoding="utf-8-sig")
        for i, row in enumerate(source.splitlines(), 1):
            if row.strip() in {"export default {", "};", ""} or row.lstrip().startswith("//"):
                continue
            match = re.fullmatch(r"\s*(\w+):\s*(\[.*\]),?\s*", row)
            if not match:
                raise ValueError(f"{name}.js:{i} 每行须为一名武将的提示数组")
            code, text = match.groups()
            if code in entries:
                raise ValueError(f"武将重复 {code}")
            tips = ast.literal_eval(text)
            if len(tips) != 6:
                raise ValueError(f"{code} 需要三条用法、三条应对")
            for tip in tips:
                if (not isinstance(tip, str) or tip != tip.strip() or not tip.endswith("。")
                        or not 8 <= len(tip) <= 40):
                    raise ValueError(f"{code} 提示需为 8 至 40 字的短句 {tip!r}")
                if tip in phrases:
                    raise ValueError(f"{code} 与 {phrases[tip]} 提示重复 {tip}")
                phrases[tip] = code
            entries[code] = tips
    return entries


def fingerprint(hero):
    # Catalog metadata covers printed rules, base stats, skill costs and identity.
    # Code-only behavior changes still require human review (see project rules).
    raw = json.dumps(hero, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def differences(roster, entries, reviewed):
    missing = sorted(roster.keys() - entries.keys())
    extra = sorted((entries.keys() | reviewed.keys()) - roster.keys())
    changed = [f"{code} {hero['name']}" for code, hero in roster.items()
               if fingerprint(hero) != reviewed.get(code)]
    return [f"{name}　{'、'.join(items)}" for name, items in
            (("缺少武将提示", missing), ("名单外武将", extra), ("需复核用法和应对", changed)) if items]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", nargs="+", metavar="CODE", help="只记录已人工核对的武将编码")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "src"))
    from wujiang.tactical.rooms.multiplayer import hero_lookup

    roster = hero_lookup()
    entries = read_entries()
    reviewed = json.loads(REVIEW.read_text(encoding="utf-8")) if REVIEW.exists() else {}
    if args.review:
        for code in args.review:
            if code not in roster and code in reviewed and code not in entries:
                del reviewed[code]
            elif code not in entries or code not in roster:
                parser.error(f"请先核对该武将的名单与文案 {code}")
            else:
                reviewed[code] = fingerprint(roster[code])
        REVIEW.write_text(json.dumps(reviewed, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    errors = differences(roster, entries, reviewed)
    if errors:
        print("\n".join(errors))
        return 1
    print(f"已核对 {len(entries)} 名武将，共 {sum(map(len, entries.values()))} 条提示。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
