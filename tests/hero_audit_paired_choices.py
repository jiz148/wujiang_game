"""Control followed by unrestricted standard AI on one retained board and one worker lease."""
import json
from pathlib import Path

from hero_audit_reactions import SavedReaction
from hero_audit_skill_choice import SavedChoice


class ActiveComparison(SavedChoice):
    def compare(self):
        self.manual()
        control = Path('control-settlement.json')
        Path('settlement.json').replace(control)
        observed = json.loads(control.read_text(encoding='utf-8'))
        self.audit_spec = self.audit_spec | {'control_effects': observed['effects']}
        self.free()


class ReactionComparison(SavedReaction):
    def compare(self):
        self.manual()
        control = Path('control-reaction.json')
        Path('reaction.json').replace(control)
        used = json.loads(control.read_text(encoding='utf-8'))['used']
        self.audit_spec = self.audit_spec | {'incoming': used['incoming'],
                                             'manual_allied_damage': used['effects']['allied_damage']}
        self.free()
