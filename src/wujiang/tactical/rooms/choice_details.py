"""Player-only choice explanations, assembled after the room's visibility filters.

Do not evaluate another preview, query costs or create a unit here. In particular
a reaction preview can be shared with the live queue. Copy every changed branch.
"""

from __future__ import annotations

from itertools import groupby


def _text(entry):
    fragment = (entry.get("source_fragment") or "").strip()
    if fragment and fragment.lstrip("¥￥ ") != entry.get("name"):
        return fragment
    return entry.get("description") or fragment


def _remaining(skill):
    parts = []
    selection = (skill.get("preview") or {}).get("selection") or {}
    if cooldown := skill.get("cooldown_remaining"):
        parts.append(f"冷却剩 {cooldown} 个己方回合")
    if skill.get("window_remaining_uses") is not None and skill.get("window_active", True):
        parts.append(f"本周期剩 {skill['window_remaining_uses']} 次")
    if (skill.get("max_uses_per_turn") is not None and not skill.get("extra_turn_uses_available")
            and skill.get("uses_this_turn") is not None
            and not any(c.get("code") in {"free", "paid"} for c in
                        selection.get("choices") or () if isinstance(c, dict))):
        parts.append(f"本回合剩 {max(0, skill['max_uses_per_turn'] - skill['uses_this_turn'])} 次")
    if skill.get("max_uses_per_battle") is not None and skill.get("uses_this_battle") is not None:
        total = skill["max_uses_per_battle"] + (skill.get("additional_battle_uses") or 0)
        parts.append(f"本场剩 {max(0, total - skill['uses_this_battle'])} 次")
    if skill.get("duration_text"):
        parts.append(skill["duration_text"])
    return " · ".join(parts)


def _price(skill, wrapper=None, source_skill=None):
    """A copied action's empty-payload quote is current; its printed text may not be."""
    text = skill.get("mana_cost_text")
    mana = skill.get("mana_cost")
    discount = getattr(wrapper, "public_copy_discount", 0)
    if text and "魔力点" in text:
        return text  # This resource is never waived by a mana discount.
    if getattr(wrapper, "public_copy_no_mana", False):
        return "不费魔"
    if discount and text:
        describe = getattr(source_skill, "public_discounted_mana", None)
        if describe:
            return describe(discount)
        if text != "不费魔":
            return f"{text}，总魔耗再减 {discount}，最低 0 魔"
    if text:
        return text
    if skill.get("variable_mana_cost"):
        if discount:
            return f"按施放条件计算，总魔耗减 {discount}，最低 0 魔"
        return f"当前预估 {mana:g} 魔，随施放条件变化" if mana else "魔耗随施放条件变化"
    if mana is not None:
        return f"费 {mana:g} 魔" if mana else "不费魔"


def _skill(skill, source=None, *, original=None, wrapper=None, source_skill=None):
    text = _text(skill)
    if original and not skill.get("source_fragment"):
        text = _text(original) or text
    return dict(kind="skill", name=skill.get("name"), source=source, description=text,
                cost=_price(skill, wrapper, source_skill), remaining=_remaining(skill))


def _grant(skill, owner, definition=None):
    # A newly learned skill has neither the original owner's cooldown nor
    # their discounts. Actual target-dependent fees are quoted at cast time.
    fresh = dict(skill, uses_this_turn=0, uses_this_battle=0, cooldown_remaining=0,
                 additional_battle_uses=0, extra_turn_uses_available=False,
                 mana_cost=skill.get("base_mana_cost"))
    if limit := getattr(definition, "public_grant_limit", None):
        fresh["max_uses_per_battle"] = min(limit, skill.get("max_uses_per_battle") or limit)
    fresh.pop("window_remaining_uses", None)
    detail = _skill(fresh, owner["name"])
    if detail["cost"] and not fresh.get("variable_mana_cost"):
        detail["cost"] = "基础消耗 · " + detail["cost"]
    return _grant_note(detail, definition)


def _grant_note(detail, definition):
    note = getattr(definition, "public_grant_note", None)
    if note:
        detail["remaining"] = " · ".join(filter(None, (detail.get("remaining"), note)))
    return detail


def _trait(owner, index):
    # The replay index identifies a component. The printed card can have
    # non-selectable clauses, linked clauses and gaps after losing a trait.
    trait = owner["traits"][index]
    number = trait.get("trait_number") or index + 1
    label = trait.get("trait_label") or f"特性{number}"
    text = trait.get("source_text") or trait.get("source_fragment") or trait.get("description", "")
    return dict(kind="trait", name=label, trait_number=number, description=text, source=owner["name"])


def _card_order(rows, details=None):
    """Sort only adjacent trait options from one source, never replay IDs or the live queue."""
    def detail(row):
        if isinstance(row, dict):
            return row.get("choice_detail") or {}
        return details.get(row, {}) if details and isinstance(row, str) else {}

    def source(row):
        entry = detail(row)
        return entry.get("source") if entry.get("trait_number") else None

    result = []
    for name, group in groupby(rows, key=source):
        result.extend(sorted(group, key=lambda row: detail(row)["trait_number"]) if name else group)
    return result


def _unit(unit):
    if "trait_sources" in unit:
        traits = [dict(kind="trait", name=f"特性{number}", description=text, source=unit["name"])
                  for number, text in enumerate(unit["trait_sources"], 1) if text]
    else:
        traits = [_trait(unit, i) for i in range(len(unit["traits"]))]
    return dict(kind="unit", name=unit["name"], stats=dict(unit["stats"]),
                skills=[_skill(skill) for skill in unit["skills"]],
                traits=traits)


def summon_detail(template, *, name=None, stats=None, skill_text=None, trait_text=None):
    """Use the public definition, not a live summon or randomly rolled sample."""
    def rows(text):
        return [{"name": text}] if text and text != "无" else []

    if stats is None:
        stats = getattr(template, "public_base_stats", None) or template.base_stats.to_dict()
    if skill_text is None:
        skill_text = getattr(template, "public_skill_text", None) or template.raw_skill_text
    if trait_text is None:
        trait_text = getattr(template, "public_trait_text", None) or template.raw_trait_text
    return dict(kind="unit", name=name or template.hero_name, stats=dict(stats),
                skills=rows(skill_text), traits=rows(trait_text))


def _option(entry, detail):
    return {**entry, "choice_detail": detail} if detail else entry


class ChoiceDetails:
    """Join choice references to this viewer's public units only."""

    def __init__(self, state, battle):
        self.battle = battle
        self.units = {u["id"]: u for u in state["destroyed_units"]}
        self.units.update((u["id"], u) for u in state["units"])
        self.durations = {}
        self.held = {}
        active = {item["unit_id"] for item in state["active_units"]}
        for unit in state["units"]:
            for effect in unit.get("status_effects", ()):
                source = effect.get("source_unit_id")
                name = effect.get("source_skill")
                if source in active and name and effect.get("duration_text"):
                    subject = unit["name"] + " · " if source != unit["id"] else ""
                    caption = subject + effect["name"] + "，" + effect["duration_text"]
                    self.durations.setdefault((source, name), {})[caption] = None

    def held_skills(self, actor, unit):
        """Attach public loan expiry to the granted action, as well as the grantor."""
        for row in actor.get("statuses", ()):
            code = row.get("declared_skill_code")
            if code and row.get("free_uses_remaining") is not None and row.get("owner_turns_remaining"):
                self.held[actor["id"], code] = (
                    f"{row['name']}免费剩 {row['free_uses_remaining']} 次，"
                    f"至第 {row['owner_turns_remaining']} 次本人轮末")
        visible = {effect["status_id"]: effect for effect in actor.get("status_effects", ())
                   if effect.get("status_id") and effect.get("duration_text")}
        if not visible:
            return
        for status in unit.statuses:
            effect = visible.get(status.component_id)
            if not effect:
                continue
            borrowed = getattr(status, "borrowed", None)
            for skill in borrowed if isinstance(borrowed, list) else (borrowed,):
                if skill is not None and skill in unit.skills:
                    self.held[actor["id"], skill.code] = effect["name"] + "，" + effect["duration_text"]

    def skill_option(self, entry, owner, definition=None, *, grant=False):
        if not owner or not isinstance(entry, dict):
            return entry
        original = next((s for s in owner.get("skills", ()) if s["code"] == entry.get("code")), None)
        actual = entry.get("action")
        if actual:
            # Read only the class's presentation hook for an already visible
            # skill. The authoritative counters and fees belong to the copy.
            source_skill = None
            if original and actual.get("mana_cost_text") and getattr(definition, "public_copy_discount", 0):
                source = self.battle.choice_prompt_unit(owner["id"])
                if source:
                    source_skill = next((s for s in source.skills if s.code == entry["code"]), None)
            detail = _skill(actual, owner.get("name"), original=original,
                            wrapper=definition, source_skill=source_skill)
        elif not original:
            return entry
        elif grant:
            detail = _grant(original, owner, definition)
        else:
            detail = _skill(original, owner["name"])
        return _option(entry, detail)

    def target(self, entry, definition=None, *, grant=False):
        if not isinstance(entry, dict) or not entry.get("skills"):
            return entry
        owner = self.units.get(entry.get("unit_id"), {})
        return {**entry, "skills": [self.skill_option(s, owner, definition, grant=grant) for s in entry["skills"]]}

    def effect(self, entry, source, action, definition):
        if not isinstance(entry, dict) or "choice_detail" in entry:
            return entry
        code = str(entry.get("code") or "")
        unit = self.units.get(entry.get("id") or entry.get("unit_id") or code)
        if unit:
            return _option(entry, _unit(unit))
        label = entry.get("label") or entry.get("name") or ""
        if not isinstance(label, str) or ("," in code and all(v.lstrip("+-").isdigit() for v in code.split(","))):
            return entry
        if source and code.startswith("trait:"):
            for index, trait in enumerate(source["traits"]):
                # Plunder / Deceptive Space use component IDs, Contract Release
                # uses a choice index and the original internal name.
                if code in ("trait:" + trait["id"], f"trait:{index}:{trait['name']}"):
                    detail = _grant_note(_trait(source, index), definition)
                    return _option({**entry, "label": detail["name"]}, detail)
        if source:
            for skill in source["skills"]:
                if code == "skill:" + skill["id"]:
                    return _option(entry, _grant(skill, source, definition))
                if label.partition("→")[0].strip() == skill["name"]:
                    return _option(entry, _skill(skill, source["name"]))
        if not label:
            return entry
        text = entry.get("description") or entry.get("effect_text")
        if not text and (branches := getattr(definition, "public_option_effects", None)):
            text = branches.get(code)
        if not text:
            return entry  # The label itself is the effect. Do not repeat the parent skill.
        return _option(entry, dict(kind="effect", name=label, source=action.get("name"), description=text))

    def selection(self, selection, actor, action, definition):
        result = dict(selection)
        mode = selection.get("mode")
        if template := getattr(definition, "public_option_text", None):
            result["choice_template"] = template
        if selection.get("targets"):
            result["targets"] = [self.target(row, definition, grant=mode in ("unit_skill_declare", "agency_contract"))
                                 for row in selection["targets"]]
        if selection.get("skills"):
            result["skills"] = [self.skill_option(s, actor, definition, grant=mode == "ancient_fusion")
                                for s in selection["skills"]]
        for key in ("options", "choices", "candidates"):
            if key == "candidates" and selection.get("mode") != "revive_unit_cell":
                continue  # Living units already have public cards; do not repeat them for each movement.
            if isinstance(selection.get(key), list):
                result[key] = _card_order(self.effect(row, actor, action, definition) for row in selection[key])
        groups = selection.get("options_by_target")
        if isinstance(groups, dict):
            result["options_by_target"] = {
                uid: _card_order(self.effect(row, self.units.get(uid), action, definition) for row in entries)
                for uid, entries in groups.items()
            }
        return result

    def action(self, action, actor, skills):
        preview = action.get("preview") or {}
        code = action.get("code") or action.get("action_code")
        definition = skills.get(code)
        if isinstance(preview.get("selection"), dict):
            selection = preview["selection"]
            preview = {**preview, "selection": self.selection(selection, actor, action, definition)}
        if targets := preview.get("heaven_punishment_targets"):
            preview = {**preview, "heaven_punishment_targets": [self.target(row) for row in targets]}
        if preview is not action.get("preview") and preview:
            action["preview"] = preview
        name = action.get("name") or action.get("action_name")
        captions = list(self.durations.get((actor["id"], name), ()))
        if loan := self.held.get((actor["id"], code)):
            captions.append(loan)
        for key in ("public_duration", "public_remaining"):
            if text := getattr(definition, key, ""):
                captions.append(text)
        if captions:
            action["duration_text"] = "；".join(captions)
        if template := getattr(definition, "public_summon_type", None):
            overrides = getattr(definition, "public_summon_overrides", None)
            action["choice_detail"] = summon_detail(template, **(overrides(actor) if overrides else {}))

    def prompt(self, prompt, actor, components, context):
        options = [key for key in prompt.get("options", ()) if isinstance(key, str)]
        labels = (prompt.get("choice_context") or {}).get("option_labels", {})
        details = {}
        for component in components:
            if getattr(component, "choice_prompt", None) == prompt.get("action_name"):
                for key, description in getattr(component, "public_option_effects", {}).items():
                    if key in options and key in labels:
                        details[key] = dict(kind="effect", name=labels[key], source=component.name,
                                            description=description)
            references = getattr(component, "public_choice_references", None)
            if references is None:
                continue
            for key, (kind, source, value) in references(context, options).items():
                if key not in options:
                    continue
                if kind == "summon":
                    details[key] = summon_detail(value)
                    continue
                owner = self.units.get(source)
                if not owner:
                    continue
                if kind == "trait" and 0 <= value < len(owner["traits"]):
                    details[key] = _trait(owner, value)
                elif kind == "fresh_skill":
                    skill = next((s for s in owner["skills"] if s["code"] == value), None)
                    if skill:
                        details[key] = _grant(skill, owner)
        for key in options:
            if key in details:
                continue
            if key in self.units:
                details[key] = _unit(self.units[key])
            elif isinstance(labels.get(key), str):
                label = labels[key]
                skill = next((s for s in actor["skills"] if s["name"] == label.partition("→")[0].strip()), None)
                if skill:
                    details[key] = _skill(skill, actor["name"])
                elif label != key:
                    details[key] = dict(kind="effect", name=label, source=prompt.get("action_name"))
        if details:
            prompt["option_details"] = details
            if any(row.get("trait_number") for row in details.values()):
                prompt["options"] = _card_order(prompt["options"], details)


def add_choice_details(battle, state):
    if not state["active_units"]:
        return
    reader = ChoiceDetails(state, battle)
    for entry in state["active_units"]:
        actor = reader.units.get(entry["unit_id"])
        unit = battle.choice_prompt_unit(entry["unit_id"])
        if actor is None or unit is None:
            continue
        prompt = state.get("pending_damage_choice")
        if prompt and entry["unit_id"] == prompt["unit_id"]:
            context = (battle.pending_damage_choice or {}).get("choice_context") or {}
            reader.prompt(prompt, actor, (*unit.skills, *unit.traits), context)
            continue
        skills = {s.code: s for s in unit.skills}
        reader.held_skills(actor, unit)
        for group in ("actions", "reactions"):
            for action in entry[group]["actions"]:
                reader.action(action, actor, skills)
