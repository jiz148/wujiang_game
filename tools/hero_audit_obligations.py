"""Source-derived obligations. A planned scenario alone never certifies a clause."""
import hashlib
import re


def sentences(text):
    return [s.strip().replace('\0', '。') for s in re.split(r'[；;。\n]+', text or '') if s.strip()]


def common_entries(text):
    entries = {}
    entry = None
    for line in text.splitlines():
        if line.startswith('### '):
            entry = []
            for name in line[4:].split(' / '):
                entries[name.strip()] = entry
        elif line.startswith('## '):
            entry = None
        elif entry is not None:
            value = line.strip().removeprefix('- ').strip()
            if value and not value.endswith('：'):
                entry.extend(sentences(value))
    return entries


def conditions(clause):
    if re.search(r'(?:每|一)回合(?:最多)?(?:一|1)次', clause):
        return '同一进攻回合、资源与合法目标均充足', '先成功使用一次，再次声明；在下一个合资格回合重试', '同回合第二次被拒，下次合资格回合重新可用'
    cooldown = re.search(r'(\d+|[一二三四五六七八九十]+)轮一次', clause)
    if cooldown:
        return '准备合法目标并记下本人回合顺位', '实际施放，然后逐次推进本人及其他武将的回合', f'每次核对声明是否允许，确认「{cooldown[0]}」冷却到期的首个可用时点'
    if re.match(r'费用[：:]', clause):
        return '技能可用，设置刚好够与不足两档资源', '对合法目标声明同一技能', '核对实际支付量及资源不足时的拒绝'
    if re.match(r'次数[：:]', clause):
        return '准备有足够资源的局面，并区分本人、对手回合', '逐次合法施放至上限，再尝试一次并推进回合', '核对实际可用次数和重置时机'
    if '连锁速度' in clause:
        return '由敌方实际声明可响应的动作', '轮到本人时提交或跳过该响应', '核对连锁速度、结算顺序和被影响的原动作'
    if any(x in clause for x in ('合法落点', '棋盘边界', '边缘', '点格', '选满', '格子')):
        return '布置棋盘内部及边缘的对应目标或落点', '分别提交满足及违反该选取条件的动作', '核对合法性、正式结算的格和该格实际受体'
    if any(x in clause for x in ('回合开始', '回合结束', '己方回合', '本人轮', '下回合')):
        return '在条款指定时点之前记录状态，安排本人和其他武将轮次', '推进至该时点并继续推进至下一边界', '核对实际触发者、状态变化和终止时点'
    if any(x in clause for x in ('免疫', '不受到', '护盾', '破魔', '伤害')):
        return '设置满足与不满足防护或命中条件的受体', '正式出招并结算可用反应', '逐受体核对损血、护盾及附带效果'
    if any(x in clause for x in ('分身', '复制体', '召唤')):
        return '布置本体、合法空格及可区别归属的友敌单位', '执行产生或影响相关单位的动作', '核对实际数量、归属、位置、能力和持续条件'
    if clause.startswith('若') or '时' in clause:
        return '分别构造条款所列条件成立和不成立的局面', '触发同一类正式动作', '比较两次结果与条款原文'
    return '待按该条款细化', '待核实合法选择', '待对应具体断言'


def plan_for(code, hero, common):
    row = hero['source_row']
    out, seen = [], set()
    def add(origin, ability, text, source):
        for clause in sentences(text):
            key = (origin, ability, clause)
            if key in seen:
                continue
            seen.add(key)
            digest = hashlib.sha256('\0'.join(key).encode()).hexdigest()[:10]
            start, choices, observed = conditions(clause)
            out.append(dict(id=f'R{row:03d}-{origin}-{digest}', ability=ability, clause=clause,
                            source=source, start=start, choices=choices, observation=observed))
    fragments = hero.get('fragments') or []
    if fragments:
        for f in fragments:
            name = f['name']
            # Preserve punctuation inside the printed skill name, e.g. 宇宙飞龙。星辰.
            printed = re.split(r'[（(【]', f['fragment'], maxsplit=1)[0]
            fragment = printed.replace('。', '\0') + f['fragment'][len(printed):]
            add('K', name, fragment, f'最新武将!K{row}')
            if f['common'] and f['fragment'].strip() == name:
                for line in common.get(name, []):
                    add('C', name, line, '通用技能和特性说明 · ' + name)
    else:
        add('K', '技能', hero['skills_text'], f'最新武将!K{row}')
        for skill in hero['historical_skills']:
            name = skill['skill_name']
            # Legacy registrations have no parsed Excel fragments. Only inherit
            # common semantics from an unqualified, standalone printed name.
            if name in common and re.search(r'(?<!\S)' + re.escape(name) + r'(?!\S)', hero['skills_text'] or ''):
                for line in common[name]:
                    add('C', name, line, '通用技能和特性说明 · ' + name)
    for value in sentences(hero['traits_text']):
        if value in ('无', '无特性'):
            continue
        add('L', '特性', value, f'最新武将!L{row}')
        for name in value.split():
            for line in common.get(name, []):
                add('C', name, line, '通用技能和特性说明 · ' + name)
    design = hero.get('design', {})
    for key in ('key_rules', 'interaction_boundaries'):
        value = design.get(key)
        if isinstance(value, str):
            add('D', '已存设计', value, '武将设计思想 · ' + code + ' · ' + key)
    for answer in design.get('questionnaire_items') or []:
        if isinstance(answer, dict) and answer.get('saved_answer') and answer.get('effect'):
            add('Q', '已答复', answer['effect'], str(answer.get('id', '')) + ' · ' + str(answer['saved_answer']))
    for entry in hero.get('prior_answers', []):
        answer = entry['answer'].strip()
        choice = re.match(r'^([a-zA-Z])(?:$|[，,。.:：、\s])', answer)
        if choice:
            option = re.search(r'(?im)^\s*' + choice[1] + r'(?:[.．、：:]|\s)\s*([^\n]+)', entry.get('options') or '')
            if option:
                answer = option[1] + ('。' + answer[1:].lstrip('，,。.:：、 ') if len(answer) > 1 else '')
        add('A', entry['id'], answer, entry['source'] + ' · ' + entry['id'] + ' · ' + str(entry['question']))
    return out
