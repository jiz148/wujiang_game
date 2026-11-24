"""Static AI scoring review hints; never constructs heroes or runs battles.

Calls/loops are source occurrences, not measured invocations or proof of a
slow path. Inherited hooks, dynamic dispatch and helper indirection still
need manual call-path review. No gameplay files are modified.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CALL_FAMILIES = {
    'control_score': 'action_opportunities',
    'r21_control_score': 'action_opportunities',
    'r21_unit_action_opportunities': 'action_opportunities',
    'r12_costly_window': 'future_skill_search',
    'r12_preparation_score': 'future_skill_search',
    'r13_recovery_value': 'future_heal_search',
    'winged_leap_score': 'multi_stage_movement',
    'r21_winged_leap_score': 'multi_stage_movement',
    'r21_winged_contact_value': 'multi_stage_movement',
    'kings_insight_score': 'reaction_search',
    'friendly_mirror_score': 'incoming_threat_search',
    'r19_incoming_position_risk': 'incoming_threat_search',
    'r21_barrier_position_value': 'incoming_threat_search',
    'r19_attack_window_value': 'future_attack_search',
    'r21_unit_attack_opportunity': 'future_attack_search',
    'reviewed_r17_position_value': 'position_value',
    'r12_effect_score': 'effect_replay',
    'r13_effect_score': 'effect_replay',
    'r15_effect_score': 'effect_replay',
    'r17_effect_score': 'effect_replay',
    'r18_effect_score': 'effect_replay',
    'r19_effect_score': 'effect_replay',
    'owned_effect_score': 'effect_replay',
    'reviewed_r17_effect_score': 'effect_replay',
    'reviewed_r18_effect_score': 'effect_replay',
    'reviewed_r19_effect_score': 'effect_replay',
    'score_skill_payload': 'nested_skill_scoring',
    'skill_payload_has_effective_enemy_impact': 'impact_gate',
    'ai_probe_rollback': 'rollback',
    'probe_rollback': 'rollback',
    'resolve_queued_action': 'action_resolution',
}
FLAGS = {'ai_candidate_plan', 'ai_effective_impact_rule', 'ai_probe_hostile_effect'}


def name_of(node: ast.AST) -> str:
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ''


class Calls(ast.NodeVisitor):
    def __init__(self):
        self.depth = 0
        self.rows = []

    def visit_Call(self, node):
        name = name_of(node.func)
        if name in CALL_FAMILIES:
            self.rows.append({'call':name, 'family':CALL_FAMILIES[name],
                              'line':node.lineno, 'loop_depth':self.depth})
        self.generic_visit(node)

    def visit_For(self, node):
        self.visit(node.iter)
        self.depth += 1
        for child in node.body:
            self.visit(child)
        self.depth -= 1
        for child in node.orelse:
            self.visit(child)

    visit_AsyncFor = visit_For

    def visit_While(self, node):
        self.depth += 1
        self.generic_visit(node)
        self.depth -= 1

    def comprehension(self, node):
        self.depth += len(node.generators)
        self.generic_visit(node)
        self.depth -= len(node.generators)

    visit_ListComp = comprehension
    visit_SetComp = comprehension
    visit_DictComp = comprehension
    visit_GeneratorExp = comprehension


def inspect(source: str, path: str) -> tuple[list[dict], list[dict]]:
    tree = ast.parse(source, filename=path)
    functions, classes = [], []

    def function(node, owner=''):
        calls = Calls()
        calls.visit(node)
        if calls.rows:
            functions.append({'path':path, 'owner':owner, 'function':node.name,
                              'line':node.lineno, 'calls':calls.rows})

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function(node)
        elif isinstance(node, ast.ClassDef):
            flags = {}
            methods = []
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    function(member, node.name)
                    methods.append(member.name)
                elif isinstance(member, ast.Assign):
                    for target in member.targets:
                        if isinstance(target, ast.Name) and target.id in FLAGS:
                            flags[target.id] = ast.unparse(member.value)
            if flags:
                classes.append({'path':path, 'class':node.name, 'line':node.lineno,
                                'declared_flags':flags, 'declared_methods':methods})
    return functions, classes


def audit(root: Path) -> dict:
    tactical = root/'src/wujiang/tactical'
    paths = sorted(set((tactical/'heroes').rglob('*.py')) |
                   set((tactical/'rooms').glob('ai*.py')))
    functions, classes, hashes = [], [], {}
    for path in paths:
        data = path.read_bytes()
        relative = path.relative_to(root).as_posix()
        hashes[relative] = hashlib.sha256(data).hexdigest()
        found, declared = inspect(data.decode('utf-8-sig'), relative)
        functions.extend(found)
        classes.extend(declared)
    # Resolve only literal, explicit impact-plan declarations. This does not
    # prove inheritance, caller reachability or repeated runtime execution.
    rules_tree = ast.parse((tactical/'heroes/ai_impact_rule.py').read_text(encoding='utf-8-sig'))
    rules = {target.id:node.value.args[0].value
             for node in rules_tree.body if isinstance(node, ast.Assign)
             and isinstance(node.value, ast.Call)
             and name_of(node.value.func) == 'PositiveEffectImpactRule'
             and node.value.args and isinstance(node.value.args[0], ast.Constant)
             for target in node.targets if isinstance(target, ast.Name)}
    priorities = {(row['path'],row['owner']):row for row in functions
                  if row['function']=='ai_priority_score'}
    pairs = []
    for cls in classes:
        rule = cls['declared_flags'].get('ai_effective_impact_rule')
        priority = priorities.get((cls['path'],cls['class']))
        if rule in rules and priority and any(call['call']==rules[rule] for call in priority['calls']):
            pairs.append({'path':cls['path'], 'class':cls['class'], 'line':cls['line'],
                          'shared_score_method':rules[rule],
                          'declared_candidate_plan':cls['declared_flags'].get('ai_candidate_plan', 'inherited/default')})
    families = Counter(call['family'] for row in functions for call in row['calls'])
    stable = all(hashlib.sha256((root/path).read_bytes()).hexdigest() == value
                 for path, value in hashes.items())
    return {'kind':'static_review_hints', 'source_files':len(paths),
            'sources_stable':stable, 'family_source_occurrences':dict(sorted(families.items())),
            'functions':functions, 'candidate_classes':classes,
            'explicit_gate_score_pairs':pairs, 'source_sha256':hashes,
            'limitations':['No runtime call counts, timings, speedup estimates or automatic defect verdicts.',
                           'Inherited hooks and dynamic dispatch require manual verification.',
                           'Changing score formulas or shortlisting may change AI decisions.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Optional JSON evidence path; gameplay files stay untouched.')
    args = parser.parse_args()
    result = audit(ROOT)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key:result[key] for key in
        ('kind','source_files','sources_stable','family_source_occurrences')}, ensure_ascii=True))
    print('Functions with review hints:', len(result['functions']))
    print('Classes with candidate/impact declarations:', len(result['candidate_classes']))
    print('Explicit gate/priority score pairs to inspect:', len(result['explicit_gate_score_pairs']))
    raise SystemExit(0 if result['sources_stable'] else 'Sources changed during audit; rerun the static scan.')


if __name__ == '__main__':
    main()
