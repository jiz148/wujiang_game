"""Public wording for traits. Internal component keys are never captions."""

from __future__ import annotations

from functools import lru_cache

from wujiang.tactical.heroes.excel_roster_data import EXCEL_HERO_SPECS
from wujiang.tactical.heroes.hero_kit import trait_source_text

# Native cards predate source_fragment. Associate clauses with the component
# that actually owns them, never with the current position in a mutable list.
# Repeated keys share ONE game component but keep separate printed numbers.
# Empty slots (e.g. footprint) also have numbers, but no selectable component.
_CLAUSE_OWNERS = {
    "ellie": ("技能后免伤",),
    "dark_human": ("攻击 3 次", "飞行", ""),
    "fire_funeral": ("攻一魔免", "可格挡反击"),
    "elite_soldier": ("", "压制射击"),
    "bard": ("原地回复",),
    "element_hunter": ("元素破魔",),
    "undead_king_lina": ("攻击 2 次", "攻击半破魔", "执念目标", "", "击破重置", "压制回复", "沙尘自然回复"),
    "rock_god": ("自然回魔", "局部沙尘", ""),
    "doomlight_dragon": ("", "飞行", "反噬末日光", "反噬末日光", "反噬末日光", "超量生命"),
    "masamune": ("弧形攻击", "乘骑飞跃", "三连重斩", "下马战技"),
    "jade": ("飞行", "受阻超频"),
    "n": ("攻击魔力点+1", "攻击数=魔+1", "魔无上限", "魔护体"),
    "blood_eater": ("攻击半破魔", "噬血魔力点", "噬血魔力点", "八点魔力点防护"),
    "li": ("攻击 3 次", "攻击吸血", "没有移动次数限制", "不受敌方减速"),
    "chanter": ("自然回魔",),
    "erasure_apostle": ("抹杀回收", "抹杀回收"),
    "dragon_rider": ("龙骑统御",),
    "soul_wraith": ("物免", "可穿人", "飞行", "弧形攻击", "攻击吸魔", "孤魂魔免", "受阻成长"),
    # Extra components and clauses without a one-to-one workbook binding.
    "excel_r020": ("飞行", "世界之种连根", "世界之种连根", "世界之种连根"),
    "excel_r065": ("飞行", "弧形攻击", "鹰蓄速", "鹰蓄速", "鹰蓄速", "鹰蓄速"),
    "excel_r303": ("昼行追猎", "昼行追猎", "昼行追猎", "攻击吸血", "昼行追猎", "昼行追猎"),
    "excel_r306": ("风暴之灵", "风暴之灵", "风暴之灵", "可穿人", "风暴之灵", "风暴之灵"),
    "excel_r314": ("深渊追猎", "新能源容量", "深渊追猎", "深渊追猎"),
    "excel_r373": ("自然回魔", "电子超频", "零魔超频"),
}

# Some source cards register just the first clause with the component
# factory. Keep the rest of that effect (caps, resets, conditions) attached
# to the same option, including when inspecting it from another unit.
_FOLLOWING = {
    "excel_r022": ("D。魔力点", 1),
    "excel_r064": ("光暗交替", 2),
    "excel_r069": ("月面兽", 2),
    "excel_r101": ("山岗蓄力", 1),
    "excel_r107": ("游侠分身", 1),
    "excel_r120": ("以魔代步", 1),
    "excel_r122": ("仪式方向记录", 3),
    "excel_r142": ("猫叔反制", 1),
    "excel_r168": ("月下射术", 3),
    "excel_r241": ("军神再临", 2),
    "excel_r242": ("赤候牺牲", 1),
    "excel_r246": ("武神再临", 1),
    "excel_r248": ("古龙献祭再临", 1),
    "excel_r250": ("古代机械兽夺技", 1),
    "excel_r271": ("骑士号令", 1),
    "excel_r281": ("水银分裂", 2),
    "excel_r302": ("真红位移", 2),
    "excel_r307": ("傀儡计数点", 1),
    "excel_r325": ("绅士防身", 1),
    **{f"excel_r{i}": ("守护灵牵系", 1) for i in range(344, 350)},
    "excel_r356": ("强袭犀牛遗志", 1),
    "excel_r370": ("灰烬计数点", 2),
    "excel_r371": ("大地计数点", 2),
    "excel_r372": ("太虚计数点", 2),
    "excel_r376": ("冰眼命中", 1),
    "excel_r382": ("魔之负债", 3),
}


def trait_original(code: str, raw: str, name: str, fragment: str = "") -> str:
    owners = _CLAUSE_OWNERS.get(code)
    if owners and name and raw and name in owners:
        clauses = raw.strip("；").split("；")
        if len(clauses) == len(owners):
            text = "；".join(part for part, key in zip(clauses, owners) if key == name)
            if not fragment or fragment in text:
                return text
    following = _FOLLOWING.get(code)
    if following and fragment and name == following[0] and raw:
        clauses = raw.split("；")
        if fragment in clauses:
            start = clauses.index(fragment)
            return "；".join(clauses[start:start + following[1] + 1])
    return trait_source_text(code, raw, fragment)


# Reuse the workbook boundaries, including semicolons inside parentheses.
_PRINTED = {spec["code"]: tuple(item["fragment"] for item in spec["trait_fragments"])
            for spec in EXCEL_HERO_SPECS}


@lru_cache(maxsize=512)
def printed_traits(code: str, raw: str, bindings: tuple[tuple[str, str], ...]) -> tuple[tuple[str, str], ...]:
    """Pair every original row with its component key before any transfers.

    A component can cover non-adjacent rows. Never rearrange the combat list:
    choice payloads and effect resolution use its own order.
    """
    if code in _PRINTED:
        rows = _PRINTED[code]
    elif code in _CLAUSE_OWNERS:
        rows = tuple(raw.strip("；").split("；"))
    else:
        return ()
    owners = {}
    for name, fragment in bindings:
        source = trait_original(code, raw, name, fragment)
        if source:
            # Compare whole fragments, not keyword substrings in other rules.
            for row in rows:
                if f"；{row}；" in f"；{source}；":
                    owners[row] = name
    return tuple((row, owners.get(row, "")) for row in rows)
