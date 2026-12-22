"""BP-only decisions from the public draft, base stats and completed BP matches."""

from __future__ import annotations

import secrets
from collections import Counter
from functools import lru_cache


def _value(hero, total, lineup):
    # A weak cold-start prior. Cap extreme mobility/range, including board-wide
    # abilities. These are ranking scores, never the win rates shown to players.
    stats = hero.get("stats", {})
    power = sum(min(6, stats.get(key, 0)) for key in ("attack", "defense", "speed", "attack_range", "mana"))
    prior = max(.46, min(.54, .50 + .004 * (int(hero["level"]) - 5) + .002 * (power - 16)))
    # Exact-lineup games are already part of total. Use *other* games once
    # to build the prior and give the matching observations their own weight.
    local_n, local_w = lineup.get("picks", 0), lineup.get("wins", 0)
    other_n = max(0, total.get("picks", 0) - local_n)
    other_w = max(0, total.get("wins", 0) - local_w)
    baseline = (other_w + 16 * prior) / (other_n + 16)
    return (local_w + 16 * baseline) / (local_n + 16)


def _best_roster(pool, values, levels, count, budget):
    """Best distinct remaining picks (at most five). Replan after each commit."""
    ranked = sorted(pool, key=values.get, reverse=True)
    if count == 1:
        return ranked[:1]
    # A roster can use at most count heroes of any given price. Keep the
    # best of those, then solve the small 0/1 knapsack by slots and total cost.
    seen = Counter()
    plans = [{0: (0, ())}] + [{} for _ in range(count)]
    for code in ranked:
        cost = levels[code]
        seen[cost] += 1
        if seen[cost] > count:
            continue
        for n in range(count, 0, -1):
            for spent, (value, picks) in plans[n - 1].items():
                price = spent + cost
                score = value + values[code]
                if price <= budget and (price not in plans[n] or score > plans[n][price][0]):
                    plans[n][price] = score, (*picks, code)
    return max(plans[count].values(), default=(0, ()), key=lambda plan: plan[0])[1]


def _choose_close(best, pool, values, levels, totals):
    # Preserve the level and the rest of the plan. Only explore near ties
    # with little evidence, or true ties. Never advance battle randomness.
    def cold(code):
        return totals.get(code, {}).get("picks", 0) < 4

    return secrets.choice([code for code in pool if levels[code] == levels[best]
                           and (values[code] == values[best]
                                or (cold(best) and cold(code) and abs(values[code] - values[best]) <= .005))])


def draft_choice(room, kind, seat, candidates, known, store):
    slots = room._bp_participants() if kind == "ban" else (seat,)
    lineups = {room._bp_faction(slot): room._bp_context(slot)[1:] for slot in slots}
    totals, matches = store.bp_pick_counts(lineups.values())
    levels = {code: int(hero["level"]) for code, hero in known.items()}
    tier = room.bp_format == "tier"

    @lru_cache(maxsize=None)
    def scores(faction):
        exact = matches[lineups[faction]]
        return {code: _value(hero, totals.get(code, {}), exact.get(code, {}))
                for code, hero in known.items()}

    def plan(slot, pool):
        values = scores(room._bp_faction(slot))
        count = 1 if tier else room.bp_team_size - len(room._bp_picks(slot))
        budget = room._bp_level_cap() - room._bp_total_level(slot, known=known)
        return _best_roster(pool, values, levels, count, budget)

    ours = room._bp_faction(seat)
    if kind == "pick":
        best = plan(seat, candidates)[0]
        return _choose_close(best, candidates, scores(ours), levels, totals)

    # Read the actual upcoming pick block, including consecutive picks. Later
    # tier rounds may have different levels and a different starting seat.
    order = Counter()
    for action, slot in room._bp_sequence()[len(room.bp_actions):]:
        if action == "pick":
            order[slot] += 1
            if tier and len(order) == len(slots):
                break
        elif order:
            break

    protected, threats, bannable = set(), {}, set(candidates)
    for slot, amount in order.items():
        faction = room._bp_faction(slot)
        if faction == ours and threats:
            continue  # A later ally cannot guarantee a first pick.
        legal = candidates if tier else room._bp_candidates("pick", slot, known=known)
        pool = [code for code in legal if code not in protected]
        roster = plan(slot, pool)
        if faction == ours:
            protected.update(roster[:amount])
            continue
        # Only deny a hero that this particular opponent can afford and
        # legally draft. Earlier picks break equal threats across factions.
        possible = [code for code in pool if code in bannable]
        if possible:
            values = scores(faction)
            best = next((code for code in roster if code in possible), None) or max(possible, key=values.get)
            target = _choose_close(best, possible, values, levels, totals)
            threats[target] = max(threats.get(target, 0), values[target])
    if threats:
        return max(threats, key=threats.get)
    # A compulsory ban can have only friendly targets under tight budgets.
    expendable = [code for code in candidates if code not in protected]
    return min(expendable or candidates, key=scores(ours).get)
