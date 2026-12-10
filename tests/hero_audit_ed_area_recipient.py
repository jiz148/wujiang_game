"""R208 attached Ed is not a recipient of real no-damage area effects."""

from hero_audit_ed_choices import EdChoices, create_hero


class EdAreaRecipient(EdChoices):
    def attached_ed_is_not_a_field_recipient_of_a_real_area_hp_rewrite(self):
        owner, host, ritualist, reserve = [create_hero(code, team) for code, team in
                                           (('excel_r208', 1), ('bard', 1), ('excel_r144', 1), ('bard', 2))]
        board = self.board([(owner, 5, 5), (host, 6, 5), (ritualist, 8, 5), (reserve, 12, 8)],
                           (owner, ritualist, host, reserve))
        owner.current_hp, owner.max_health = 1.5, 2
        host.current_hp = host.max_health = 8
        ritualist.current_mana = ritualist.max_mana()
        command = self.skill(ritualist, 'medical_ritual')
        self.play(board, self.skill(owner, 'ed_possess', target_unit_id=host.unit_id))
        self.advance(board, ritualist)
        self.assertEqual((owner.current_hp, owner.position, owner.attached_to_unit_id),
                         (1.5, host.position, host.unit_id))
        self.save_board(board, owner, '埃德已无伤附在友军身上。病医仪式7×7确实改写同格宿主的血，装备中的埃德无受体资格。')

        queued = board.build_queued_action(command)
        self.play(board, command)
        self.evidence(declared_owner=owner.unit_id in queued.target_unit_ids,
                      declared_host=host.unit_id in queued.target_unit_ids,
                      attached_hp=owner.current_hp, host_hp=host.current_hp,
                      attached_has_ritual=owner.has_status('病医仪式'), host_has_ritual=host.has_status('病医仪式'))
        self.assertEqual((host.current_hp, host.has_status('病医仪式')), (0.5, True))
        self.assertNotIn(owner.unit_id, queued.target_unit_ids)
        self.assertEqual((owner.current_hp, owner.has_status('病医仪式')), (1.5, False))
