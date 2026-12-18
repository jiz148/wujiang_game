"""Audit hero and autochess damage units without importing game code."""

from __future__ import annotations

import ast
from pathlib import Path

from check_new_hero_candidates import assigned_literal


TACTICAL = Path(__file__).resolve().parents[1] / "src/wujiang/tactical"
HEROES = TACTICAL / "heroes"

# Indirect HP amounts reviewed at their source. New unrecognized expressions
# need review even when an author uses a variable instead of a numeric literal.
REVIEWED_HP = {
    ("common", "damage"): "curse halves remaining HP",
    ("first_five", "damage"): "fire halves remaining HP",
    ("doomlight_dragon", "damage"): "doomlight halves remaining HP",
    ("li", "damage"): "red heat halves remaining HP",
    ("sandstorm", "damage"): "weather fractions",
    ("evil_skeleton_r267", "self.hp_cost"): "blood cost",
    ("kamp", "damage_by_target[target.unit_id]"): "1/16 max HP per recipient",
    ("golden_wheel_lucun", "amount"): "transfer of settled HP loss",
    ("revenge_seed", "queued.payload.get('share_amount')"): "shared explicit HP loss",
    ("shadow_god_last", "round(max(0.0, after - before), 4)"): "difference of two power calculations",
    ("fisher_garden_demon", "sum((amount * probability for amount, probability in rows))"):
        "AI expectation over defense-adjusted hits",
    ("area_helpers", "raw_damage"): "pass-through checked at callers",
    ("equipment_effects", "amount"): "equipment HP fractions",
}


def fraction(node: ast.expr) -> bool:
    if isinstance(node, ast.Constant):
        return node.value is None or isinstance(node.value, (int, float)) and 0 <= node.value < 1
    if isinstance(node, ast.IfExp):
        return fraction(node.body) and fraction(node.orelse)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "round" and node.args:
        return fraction(node.args[0])
    return (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)
            and isinstance(node.left, ast.Attribute) and node.left.attr in {"max_health", "current_hp"}
            and isinstance(node.right, ast.Constant) and isinstance(node.right.value, (int, float))
            and node.right.value > 1)


def raw_inputs(tree: ast.Module):
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "raw_damage":
            yield node.value
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == "raw_damage":
                    yield value
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if (isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant)
                        and target.slice.value == "raw_damage"):
                    yield node.value
                elif (isinstance(target, ast.Attribute) and target.attr == "raw_damage"
                      and isinstance(node.value, ast.Constant) and node.value.value not in (0, None)):
                    yield node.value


def violations(tree: ast.Module):
    for node in ast.walk(tree):
        if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Attribute) and node.target.attr == "raw_damage":
            if isinstance(node.op, (ast.Add, ast.Sub)):
                yield node
        elif isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Attribute) and target.attr == "raw_damage" for target in node.targets
        ):
            for part in ast.walk(node.value):
                if (isinstance(part, ast.BinOp) and isinstance(part.op, (ast.Add, ast.Sub))
                        and isinstance(part.right, ast.Constant) and isinstance(part.right.value, (int, float))
                        and part.right.value >= 1):
                    yield node
                    break


def main() -> int:
    codes = assigned_literal(HEROES / "excel_roster.py", "IMPLEMENTED_EXCEL_HERO_CODES")
    specs = assigned_literal(HEROES / "excel_roster_data.py", "EXCEL_HERO_SPECS")
    missing = set(codes).difference(row["code"] for row in specs)
    if missing:
        raise ValueError(f"Registered hero data missing: {sorted(missing)}")
    paths = sorted(HEROES.rglob("*.py")) + [TACTICAL / "rooms" / f"{name}_effects.py"
                                            for name in ("synergy", "equipment")]
    inputs = errors = 0
    for path in paths:
        source = path.read_text(encoding="utf-8-sig")
        if "raw_damage" not in source:
            continue
        tree = ast.parse(source, filename=str(path))
        for value in raw_inputs(tree):
            inputs += 1
            if not fraction(value) and (path.stem, ast.unparse(value)) not in REVIEWED_HP:
                print(f"{path}:{value.lineno}: review explicit HP input {ast.unparse(value)}")
                errors += 1
        for node in violations(tree):
            print(f"{path}:{node.lineno}: review HP modifier {ast.unparse(node)}")
            errors += 1
    print(f"{len(codes)} registered Excel heroes, {len(paths)} files, {inputs} explicit HP inputs, {errors} flagged.")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
