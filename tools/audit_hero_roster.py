"""Plan from live source rows and existing assertions; run one serial, resumable batch."""
import argparse
import ast
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import time

import audit_hero_case as runner
from excel_source_freshness import source_differences

ROOT, CURRENT = runner.ROOT, runner.CURRENT
PLAN = CURRENT / 'roster.json'
HISTORY = ROOT / 'reports/full-ai-stress/20261125T054457Z/mechanism-review/wave-0001-62ed7b1f/skill-progress.csv'
CHAIN_ONLY_INSTANTS = {'crow_cut', 'mind_read', 'divine_light'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def focus_codes(method, helpers, visited=frozenset()):
    assigned = {n.targets[0].id: n.value for n in ast.walk(method) if isinstance(n, ast.Assign)
                and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)}
    def first_code(arg):
        if isinstance(arg, ast.Name):
            arg = assigned.get(arg.id)
        if isinstance(arg, ast.IfExp):
            return first_code(arg.body) | first_code(arg.orelse)
        if isinstance(arg, (ast.List, ast.Tuple)) and arg.elts:
            arg = arg.elts[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            return {arg.value}
        return set()
    codes = set()
    for call in (node for node in ast.walk(method) if isinstance(node, ast.Call)):
        if isinstance(call.func, ast.Name) and call.func.id == 'create_battle' and call.args:
            codes.update(first_code(call.args[0]))
        if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name) and call.func.value.id == 'self':
            name = call.func.attr
            if name in helpers and name not in visited:
                codes.update(focus_codes(helpers[name], helpers, visited | {name}))
    return codes


def existing_scenarios(heroes):
    """Index focused offline battles. A test ID is a lead until its clauses are reviewed."""
    found = defaultdict(list)
    tests = ROOT / 'tests'
    hero_names = sorted(heroes, key=len, reverse=True)
    for path in sorted({tests / 'test_behavior.py', tests / 'test_battle.py', *tests.glob('test_r[0-9]*.py')}):
        source = path.read_text(encoding='utf-8')
        lines = source.splitlines()
        tree = ast.parse(source)
        module_row = re.fullmatch(r'test_r(\d{3})_[a-z_]+', path.stem)
        for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
            helpers = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef) and not n.name.startswith('test_')}
            for method in cls.body:
                if not isinstance(method, ast.FunctionDef) or not method.name.startswith('test_'):
                    continue
                body = '\n'.join(lines[method.lineno - 1:method.end_lineno])
                if not any(x in body for x in ('perform_action(', 'resolve_damage(', '.move_unit(', '.end_turn(',
                                               'self.cast(', '.execute(', '.start_current_turn(')):
                    continue
                if any(x in body for x in ('subprocess', 'Room(', 'TemporaryDirectory', 'open(', 'server.', 'rooms.create')):
                    continue
                calls = [n for n in ast.walk(method) if isinstance(n, ast.Call)]
                assertions = sorted((n.lineno, ast.unparse(n)[:500]) for n in calls
                                    if isinstance(n.func, ast.Attribute) and n.func.attr.startswith('assert'))
                if not assertions:
                    continue
                codes = focus_codes(method, helpers)
                if module_row:
                    codes = {'excel_r' + module_row[1]}
                else:
                    # The tested hero can be defending. A case named for it
                    # with its literal registration in the board takes priority.
                    named = method.name.removeprefix('test_').removeprefix('scenario_')
                    literals = {node.value for node in ast.walk(method) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
                    named_actor = next((code for code in hero_names if named.startswith(code + '_') and code in literals), None)
                    if named_actor:
                        codes = {named_actor}
                if len(codes) != 1 or not codes <= heroes:
                    continue
                hero = codes.pop()
                test = f'{path.stem}.{cls.name}.{method.name}'
                found[hero].append(dict(test=test, line=method.lineno, file=path.relative_to(ROOT).as_posix(),
                                        assertions=assertions, ai_choice=any(k in body for k in (
                                            'choose_turn_', 'choose_chain_reaction(', 'build_skill_candidates(', 'score_skill_payload(')),
                                        keywords=sorted({n.value for n in ast.walk(method)
                                                         if isinstance(n, ast.Constant) and isinstance(n.value, str)
                                                         and re.fullmatch(r'[a-z][a-z_0-9]+', n.value)})))
    return found


def prepare(catalog):
    import openpyxl
    from wujiang.tactical.heroes.excel_roster_data import EXCEL_HERO_SPECS
    from new_hero_context import PENDING_WORKBOOKS, saved_answers

    designs = {r['code']: r for r in read(ROOT / 'docs/武将设计思想.json')['heroes']}
    cases = read(runner.CASES)
    older_review = {h['code']: h.get('items', []) for h in read(ROOT / 'docs/武将符合性审查.json')['heroes']}
    decisions_book = openpyxl.load_workbook(ROOT / 'docs/hero-audit-decisions.xlsx', read_only=True, data_only=True)
    decisions = []
    try:
        for sheet in decisions_book.worksheets:
            for item in sheet.iter_rows(min_row=2, max_col=10, values_only=True):
                if item[0]:
                    decisions.append(dict(id=item[0], subject=item[1], answer=item[2], source=item[3], evidence=item[4],
                                          status=item[8], change=item[9], sheet=sheet.title))
    finally:
        decisions_book.close()
    specs = {r['code']: r for r in EXCEL_HERO_SPECS}
    workbook = openpyxl.load_workbook(ROOT / 'data/武将yoo.xlsx', read_only=True, data_only=True)
    try:
        rows = list(workbook['最新武将'].values)
    finally:
        workbook.close()
    source_rows = {r[4]: i for i, r in enumerate(rows, 1) if len(r) > 4 and r[4]}
    row_keys = {f'excel_r{n:03d}' for n in source_rows.values()}
    previous_answers = defaultdict(dict)
    for key, answers in saved_answers(row_keys).items():
        for identifier, question, options, answer in answers:
            if answer.strip():
                previous_answers[key][identifier] = dict(id=identifier, question=question, options=options,
                                                        answer=answer, source='武将实现问题清单.xlsx · 问卷')
    books = [ROOT / 'docs' / name for name in PENDING_WORKBOOKS]
    books.extend(sorted((ROOT / 'outputs').glob('*/新武将全部待答问题_请在此回答_*.xlsx'),
                        key=lambda path: path.stat().st_mtime))
    for path in books:
        if not path.is_file() or path.name.startswith('~$'):
            continue
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet in wb:
                for i, cells in enumerate(sheet.iter_rows(max_col=6, values_only=True), 1):
                    identifier, _, excerpt, question, options, answer = cells
                    if answer in (None, '') or not isinstance(identifier, str) or not re.fullmatch(r'R\d{3}(?:[/、／]R\d{3})*-\d+', identifier):
                        continue
                    for key in re.findall(r'R(\d{3})', identifier):
                        previous_answers['excel_r' + key][identifier] = dict(
                            id=identifier, question=question, options=options, answer=str(answer), excerpt=excerpt,
                            source=f'{path.relative_to(ROOT)} · {sheet.title}!F{i}')
        finally:
            wb.close()
    old = defaultdict(list)
    if HISTORY.is_file():
        with HISTORY.open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                old[row['hero']].append({k: row[k] for k in ('skill', 'skill_name', 'declared', 'last_classified_job')})
    linked = existing_scenarios(set(catalog['heroes']))
    roster = {}
    for code in catalog['heroes']:
        design = designs.get(code, {})
        number = specs.get(code, {}).get('source_row') or source_rows.get(design.get('name'))
        row = rows[number - 1] if number else (None,) * 12
        named = dict(cases.get(code, {}))
        known = {case['test'] for case in named.values()}
        for method in linked[code]:
            if method['test'] in known:
                continue
            case_id = 'existing-' + method['test']
            named[case_id] = dict(test=method['test'], source=f'最新武将!K{number}:L{number}；逐条对应待复核',
                                  expected='复跑既有定向实战，仅核对下列具体断言。', mapping_pending=True,
                                  assertions=method['assertions'], keywords=method['keywords'],
                                  ai_choice=method['ai_choice'])
        roster[code] = dict(name=row[4] or design.get('name'), source_row=number, skills_text=row[10], traits_text=row[11],
                            fragments=specs.get(code, {}).get('skill_fragments', []),
                            prior_answers=list(previous_answers[f'excel_r{number:03d}'].values()),
                            source_differences=source_differences(specs[code], row) if code in specs else [],
                            design={k: design.get(k) for k in ('player_fantasy', 'skill_synergy', 'ai_policy', 'ai_priorities',
                                    'counterplay', 'key_rules', 'inferred_rulings', 'questionnaire_items', 'audit_expectations',
                                    'weaknesses', 'operation_sequence', 'design_intent', 'interaction_boundaries',
                                    'unresolved_ambiguities', 'current_audit_findings')},
                            decisions=[d for d in decisions if (number and f'R{number:03d}' in d['id']) or any(
                                part.strip() == row[4] for part in re.split('[；;／]', str(d['subject'])))],
                            earlier_review=older_review.get(code, []),
                            cases=named, historical_skills=old[code])
    hidden = {code: dict(scope='战略模式内部注册项，可单测构造、技能与战斗结算') for code in catalog['hidden']}
    plan = dict(heroes=roster, excel_registered=sum(code in specs for code in roster), hidden=hidden,
                decisions=decisions,
                historical_index=str(HISTORY.relative_to(ROOT)), source_workbook_sha256=runner.file_digest(ROOT / 'data/武将yoo.xlsx'))
    runner.atomic_json(PLAN, plan)
    return plan


def task(kind, hero=None, skill=None, scenario='mixed-contact', **details):
    return dict(kind=kind, hero=hero, skill=skill, scenario=scenario, units=30, seed=17,
                samples=1, clean_sample_only=True) | details


def directed_choices(code, hero, results):
    for first_spec, directory, observation in results.get('skill_measurements', []):
        best = observation.get('best_candidate') or {}
        definition = observation.get('skill_definition') or {}
        if not best:
            continue
        ability, name = first_spec['skill'], definition['name']
        if ability == 'electronic_repair' and 'repair-free' in results:
            continue
        fragment = next((f['fragment'] for f in hero.get('fragments', []) if f['name'] == name), '')
        if first_spec['scenario'] == 'mixed-reaction':
            source = f"最新武将!K{hero['source_row']} {fragment or name}，连锁响应的一般规则"
            common = dict(board_sha256=observation['input_sha256'], board_file=str(directory / 'input.pkl.gz'),
                          payload=best['payload'], source=source)
            key = 'react-' + ability
            if key not in results['earlier_cases']:
                yield task('rule_case', code, ability, 'mixed-reaction', case_id='compare-react-' + ability,
                           **common, ai_choice=True, test='hero_audit_paired_choices.ReactionComparison.compare',
                           expected='先在同一声明中比较跳过与手动响应的友方损血，再恢复局面由标准AI自由响应，核对是否达到手动防伤收益。')
                continue
            yield task('rule_case', code, ability, 'mixed-reaction', case_id=key, **common,
                       test='hero_audit_reactions.SavedReaction.manual',
                       expected='相同声明分别跳过和手动响应，比较正式结算后的友方损血。')
            if key in results:
                control = read(results[key] / 'reaction.json')['used']
                yield task('rule_case', code, ability, 'mixed-reaction', case_id='react-choice-' + ability,
                           **common, ai_choice=True, incoming=control['incoming'],
                           manual_allied_damage=control['effects']['allied_damage'], test='hero_audit_reactions.SavedReaction.free',
                           expected='同一响应窗口允许标准AI自由选择或跳过，验证其实际防伤收益达到手动对照。')
            continue
        if best.get('score', 0) <= 0 or definition.get('timing') not in ('active', 'instant'):
            continue
        if name in ('回血', '治疗'):
            criterion, expected = 'allied_healing', '友军实际恢复生命'
        elif ability == 'chess_synergy_pierce' or name in ('机枪', '导弹', '流星', '龙息', '远程龙息', '穿刺', '远程穿刺', '撕裂', '大火葬'):
            criterion, expected = 'enemy_damage', '敌方实际损失生命'
        elif re.search(r'(?:召唤|制造).{0,12}(?:个|只|分身)', fragment):
            criterion, expected = 'summons', '施术者实际新增存活召唤物'
        elif re.search(r'(?:对方|敌方|给予|造成).{0,16}(?:伤害|点伤)', fragment):
            criterion, expected = 'enemy_damage', '敌方实际损失生命'
        else:
            continue
        source = ('自走棋羁绊源表 · 剑士一级授予穿刺' if ability == 'chess_synergy_pierce' else
                  f"最新武将!K{hero['source_row']} {fragment or name}；同名通用技能与武将说明")
        common = dict(criterion=criterion, board_sha256=observation['input_sha256'], source=source,
                      board_file=str(directory / 'input.pkl.gz'), payload=best['payload'])
        key = 'settle-' + ability
        if key not in results['earlier_cases']:
            yield task('rule_case', code, ability, first_spec['scenario'], case_id='compare-choice-' + ability,
                       **common, ai_choice=True, test='hero_audit_paired_choices.ActiveComparison.compare',
                       expected=f'先手动验证{expected}，再恢复同一输入让标准AI自由选招，核对收益、击倒数及友军损血。')
            continue
        yield task('rule_case', code, ability, first_spec['scenario'], case_id=key, **common,
                   test='hero_audit_skill_choice.SavedChoice.manual',
                   expected=f'从该技能测时的同一输入手动施放，检查{expected}，并观察友军损血。')
        if key in results:
            control = read(results[key] / 'settlement.json')['effects']
            yield task('rule_case', code, ability, first_spec['scenario'], case_id='choice-' + ability,
                       **common, ai_choice=True, control_effects=control, test='hero_audit_skill_choice.SavedChoice.free',
                       expected=f'标准 AI 独立选择第一手。记录能否达到手动对照的{expected}与击倒数，且无友军损血；其他打法保留待复核。')


def form_cases(code, hero, skill, results):
    if skill['code'] == 'electronic_repair':
        return  # Re-entry preserves the destroyed unit. It does not grant a new form.
    measured = next(((directory, obs) for req, directory, obs in results.get('skill_measurements', [])
                     if req['skill'] == skill['code'] and not req.get('conditional_parent')), None)
    if not measured or skill['timing'] not in ('active', 'instant'):
        return
    directory, obs = measured
    best = obs.get('best_candidate') or {}
    fragment = next((f['fragment'] for f in hero['fragments'] if f['name'] == skill['name']), '')
    name = skill['name']
    if re.search('变身|形态转换|形态切换|觉醒|切换形态', name + fragment):
        observe = 'form'
    elif re.search('召唤|分身', name) or re.search('(?:召唤|制造).{0,12}(?:个|只|分身)', fragment):
        observe = 'summon'
    else:
        return
    if not best:
        return
    case_id = 'form-' + skill['code']
    yield task('rule_case', code, skill['code'], 'mixed-open', case_id=case_id, observe=observe,
               source=f"最新武将!K{hero['source_row']} {fragment or name}", expected='正式施放后核对新增单位及其归属，或前后技能清单和可用性。',
               board_file=str(directory / 'input.pkl.gz'), board_sha256=obs['input_sha256'], payload=best['payload'],
               test='hero_audit_forms.FormChange.activate')
    if case_id in results:
        folder = results[case_id]
        form = read(folder / 'form.json')
        for gained in form['gained']:
            yield task('skill', code, gained, 'mixed-open', conditional_parent=case_id,
                       input_file=str(folder / 'form.pkl.gz'), original_input_sha256=form['input_sha256'])


def cases_for(code, hero, inventory, results):
    named = [(case_id, rule) for case_id, rule in hero['cases'].items()]
    def rule_task(pair):
        case_id, rule = pair
        return task('rule_case', code, **rule, case_id=case_id)
    # Spend first on reviewed expectations, and one existing rule witness if available.
    yield task('inventory', code)
    reviewed = [pair for pair in named if not pair[1].get('mapping_pending')]
    legacy = [pair for pair in named if pair[1].get('mapping_pending')]
    yield from map(rule_task, reviewed)
    if any(s['code'] == 'protection' and s['class'].endswith('.PassiveProtectionSkill')
           for s in inventory.get('skills', [])):
        yield task('rule_case', code, 'protection', case_id='common-protection', timeout=8,
                   source=f"最新武将!K{hero['source_row']}，通用技能和特性说明 · 保护",
                   test='hero_audit_protection.Protection.successive',
                   expected='首次敌方穿刺同时命中本人和友军，仅本人获两盾；连锁后余一盾，交班后清零。另一敌方将接班再攻击时可再次付一魔响应。')
    prepared_boards = {}
    for key, ability in (('repair-board', 'electronic_repair'), ('ion-incoming', 'ion_shield'),
                         ('common-protection', 'protection')):
        if key in results:
            folder = results[key]
            data = read(folder / 'opportunity.json')
            prepared_boards[ability] = dict(input_file=str(folder / 'opportunity.pkl.gz'),
                                            original_input_sha256=data['input_sha256'])
            if key == 'common-protection':
                for option in data.get('offered', []):
                    if any(s['code'] == option and (s['timing'] not in ('active', 'instant') or option in CHAIN_ONLY_INSTANTS)
                           for s in inventory['skills']):
                        prepared_boards.setdefault(option, prepared_boards[ability])
    if 'xilai-points' in results:
        folder = results['xilai-points']
        board = read(folder / 'opportunity.json')
        for ability in ('great_strength', 'anger', 'twin_chamber_dragon'):
            prepared_boards[ability] = dict(input_file=str(folder / 'opportunity.pkl.gz'),
                                            original_input_sha256=board['input_sha256'])
    if 'electronic_repair' in prepared_boards:
        board = prepared_boards['electronic_repair']
        yield task('rule_case', code, 'electronic_repair', case_id='repair-free', ai_choice=True,
                   test='hero_audit_repair_factory.Factory.free_repair', board_file=board['input_file'],
                   board_sha256=board['original_input_sha256'], source=hero['cases']['repair-board']['source'],
                   expected='同一初始局面由标准AI自由选择，在本回合修复己方机甲并保持归属，对方机甲仍不在场。')
    charge = results.get('charged-board')
    if charge and (charge / 'charged.json').is_file():
        yield task('skill', code, 'star_cosmic_dragon', 'mixed-open', input_file=str(charge / 'charged.pkl.gz'),
                   original_input_sha256=read(charge / 'charged.json')['input_sha256'])
    # Literal skill codes bind an established test to an actual ability of this hero.
    # A duel's first combatant alone doesn't establish ownership of its assertions.
    skills = {s['code'] for s in inventory.get('skills', [])}
    legacy = [pair for pair in legacy if skills.intersection(pair[1]['keywords']) or
              re.match(r'test_r\d', pair[1]['test']) or code in pair[1]['test'].split('.')[-1]]
    yield from map(rule_task, legacy[:1])
    for trait in inventory.get('traits', []):
        if code == 'excel_r036' and 'sanctuary-recovery' in hero['cases']:
            # The same handoff has two independent HP and MP sources.
            # The reviewed three-arm case above isolates both contributions.
            continue
        if trait['name'] in ('自然回魔', '自然回血', '自然回复', '原地回魔', '原地回血', '原地回复'):
            ability = trait['class'].rsplit('.', 1)[-1]
            yield task('rule_case', code, ability, 'turn-recovery', case_id='turn-' + ability,
                       trait_name=trait['name'], trigger_timing=True, timeout=8,
                       test='hero_audit_turn_traits.Recovery.turn',
                       source=f"最新武将!L{hero['source_row']}；《通用技能和特性说明》{trait['name']}",
                       expected=f"布置30名单位和未满资源，正式交班后按{trait['name']}回复血四分之一或魔一点。")
    def opportunity(case_id, method, expected, **details):
        return task('rule_case', code, case_id=case_id, test='hero_audit_opportunities.DirectedBattle.' + method,
                    source=f"最新武将!K{hero['source_row']}:L{hero['source_row']}及通用规则", expected=expected, **details)
    if 'meteor-free-choice' not in hero['cases'] and 'electronic_repair' not in prepared_boards:
        yield opportunity('finish-control', 'finish_control', '相邻无盾敌方仅余四分之一血，普通攻击正式结算后击倒。')
        if 'finish-control' in results:
            yield opportunity('finish-free', 'finish_free', '复用相同初始局面。允许任何合法招法，在本轮六个动作内击倒唯一敌将。', ai_choice=True)
    if 'first-free' not in hero['cases'] and any(s['code'] == 'shensu' and s['class'].endswith('.ShensuSkill') for s in inventory.get('skills', [])):
        yield opportunity('haste', 'haste', '通用神速费1魔，位置不变，普通移动距离加3；当轮不可再用，实走后加速消失。', skill='shensu')
    yield task('full', code, scenario='mixed-open', **prepared_boards.get('electronic_repair', {}))
    common_cases = {
        ('飞跃', 'DashMoveSkill'): ('leap', '同一直线上两格声明被拒且不收费，三格正式执行并支付一魔。'),
        ('变硬', 'HardenSkill'): ('harden', '施放后守加一并支付一魔，立即再次施放应失败且守与魔均不再变化。'),
        ('穿刺', 'PierceSkill'): ('pierce', '两个独立无盾敌人占据相邻直线两格，穿刺实付一点五魔，两者都损血。'),
    }
    resource_cases = {
        ('drain_mana', 'DrainManaSkill'): ('drain', '吸魔命中后敌人少一魔、本人多一魔，血量保持，同回合再用被拒。'),
        ('recover_mana', 'RecoverManaSkill'): ('recover', '连续给友军和敌军回魔，分别增加一魔和达到上限的半魔，施术者实付两魔。'),
        ('machine_gun', 'MachineGunSkill'): ('machine_gun', '合法三格射线上敌我双方都实际损血，施术者不扣魔且同回合不能重复。'),
    }
    for skill in inventory.get('skills', []):
        resource = resource_cases.get((skill['code'], skill['class'].rsplit('.', 1)[-1]))
        if resource:
            method, expected = resource
            yield task('rule_case', code, skill['code'], case_id='common-' + method,
                       source=f"最新武将!K{hero['source_row']} · {skill['name']}及适用通用技能说明",
                       test='hero_audit_common_resources.CommonResources.' + method, expected=expected)
        if skill['class'].rsplit('.', 1)[-1] in ('DragonBreathSkill', 'RemoteDragonBreathSkill'):
            yield task('rule_case', code, skill['code'], case_id='common-breath',
                       source=f"最新武将!K{hero['source_row']} {skill['name']}；通用规则，第245行",
                       expected='声明包含留在区内及随后离开的两个受体。连锁结算后，留在区内者实际损血，离开者和新入区者仍满血。',
                       test='test_dragon_breath_declaration.DragonBreathDeclarationTests.test_near_and_remote_breath_only_hit_declared_units_still_in_area')
        case = common_cases.get((skill['name'], skill['class'].rsplit('.', 1)[-1]))
        if skill['code'] == 'harden' and 'first-free' in hero['cases']:
            continue
        if code == 'li' and skill['name'] == '飞跃':
            continue  # The recorded hero-specific rule allows one to three cells.
        if case and not re.search(r'(?:免费|费用|不费魔|不用魔).{0,6}' + skill['name'], hero['traits_text'] or ''):
            method, expectation = case
            yield task('rule_case', code, skill['code'], case_id='common-' + method,
                       source=f"最新武将!K{hero['source_row']}；《通用技能和特性说明》{skill['name']}",
                       test='hero_audit_common_active.CommonActive.' + method, expected=expectation)
    for skill in inventory.get('skills', []):
        reaction = skill['timing'] not in ('active', 'instant') or skill['code'] in CHAIN_ONLY_INSTANTS
        scenario = 'mixed-reaction' if reaction else 'mixed-open'
        if skill['code'] in ('heal', 'baptism'):
            scenario = 'mixed-wounded-history'
        # A normal pressure board depends on the hero, seed and scenario alone.
        # Once constructed under the cap, share that exact checked input between
        # different skills. Preserve the request of any previously attempted item.
        original = results['requests'].get((skill['code'], scenario))
        board = results.get('boards', {}).get(scenario, {})
        if reaction and skill['code'] not in prepared_boards:
            if not results.get('tried_incoming'):
                results['tried_incoming'] = True
                yield task('rule_case', code, scenario='mixed-reaction', case_id='incoming-control', timeout=8,
                           source=f"最新武将!K{hero['source_row']}；通用被动在对方声明动作时响应",
                           expected='为武将构造三十单位真实来袭，推进到本人响应时刻并记录实际可选技能。',
                           test='hero_audit_reaction_board.IncomingAttack.prepare')
            if 'incoming-control' in results:
                folder = results['incoming-control']
                incoming = read(folder / 'incoming.json')
                if skill['code'] in incoming['offered']:
                    prepared_boards[skill['code']] = dict(opportunity='declared-adjacent-attack',
                        input_file=str(folder / 'incoming.pkl.gz'), original_input_sha256=incoming['input_sha256'])
            if skill['code'] not in prepared_boards and skill['code'] in CHAIN_ONLY_INSTANTS:
                if not results.get('tried_incoming_skill'):
                    results['tried_incoming_skill'] = True
                    yield task('rule_case', code, scenario='mixed-reaction', case_id='incoming-skill-control',
                               timeout=8, incoming_skill='pierce',
                               source=f"最新武将!K{hero['source_row']}；对其他单位技能的真实连锁机会",
                               expected='以真实穿刺代替普攻，推进到本人可选反应，保存棋局和可选动作。',
                               test='hero_audit_reaction_board.IncomingAttack.prepare')
                if 'incoming-skill-control' in results:
                    folder = results['incoming-skill-control']
                    incoming = read(folder / 'incoming.json')
                    if skill['code'] in incoming['offered']:
                        prepared_boards[skill['code']] = dict(opportunity='declared-adjacent-skill',
                            input_file=str(folder / 'incoming.pkl.gz'), original_input_sha256=incoming['input_sha256'])
        checked = prepared_boards.get(skill['code'])
        if checked:
            # Earlier versions first probed a board without a response window. Reuse
            # its positive result if available, or take the now verified opportunity.
            prior = results.get('status_by_input', {}).get((skill['code'], scenario))
            if original and prior in ('ok', 'timeout', 'error', 'mismatch'):
                yield original
            else:
                yield task('skill', code, skill['code'], scenario, **checked)
        else:
            yield original or task('skill', code, skill['code'], scenario, **(checked or board))
        yield from form_cases(code, hero, skill, results)
    yield from directed_choices(code, hero, results)
    if any(row['skill'] == 'chess_synergy_pierce' for row in hero['historical_skills']):
        ability = 'chess_synergy_pierce'
        yield task('rule_case', code, ability, case_id='sword-synergy',
                   source='自走棋羁绊源表 · 剑士一级；历史测时曾向本将授予穿刺',
                   test='hero_audit_sword_synergy.Swords.granted_pierce',
                   expected='用实际剑士棋子计算二人与三人的门槛，正式施加己方场地后验证敌我技能、双格命中、不费魔及每回合一次。')
        if 'sword-synergy' in results:
            directory = results['sword-synergy']
            before = len(results.get('skill_measurements', []))
            yield task('skill', code, ability, 'mixed-open', conditional_parent='sword-synergy',
                       input_file=str(directory / 'opportunity.pkl.gz'),
                       original_input_sha256=read(directory / 'opportunity.json')['input_sha256'])
            yield from directed_choices(code, hero, results | {'skill_measurements':results.get('skill_measurements', [])[before:]})
    for original, relative, phase in results.get('timeouts', []):
        if phase not in ('measure', 'fixture.add_unit', 'fixture.constructor'):
            continue
        reduced = {k: v for k, v in original.items() if k not in ('input_file', 'original_input_sha256', 'original_witness')}
        yield reduced | dict(retry_of=relative, units=12, samples=1, diagnostic=True,
                             diagnostic_reason=f'原30单位停于{phase}，固定武将、种子及场景缩至12单位以区分单位规模开销。')
    yield from map(rule_task, legacy[1:])
    for first_spec, directory, first in results.get('slow_measurements', []):
        for number in (2, 3):
            yield first_spec | dict(samples=1, sample_number=number, input_file=str(directory / 'input.pkl.gz'),
                                    original_input_sha256=first['input_sha256'], original_witness=first['witness'])
            if results.get('sample_status') != 'ok':
                break


def batch(plan, context, deadline, selected, resume=None, defer_failures=False):
    # On each batch recheck the output root and the offline-only worker configuration.
    if CURRENT.resolve().parent != (ROOT / 'reports/hero-rule-audit').resolve():
        raise ValueError('Audit output no longer isolated')
    heroes = plan['heroes']
    from hero_audit_report import recheck_accepted
    mappings = read(ROOT / 'docs/hero-audit-assertions.json')
    order = [selected] if selected else sorted(heroes, key=lambda code: (code != 'excel_r114', heroes[code]['source_row'] or 999))
    if not selected and resume in order:
        order = order[order.index(resume):]
    dispatched = Counter()
    reviews = []
    cursor = None
    for code in order:
        if code not in heroes:
            raise ValueError('Unknown public hero: ' + code)
        cursor = code
        if time.monotonic() >= deadline:
            return dict(stop='batch_end', cursor=code, dispatched=dispatched)
        _, state = runner.state_for(CURRENT, code)
        if state['used_seconds'] >= runner.hero_budget_seconds(state):
            continue
        reviewed = mappings.get(code, {}).get('_scope', {}).get('reviewed_complete')
        eligible_to_finish = reviewed and not any(not issue.get('answer') for issue in heroes[code].get('decisions', []))
        if eligible_to_finish and state['attempts'] and recheck_accepted(code, heroes[code], state, context, mappings):
            continue
        used_retries = {directory for a in state['attempts'] if a.get('retry_of')
                        for directory in (a['directory'], a['retry_of'])}
        inventory, results = {}, {'requests': {}, 'earlier_cases': {a.get('case') for a in state['attempts']}}
        for attempt in state['attempts']:
            if attempt['kind'] != 'skill':
                continue
            if attempt['identity'] not in {runner.fingerprint([attempt['key'], v, None])
                                           for v in [context['validity'], *context.get('compatible', [])]}:
                continue
            old = read(CURRENT / attempt['directory'] / 'request.json')
            if old.get('samples') == 1 and not old.get('sample_number') and not old.get('case_id') and not old.get('diagnostic') and not old.get('conditional_parent'):
                if old.get('input_file') and Path(old['input_file']).name != 'input.pkl.gz':
                    continue
                old.pop('timeout', None)
                results['requests'].setdefault((old['skill'], old['scenario']), old)
                results.setdefault('status_by_input', {}).setdefault((old['skill'], old['scenario']), attempt['status'])
        for spec in cases_for(code, heroes[code], inventory, results):
            result = runner.dispatch(CURRENT, spec, context, deadline, retry_reason=spec.get('diagnostic_reason'))
            status = result['status']
            if spec.get('sample_number'):
                results['sample_status'] = result.get('previous', status)
            if status == 'budget_exhausted':
                break
            if status == 'batch_end':
                return dict(stop=status, cursor=cursor, dispatched=dispatched)
            if status != 'skipped' and status != 'retry_held':
                dispatched[status] += 1
                print(code, spec.get('case_id') or spec.get('skill') or spec['kind'], status, flush=True)
            if status in runner.STOP_BATCH:
                return dict(stop=status, cursor=cursor, dispatched=dispatched)
            if status in ('mismatch', 'error'):
                if defer_failures and not selected:
                    # Preserve the remaining hero allowance for a fix or an
                    # informed counterexample. Other heroes can still run.
                    item = dict(hero=code, case=spec.get('case_id') or spec.get('skill') or spec['kind'],
                                status=status, evidence=result['directory'])
                    runner.atomic_json(CURRENT / 'review' / (result['directory'].split('/')[-1] + '.json'), item)
                    reviews.append(item)
                    break
                return dict(stop='review_failure', cursor=cursor, evidence=result['directory'], dispatched=dispatched)
            if spec['kind'] in ('skill', 'full') and spec['samples'] == 1 and not spec.get('sample_number') and not spec.get('diagnostic') and status in ('timeout', 'retry_held'):
                relative = result['directory']
                receipt = CURRENT / relative / 'audit.json'
                if receipt.is_file() and relative not in used_retries:
                    recorded = read(receipt)['result']
                    if recorded['status'] == 'timeout':
                        results.setdefault('timeouts', []).append((spec, relative, recorded.get('phase', {}).get('phase')))
            if spec.get('case_id') and result.get('previous', status) == 'ok':
                results[spec['case_id']] = CURRENT / result['directory']
            if spec['kind'] == 'skill' and spec['scenario'] == 'mixed-reaction' and not spec.get('opportunity') and result.get('previous', status) == 'blocked':
                receipt = read(CURRENT / result['directory'] / 'audit.json')
                results.setdefault('blocked_reactions', {})[spec['skill']] = receipt['result']['observed'].get('reason') or ''
            if spec['kind'] in ('skill', 'full') and spec['samples'] == 1 and not spec.get('input_file') and result.get('directory'):
                directory = CURRENT / result['directory']
                if result.get('previous', status) in ('ok', 'blocked', 'timeout'):
                    receipt = read(directory / 'audit.json')
                    # Only reuse a timed-out board when snapshot capture completed.
                    if ((directory / 'input.pkl.gz').is_file() and (directory / 'fixture.json').is_file()
                            and runner.artifacts_intact(directory, receipt.get('artifacts', {}))):
                        digest = read(directory / 'fixture.json')['input_sha256']
                        results.setdefault('boards', {}).setdefault(spec['scenario'], dict(
                            input_file=str(directory / 'input.pkl.gz'), original_input_sha256=digest))
            if spec['kind'] in ('skill', 'full') and spec['samples'] == 1 and not spec.get('sample_number') and not spec.get('diagnostic') and result.get('previous', status) == 'ok':
                directory = CURRENT / result['directory']
                receipt = read(directory / 'audit.json')
                first = receipt['result']['observed']
                if spec['kind'] == 'skill':
                    results.setdefault('skill_measurements', []).append((spec, directory, first))
                if first['first_ms'] > 200 and receipt.get('runtime_sha256') == context['validity']:
                    results.setdefault('slow_measurements', []).append((spec, directory, first))
            if spec['kind'] == 'inventory' and result.get('previous', status) == 'ok':
                inventory.update(read(CURRENT / result['directory'] / 'audit.json')['result']['observed'])
            if eligible_to_finish and status == 'ok':
                _, saved = runner.state_for(CURRENT, code)
                if recheck_accepted(code, heroes[code], saved, context, mappings):
                    break
    return dict(stop='planned_cases_finished', cursor=None, dispatched=dispatched, reviews=reviews)


def resume_cursor():
    for filename in ('resume.json', 'coverage.json'):
        path = CURRENT / filename
        if path.is_file():
            return read(path).get('next_hero')
    return None


def coverage(plan, result, selected=None, render_context=None):
    rows = []
    for code, hero in plan['heroes'].items():
        path = CURRENT / 'heroes' / (code + '.json')
        state = read(path) if path.exists() else dict(used_seconds=0, attempts=[])
        counts = Counter(a['status'] for a in state['attempts'])
        rows.append(dict(hero=code, name=hero['name'], used_seconds=state['used_seconds'], attempts=counts,
                         status='预算到限，待补测' if state['used_seconds'] >= runner.hero_budget_seconds(state)
                         else '部分实测，待补测' if counts else '未测'))
    total = len(rows)
    next_hero = result['cursor']
    if selected:
        result['focused_hero'] = selected
        next_hero = resume_cursor()
    summary = dict(public=total, excel_registered=plan['excel_registered'], hidden=len(plan['hidden']),
                   started=sum(bool(r['attempts']) for r in rows),
                   next_hero=next_hero, batch=result, heroes=rows)
    batch_path = CURRENT / 'batches' / (str(time.time_ns()) + '.json')
    runner.atomic_json(batch_path, result)
    runner.atomic_json(CURRENT / 'resume.json', dict(next_hero=next_hero, batch=batch_path.name))
    from importlib import reload
    try:
        import hero_audit_test_sources
        reload(hero_audit_test_sources)
        import hero_audit_report as report
        reload(report.obligations)
        reload(report).render(plan, summary, render_context)
    except Exception as exc:
        issue = dict(status='report_error', error=repr(exc), batch=batch_path.name)
        runner.atomic_json(CURRENT / 'report-errors' / batch_path.name, issue)
        raise
    summary['report_status'] = 'ready'
    runner.atomic_json(CURRENT / 'coverage.json', summary)
    print(json.dumps({k: v for k, v in summary.items() if k != 'heroes'}, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hero')
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--seconds', type=float, default=60)
    parser.add_argument('--continue-batches', action='store_true', help='Continue serial batches until this queue ends or a guard stops it')
    parser.add_argument('--defer-failures', action='store_true', help='Save red cases for review and move to the next independent hero')
    parser.add_argument('--stop-after-batch', action='store_true', help='Ask the active audit to yield after its next saved batch')
    parser.add_argument('--report-only', action='store_true', help='Rebuild coverage from saved cases without dispatching hero cases')
    args = parser.parse_args()
    stop_file = CURRENT / 'stop-after-batch.json'
    if args.stop_after_batch:
        runner.atomic_json(stop_file, dict(requested=time.time()))
        return 0
    if not 12 <= args.seconds <= 60:
        parser.error('Batch limit must be 12–60 seconds')
    runner.REPORTS.mkdir(parents=True, exist_ok=True)
    with runner.RunLock(runner.REPORTS / 'worker.lock'):
        deadline = time.monotonic() + args.seconds
        context = runner.source_context()
        plan_files = (Path(__file__), runner.CASES, ROOT / 'docs/hero-audit-decisions.xlsx', ROOT / 'docs/武将设计思想.json')
        plan_versions = tuple(runner.file_digest(p) for p in plan_files)
        if args.prepare or not PLAN.exists():
            result = runner.dispatch(CURRENT, task('catalog'), context, deadline)
            if result.get('previous', result['status']) != 'ok':
                raise RuntimeError(result)
            plan = prepare(read(CURRENT / result['directory'] / 'audit.json')['result']['observed'])
        else:
            plan = read(PLAN)
        resume = resume_cursor()
        if args.report_only:
            coverage(plan, dict(stop='report_only', cursor=resume, dispatched={},
                                source_sha256=context['source_sha256']), args.hero, render_context=context)
            return 0
        while True:
            started = time.monotonic()
            result = batch(plan, context, deadline - .6, args.hero, resume, args.defer_failures)
            result.update(source_sha256=context['source_sha256'], elapsed_seconds=time.monotonic() - started)
            coverage(plan, result, args.hero)
            if stop_file.exists():
                stop_file.unlink()
                return 0
            if not args.continue_batches or result['stop'] != 'batch_end':
                return 2 if result['stop'] in runner.STOP_BATCH else 0
            resume = result['cursor']
            deadline = time.monotonic() + args.seconds
            next_context = runner.source_context()
            if (next_context['validity'] != context['validity'] or next_context['tests'] != context['tests']
                    or plan_versions != tuple(runner.file_digest(p) for p in plan_files)):
                print('实测代码、计划或裁决输入已变，本批进度已保存。', flush=True)
                return 3
            context = next_context


if __name__ == '__main__':
    raise SystemExit(main())
