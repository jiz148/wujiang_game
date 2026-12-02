"""Render the three audit dimensions from durable receipts. No battle or AI imports."""
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import statistics

import audit_hero_case as audit
import hero_audit_obligations as obligations
import hero_audit_provenance as provenance
from hero_audit_test_sources import executed_assertions

LABEL = {'ok': '通过', 'skipped': '复用', 'mismatch': '断言失败', 'blocked': '缺少触发机会',
         'timeout': '超时', 'error': '程序异常', 'interrupted': '中断', 'memory_limit': '内存保护',
         'source_changed': '实测中输入版本变化'}
IMPLEMENTATION_FOLLOWUP = '已答复，待实现和复测'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def decision_waits_for_answer(issue):
    return issue.get('implementation_pending') is not True and not str(issue.get('answer') or '').strip()


def cell(value):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    return str('待核对' if value is None or value == '' else value).replace('|', '／').replace('\n', ' ')


def save_text(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.md.tmp')
    temp.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    temp.replace(path)


def review_queue():
    issues = []
    for path in sorted((audit.CURRENT / 'review').glob('*.json')):
        row = read(path)
        if not row.get('retest'):
            attempts = read(audit.CURRENT / 'heroes' / (row['hero'] + '.json'))['attempts']
            seen = False
            original = read(audit.CURRENT / row['evidence'] / 'request.json')
            annotations = {'timeout', 'keywords', 'mapping_pending', 'assertions'}
            key = {k: v for k, v in original.items() if k not in annotations}
            for a in attempts:
                if a['directory'] == row['evidence']:
                    seen = True
                elif seen and a.get('case') == row['case'] and a['status'] == 'ok':
                    receipt = audit.CURRENT / a['directory'] / 'audit.json'
                    if not receipt.is_file() or audit.file_digest(receipt) != a.get('audit_sha256'):
                        continue
                    packet = read(receipt)
                    if {k: v for k, v in packet['request'].items() if k not in annotations} == key:
                        row['retest'] = a['directory']
                        row['retest_source'] = packet['source_sha256']
                        audit.atomic_json(path, row)
                        break
        issues.append(row)
    return issues


def checked_clauses(code, case_id, req, obs, mappings, *, signed_outcome=None):
    expected = mappings.get(code, {}).get(case_id, [])
    if case_id == 'sword-synergy':
        expected = [
            [code+'-SWORD-GRANT','chess_synergy_pierce','两名剑士未达门槛、三名达一级。本人原无此技，激活己方羁绊后获得，对方未获',[35,37,39,45,46]],
            [code+'-SWORD-HIT','chess_synergy_pierce','连续两格各有四分之一血的敌方受体，实际穿刺同时击破两者，魔量不变',[56,57,58]],
            [code+'-SWORD-LIMIT','chess_synergy_pierce','每回合一次，用后计一并拒绝再用',[60,61]],
        ]
    if case_id == 'common-protection':
        late_assertions = any(a['line'] == 82 and a['file'] == 'hero_audit_protection.py' for a in obs.get('assertions', []))
        shield_lines = [73, 74, 75, 76, 77, 78, 80, 82] if late_assertions else [68, 69, 70, 71, 72, 73, 75, 77]
        grant, hp, mana, used, unavailable, remaining, ally_hit, expires = shield_lines
        expected = [
            [code + '-PROTECT-SPEED', 'protection', '正式来袭时的连锁速度为二', [33,56,grant]],
            [code + '-PROTECT-SELF', 'protection', '穿刺声明同时包含本人和友军，只有本人获两层，友军实际损血', [56,grant,hp,ally_hit]],
            [code + '-PROTECT-MP', 'protection', '在两个不同敌将回合响应，每次实际扣一魔', [mana,mana]],
            [code + '-PROTECT-LIMIT', 'protection', '本回合使用后同一声明不能再响应，下一敌将回合能再次成功保护', [grant,grant,used,used,unavailable,unavailable]],
            [code + '-PROTECT-END', 'protection', '实际承受一击后剩一盾，正式交班后归零', [hp,hp,remaining,remaining,expires,expires]],
        ]
    if case_id == 'haste':
        expected = [[code + '-HASTE-01', 'shensu', '施放不移动且实付一魔', [34, 35]],
                    [code + '-HASTE-02', 'shensu', '本回合下一次普通移动格数加三且禁止重复施放', [36, 37]],
                    [code + '-HASTE-03', 'shensu', '实际普通移动后到达终点并消耗神速状态', [43, 44]]]
    common_clauses = {
        'common-leap': [('02', '两格声明被拒，魔量和位置均保持原值', [22,24]),
                        ('03', '三格正式飞跃到达指定落点', [27]), ('MP', '实付一魔并登记一次使用', [28,29])],
        'common-harden': [('DEF', '获得变硬且守加一', [39,40]), ('MP', '实付一魔', [38]),
                          ('REPEAT', '立即重复施放被拒且未再加守或扣魔', [41,43,44])],
        'common-pierce': [('AREA', '两个独立受体占据选中的两格，均实际损血', [69,70]),
                          ('MP', '一次实际施放扣一点五魔并登记一次使用', [71,72])],
        'common-drain': [('MANA', '敌人从一点五魔降到零点五，施术者增加一魔，目标血量保持', [25,26,27]),
                         ('LIMIT', '同回合再次声明的可用检查拒绝', [28])],
        'common-recover': [('RECEIVERS', '正式给敌我各一名回魔，友方加一，敌方只加半魔到上限', [45,46]),
                           ('COST', '两次各自支付一魔，施术者从二魔降到零', [47])],
        'common-machine_gun': [('FRIEND-FOE', '三格选线实际命中友军与敌人，两人都损血', [68,69]),
                               ('COST', '使用时魔量保持', [70]),
                               ('LIMIT', '一次施放计次后，同回合可用检查拒绝', [71,72])],
    }
    if case_id in common_clauses and req['test'].startswith(
            ('hero_audit_common_active.CommonActive.', 'hero_audit_common_resources.CommonResources.')):
        expected = [[f"{code}-{case_id}-{tag}", req['skill'], label, lines] for tag, label, lines in common_clauses[case_id]]
    if case_id == 'common-breath' and req['test'].startswith('test_dragon_breath_declaration.'):
        expected = [[code + '-BREATH-DECLARE', req['skill'], '真实连锁声明包含两个原受体', [52,54]],
                    [code + '-BREATH-STAY', req['skill'], '原受体留在区内且实际损血', [63,64]],
                    [code + '-BREATH-LEAVE', req['skill'], '原受体离开后仍满血，新入区者也仍满血', [63,65,66]]]
    if req['test'].startswith('hero_audit_skill_choice.SavedChoice.'):
        free = req['test'].endswith('.free')
        expected = [[f"{code}-{case_id}", req['skill'], req['expected'], [39,82,83,84] if free else [39,75,76]]]
    if req['test'].startswith('hero_audit_reactions.SavedReaction.'):
        lines = [21,37,84,87] if req.get('ai_choice') else [21,21,37,37,76,79]
        expected = [[f"{code}-{case_id}", req['skill'], req['expected'], lines]]
    if req['test'] == 'hero_audit_turn_traits.Recovery.turn':
        name = req['trait_name']
        expected = []
        if '回血' in name or '回复' in name:
            expected.append([f"{code}-{case_id}-HP", req['skill'], name + '在正式交班时回复四分之一血', [51,53]])
        if '回魔' in name or '回复' in name:
            expected.append([f"{code}-{case_id}-MP", req['skill'], name + '在正式交班时回复一点魔', [51,55]])
    filename = req['test'].split('.')[0] + '.py'
    if req['test'] == 'hero_audit_paired_choices.ReactionComparison.compare':
        filename = 'hero_audit_reactions.py'
        expected = [[f"{code}-{case_id}", req['skill'], req['expected'], [21,21,21,37,37,37,76,79,84,87]]]
    elif req['test'] == 'hero_audit_paired_choices.ActiveComparison.compare':
        filename = 'hero_audit_skill_choice.py'
        expected = [[f"{code}-{case_id}", req['skill'], req['expected'], [39,39,75,76,82,83,84]]]
    if obs.get('status') != 'ok':
        return []
    hits = Counter((a['file'], a['line']) for a in obs.get('assertions', []))
    verified = []
    for tag, skill, label, lines, *outcome_checks in expected:
        by_file = lines if isinstance(lines, dict) else {filename: lines}
        witnesses = Counter((file, line) for file, locations in by_file.items() for line in locations)
        if not witnesses <= hits:
            continue
        shown = [f'{file}:{line}' for file, line in witnesses] if isinstance(lines, dict) else list(lines)
        if outcome_checks:
            # A decision can select between results that the formal battle
            # already captured. Require exact values from an intact receipt.
            expected_values, = outcome_checks
            if signed_outcome is None or any(
                    key not in signed_outcome or signed_outcome[key] != value
                    for key, value in expected_values.items()):
                continue
            shown.extend(f'outcome.json 中 {key} = {json.dumps(value, ensure_ascii=False)}'
                         for key, value in expected_values.items())
        verified.append((tag, skill, label, shown))
    return verified


def shared_rule_witness(spec, mappings, context):
    """Reuse a particular signed assertion for a reviewed common implementation."""
    hero, case, directory = spec['hero'], spec['case'], spec['directory']
    ledger = read(audit.CURRENT / 'heroes' / f'{hero}.json')
    entry = next((row for row in ledger['attempts'] if row['directory'] == directory), None)
    file = audit.CURRENT / directory / 'audit.json'
    if entry is None or not file.is_file() or entry.get('audit_sha256') != audit.file_digest(file):
        return None
    packet = read(file)
    req, result = packet['request'], packet['result']
    if (req.get('hero'), req.get('case_id'), result['status']) != (hero, case, 'ok'):
        return None
    dependencies = entry.get('dependencies', {})
    test_file = 'tests/' + req['test'].split('.')[0] + '.py'
    selected = dependencies.get(test_file, context['tests'].get(test_file))
    if (not audit.receipt_identity_matches(context, req, file.parent, packet, entry, selected)
            or not audit.artifacts_intact(file.parent, packet.get('artifacts', {}))
            or not all(audit.same_test(audit.CURRENT, audit.ROOT, name, old, context['tests'].get(name),
                                       req['test']) for name, old in dependencies.items())):
        return None
    for tag, ability, label, lines in checked_clauses(hero, case, req, result['observed'], mappings):
        if tag == spec['source_tag'] and ability == spec['ability']:
            return (f"{spec['applicability']}。{label}", req['test'], lines,
                    f'[共用规则的既有实测](../{directory}/audit.json)')
    return None


def hero_page(code, hero, state, mappings, dest, context, common, fixture_findings=None):
    design = hero['design']
    lines = [f"# {hero['name']}（{code}）", '', f"源表《武将yoo.xlsx》最新武将第 {hero['source_row']} 行。",
             '', f"**技能原文**　{cell(hero['skills_text'])}", '', f"**特性原文**　{cell(hero['traits_text'])}",
             '', '## 打法与配合', '', cell(design.get('player_fantasy')), '',
             cell(design.get('skill_synergy') or design.get('operation_sequence') or design.get('design_intent')),
             '', '**AI 取舍**　' + cell(design.get('ai_policy') or design.get('ai_priorities')),
             '', '**克制**　' + cell(design.get('counterplay') or design.get('weaknesses') or '原有档案缺少专门的反制结论，尚待实战验证。'),
             '', '**关键规则与已答复**　' + cell(design.get('key_rules') or design.get('interaction_boundaries') or design.get('design_intent'))]
    if design.get('questionnaire_items'):
        lines += ['', cell(design['questionnaire_items'])]
    if design.get('current_audit_findings'):
        lines += ['', '**本轮实测**　' + cell(design['current_audit_findings'])]
    if hero.get('prior_answers'):
        lines += ['', '### 已填答复原件', '',
                  '| 问题编号 | 当时问题 | 当时选项 | 用户答复 | 来源 |', '| --- | --- | --- | --- | --- |']
        for answer in hero['prior_answers']:
            lines.append('| ' + ' | '.join(cell(answer.get(k)) for k in ('id', 'question', 'options', 'answer', 'source')) + ' |')
    decisions = hero.get('decisions', [])
    pending_decisions = {issue['id'] for issue in decisions if decision_waits_for_answer(issue)}
    implementation_followups = sorted({issue['id'] for issue in decisions
                                       if issue.get('implementation_pending') is True})
    if decisions:
        lines += ['', '## 裁决记录', '']
        for issue in decisions:
            lines.append(f"- {issue['id']}（{issue['sheet']}）。{issue['source']}。{issue['evidence']} "
                         f"答复：{issue['answer'] or '待回答'}。{issue['change'] or ''}"
                         + (IMPLEMENTATION_FOLLOWUP + '。' if issue['id'] in implementation_followups else ''))
    if hero.get('earlier_review'):
        lines += ['', '## 既有审查线索', '']
        for item in hero['earlier_review']:
            lines.append(f"- {cell(item.get('requirement'))}。既有记录：{cell(item.get('verdict'))}。{cell(item.get('evidence'))}")
    lines += ['', '## 技能与特性覆盖', '', '| 项目 | 类型或来源 | 已核准条款 | AI 用法 | 约 30 单位测时 | 程序执行 |',
              '| --- | --- | --- | --- | --- | --- |']
    components = {}
    confirmed = defaultdict(set)
    ai_usage = {}
    execution = defaultdict(Counter)
    tool_errors = []
    fixture_findings = fixture_findings or {}
    timings = defaultdict(list)
    trigger_records, discovered = {}, {}
    current_samples = defaultdict(list)
    rows, clauses, past_clauses, raw_status = [], {}, {}, Counter()
    existing_assertions = []
    diagnostic_times = []
    completed_tests = set()
    successful_cases = set()
    failed_cases = set()
    measured = set()
    versions = set()
    timing_os_builds = set()
    scene_dispatched = False
    for entry in state['attempts']:
        relative = entry['directory']
        file = audit.CURRENT / relative / 'audit.json'
        if not file.exists():
            raw_status['中断／证据缺失'] += 1
            continue
        packet = read(file)
        req, result = packet['request'], packet['result']
        scene_dispatched |= req['kind'] in {'rule_case', 'skill', 'full'}
        if entry.get('audit_sha256') != audit.file_digest(file):
            raw_status['证据损坏'] += 1
            continue
        obs = result.get('observed', {})
        versions.add(packet['source_sha256'][:12])
        status = result['status']
        if status == 'source_changed':
            obs = obs | {'status': status}
        test_file = 'tests/' + req.get('test', '').split('.')[0] + '.py'
        dependencies = entry.get('dependencies', {})
        selected_hash = dependencies.get(test_file, context['tests'].get(test_file))
        current = (audit.receipt_identity_matches(context, req, file.parent, packet, entry, selected_hash)
                   and all(audit.same_test(audit.CURRENT, audit.ROOT, name, old, context['tests'].get(name),
                                           req.get('test', '')) for name, old in dependencies.items())
                   and audit.artifacts_intact(file.parent, packet.get('artifacts', {})))
        raw_status[LABEL.get(status, status)] += 1
        if req.get('skill'):
            execution[req['skill']][LABEL.get(status, status)] += 1
        case_id = req.get('case_id') or req.get('skill') or req['kind']
        link = f'[原始结果](../{relative}/audit.json)'
        diagnostic = '\n'.join(obs.get('diagnostics', []))
        audit_test_error = status == 'error' and 'hero_audit_' in diagnostic and '\\tactical\\' not in diagnostic
        if relative in fixture_findings:
            tool_errors.append((case_id, fixture_findings[relative], link))
        elif status in audit.STOP_BATCH or (status == 'error' and
                (result.get('phase', {}).get('phase', '').startswith('fixture') or not obs or audit_test_error)):
            tool_errors.append((case_id, obs.get('error') or result.get('error') or status, link))
        if req['kind'] == 'inventory' and status == 'ok':
            for skill in obs['skills']:
                components[skill['code']] = (skill['name'], skill['timing'])
            for trait in obs['traits']:
                components[trait['class'].split('.')[-1]] = (trait['name'], '特性')
        if current and status == 'ok' and 'opportunity.json' in packet.get('artifacts', {}):
            opportunity = read(file.parent / 'opportunity.json')
            if opportunity.get('actor_code') == code:
                for skill in opportunity.get('skills', []):
                    components.setdefault(skill['code'], (skill['name'], skill['timing']))
        if req['kind'] == 'rule_case':
            signed_outcome = (read(file.parent / 'outcome.json') if current and status == 'ok'
                              and 'outcome.json' in packet.get('artifacts', {}) else None)
            for tag, ability, label, witnesses in checked_clauses(
                    code, case_id, req, obs, mappings, signed_outcome=signed_outcome):
                if current:
                    confirmed[ability].add(tag)
                    clauses[tag] = (label, req['test'], witnesses, link)
                    if (req.get('ai_choice') and
                            (req['test'] == 'test_hero_audit_star.StarFreeChoice.test_finish_two_distant_enemies'
                             or req['test'].startswith('hero_audit_paired_choices.')
                             or req['test'].startswith('hero_audit_cat_choice.CatChoiceAudit.')
                             or req['test'].startswith('hero_audit_thor_choice.ThorChoiceAudit.')
                             or req['test'] == 'hero_audit_thor_defense.ThorDefenseAudit.block_counter_and_free_choice'
                             or req['test'] == 'hero_audit_cat_speed.CatSpeedAudit.reach_wounded_enemy'
                             or req['test'] in ('hero_audit_repair_factory.Factory.free_repair',
                                                'hero_audit_dream_choice.DreamChoice.hold_pursuer',
                                                'hero_audit_contract_choice.ContractChoice.close_ally',
                                                'hero_audit_whirlwind_choice.WhirlwindChoice.finish_third_cell',
                                                'hero_audit_silver_choice.SilverChoice.two_enemies_after_rebirth',
                                                'hero_audit_crow_turns.Crow.passive_choice',
                                                'hero_audit_wolf_mount.WolfMount.choice')
                             or req['test'] in ('hero_audit_skill_choice.SavedChoice.free',
                                                'hero_audit_reactions.SavedReaction.free'))):
                        ai_usage[ability] = '已验证该局面'
                else:
                    past_clauses[tag] = (label, req['test'], witnesses, link)
            if status == 'ok' and current:
                completed_tests.add(req['test'])
                successful_cases.add(case_id)
            elif status == 'mismatch' and current:
                failed_cases.add(case_id)
            if req.get('assertions') and obs.get('assertions'):
                declared = executed_assertions(audit.CURRENT, audit.ROOT, req['test'], dependencies.get(test_file))
                filename = req['test'].split('.')[0] + '.py'
                seen_lines = set()
                for call in obs['assertions']:
                    line = call['line']
                    if call['file'] != filename or line not in declared or line in seen_lines:
                        continue
                    seen_lines.add(line)
                    expression = declared[line]
                    # A failure does not reveal which earlier subTest statements
                    # passed. Keep its reached checks as observations only.
                    tag = hashlib.sha256((req['test'] + '\0' + expression).encode()).hexdigest()[:10]
                    existing_assertions.append((f"R{hero['source_row']:03}-OBS-{tag}", req['test'], line, expression,
                        [other['values'] for other in obs['assertions'] if other['file'] == filename and other['line'] == line],
                        '通过' if current and status == 'ok' else '旧版通过' if status == 'ok' else '已到达', link))
            actual = obs.get('diagnostics') or f"执行到 {len(obs.get('assertions', []))} 个断言调用"
            if case_id == 'finish-free' and (file.parent / 'worker.log').is_file():
                trace = [s.split('标准 AI ', 1)[-1].strip() for s in
                         (file.parent / 'worker.log').read_text(encoding='utf-8', errors='replace').splitlines() if '标准 AI ' in s]
                if trace:
                    actual = [actual, *trace]
                    link += f' · [自由选招过程](../{relative}/worker.log)'
            settlement_file = file.parent / 'settlement.json'
            for control_file in ('control-settlement.json', 'control-reaction.json'):
                if (file.parent / control_file).is_file():
                    link += f' · [同局手动对照](../{relative}/{control_file})'
            if settlement_file.is_file():
                settlement = read(settlement_file)
                actual = [actual, settlement['action'], settlement['effects']]
                link += f' · [结算](../{relative}/settlement.json)'
            for filename in ('reaction.json', 'trigger.json', 'race.json', 'outcome.json'):
                path = file.parent / filename
                if path.is_file():
                    data = signed_outcome if filename == 'outcome.json' and signed_outcome is not None else read(path)
                    actual = data
                    link += f' · [触发与结算](../{relative}/{filename})'
                    if status == 'ok' and current and filename == 'trigger.json':
                        excluded = mappings.get(code, {}).get('_excluded_triggers', {}).get(case_id, [])
                        for ability in data.get('verified_components', [req['skill']]):
                            if ability in excluded:
                                continue
                            trigger_records[ability] = (data, link)
                            timing_os_builds.add(packet.get('machine', {}).get('os'))
                            if ability != req.get('skill'):
                                execution[ability]['通过（实际触发）'] += 1
            form_file = file.parent / 'form.json'
            if form_file.is_file():
                form = read(form_file)
                actual = dict(created=form['created'], gained=form['gained'], lost=form['lost'], availability=form['availability'])
                link += f' · [形态与归属](../{relative}/form.json)'
                for skill in form['gained']:
                    discovered[skill] = (skill, '正式变化后获得')
                for uid, unit in form['created'].items():
                    if unit['owner'] != form['action'].get('unit_id'):
                        continue
                    for skill in unit['skills']:
                        discovered[f"{unit['code']}/{skill}"] = (skill, f"实测召唤物 {unit['name']} 持有")
        else:
            actual = obs.get('chosen_action') or obs.get('best_candidate') or obs.get('reason') or status
        if req['kind'] in ('full', 'skill', 'profile'):
            key = (req.get('skill') or '整次自由选招', req['scenario'], obs.get('input_sha256') or relative,
                   packet.get('runtime_sha256') or packet['source_sha256'], obs.get('witness'))
            if current and not req.get('diagnostic') and status == 'ok' and obs.get('samples_ms') and obs.get('candidate_count', 0) > 0:
                measured.add(req.get('skill') or 'full')
                current_samples[key].extend(obs['samples_ms'])
                timing_os_builds.add(packet.get('machine', {}).get('os'))
            if req.get('diagnostic'):
                diagnostic_times.append((req, obs, result, link))
            else:
                timings[key].append((req, obs, result, link))
        if status not in ('ok', 'blocked'):
            actual = obs.get('error') or obs.get('diagnostics') or result.get('error') or result.get('phase')
        label = LABEL.get(status, status) + ('' if current else '（旧版现场）')
        expectation = cell(req.get('expected') or req['scenario'])
        if req.get('source'):
            expectation += ' · ' + cell(req['source'])
        rows.append((case_id, label, expectation, cell(actual),
                     result.get('phase', {}).get('phase', '启动'), link, relative))
    for tag, spec in mappings.get(code, {}).get('_shared_rule_witnesses', {}).items():
        if verified := shared_rule_witness(spec, mappings, context):
            confirmed[spec['ability']].add(tag)
            clauses[tag] = verified
    for key, (name, source) in discovered.items():
        components.setdefault(key, (name, source))
    for old in hero['historical_skills']:
        components.setdefault(old['skill'], (old['skill_name'],
                              '历史动态条目，待确认来源' if old['declared'] == 'False' else '历史登记，待本轮构造'))
    for key, item in mappings.get(code, {}).get('_structural', {}).items():
        if item['source_text'] in (hero.get(item.get('source_field', 'traits_text')) or ''):
            components[key] = (item['name'], item.get('type', '特性'))
    registered_names = {name for name, _ in components.values()}
    for fragment in hero.get('fragments', []):
        full_name = fragment['fragment'].lstrip('￥¥ ').strip()
        printed = full_name.split('（')[0].split('(')[0].split('【')[0].strip()
        spellings = {fragment['name'], printed, full_name}
        spellings.update(mappings.get(code, {}).get('_fragment_aliases', {}).get(fragment['name'], []))
        # A shared heading may declare multiple names for the same ability.
        shared = common.get(fragment['name'])
        if shared is not None:
            spellings.update(name for name, clauses in common.items() if clauses is shared)
        if spellings.isdisjoint(registered_names):
            components['source:' + fragment['name']] = (fragment['name'], '源表片段，待关联')
    planned = obligations.plan_for(code, hero, common)
    completed_timings = {('full' if key[0] == '整次自由选招' else key[0]) for key, samples in current_samples.items()
                         if samples[0] <= 200 or len(samples) == 3}
    dims = Counter()
    dimension_status = {dim: Counter() for dim in ('规则', 'AI用法', '约30单位测时', '程序执行')}
    for ability, (name, timing) in components.items():
        pressure = [result['status'] for key, records in timings.items() if key[0] == ability for _, _, result, _ in records]
        timing_status = '有有效候选' if ability in measured else '、'.join(dict.fromkeys(LABEL.get(s, s) for s in pressure if s != 'ok')) or '待测'
        if ability in measured and ability not in completed_timings:
            timing_status = '有有效候选，待补足采样'
        if ability in trigger_records:
            timing_status = '已测实际触发动作'
        required = mappings.get(code, {}).get('_scope', {}).get('components', {}).get(ability, {})
        if required.get('timing_na_reason'):
            timing_status = '不适用（' + required['timing_na_reason'] + '）'
        choices = set(required.get('ai_cases', []))
        verified = choices & successful_cases
        failed = (choices & failed_cases) - verified
        if verified:
            ai_usage[ability] = '适用场景已验证' if verified == choices else '部分场景已验证'
        usage = ai_usage.get(ability, '待验证适用性' if timing == '特性' else '待定向选择')
        if failed:
            usage = '部分场景已验证，尚有选择失败' if verified else '定向选择失败'
        if required.get('ai_na_reason'):
            usage = '不适用（' + required['ai_na_reason'] + '）'
        elif ability in trigger_records and trigger_records[ability][0].get('selection') == '轮次交接自动触发':
            usage = '不适用（自动恢复无施放选择）'
        rules = '、'.join(sorted(confirmed[ability]))
        ran = '、'.join(f'{label} {count}' for label, count in execution[ability].items())
        lines.append(f'| {cell(name)} / {ability} | {timing} | {rules or "待逐条验证"} | {usage} | {timing_status} | {ran or "待关联"} |')
        dims['能力条目'] += 1
        dims['有核准规则条款'] += bool(rules)
        dims['有定向AI选择证据'] += ability in ai_usage
        dims['有独立有效候选测时'] += ability in measured
        dims['有实际触发动作测时'] += ability in trigger_records
        disputed = any(issue.get('sheet') != 'AI简化确认' and issue['id'] in pending_decisions and
                       (issue['id'] in required.get('decision_ids', [])
                        or any(part.strip().split('／')[-1] == name
                               for part in str(issue.get('subject') or '').replace(';', '；').split('；')))
                       for issue in decisions)
        required_rules = required.get('clauses', [])
        if disputed:
            rule_state = '待裁决'
        elif required_rules and set(required_rules) <= clauses.keys():
            rule_state = '适用规则已验证'
        elif required.get('rule_na_reason'):
            rule_state = '不适用'
        else:
            rule_state = '部分条款已验证' if rules else '待逐条对应'
        dimension_status['规则'][rule_state] += 1
        dimension_status['AI用法'][usage] += 1
        dimension_status['约30单位测时'][timing_status] += 1
        dimension_status['程序执行']['有关联运行记录' if ran or rules else '待关联'] += 1
    lines += ['', '## 本次断言与证据', '', '| 编号 | 实际核对的结果 | 测试方法及执行到的断言行 | 记录 |',
              '| --- | --- | --- | --- |']
    for tag, (label, test, witnesses, link) in clauses.items():
        lines.append(f'| {tag} | {label} | {test} · {", ".join(map(str, witnesses))} | {link} |')
    lines += ['', '### 原文条款与待测条件', '',
              '同项断言列出可用证据。每条原文的通过范围以已核准断言为准。', '',
              '| 条款编号 | 出处与原文 | 起始条件 | 操作 | 应观察的结果 | 同项断言 |',
              '| --- | --- | --- | --- | --- | --- |']
    waiting_clauses = {tag: detail['id'] for tag, detail in
                       mappings.get(code, {}).get('_decision_observations', {}).items()
                       if detail['id'] in pending_decisions and detail['observed'] in clauses}
    linked_source_count = 0
    pending_sources = []
    for item in planned:
        mapping = mappings.get(code, {})
        bindings = mapping.get('_sources', {}).get(item['id'], [])
        if not bindings and item['ability'] == '神速':
            suffixes = {'费用：1 魔': '01', '本身不执行移动': '01',
                        '次数：每回合最多 1 次': '02', '效果：本回合下一次普通移动的移动格数 +3': '02'}
            if suffix := suffixes.get(item['clause']):
                bindings = [*bindings, f'{code}-HASTE-{suffix}']
        if not bindings and item['ability'] == '保护':
            protection = {'费用：1 魔': 'MP', '次数：每回合最多 1 次': 'LIMIT', '连锁速度：2': 'SPEED',
                          '效果：给自己增加 2 层临时护盾': 'SELF', '临时护盾只持续到当前回合结束': 'END'}
            suffix = protection.get(item['clause'])
            if item['clause'].startswith('在多人 / 多武将对战里'):
                suffix = 'LIMIT'
            if suffix:
                bindings = [*bindings, f'{code}-PROTECT-{suffix}']
        if not bindings and item['ability'] == '机枪':
            suffix = {'费用：0 魔': 'COST', '次数：每回合最多 1 次': 'LIMIT'}.get(item['clause'])
            if item['clause'].startswith('未限定阵营'):
                suffix = 'FRIEND-FOE'
            if suffix:
                bindings = [*bindings, f'{code}-common-machine_gun-{suffix}']
        if not bindings and item['ability'] == '回魔':
            if item['clause'].startswith('费用：1 魔'):
                bindings = [*bindings, f'{code}-common-recover-COST']
            if item['clause'].startswith('被击中单位当前魔'):
                bindings = [*bindings, f'{code}-common-recover-RECEIVERS']
        tags = [tag for tag in dict.fromkeys(bindings) if tag in clauses]
        start, choices, observation = mapping.get('_conditions', {}).get(
            item['id'], [item['start'], item['choices'], item['observation']])
        excluded = mapping.get('_source_na', {}).get(item['id'])
        missing = sorted(set(bindings) - clauses.keys())
        if excluded:
            evidence = f'不适用（{cell(excluded)}）'
        elif not bindings or missing:
            if not bindings or any(tag not in waiting_clauses for tag in missing):
                pending_sources.append(item['id'])
            waiting_labels = [f'{tag}（待裁决 {waiting_clauses[tag]}）' if tag in waiting_clauses
                              else f'{tag}（待实测）' for tag in missing]
            evidence = '、'.join([*tags, *waiting_labels]) or '待逐项对应'
        else:
            linked_source_count += 1
            evidence = '、'.join(tags)
        lines.append(f"| {item['id']} | {cell(item['source'])} · {cell(item['clause'])} | {start} | "
                     f"{choices} | {observation} | {evidence} |")
    if past_clauses.keys() - clauses.keys():
        lines += ['', '### 本次工作中早期版本的断言', '', '以下条款在注明的输入上执行通过。工作树或测试依赖已变化，当前验收分母中仍待复核。', '']
        for tag, (label, test, witnesses, link) in past_clauses.items():
            if tag not in clauses:
                lines.append(f'- {tag}。{label}。{test} 第 {", ".join(map(str, witnesses))} 行。{link}')
    if existing_assertions:
        lines += ['', '### 复跑既有测试的逐项观测', '', '<details><summary>查看测试原断言及实际值</summary>', '',
                  '编号按测试方法与断言表达式生成。同一表达式在多次运行中保留同一编号。对象、列表等复杂值记录类型，精确比较由测试执行。',
                  '', '| 观测编号 | 测试与行 | 预期断言 | 实际参数 | 运行 |',
                  '| --- | --- | --- | --- | --- |']
        for tag, method, line, expression, values, label, link in existing_assertions:
            lines.append(f'| {tag} | {method} · {line} | `{cell(expression)}` | {cell(values)} | {label} · {link} |')
        lines += ['', '</details>']
    lines += ['', '## 压力局原始测时', '', '墙钟和 CPU 时间单位均为毫秒。每组使用相同输入、源版本及选招指纹。',
              '', '| 项目／场景 | 请求／实到单位 | 候选 | 样本 | 墙钟 | CPU | 中位／最大墙钟 | 动作或缺口 | 证据 |',
              '| --- | --- | ---: | ---: | --- | --- | --- | --- | --- |']
    for key, records in timings.items():
        req, obs, result, _ = records[0]
        wall = [v for _, o, _, _ in records for v in o.get('samples_ms', [])]
        cpu = [v for _, o, _, _ in records for v in o.get('cpu_samples_ms', [])]
        agg = f'{statistics.median(wall):.1f}／{max(wall):.1f}' if len(wall) == 3 else '—'
        actual = obs.get('reason') or obs.get('chosen_action') or obs.get('best_candidate') or result['status']
        lines.append(f"| {key[0]}／{key[1]} | {req['units']}／{obs.get('actual_units','未知')} | "
                     f"{obs.get('candidate_count','—')} | {len(wall)} | {', '.join(f'{v:.1f}' for v in wall)} | "
                     f"{', '.join(f'{v:.1f}' for v in cpu)} | {agg} | {cell(actual)} | {' · '.join(r[-1] for r in records)} |")
    for ability, (data, link) in trigger_records.items():
        if 'samples_wall_cpu_ms' in data:
            wall, cpu = zip(*data['samples_wall_cpu_ms'])
            action = cell(data['selection'])
            if 'before' in data and 'after' in data:
                action += f"，{data['before']} → {data['after']}"
            if 'selection_wall_cpu_ms' in data:
                selection_wall, selection_cpu = data['selection_wall_cpu_ms']
                action += f"，选招墙钟／CPU {selection_wall:.1f}／{selection_cpu:.1f} 毫秒"
        else:
            wall, cpu = [data['wall_ms']], [data['cpu_ms']]
            action = cell(data['action'])
        agg = f'{statistics.median(wall):.1f}／{max(wall):.1f}' if len(wall) == 3 else '—'
        lines.append(f"| {ability}／实际触发 | {data['requested_units']}／{data['actual_units']} | "
                     f"{data.get('candidates', '自动触发')} | {len(wall)} | {', '.join(f'{v:.1f}' for v in wall)} | "
                     f"{', '.join(f'{v:.1f}' for v in cpu)} | {agg} | {action} | {link} |")
    if diagnostic_times:
        lines += ['', '### 单独诊断', '']
        for req, obs, result, link in diagnostic_times:
            detail = (f"剖析墙钟 {obs['profile']['elapsed_ms']:.1f} 毫秒。 "
                      if obs.get('profile') else '')
            lines.append(f"- {req.get('skill') or '整次选招'}，请求 {req['units']} 个单位，实到 {obs.get('actual_units', '未知')}。"
                         f"墙钟 {obs.get('samples_ms', [])} 毫秒，CPU {obs.get('cpu_samples_ms', [])} 毫秒。"
                         f"{detail}{LABEL.get(result['status'], result['status'])}。{link}")
    if prior_builds := sorted(timing_os_builds - {None, context.get('machine', {}).get('os')}):
        lines += ['', f"含同一机器在 Windows 版本 {', '.join(prior_builds)} 的有效原始测时。各系统版本分别保留样本。"]
    budget = audit.hero_budget_seconds(state)
    elapsed = f"{state['used_seconds']:.3f}／{budget}" if math.isfinite(budget) else f"{state['used_seconds']:.3f}"
    rerun_option = '' if math.isfinite(budget) else ' --uncapped-time'
    lines += ['', '## 执行与复跑', '', f"累计实测 {elapsed} 秒。记录的工作树指纹包括 {', '.join(sorted(versions)) or '尚未运行'}。"
              '各次的种子、机型、限额和完整版本见原始结果。',
              '', '| 用例 | 执行状态 | 预期或场景 | 实际 | 最后阶段 | 结果／同账本复跑命令 |', '| --- | --- | --- | --- | --- | --- |']
    for case_id, status, expected, actual, phase, link, relative in rows:
        lines.append(f'| {case_id} | {status} | {expected} | {actual} | {phase} | {link} · '
                     f'`python tools/audit_hero_case.py{rerun_option} --saved {relative}` |')
    if tool_errors:
        lines += ['', '## 工具与建局失败', '']
        lines += [f'- {case_id}。{cell(reason).rstrip("。")}。{link}' for case_id, reason, link in tool_errors]
    # Scope lists are populated from each hero's source once the independent
    # obligations (including conditional abilities) have actually been mapped.
    scope = mappings.get(code, {}).get('_scope', {})
    reviewed_rules = clauses.keys() | waiting_clauses.keys()
    scope_ready = (bool(scope.get('reviewed_complete')) and set(components) == set(scope['components'])
                   and 'full' in completed_timings and not pending_sources
                   and all((bool(s['clauses']) or bool(s.get('rule_na_reason'))) and set(s['clauses']) <= reviewed_rules and
                           (set(s['ai_cases']) <= successful_cases if s['ai_cases'] else bool(s.get('ai_na_reason'))) and
                           (s['timing'] in completed_timings or s['timing'] in trigger_records if s.get('timing') else bool(s.get('timing_na_reason')))
                           for s in scope['components'].values()))
    accepted = scope_ready and not pending_decisions and not implementation_followups
    waiting_only = scope_ready and bool(pending_decisions) and not implementation_followups
    if scope.get('budget_note'):
        lines += ['', scope['budget_note']]
    case_replacements = mappings.get(code, {}).get('_case_replacements', {})
    replaced = {case_id for case_id, replacements in case_replacements.items()
                if replacements and set(replacements) <= successful_cases}
    pending = [case_id for case_id, req in hero['cases'].items()
               if req['test'] not in completed_tests and case_id not in replaced]
    if replaced:
        lines += ['', '### 已由正式出招覆盖的旧用例', '']
        lines += [f"- `{case_id}` 的适用断言已由 `{ '、'.join(case_replacements[case_id]) }` 验证。"
                  for case_id in sorted(replaced)]
    if accepted:
        lines[2:2] = ['**已完整验收**', '']
        if pending:
            lines += ['', '## 既有用例待复跑', '', '、'.join(pending)]
    elif waiting_only:
        lines[2:2] = ['**待裁决，已有实测对照**', '']
    elif implementation_followups:
        lines[2:2] = [f'**{IMPLEMENTATION_FOLLOWUP}**', '']
        lines += ['', '## 实现与复测', '', '、'.join(implementation_followups)]
    if pending_decisions and (waiting_only or implementation_followups):
        lines += ['', '## 待裁决', '', '、'.join(sorted(pending_decisions))]
    if not scope_ready:
        lines += ['', '## 待复核', '', '已登记且尚无成功运行记录的用例：' + ('、'.join(pending) or '无'),
                  '', '待逐条检查的设计局面：' + cell((design.get('audit_expectations') or {}).get('directed_scenarios')
                     if isinstance(design.get('audit_expectations'), dict) else design.get('audit_expectations')),
                  '', '每项能力还需要核对适用的原文条款、手动对照和标准 AI 自由选择。自动发现的旧测试保留断言记录，待对应到原文。']
    if scope and not accepted:
        if pending_sources:
            lines += ['', '仍缺实测对应的原文条款：' + '、'.join(pending_sources)]
        if 'full' not in completed_timings:
            lines += ['', '整次自由选招仍缺有效测时或所需的补充样本。']
        lines += ['', '### 逐项验收缺口', '', '| 能力 | 待取证的条款 | 待验证的自由选择 | 待测时 |',
                  '| --- | --- | --- | --- |']
        for ability, required in scope['components'].items():
            gaps = [f'{tag}（待裁决 {waiting_clauses[tag]}）' if tag in waiting_clauses else tag
                    for tag in sorted(set(required['clauses']) - clauses.keys())]
            choices = sorted(set(required['ai_cases']) - successful_cases)
            timing = required.get('timing')
            timing_gap = '—'
            if timing and timing not in completed_timings and timing not in trigger_records:
                timing_gap = f'{timing}（待补足采样）' if timing in measured else timing
            lines.append(f"| {ability} | {', '.join(gaps) or '已覆盖'} | "
                         f"{', '.join(choices) or required.get('ai_na_reason') or '已覆盖'} | "
                         f"{timing_gap} |")
    save_text(dest, lines)
    return dict(dimensions=dict(dims), dimension_status=dimension_status, source_clauses=len(planned),
                verified_clauses=len(clauses), linked_sources=linked_source_count, pending_sources=pending_sources,
                attempts=dict(raw_status), accepted=accepted, waiting_only=waiting_only,
                implementation_followups=implementation_followups,
                fixture_or_tool_errors=len(tool_errors), scene_dispatched=scene_dispatched,
                current_free_choice=bool(ai_usage), current_ai_timing=bool(completed_timings or trigger_records))


def recheck_accepted(code, hero, state, context, mappings):
    common = obligations.common_entries((audit.ROOT / 'docs/通用技能和特性说明.md').read_text(encoding='utf-8'))
    return hero_page(code, hero, state, mappings, audit.CURRENT / 'reports' / (code + '.md'), context, common)['accepted']


def render(plan, coverage, context=None):
    # A long-running roster process can span an edit to proof validation.
    # Only reload here, between batches, when no worker is in flight.
    from importlib import reload
    reload(provenance)
    reload(audit)
    context = context or audit.source_context()
    directory = audit.CURRENT / 'reports'
    directory.mkdir(parents=True, exist_ok=True)
    mappings = read(audit.ROOT / 'docs/hero-audit-assertions.json')
    common_path = audit.ROOT / 'docs/通用技能和特性说明.md'
    common = obligations.common_entries(common_path.read_text(encoding='utf-8'))
    report_version = [audit.file_digest(path) for path in (Path(__file__), Path(obligations.__file__),
                                                          Path(provenance.__file__), Path(audit.__file__),
                                                          Path(__file__).with_name('hero_audit_test_sources.py'),
                                                          common_path)]
    cache_path = directory / 'index.json'
    cache = read(cache_path) if cache_path.exists() else {}
    statuses, dims = Counter(), Counter()
    dimension_status = defaultdict(Counter)
    issues = review_queue()
    fixtures = defaultdict(dict)
    for issue in issues:
        if issue.get('category') == 'test_fixture':
            fixtures[issue['hero']][issue['evidence']] = issue['assessment']
    lines = []
    for row in sorted(coverage['heroes'], key=lambda r: plan['heroes'][r['hero']]['source_row'] or 999):
        code = row['hero']
        hero = plan['heroes'][code]
        state_path = audit.CURRENT / 'heroes' / (code + '.json')
        state = read(state_path) if state_path.exists() else dict(attempts=[], used_seconds=0)
        tests = {name: context['tests'].get(name) for a in state['attempts'] for name in a.get('dependencies', {})}
        version = audit.fingerprint([report_version, hero, state, mappings.get(code), context['validity'], tests,
                                     fixtures.get(code)])
        page = directory / (code + '.md')
        if not page.exists() or cache.get(code, {}).get('version') != version or 'dimension_status' not in cache.get(code, {}):
            cache[code] = hero_page(code, hero, state, mappings, page, context, common,
                                    fixtures.get(code)) | {'version': version}
        info = cache[code]
        if info['accepted']:
            row['status'] = '通过'
        elif info['implementation_followups']:
            row['status'] = IMPLEMENTATION_FOLLOWUP
        elif info['waiting_only']:
            row['status'] = '待裁决，已有实测对照'
        elif mappings.get(code, {}).get('_scope', {}).get('budget_limit_reached'):
            row['status'] = '预算到限，待补测'
        statuses.update(info['attempts'])
        dims.update(info['dimensions'])
        for dim, counters in info['dimension_status'].items():
            dimension_status[dim].update(counters)
        lines.append(f"| [{hero['name']}]({code}.md) | {code} | {state['used_seconds']:.2f} | {row['status']} | "
                     f"{info['verified_clauses']} | {sum(info['attempts'].values())} |")
    coverage['accepted_heroes'] = [dict(code=code, name=hero['name']) for code, hero in plan['heroes'].items()
                                   if cache[code]['accepted']]
    coverage['accepted'] = len(coverage['accepted_heroes'])
    coverage['still_to_accept'] = coverage['public'] - coverage['accepted']
    coverage['hero_evidence'] = dict(
        scene_dispatched=sum(cache[code]['scene_dispatched'] for code in plan['heroes']),
        verified_rule=sum(cache[code]['verified_clauses'] > 0 for code in plan['heroes']),
        free_choice=sum(cache[code]['current_free_choice'] for code in plan['heroes']),
        ai_timing=sum(cache[code]['current_ai_timing'] for code in plan['heroes']),
    )
    coverage['review_queue'] = dict(recorded=len(issues),
                                    awaiting_review=sum(not r.get('assessment') and not r.get('retest') for r in issues),
                                    same_request_ok=sum(bool(r.get('retest')) for r in issues),
                                    compared=sum(r.get('disposition') == '定向对照通过' for r in issues),
                                    budget_pending=sum(r.get('disposition') == '修正后预算到限' for r in issues))
    decisions = plan.get('decisions')
    if decisions is None:
        decisions = [d for h in plan['heroes'].values() for d in h.get('decisions', [])]
    unresolved = {d['id'] for d in decisions if decision_waits_for_answer(d)}
    coverage['decisions_pending'] = sorted(unresolved)
    coverage['implementation_followups'] = [
        dict(id=identifier, hero=code)
        for code in sorted(plan['heroes'])
        for identifier in cache[code]['implementation_followups']
    ]
    coverage['dimension_status'] = {dim: dict(counts) for dim, counts in dimension_status.items()}
    coverage['source_clauses'] = sum(cache[code]['source_clauses'] for code in plan['heroes'])
    coverage['verified_clauses'] = sum(cache[code]['verified_clauses'] for code in plan['heroes'])
    coverage['linked_sources'] = sum(cache[code].get('linked_sources', 0) for code in plan['heroes'])
    audit.atomic_json(cache_path, cache)
    hero_evidence = coverage['hero_evidence']
    focused = coverage.get('batch', {}).get('focused_hero')
    cursor = coverage.get('next_hero') or '本队列已扫描'
    checkpoint_note = f"下一位：{cursor}。"
    if focused:
        checkpoint_note = f"当前集中验收：{plan['heroes'][focused]['name']}（{focused}）。名册后续断点：{cursor}。"
    header = ['# 逐将覆盖总表', '', f"公开 {coverage['public']} 名，Excel 注册 {plan['excel_registered']} 名，战略内部条目 {len(plan['hidden'])} 个。",
              '', f"有执行记录 {coverage['started']} 名，其中 {hero_evidence['scene_dispatched']} 名已派发实战或选招测时。"
              f"三维整将验收 {coverage['accepted']} 名，仍待验收 {coverage['still_to_accept']} 名。",
              '', f"至少一条独立断言已验证 {hero_evidence['verified_rule']} 名，至少一个正式 AI 自由选择局面已验证 {hero_evidence['free_choice']} 名，"
              f"至少一项达到采样要求的有效 AI 测时 {hero_evidence['ai_timing']} 名。",
              '', f"{checkpoint_note}派发及余额见[逐将账本](../heroes)和[批次进度](../coverage.json)。",
              '', f"执行记录共 {sum(statuses.values())} 次。{cell(dict(statuses))}。",
              '', f"新失败审查队列共 {len(issues)} 项，未分析 {coverage['review_queue']['awaiting_review']} 项，"
              f"同请求复测通过 {coverage['review_queue']['same_request_ok']} 项，修正对照通过 {coverage['review_queue']['compared']} 项，"
              f"修正后受预算限制 {coverage['review_queue']['budget_pending']} 项。"
              f"待裁决 {len(unresolved)} 项（{', '.join(sorted(unresolved)) or '无'}）。",
              '', f"能力条目分母含实测清单、尚待核对的历史动态条目和源表片段，共 {dims['能力条目']} 项。"
              f"已有逐条核准规则 {dims['有核准规则条款']} 项，有定向 AI 选择证据 {dims['有定向AI选择证据']} 项，"
              f"有独立有效候选测时 {dims['有独立有效候选测时']} 项，有真实触发动作测时 {dims['有实际触发动作测时']} 项。",
              '', '历史冻结审计仅供定位；当前工作树各版本独立保留原始记录。新发现的变身、召唤或共享能力会扩充分母。',
              '', f"源表、通则和设计条件共 {coverage['source_clauses']} 条，其中 {coverage['linked_sources']} 条已与对应子条件的实测证据挂接。"
              f"当前版本实际通过的独立断言条款共 {coverage['verified_clauses']} 条。",
              '', '| 统计维度 | 能力条目分母 | 各状态数量 |', '| --- | ---: | --- |',
              *[f"| {dim} | {sum(counts.values())} | {'、'.join(f'{label} {n}' for label, n in counts.items())} |"
                for dim, counts in dimension_status.items()],
              '', '| 武将 | 登记码 | 累计秒 | 整将状态 | 核准条款数 | 执行记录 |', '| --- | --- | ---: | --- | ---: | ---: |']
    failure_rows = ['', '## 失败与复测', '', '| 武将 | 原始现场 | 判断 | 后续证据 |',
                    '| --- | --- | --- | --- |']
    for issue in issues:
        original = issue['evidence']
        followup = issue.get('retest') or issue.get('followup')
        label = issue.get('disposition') or ('同请求复测通过' if issue.get('retest') else '待分析')
        if issue.get('category') == 'test_fixture':
            label = f'建局工具错误，{label}'
        elif issue.get('category') == 'stale_test':
            label = f'旧测试需更新，{label}'
        failure_rows.append(f"| {plan['heroes'][issue['hero']]['name']} | [{issue['case']}](../{original}/audit.json) | "
                            f"{label}。{cell(issue.get('assessment', ''))} | "
                            + (f"[后续现场](../{followup}/audit.json)" if followup else '待复测') + ' |')
    followup_rows = []
    if followups := coverage['implementation_followups']:
        followup_rows = ['', f'## {IMPLEMENTATION_FOLLOWUP}', '']
        for item in followups:
            code = item['hero']
            followup_rows.append(f"- {item['id']} · [{plan['heroes'][code]['name']}]({code}.md)")
    save_text(directory / '进度总表.md', header + lines + followup_rows + failure_rows)


if __name__ == '__main__':
    render(read(audit.CURRENT / 'roster.json'), read(audit.CURRENT / 'coverage.json'))
