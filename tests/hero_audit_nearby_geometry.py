"""Independent exhaustive reference for the adjacent rectangle used by dragon breath."""
import unittest

from wujiang.tactical.engine.core import Battle, Position
from wujiang.tactical.heroes.registry import create_hero
from wujiang.tactical.heroes.mechanics.next_five_geometry import nearby_rectangle_patterns


class NearbyGeometry(unittest.TestCase):
    def all_anchors(self):
        board = Battle(width=6, height=5)
        actor = create_hero(self.audit_spec['hero'], 1)
        for x in range(board.width):
            for y in range(board.height):
                actor.position = Position(x, y)
                body = set(board.unit_cells(actor))
                if not all(board.in_bounds(p) for p in body):
                    continue
                for width, height in ((1, 1), (2, 2), (3, 2), (2, 4), (7, 6)):
                    expected = set()
                    for left in range(1 - width, board.width):
                        for top in range(1 - height, board.height):
                            cells = tuple((cx, cy) for cx in range(max(left, 0), min(left + width, board.width))
                                          for cy in range(max(top, 0), min(top + height, board.height))
                                          if Position(cx, cy) not in body)
                            if any(max(abs(cx - p.x), abs(cy - p.y)) <= 1 for cx, cy in cells for p in body):
                                expected.add(cells)
                    actual = nearby_rectangle_patterns(board, actor, width, height)
                    self.assertEqual([tuple((p.x, p.y) for p in area) for area in actual], sorted(expected))
        actor.banished = True
        self.assertEqual(nearby_rectangle_patterns(board, actor, 2, 2), [])
