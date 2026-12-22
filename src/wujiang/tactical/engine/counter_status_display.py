"""Read-only counters for visible statuses in battle and auto-chess views."""
from __future__ import annotations

from math import isfinite
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .core import StatusEffect


# An explicit list avoids turning unrelated amounts, durations or private
# bookkeeping into counters. A missing field means one mark per status instance.
# The caller groups matching public rows and sums their contributions.
_COUNTERS = {
    # Public name: (board label, stored quantity, optional usage summary).
    "毒蛇计数点": ("毒蛇", None, "「毒蛇点数连击」统计自身和相邻单位的毒蛇点，每点使特性持有者本回合普攻上限 +1。毒蛇王守备压制范围内，非毒蛇单位每点守 −1，最低为 1。"),
    "剧毒计数点": ("剧毒", None, "毒王的「剧毒轮末」生效时，每点单独按攻 1 结算一次伤害。"),
    "抹杀计数点": ("抹杀", None, "放置者发动「抹杀」时移除自己放置的点，每点造成 1/4 血的破魔扣血。"),
    "熔岩计数点": ("熔岩", None, None),
    "侍从计数点": ("侍从", None, None),
    "风壁计数点": ("风壁", None, None),
    "沙王记数点": ("沙王", None, "沙王被非己方伤害击毁时，死亡位置周围 15×15 内被他标记的武将会受到不可连锁的破坏。"),
    "山神计数点": ("山神", None, "满 8 点可发动「山神术。觉醒」，清空山神点并重置所有大招。"),
    "孤花火计数点": ("花火", None, "孤花火重燃消耗 1 点，重置自身所有已用大招。"),
    "电光计数点": ("电光", None, "究极霍普可以消耗 5 点变身为「电光皇。霍普」。"),
    "龙火计数点": ("龙火", "points", "龙火命中时累加。「真红魔眼」以当前点数作为攻，造成破魔伤害。"),
    "冰眼计数点": ("冰眼", "points", "罗西塔每次命中增加 1 点。命中后的点数达到或超过 8 时触发冰爆，每回合最多一次。"),
    "泼油计数点": ("泼油", "points", "行动时掷六面骰，掷出的点数必须大于泼油点数才能成功。"),
    "叹号计数点": ("叹号", "points", "天元掷骰累加。突破按点数决定移动距离和碰撞伤害次数，结束时清零。"),
    "电子计数点": ("电子", "count", "电子盾存续时免伤。自己的电子盾每被破坏一面，守翻倍并获得 1 点。满 2 点可使用「电子食人魔2」。"),
    "新能源计数点": ("能源", "amount", "可供特警技能消耗或转移，与魔力点分开计算。"),
    "尼亚姆指示物": ("指示", "count", "静坐成功时获得 1 枚。集齐 3 枚才能普攻，攻击后移除 3 枚。"),
    "杏村追击记号": ("追击", "count", None),
    "岩兵巨大化": ("巨大", "stacks", None),
    "膨胀成长": ("膨胀", "stacks", None),
    "销魂成长": ("销魂", "stacks", None),
    "深渊追猎降速": ("追猎", "stacks_by_source", None),
    "恶魔链接·来源": ("吸取", "stacks", "每层吸取目标 1 攻、1 速。自身回合开始时叠加，目标离开 9×9 范围或攻、速任一降至 0 后一轮结束。"),
    "恶魔链接·受体": ("流失", "stacks", "每层失去 1 攻、1 速，最低降至 0。"),
    "精华": ("精华", "charges", "本回合普攻次数上限 +2。每次普攻消耗 1 次精华并获得破魔，回合结束时剩余次数转化为魔。"),
    "剩余攻击挡开": ("挡开", "charges", "每次挡开非破魔攻击或技能消耗 1 次。"),
    "X斩击": ("破魔", "piercing_charges", "本回合可进行 2 次弧形普攻。普攻被敌方技能连锁时获得 1 次破魔，供后续普攻消耗。"),
}


# These skills use the owner's own balance. The last spend may remove
# the status entirely. Never synthesize zeroes for marks on other units.
_PERSONAL_COUNTERS = {
    "mountain_awakening": "山神计数点",
    "tianyuan": "叹号计数点",
    "lonely_firework_reset": "孤花火计数点",
    "electronic_ogre_two": "电子计数点",
    "hope_flash": "电光计数点",
    "niyam_meditate": "尼亚姆指示物",
}


def empty_personal_counter(skill_code: str) -> dict[str, Any] | None:
    name = _PERSONAL_COUNTERS.get(skill_code)
    if not name:
        return None
    short, _, summary = _COUNTERS[name]
    row = dict(name=name, short=short, value=0, description=summary)
    if name == "尼亚姆指示物":
        row["limit"] = 3
    return row


def counter_status_display(status: StatusEffect) -> dict[str, Any] | None:
    """Return the current public value, never the source's private state or ID."""
    rule = _COUNTERS.get(status.name)
    if rule is None or getattr(status, "hidden", False):
        return None
    short, field, summary = rule
    value = 1 if field is None else getattr(status, field, None)
    if field == "stacks_by_source" and isinstance(value, dict):
        # Only the combined effect on this target is public.
        value = sum(value.values())
    if type(value) not in (float, int) or not isfinite(value) or value < 0:
        return None
    row = {"name": status.name, "short": short, "value": value,
           "description": summary or getattr(status, "public_status_description", "") or status.description}
    # Unlock requirements (e.g. 8 ice marks) are not storage limits.
    if status.name == "尼亚姆指示物":
        row["limit"] = 3
    elif status.name == "杏村追击记号":
        row["limit"] = 2
    elif status.name == "新能源计数点" and status.owner is not None:
        for trait in status.owner.traits:
            if trait.name == "新能源容量" and not getattr(trait, "hidden", False):
                cap = getattr(trait, "cap", None)
                if type(cap) is int and cap > 0:
                    row["limit"] = cap
                break
    return row
