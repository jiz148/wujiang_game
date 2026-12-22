"""One read-only placement batch using the current battle's blocking cells.

No action/score is stored. Only original pure geometry/overlap methods and
plain input fields qualify; unusual methods/descriptors keep ordinary calls.
"""
import os
from collections import OrderedDict, deque
from types import GetSetDescriptorType, MemberDescriptorType

from wujiang.tactical.direct_queries import _raw, _MISSING
from wujiang.tactical.prediction import _session, direct_scoring, note

_FIELDS = ("unit_id", "position", "alive", "banished", "footprint_offsets", "player_id",
           "mounted_on_unit_id", "is_mount", "is_summon", "mount_owner_id", "attached_to_unit_id",
           "allow_enemy_destination_overlap", "standable_terrain")
_UNIT_METHODS = ("footprint_cells_at", "allows_destination_overlap_with")
_BATTLE_METHODS = ("can_place_unit", "unit_cells_at", "in_bounds", "is_occupied", "units_at",
                   "unit_occupies", "blocks_position_for", "units_can_overlap", "units_at_cells",
                   "can_board_mount", "riders_for", "rider_for", "unit_has_board_presence")


def _plain_type(kind, fields):
    return (type(kind).__getattribute__ is type.__getattribute__
            and _raw(kind, "__getattribute__") is object.__getattribute__
            and _raw(kind, "__getattr__") is _MISSING
            and type(_raw(kind, "__dict__")) is GetSetDescriptorType
            and _raw(kind, "__bool__") is _MISSING and _raw(kind, "__len__") is _MISSING
            and all(not hasattr(_raw(kind, name), "__get__") for name in fields))


def _offsets(value):
    return (type(value) in (tuple, list) and len(value) <= 256
            and all(type(pair) is tuple and len(pair) == 2
                    and type(pair[0]) is int and type(pair[1]) is int for pair in value))


def legal_placement_batch(battle, mover, positions):
    """Return every legal input cell in order, or None for original execution."""
    return _placement_batch(battle, mover, positions, mask_only=False)


def _placement_batch(battle, mover, positions, *, mask_only):
    if not direct_scoring() or os.environ.get("WUJIANG_AI_DIRECT_PLACEMENT_BATCHES", "1") == "0":
        return None
    from wujiang.tactical.engine import core
    battle_type, unit_type, position_type, body_coordinates, bindings = core._DIRECT_PLACEMENT_QUERIES
    if (core.Battle is not battle_type or core.Unit is not unit_type or core.Position is not position_type
            or core.body_coordinates is not body_coordinates or type(battle) is not battle_type
            or any(type(kind).__getattribute__ is not type.__getattribute__ for kind in (unit_type, position_type))
            or not _plain_type(battle_type, ("units", "width", "height", "blocked_cells"))):
        return None
    for owner, name, function, code, defaults, kwdefaults, closure in bindings:
        current_kw = function.__kwdefaults__
        if (getattr(owner, name, None) is not function or function.__code__ is not code
                or function.__defaults__ is not defaults or type(current_kw) not in (dict, type(None))):
            return None
        current_kw = tuple(dict.items(current_kw)) if current_kw is not None else ()
        if (len(current_kw) != len(kwdefaults)
                or any(a is not c or b is not d for (a, b), (c, d) in zip(current_kw, kwdefaults))):
            return None
        try:
            current_closure = tuple(cell.cell_contents for cell in function.__closure__ or ())
        except ValueError:
            return None
        if len(current_closure) != len(closure) or any(a is not b for a, b in zip(current_closure, closure)):
            return None
    if (position_type.__getattribute__ is not object.__getattribute__
            or _raw(position_type, "__getattr__") is not _MISSING
            or any(type(_raw(position_type, name)) is not MemberDescriptorType for name in ("x", "y"))):
        return None
    def cell_ok(cell):
        return type(cell) is position_type and type(cell.x) is int and type(cell.y) is int
    data = vars(battle)
    units, width, height, terrain = (data.get(name) for name in ("units", "width", "height", "blocked_cells"))
    if (any(name in data for name in _BATTLE_METHODS) or type(units) is not dict
            or len(units) > 256 or type(width) is not int or type(height) is not int
            or type(terrain) is not set or not _offsets(tuple(terrain))
            or type(positions) is not list or len(positions) > 4096
            or not all(cell_ok(cell) for cell in positions)):
        return None
    if mask_only and not (width > 0 and height > 0 and width * height <= 1024):
        return None
    kinds, rows = {}, []
    session = _session.get()
    # Retain only CPython class proofs, with inherited-attribute invalidation.
    # Every current instance field is still read and checked below.
    from wujiang.platform.ai_prediction_native import load_kernel
    kernel = load_kernel()
    certificates = session.setdefault("placement_type_proofs", {})
    for unit in [mover, *units.values()]:
        kind = type(unit)
        if (type(kind).__getattribute__ is not type.__getattribute__
                or type(kind).__hash__ is not type.__hash__):
            return None
        if kind not in kinds:
            versions = certificates.get(kind)
            if versions is None or kernel is None or not kernel.type_versions_match((kind,), versions):
                if (not _plain_type(kind, _FIELDS)
                        or any(_raw(kind, name) is not getattr(unit_type, name) for name in _UNIT_METHODS)):
                    return None
                if kernel is not None and len(certificates) < 256:
                    getattr(kind, "__getattribute__")  # Assign inherited lookup tag.
                    versions = kernel.type_versions((kind,))
                    if versions is not None:
                        certificates[kind] = versions
            kinds[kind] = True
        state = vars(unit)
        if any(name in state for name in _UNIT_METHODS):
            return None
        # getattr cannot run user code after the type/descriptor checks above.
        values = {name: getattr(unit, name, None) for name in _FIELDS}
        if (type(values["unit_id"]) is not str or type(values["player_id"]) is not int
                or any(type(values[name]) is not bool for name in
                       ("alive", "banished", "is_mount", "is_summon", "allow_enemy_destination_overlap"))
                or values["standable_terrain"] is not None and type(values["standable_terrain"]) is not bool
                or any(values[name] is not None and type(values[name]) is not str
                       for name in ("mounted_on_unit_id", "mount_owner_id", "attached_to_unit_id"))
                or values["position"] is not None and not cell_ok(values["position"])
                or not _offsets(values["footprint_offsets"])):
            return None
        rows.append((unit, values))
    # All calls in the original placement query are now proven pure. Their
    # repeated overlap tests can share one current blocking-cell set.
    blocked = set(terrain)
    mover_id = rows[0][1]["unit_id"]
    if mask_only and any(row["standable_terrain"] or row["attached_to_unit_id"]
                         or row["mounted_on_unit_id"] or row["is_mount"] for _, row in rows):
        return None
    # Entry can depend on an attachment's actual board presence. Keep those
    # queries on the full geometry path rather than indexing hidden bodies.
    if rows[0][1]["is_summon"] and (any(type(key) is not str for key in units)
            or (mover_id not in units and any(row["attached_to_unit_id"] for _, row in rows[1:]))):
        return None
    for unit, row in rows[1:]:
        anchor = row["position"]
        if row["unit_id"] == mover_id or not row["alive"] or row["banished"] or anchor is None:
            continue
        if battle.blocks_position_for(unit, mover=mover):
            blocked.update((anchor.x + dx, anchor.y + dy) for dx, dy in row["footprint_offsets"])
        elif row["mounted_on_unit_id"] != mover_id and battle.can_board_mount(unit, mover):
            # Capacity and occupied seats depend on the whole translated body.
            # A cell mask cannot express them. Use the ordinary placement check.
            return None
    offsets = rows[0][1]["footprint_offsets"]
    def legal(x, y):
        return all(0 <= x + dx < width and 0 <= y + dy < height
                   and (x + dx, y + dy) not in blocked for dx, dy in offsets)
    # This is a cache of an already computed geometry query in this decision,
    # keyed by all pure inputs, never a preferred move or action plan. Overlap
    # and life/body changes have already been folded into the fresh mask.
    if mask_only or (0 < width * height <= 1024 and len(positions) >= width * height
            and all(0 <= cell.x < width and 0 <= cell.y < height for cell in positions)):
        key = width, height, tuple(offsets), frozenset(blocked)
        cache = session.setdefault("placement_masks", OrderedDict())
        mask = cache.get(key)
        if mask is None:
            mask = tuple(legal(x, y) for y in range(height) for x in range(width))
            size = 512 + 64 * (len(blocked) + len(offsets)) + 8 * len(mask)
            if size <= 2 * 1024 * 1024:
                used = session.get("placement_mask_bytes", 0)
                while cache and (len(cache) >= 128 or used + size > 2 * 1024 * 1024):
                    _, (_, removed) = cache.popitem(last=False)
                    used -= removed
                cache[key] = mask, size
                session["placement_mask_bytes"] = used + size
            note("direct_placement_mask_misses")
        else:
            mask = mask[0]
            cache.move_to_end(key)
            note("direct_placement_mask_hits")
        if mask_only:
            return mask
        result = [cell for cell in positions if mask[cell.y * width + cell.x]]
    else:
        result = [cell for cell in positions if legal(cell.x, cell.y)]
    note("direct_placement_batches")
    note("direct_placement_cells", len(positions))
    note("direct_placement_units_indexed", len(rows) - 1)
    return result


def _unchanged_hooks(objects, owner, names):
    return all(_plain_type(type(obj), ()) and all(
        name not in vars(obj) and _raw(type(obj), name) is getattr(owner, name) for name in names
    ) for obj in objects)


def unrestricted_move_destinations(battle, mover):
    """Skip the per-cell filter only if all current hooks unconditionally allow it."""
    if not direct_scoring() or os.environ.get("WUJIANG_AI_MOVE_TREES", "1") == "0":
        return False
    from wujiang.tactical.engine import core
    from wujiang.tactical.direct_queries import component_snapshot
    method, code = core._DIRECT_DESTINATION_METHOD
    if core.BattleComponent.normal_move_destination_allowed is not method or method.__code__ is not code:
        return False
    parts = component_snapshot(battle, mover)
    return parts is not None and _unchanged_hooks(parts, core.BattleComponent, ("normal_move_destination_allowed",))


def ordinary_move_tree(battle, mover, limit):
    """Distances and parents for AI queries where every legal edge costs one.

    Recheck live hooks and occupancy even on a cache hit. Movement probes can
    reposition bodies or replace components between two calls in one decision.
    """
    if (not direct_scoring() or type(limit) is not int or limit < 2
            or os.environ.get("WUJIANG_AI_MOVE_TREES", "1") == "0"):
        return None
    from wujiang.tactical.engine import core
    from wujiang.tactical.direct_queries import component_snapshot, default_movement_cost
    if type(battle) is not core.Battle or core.neighbor_coordinates is not core._DIRECT_MOVE_NEIGHBORS:
        return None
    for owner, name, method, code in core._DIRECT_MOVE_BINDINGS:
        if (getattr(owner, name, None) is not method or method.__code__ is not code
                or (owner is core.Battle and name in vars(battle))):
            return None
    # Fields, status-owned position checks, terrain and custom traversal can
    # depend on the preceding cell. A mask of legal destinations cannot model them.
    if (not _plain_type(core.Battle, ("field_effects", "special_terrain_cells"))
            or not _plain_type(type(mover), ("statuses", "has_flying"))
            or type(battle.field_effects) is not list
            or type(battle.special_terrain_cells) is not set or battle.special_terrain_cells
            or type(mover.statuses) is not list or mover.has_flying is not False
            or not _unchanged_hooks(battle.field_effects, core.BattleFieldEffect, (
                "allows_movement_step", "blocks_normal_terrain_step", "allows_unit_position",
                "suppresses_unit_traits", "normal_movement_step_cost"))
            or not _unchanged_hooks(mover.statuses, core.StatusEffect, ("allows_unit_position",))):
        return None
    mask = _placement_batch(battle, mover, [], mask_only=True)
    if mask is None or mover.position is None or not default_movement_cost(battle, mover):
        return None
    parts = component_snapshot(battle, mover)
    if parts is None or not _unchanged_hooks(parts, core.BattleComponent, ("allows_normal_terrain_traversal",)):
        return None
    width, height = battle.width, battle.height
    start = (mover.position.x, mover.position.y)
    key = width, height, start, limit, mask
    trees = _session.get().setdefault("ordinary_move_trees", OrderedDict())
    if key in trees:
        trees.move_to_end(key)
        note("ordinary_move_tree_hits")
        return trees[key]

    # Unit-cost Dijkstra uses an increasing insertion counter to break ties.
    # FIFO with the same neighbor order preserves both the first parent and
    # the order in which the scorer sees equally distant destinations.
    tree = {start: (0, None)}
    queue = deque([start])
    while queue:
        pos = queue.popleft()
        distance = tree[pos][0] + 1
        for cell in core.neighbor_coordinates(width, height, *pos):
            if cell in tree or not mask[cell[1] * width + cell[0]]:
                continue
            tree[cell] = distance, pos
            if distance < limit:
                queue.append(cell)
    if len(trees) >= 8:
        trees.popitem(last=False)
    trees[key] = tree
    note("ordinary_move_tree_builds")
    return tree
