(function attachBattleFeedback(global) {
  "use strict";

  const STORAGE_KEY = "wujiang-accessibility-preferences";
  const speeds = [1, 1.5, 2, 0.75];
  const defaults = {sound: false, colorblind: false, motion: "system", speed: 1, combatFeed: true};
  let preferences = {...defaults};
  let audioContext = null;
  const nextCue = new Map();
  let feedbackMatchKey = "";

  function readPreferences() {
    try {
      const saved = JSON.parse(global.localStorage?.getItem(STORAGE_KEY) || "{}");
      preferences = {
        sound: Boolean(saved.sound),
        colorblind: Boolean(saved.colorblind),
        motion: ["system", "reduce", "full"].includes(saved.motion) ? saved.motion : "system",
        speed: speeds.includes(saved.speed) ? saved.speed : 1,
        combatFeed: saved.combatFeed !== false,
      };
    } catch (_error) {
      preferences = {...defaults};
    }
    return preferences;
  }

  function savePreferences() {
    try {
      global.localStorage?.setItem(STORAGE_KEY, JSON.stringify(preferences));
    } catch (_error) {
      // Preference persistence is optional in privacy-restricted browsers.
    }
  }

  function systemReducesMotion() {
    return Boolean(global.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
  }

  function reducedMotion() {
    return preferences.motion === "reduce"
      || (preferences.motion === "system" && systemReducesMotion());
  }

  // Only cosmetic timing is local. Keep text, action deadlines, polling and
  // the room's shared autochess playback rate on their own clocks.
  function duration(ms) {
    return ms / preferences.speed;
  }

  function byId(id) {
    return global.document?.getElementById(id) || null;
  }

  function renderPreferences() {
    const body = global.document?.body;
    body?.classList.toggle("colorblind-mode", preferences.colorblind);
    body?.classList.toggle("reduce-motion", reducedMotion());
    body?.classList.toggle("hide-combat-feedback", !preferences.combatFeed);
    body?.style?.setProperty("--combat-tempo", String(duration(1)));
    for (const id of ["toggle-battle-speed", "settings-speed"]) {
      const button = byId(id);
      if (button) button.textContent = `动画 ${preferences.speed}×`;
    }
    const sound = byId("toggle-battle-sound");
    const colorblind = byId("toggle-colorblind-mode");
    const combatFeed = byId("toggle-combat-feed");
    const motion = byId("toggle-reduced-motion");
    if (sound) {
      sound.textContent = `声音：${preferences.sound ? "开" : "关"}`;
      sound.setAttribute("aria-pressed", String(preferences.sound));
    }
    if (colorblind) {
      colorblind.textContent = `色弱高对比：${preferences.colorblind ? "开" : "关"}`;
      colorblind.setAttribute("aria-pressed", String(preferences.colorblind));
    }
    if (combatFeed) {
      combatFeed.textContent = `行动记录：${preferences.combatFeed ? "开" : "关"}`;
      combatFeed.setAttribute("aria-pressed", String(preferences.combatFeed));
    }
    if (motion) {
      const label = preferences.motion === "system" ? "跟随系统" : (preferences.motion === "reduce" ? "减少" : "完整");
      motion.textContent = `动态：${label}`;
      motion.setAttribute("aria-pressed", String(reducedMotion()));
    }
    for (const [id, source] of [["settings-sound", sound], ["settings-motion", motion], ["settings-contrast", colorblind]]) {
      const control = byId(id);
      if (!control || !source) continue;
      control.textContent = source.textContent;
      if (source !== motion) control.setAttribute("aria-pressed", String(source === sound ? preferences.sound : preferences.colorblind));
    }
  }

  function initialize() {
    readPreferences();
    renderPreferences();
    const media = global.matchMedia?.("(prefers-reduced-motion: reduce)");
    media?.addEventListener?.("change", () => {
      if (preferences.motion === "system") renderPreferences();
    });
  }

  function toggle(kind) {
    if (kind === "sound") preferences.sound = !preferences.sound;
    else if (kind === "colorblind") preferences.colorblind = !preferences.colorblind;
    else if (kind === "combatFeed") preferences.combatFeed = !preferences.combatFeed;
    else if (kind === "speed") preferences.speed = speeds[(speeds.indexOf(preferences.speed) + 1) % speeds.length];
    else if (kind === "motion") {
      preferences.motion = preferences.motion === "system" ? "reduce" : (preferences.motion === "reduce" ? "full" : "system");
    }
    savePreferences();
    renderPreferences();
    if (kind === "sound" && preferences.sound) playCue("ready");
    return {...preferences};
  }

  function playBufferedNoise(ctx, start, duration, peak, cutoff = 480, attack = 0.018) {
    const sampleRate = ctx.sampleRate || 44100;
    const count = Math.max(1, Math.floor(sampleRate * duration));
    const buffer = ctx.createBuffer(1, count, sampleRate);
    const data = buffer.getChannelData(0);
    for (let index = 0; index < count; index += 1) {
      data[index] = (Math.random() * 2 - 1) * (1 - index / count);
    }
    const source = ctx.createBufferSource();
    const filter = ctx.createBiquadFilter();
    const gain = ctx.createGain();
    source.buffer = buffer;
    filter.type = "lowpass";
    filter.frequency.setValueAtTime(cutoff, start);
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(peak, start + attack);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + duration);
    source.connect(filter);
    filter.connect(gain);
    gain.connect(ctx.destination);
    source.start(start);
    source.stop(start + duration + 0.02);
  }

  function playCannonCue(ctx, now) {
    const fire = ctx.createOscillator();
    const fireGain = ctx.createGain();
    fire.type = "sawtooth";
    fire.frequency.setValueAtTime(96, now);
    fire.frequency.exponentialRampToValueAtTime(46, now + 0.16);
    fireGain.gain.setValueAtTime(0.0001, now);
    fireGain.gain.exponentialRampToValueAtTime(0.07, now + 0.012);
    fireGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.18);
    fire.connect(fireGain);
    fireGain.connect(ctx.destination);
    fire.start(now);
    fire.stop(now + 0.2);
    playBufferedNoise(ctx, now, 0.12, 0.04);
    const boom = ctx.createOscillator();
    const boomGain = ctx.createGain();
    const boomAt = now + duration(0.52);
    boom.type = "triangle";
    boom.frequency.setValueAtTime(150, boomAt);
    boom.frequency.exponentialRampToValueAtTime(52, boomAt + 0.28);
    boomGain.gain.setValueAtTime(0.0001, boomAt);
    boomGain.gain.exponentialRampToValueAtTime(0.08, boomAt + 0.02);
    boomGain.gain.exponentialRampToValueAtTime(0.0001, boomAt + 0.32);
    boom.connect(boomGain);
    boomGain.connect(ctx.destination);
    boom.start(boomAt);
    boom.stop(boomAt + 0.34);
    playBufferedNoise(ctx, boomAt, 0.3, 0.055);
  }

  function impact(strength) {
    if (!Number.isFinite(strength) || strength <= 0 || global.document?.hidden) return;
    playCue("impact", Math.sqrt(Math.min(1, strength)));
  }

  function playImpactCue(ctx, now, weight) {
    const body = ctx.createOscillator();
    const gain = ctx.createGain();
    const peak = 0.043 + 0.045 * weight;
    const end = now + 0.085 + 0.06 * weight;
    body.type = "triangle";
    body.frequency.setValueAtTime(245 - 72 * weight, now);
    body.frequency.exponentialRampToValueAtTime(108 - 48 * weight, now + 0.04 + 0.025 * weight);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(peak, now + 0.003);
    gain.gain.exponentialRampToValueAtTime(peak * 0.36, now + 0.018 + 0.012 * weight);
    gain.gain.exponentialRampToValueAtTime(0.0001, end);
    body.connect(gain);
    gain.connect(ctx.destination);
    body.start(now);
    body.stop(end + 0.005);
    // 高频只保留在起音，重击稍低沉、衰减稍慢。
    playBufferedNoise(ctx, now, 0.035 + 0.025 * weight, 0.04 + 0.04 * weight, 3300 - 1300 * weight, 0.002);
  }

  function tone(ctx, at, from, to, peak, length, shape = "sine") {
    const voice = ctx.createOscillator();
    const gain = ctx.createGain();
    voice.type = shape;
    voice.frequency.setValueAtTime(from, at);
    voice.frequency.exponentialRampToValueAtTime(to, at + length * .72);
    gain.gain.setValueAtTime(.0001, at);
    gain.gain.exponentialRampToValueAtTime(peak, at + .005);
    gain.gain.exponentialRampToValueAtTime(.0001, at + length);
    voice.connect(gain);
    gain.connect(ctx.destination);
    voice.start(at);
    voice.stop(at + length + .01);
  }

  // Read the actual visual event, not a caption or a change in shield count.
  // A swing has a short air sound, while only a confirmed hit gets the thud.
  function action(event) {
    if (event.kind === "attack") {
      playCue(["tower", "cannon"].includes(event.metadata?.sound) ? event.metadata.sound : "swing");
    } else if (event.kind === "defense") {
      playCue(event.defense_reason === "shield_break" ? "shatter" : "defense");
    } else if (event.kind === "move" || event.kind === "skill") playCue(event.kind);
  }

  function playCue(kind, weight = 0) {
    if (!kind || !preferences.sound || global.document?.hidden) return;
    const AudioCtor = global.AudioContext || global.webkitAudioContext;
    if (!AudioCtor) return;
    try {
      audioContext = audioContext || new AudioCtor();
      if (audioContext.state === "suspended") {
        audioContext.resume?.()?.catch?.(() => {});
        if (!["ready", "confirm", "tap"].includes(kind)) return;
      }
      const now = audioContext.currentTime;
      // Collapsing a wave or receiving several events together must not
      // multiply their volume. There is no delayed audio backlog.
      if (now < (nextCue.get(kind) || 0)) return;
      nextCue.set(kind, now + (kind === "tap" ? .045 : .09));
      if (kind === "move") {
        tone(audioContext, now, 290, 135, .035, .086, "triangle");
        playBufferedNoise(audioContext, now, .075, .041, 1050, .003);
        tone(audioContext, now + duration(.086), 205, 98, .046, .1, "triangle");
        return;
      }
      if (kind === "swing") {
        playBufferedNoise(audioContext, now, .115, .058, 2650, .033);
        return;
      }
      if (kind === "skill") {
        tone(audioContext, now, 260, 523, .039, .235);
        tone(audioContext, now + .045, 590, 784, .019, .26);
        playBufferedNoise(audioContext, now, .155, .022, 1600, .035);
        return;
      }
      if (kind === "shatter") {
        playBufferedNoise(audioContext, now, .09, .072, 5900, .002);
        tone(audioContext, now, 694, 435, .039, .133, "triangle");
        tone(audioContext, now + .015, 1480, 1250, .021, .225);
        tone(audioContext, now + .041, 2380, 2080, .011, .188);
        return;
      }
      if (kind === "impact") {
        playImpactCue(audioContext, now, weight);
        return;
      }
      if (kind === "cannon") {
        playCannonCue(audioContext, now);
        return;
      }
      const oscillator = audioContext.createOscillator();
      const gain = audioContext.createGain();
      if (kind === "tower") {
        oscillator.type = "triangle";
        oscillator.frequency.setValueAtTime(640, now);
        oscillator.frequency.exponentialRampToValueAtTime(280, now + 0.09);
        gain.gain.setValueAtTime(0.0001, now);
        gain.gain.exponentialRampToValueAtTime(0.05, now + 0.012);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.12);
        oscillator.connect(gain);
        gain.connect(audioContext.destination);
        oscillator.start(now);
        oscillator.stop(now + 0.14);
        return;
      }
      const tones = {
        tap: [680, 0.045], confirm: [380, 0.105],
        ready: [520, 0.08], defense: [740, 0.1], chain: [420, 0.12], death: [120, 0.18], victory: [660, 0.28], defeat: [150, 0.28],
      };
      const [frequency, length] = tones[kind] || tones.tap;
      oscillator.type = kind === "death" || kind === "defeat" ? "sawtooth" : "sine";
      oscillator.frequency.setValueAtTime(frequency, now);
      const uiSound = kind === "tap" || kind === "confirm";
      if (uiSound) oscillator.frequency.exponentialRampToValueAtTime(kind === "tap" ? 405 : 570, now + length);
      if (kind === "victory") oscillator.frequency.exponentialRampToValueAtTime(990, now + length);
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(uiSound ? 0.024 : 0.055, now + (uiSound ? 0.004 : 0.015));
      gain.gain.exponentialRampToValueAtTime(0.0001, now + length);
      oscillator.connect(gain);
      gain.connect(audioContext.destination);
      oscillator.start(now);
      oscillator.stop(now + length + 0.02);
    } catch (_error) {
      // Audio feedback must never block battle input.
    }
  }

  function unitName(battle, unitId) {
    return (battle?.units || []).find((unit) => String(unit.id) === String(unitId))?.name || "单位";
  }

  function defenseLabel(reason) {
    return ({
      shield: "护盾挡下攻击",
      shield_break: "护盾被击破",
      shield_half_break: "护盾抵消了部分伤害",
      magic_immunity: "魔法免疫生效",
      dodge: "闪避成功",
      physical_immunity: "物理免疫生效",
    })[reason] || "防御生效";
  }

  function clearFeedback() {
    const feed = byId("combat-feedback-feed");
    if (feed) feed.replaceChildren();
    const announcer = byId("battle-announcer");
    if (announcer) announcer.textContent = "";
    feedbackMatchKey = "";
  }

  function pushFeedback(kind, text, cue = kind, eventId = null) {
    const feed = byId("combat-feedback-feed");
    if (feed) {
      const item = global.document.createElement("div");
      item.className = `combat-feedback-item is-${kind}`;
      item.dataset.feedbackKind = kind;
      if (eventId) item.dataset.eventId = String(eventId);
      const icon = global.document.createElement("span");
      icon.className = "combat-feedback-icon";
      icon.setAttribute("aria-hidden", "true");
      const label = global.document.createElement("strong");
      label.textContent = text;
      item.append(icon, label);
      feed.prepend(item);
      while (feed.children.length > 3) feed.lastElementChild?.remove();
    }
    const announcer = byId("battle-announcer");
    if (announcer) announcer.textContent = text;
    playCue(cue);
  }

  function consume({previousBattle, battle, events = [], viewerTeamId = null, replayMode = false, matchKey = ""}) {
    const nextKey = String(matchKey || "");
    if (nextKey !== feedbackMatchKey) {
      const feed = byId("combat-feedback-feed");
      if (feed) feed.replaceChildren();
      feedbackMatchKey = nextKey;
    }
    if (!battle) {
      if (!nextKey) clearFeedback();
      return;
    }
    if (replayMode) return;
    events.forEach((event) => {
      if (event.kind === "defense") {
        pushFeedback("defense", event.caption || defenseLabel(event.defense_reason), null, event.id);
      } else if (event.kind === "attack") {
        const actionName = event.display_name || "攻击";
        pushFeedback("attack", event.caption || `${unitName(battle, event.actor_id)} 发动${actionName}`, null, event.id);
      } else if (event.kind === "skill") {
        pushFeedback("skill", event.caption || `${unitName(battle, event.actor_id)} 使用 ${event.display_name || "技能"}`, null, event.id);
      } else if (event.kind === "move" && event.caption) {
        pushFeedback("move", event.caption, null, event.id);
      }
    });
    if (!previousBattle) return;
    const previousUnits = new Map((previousBattle.units || []).map((unit) => [String(unit.id), unit]));
    (battle.units || []).forEach((unit) => {
      const before = previousUnits.get(String(unit.id));
      const wasAlive = before && !before.destroyed && Number(before.hp || 0) > 0;
      const isDead = Boolean(unit.destroyed) || Number(unit.hp || 0) <= 0;
      if (wasAlive && isDead) pushFeedback("death", `${unit.name || "单位"} 被击破`, "death");
    });
    const previousReactorId = previousBattle.pending_chain?.current_unit_id || "";
    const currentReactorId = battle.pending_chain?.current_unit_id || "";
    if (battle.pending_chain && previousReactorId !== currentReactorId) {
      const responder = unitName(battle, battle.pending_chain.current_unit_id);
      const announcer = byId("battle-announcer");
      if (announcer) announcer.textContent = `连锁：等待 ${responder} 响应`;
      playCue("chain");
    }
    if (!previousBattle.winner && battle.winner) {
      const won = viewerTeamId !== null && Number(viewerTeamId) === Number(battle.winner);
      pushFeedback(won ? "victory" : "defeat", won ? "战斗胜利" : "战斗结束：对方获胜", won ? "victory" : "defeat");
    }
  }

  global.WujiangBattleFeedback = Object.freeze({
    action,
    duration,
    clear: clearFeedback,
    consume,
    impact,
    initialize,
    preferences: () => ({...preferences}),
    tap: (confirm = false) => playCue(confirm ? "confirm" : "tap"),
    reducedMotion,
    renderPreferences,
    toggle,
  });
}(globalThis));
