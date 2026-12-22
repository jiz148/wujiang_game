"""Shared recipient resolution for shield-piercing nondamage controls."""

from __future__ import annotations

from wujiang.tactical.engine.core import Battle, Unit

def piercing_nondamage_recipient(battle: Battle, actor: Unit, target: Unit, *,
                                 action_name: str, code: str,
                                 cannot_evade: bool = False,
                                 ignore_magic_immunity: bool = False,
                                 defend_all_targets: bool = False,
                                 ignore_targeting_restrictions: bool = False) -> Unit | None:
    target = battle.effect_recipient(target)
    # Two-sided effects can also break allied shields or consume allied dodges.
    if target.skill_non_damage_effects_blocked():
        battle.log_public_event(f"{target.name} 未受【{action_name}】的无伤效果影响。", source=actor, target=target)
        return None
    result = battle.validate_target(actor, target, action_name=action_name, is_skill=True,
        is_hostile=defend_all_targets or target.player_id != actor.player_id, ignore_shield=True,
        cannot_evade=cannot_evade, ignore_magic_immunity=ignore_magic_immunity,
        ignore_targeting_restrictions=ignore_targeting_restrictions,
        resolve_defenses=False, record_effect_on_validation=False,
        tags={"skill", code, "control"})
    target = result.target
    if result.cancelled:
        battle.log_public_event(result.reason or f"{target.name} 未受【{action_name}】影响。", source=actor, target=target)
        return None
    if target.skill_non_damage_effects_blocked():
        battle.log_public_event(f"{target.name} 未受【{action_name}】的无伤效果影响。", source=actor, target=target)
        return None
    check_defenses = defend_all_targets or target.player_id != actor.player_id
    if check_defenses and target.total_shields() > 0:
        pierced = result.ignore_shield and not any(
            component.ignores_incoming_piercing for component in target.iter_components()
        )
        target.consume_one_shield()
        battle.record_shield_break_summary(actor, target, action_name)
        battle.emit_defense_visual_event(source=actor, target=target, action_name=action_name,
                                         defense_reason="shield_break" if pierced else "shield")
        if not pierced:
            battle.log_public_event(f"{target.name} 的护盾挡下了【{action_name}】。", source=actor, target=target)
            return None
        battle.log_public_event(f"{target.name} 的一层护盾被【{action_name}】贯穿并打碎。", source=actor, target=target)
    if check_defenses and target.dodge_charges > 0 and not result.cannot_evade:
        target.dodge_charges -= 1
        battle.emit_defense_visual_event(source=actor, target=target, action_name=action_name,
                                         defense_reason="dodge")
        battle.log_public_event(f"{target.name} 闪避了【{action_name}】。", source=actor, target=target)
        return None
    if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=action_name):
        return None
    return target


