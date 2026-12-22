// Only the server's cells/target_unit_ids allow a click. Empty squares are
// a reference for the attack's geometry, including multi-cell origins.
export function attackGuide(action) {
  const preview = action?.preview;
  if (action?.kind !== 'attack' || preview?.selection || preview?.cell_targeted_attack) return null;
  return preview?.attack_guide || null;
}

function geometry(guide, x, y) {
  let nearest = Infinity;
  let aligned = false;
  for (const pos of guide.origins) {
    const dx = Math.abs(x - pos.x);
    const dy = Math.abs(y - pos.y);
    const distance = Math.max(dx, dy);
    nearest = Math.min(nearest, distance);
    if (distance <= guide.reach && (!guide.straight || !dx || !dy || dx === dy)) aligned = true;
  }
  return {nearest, aligned};
}

export function withinAttackGuide(guide, x, y) {
  if (!guide) return false;
  const {nearest, aligned} = geometry(guide, x, y);
  return aligned && nearest > 0 && nearest >= guide.minimum;
}

export function attackMissReason(action, x, y, unit) {
  const guide = attackGuide(action);
  if (!guide) return action.preview?.cell_targeted_attack ? '请点高亮攻击格' : '不符合本次普攻条件，请选高亮目标';
  const {nearest, aligned} = geometry(guide, x, y);
  const reason = unit && guide.rejected?.[unit.id];
  if (reason && reason !== '目标超出普攻范围。' && reason !== '目标不在普攻直线上。') {
    return reason.replace(/。$/, '');
  }
  if (nearest === Infinity) return '当前没有可用的攻击起点';
  if (nearest > guide.reach || reason === '目标超出普攻范围。') {
    return '超出射程 · 距离 ' + nearest + ' 格 / 射程 ' + guide.reach;
  }
  if (nearest < guide.minimum) return '目标太近 · 最短射程 ' + guide.minimum + ' 格';
  if (!aligned || reason) return '不在攻击直线上 · 需横、竖或斜向对齐';
  if (!unit) return '空格无法普攻，请选择高亮单位';
  if (action.preview.target_unit_ids?.includes(unit.id)) return '请点该单位身上高亮的格子';
  return '该单位不满足普攻条件，请选高亮目标';
}
