// 房间席位指玩家，战斗快照中的 player_id 指阵营。两者可以不同。
export const battleTeamOptions = [
  ["1", "红队"], ["2", "蓝队"], ["3", "绿队"], ["4", "紫队"],
];

export function battleTeamLabel(teamId) {
  return battleTeamOptions[Number(teamId) - 1]?.[1] || `队伍 ${Number(teamId)}`;
}

export function battleSeatLabel(teamId, unit) {
  const team = battleTeamLabel(teamId);
  const seatId = Number(unit?.owner_seat_id);
  return seatId && Number(unit?.player_id) === Number(teamId) ? `${team} · 席位 ${seatId}` : team;
}

export function roomTeamIds(room) {
  const ids = room?.team_ids?.length ? room.team_ids : (room?.seats || []).map(seat => seat.team_id);
  return [...new Set(ids.map(Number).filter(id => id > 0))].sort((a, b) => a - b);
}

export function roomTeamFormat(room) {
  if (room?.mode === "autochess") return "";
  const sizes = roomTeamIds(room).map(team =>
    (room.seats || []).filter(seat => Number(seat.team_id) === team).length
  ).filter(Boolean);
  return sizes.length >= 2 ? sizes.join("v") : "";
}

export function roomLineupFormat(room) {
  const seats = roomTeamFormat(room);
  if (!seats || room.mode !== "classic" || !room.classic_team_size || !room.classic_effective_team_size) return seats;
  const heroes = roomTeamIds(room).map(() => room.classic_effective_team_size).join("v");
  return `${seats} · 武将 ${heroes}`;
}
