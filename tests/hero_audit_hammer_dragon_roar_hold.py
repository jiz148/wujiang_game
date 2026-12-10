"""R203 holds a one-use Roar that would strengthen two enemies."""

from hero_audit_hammer_dragon_choices import HammerDragonChoices, create_hero


class HammerDragonRoarHold(HammerDragonChoices):
    def standard_holds_roar_when_only_enemy_dragon_allies_would_also_benefit(self):
        owner, spear, magic, bard = (
            create_hero(code, side) for code, side in
            (('excel_r203', 1), ('excel_r204', 2), ('excel_r205', 2), ('bard', 2))
        )
        dragons = (spear, magic)
        board = self.board([(owner, 5, 5), (spear, 7, 4), (magic, 7, 6), (bard, 3, 5)],
                           (owner, spear, magic, bard))
        owner.current_mana = 0
        owner.cannot_move = True
        for enemy in dragons:
            enemy.current_hp = enemy.max_health = 6
            enemy.current_mana = 0
            enemy.base_stats.defense = 7
            enemy.physical_immunity = True
        bard.current_hp, bard.current_mana, bard.base_stats.defense = 0.25, 0, 4
        code, status = 'hammer_dragon_roar', '锤星龙吼'
        roar, hand = self.skill(owner, code), self.square(owner, 3, 5)
        targets = [unit.unit_id for unit in (owner, *dragons)]
        self.assertCountEqual(board.build_queued_action(roar).target_unit_ids, targets)
        self.assertEqual(board.build_queued_action(hand).target_unit_ids, [bard.unit_id])
        self.assertFalse(board.build_queued_action(self.skill(owner, 'drsmash')).target_unit_ids)
        self.save_board(board, owner, '龙吼除本人外只强化两名敌方古龙；西边残血非古龙可用普通方阵稳杀。')

        wrong = self.restore()
        before = {key: (wrong.get_unit(key).stat('defense'), wrong.get_unit(key).stat('speed')) for key in targets}
        self.play(wrong, roar)
        for key, (defense, speed) in before.items():
            unit = wrong.get_unit(key)
            self.assertTrue(unit.has_status(status))
            self.assertEqual((unit.stat('defense'), unit.stat('speed')), (defense + 2, speed + 2))
        self.assertEqual(wrong.get_unit(bard.unit_id).current_hp, 0.25)

        def resolve(world, action, *, autonomous=False):
            source = world.get_unit(owner.unit_id)
            actions = []
            for _ in range(2):
                self.assertEqual((action.get('type'), action.get('unit_id')), ('attack', source.unit_id))
                actions.append(action)
                self.play(world, action)
                if bard.unit_id not in world.units or not autonomous:
                    break
                action = self.choose(world)
            self.assertNotIn(bard.unit_id, world.units)
            self.assertEqual(source.get_skill(code).uses_this_battle, 0)
            self.assertTrue(all(not world.get_unit(enemy.unit_id).has_status(status) for enemy in dragons))
            return dict(defeated=bard.unit_id, unbuffed_enemies=[enemy.unit_id for enemy in dragons],
                        roar_retained=True), actions

        expected, _ = resolve(board, hand)
        trial = self.restore()
        standard = self.choose(trial)
        self.evidence(manual=hand, manual_result=expected, mistaken_roar=roar,
                      enemies_really_buffed=[enemy.unit_id for enemy in dragons], standard=standard)
        actual, actions = resolve(trial, standard, autonomous=True)
        self.assertEqual(actual, expected)
        self.evidence(manual=hand, manual_result=expected, mistaken_roar=roar,
                      enemies_really_buffed=[enemy.unit_id for enemy in dragons], standard=actions, standard_result=actual)
