/* ============================================================
   沉默的四方 · 纯前端引擎（静态版）
   ------------------------------------------------------------
   这是 core/engine.py + web/app.py 的浏览器移植：数据从
   data/game.json 读取，存档写在 localStorage，所以没有后端也能玩，
   可以直接放到 GitHub Pages / 任何静态托管上。
   规则与 Python 版一一对应：事件抽取、道具门槛、结算、结局判定、
   成就、图鉴全部在这里算。
   ============================================================ */

(function (global) {
  "use strict";

  const PROFILE_KEY = "sb_profile_v2";
  const RUN_KEY = "sb_run_v2";
  const DEFAULT_PROFILE = {
    version: 1,
    difficulty: "standard",
    unlocked: [1],
    results: {},
    endings: [],
    achievements: [],
    plays: 0,
    seen_events: [],
    choice_log: {},
    items_seen: [],
    updated: "",
  };

  let DATA = null;
  let loading = null;

  /* ---------------- 存档（localStorage，每个浏览器一份） ---------------- */

  function readJSON(key) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      return null;
    }
  }

  function writeJSON(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
      return true;
    } catch (e) {
      return false;
    }
  }

  function clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function loadProfile() {
    const saved = readJSON(PROFILE_KEY);
    const base = clone(DEFAULT_PROFILE);
    if (saved && typeof saved === "object") {
      Object.keys(DEFAULT_PROFILE).forEach((k) => {
        if (saved[k] !== undefined) base[k] = saved[k];
      });
    }
    base.version = 1;
    return base;
  }

  function saveProfile(p) {
    p.updated = new Date().toISOString().slice(0, 19).replace("T", " ");
    writeJSON(PROFILE_KEY, p);
  }

  function loadRun() {
    const run = readJSON(RUN_KEY);
    if (!run || typeof run !== "object") return null;
    const need = ["chapter", "turn", "resources", "items", "flags", "phase"];
    if (!need.every((k) => run[k] !== undefined)) return null;
    return run;
  }

  function saveRun(state) {
    writeJSON(RUN_KEY, state);
  }

  function clearRun() {
    try {
      localStorage.removeItem(RUN_KEY);
    } catch (e) {}
  }

  /* ---------------- 基础查询 ---------------- */

  function getChapter(cid) {
    const ch = DATA.chapters[String(cid)];
    if (!ch) throw new Error("没有第 " + cid + " 章");
    return ch;
  }

  function eventById(ch, id) {
    if (!id) return null;
    return ch.events.find((e) => e.id === id) || null;
  }

  function allEvents() {
    const out = [];
    DATA.order.forEach((cid) => getChapter(cid).events.forEach((e) => out.push(e)));
    return out;
  }

  /* ---------------- 新开一局 ---------------- */

  function newState(cid, difficulty) {
    const ch = getChapter(cid);
    const diff = DATA.difficulties[difficulty] || DATA.difficulties[DATA.default_difficulty];
    const bonus = diff.start_bonus || 0;
    const resources = {};
    Object.keys(ch.resources).forEach((key) => {
      const meta = ch.resources[key];
      resources[key] = Math.max(1, Math.min(meta.max, meta.start + bonus));
    });
    const state = {
      chapter: cid,
      difficulty: difficulty,
      turn: 1,
      phase: "play",
      resources: resources,
      items: (ch.start_items || []).slice(),
      flags: (ch.start_flags || []).slice(),
      used: [],
      event: null,
      history: [],
      last: null,
      ending: null,
    };
    const first = drawEvent(state, ch);
    state.event = first.id;
    state.used.push(first.id);
    return state;
  }

  /* ---------------- 事件抽取 ---------------- */

  function eventSetsFlag(ev, flag) {
    return ev.choices.some((c) => (c.flags || []).indexOf(flag) >= 0);
  }

  function flagSources(ch) {
    const sources = {};
    ch.events.forEach((ev) => {
      ev.choices.forEach((c) => {
        (c.flags || []).forEach((f) => {
          (sources[f] = sources[f] || []).push(ev.id);
        });
      });
    });
    return sources;
  }

  function neededFlags(state, ch) {
    let need = ch.objectives.map((o) => o.flag).filter((f) => state.flags.indexOf(f) < 0);
    const sources = flagSources(ch);
    const extra = [];
    need.forEach((flag) => {
      (sources[flag] || []).forEach((eid) => {
        const ev = eventById(ch, eid);
        if (!ev) return;
        ((ev.when || {}).flags || []).forEach((f) => extra.push(f));
        ev.choices.forEach((c) => {
          if ((c.flags || []).indexOf(flag) >= 0) {
            (((c.req || {}).flags) || []).forEach((f) => extra.push(f));
          }
        });
      });
    });
    const second = [];
    extra.forEach((flag) => {
      (sources[flag] || []).forEach((eid) => {
        const ev = eventById(ch, eid);
        if (!ev) return;
        ((ev.when || {}).flags || []).forEach((f) => second.push(f));
        ev.choices.forEach((c) => {
          if ((c.flags || []).indexOf(flag) >= 0) {
            (((c.req || {}).flags) || []).forEach((f) => second.push(f));
          }
        });
      });
    });
    const merged = extra.concat(second).filter((f) => state.flags.indexOf(f) < 0);
    need = need.concat(merged);
    return new Set(need);
  }

  function eligible(ev, state) {
    const when = ev.when || {};
    if (when.turn_min !== undefined && state.turn < when.turn_min) return false;
    if (when.turn_max !== undefined && state.turn > when.turn_max) return false;
    if ((when.flags || []).some((f) => state.flags.indexOf(f) < 0)) return false;
    if ((when.not_flags || []).some((f) => state.flags.indexOf(f) >= 0)) return false;
    if ((when.items || []).some((it) => state.items.indexOf(it) < 0)) return false;
    const minRes = when.min_res || {};
    if (Object.keys(minRes).some((k) => (state.resources[k] || 0) < minRes[k])) return false;
    // 关键规则：事件里只要有一条选项需要你还没有的道具，这个"选择题"就先不出现。
    for (const c of ev.choices) {
      const reqItems = ((c.req || {}).items) || [];
      for (const it of reqItems) {
        if (state.items.indexOf(it) < 0) return false;
      }
    }
    return true;
  }

  function pickWeighted(pool, weights) {
    const total = weights.reduce((a, b) => a + b, 0);
    if (!(total > 0)) return pool[Math.floor(Math.random() * pool.length)];
    let r = Math.random() * total;
    for (let i = 0; i < pool.length; i += 1) {
      r -= weights[i];
      if (r <= 0) return pool[i];
    }
    return pool[pool.length - 1];
  }

  function drawEvent(state, ch) {
    let pool = ch.events.filter((ev) => state.used.indexOf(ev.id) < 0 && eligible(ev, state));
    if (!pool.length) {
      pool = ch.events.filter((ev) => ev.id !== state.event && eligible(ev, state));
    }
    if (!pool.length) pool = ch.events.slice();

    const need = neededFlags(state, ch);
    const progress = state.turn / Math.max(1, ch.turns);

    // 能补上你还缺的道具的事件适当加权，让你先拿到工具、早点解锁更多选择题
    const wanted = new Set();
    ch.events.forEach((ev0) => {
      ev0.choices.forEach((c0) => {
        (((c0.req || {}).items) || []).forEach((it) => {
          if (state.items.indexOf(it) < 0) wanted.add(it);
        });
      });
    });

    if (progress >= 0.65 && need.size) {
      const pref = pool.filter((ev) => Array.from(need).some((f) => eventSetsFlag(ev, f)));
      if (pref.length) pool = pref;
    }

    const weights = pool.map((ev) => {
      let w = Number(ev.w === undefined ? 5 : ev.w);
      if (Array.from(need).some((f) => eventSetsFlag(ev, f))) w *= 1 + 6 * progress;
      const gives = new Set();
      ev.choices.forEach((c) => (c.items_add || []).forEach((it) => gives.add(it)));
      if (Array.from(gives).some((it) => wanted.has(it))) w *= 1.6;
      return w;
    });
    return pickWeighted(pool, weights);
  }

  /* ---------------- 选项门槛 ---------------- */

  function checkReq(state, req) {
    req = req || {};
    const reasons = [];
    const missing = (req.items || []).filter((it) => state.items.indexOf(it) < 0);
    if (missing.length) {
      reasons.push("需要" + missing.map((it) => "「" + it + "」").join("") + "解锁");
    }
    if ((req.flags || []).some((f) => state.flags.indexOf(f) < 0)) reasons.push("前置条件尚未达成");
    if ((req.not_flags || []).some((f) => state.flags.indexOf(f) >= 0)) reasons.push("当前状态不允许");
    const res = req.res || {};
    Object.keys(res).forEach((k) => {
      if ((state.resources[k] || 0) < res[k]) {
        reasons.push("资源不足：" + resName(state, k) + " 需 ≥ " + res[k]);
      }
    });
    const uniq = Array.from(new Set(reasons));
    if (uniq.length) return { ok: false, reason: uniq.join("；") };
    return { ok: true, reason: "" };
  }

  function missingItems(state, req) {
    return (((req || {}).items) || []).filter((it) => state.items.indexOf(it) < 0);
  }

  function resName(state, key) {
    const ch = getChapter(state.chapter);
    return (ch.resources[key] || {}).name || key;
  }

  function visibleRows(state, ev) {
    return ev.choices.map((c, i) => {
      const req = c.req || {};
      const chk = checkReq(state, req);
      const lack = missingItems(state, req);
      const reqItems = (req.items || []).slice();
      const grants = (c.items_add || []).slice();
      let kind = "normal";
      if (grants.length && chk.ok) kind = "grant";
      else if (lack.length) kind = "need_item";
      else if (!chk.ok) kind = "locked";
      return {
        index: i,
        name: c.name,
        locked: !chk.ok,
        reason: chk.reason,
        risky: !!c.risk,
        gated: reqItems.length > 0 && !chk.ok,
        gate_items: lack,
        req_items: reqItems,
        grants: grants,
        kind: kind,
      };
    });
  }

  /* ---------------- 结算 ---------------- */

  function applyEffects(state, eff) {
    const ch = getChapter(state.chapter);
    const deltas = {};
    Object.keys(eff || {}).forEach((k) => {
      if (!(k in ch.resources)) return;
      const before = state.resources[k];
      const after = Math.max(0, Math.min(ch.resources[k].max, before + parseInt(eff[k], 10)));
      state.resources[k] = after;
      if (after !== before) deltas[k] = after - before;
    });
    return deltas;
  }

  function applyItems(state, add, remove) {
    (add || []).forEach((it) => state.items.push(it));
    (remove || []).forEach((it) => {
      const i = state.items.indexOf(it);
      if (i >= 0) state.items.splice(i, 1);
    });
  }

  function upkeep(state) {
    const ch = getChapter(state.chapter);
    const diff = DATA.difficulties[state.difficulty] || DATA.difficulties[DATA.default_difficulty];
    const scaled = {};
    Object.keys(ch.upkeep || {}).forEach((k) => {
      scaled[k] = Math.round(ch.upkeep[k] * diff.drain);
    });
    return applyEffects(state, scaled);
  }

  function anyZero(state, ch) {
    return Object.keys(ch.resources).some((k) => state.resources[k] <= 0);
  }

  function judge(state, ch) {
    const flags = new Set(state.flags);
    const objectivesDone = ch.objectives.every((o) => flags.has(o.flag));
    const min = ch.perfect_min || 0;
    const minOk = Object.keys(state.resources).every((k) => state.resources[k] >= min);
    const extra = ch.perfect_res || {};
    const extraOk = Object.keys(extra).every((k) => (state.resources[k] || 0) >= extra[k]);
    return objectivesDone && minOk && extraOk ? "perfect" : "survive";
  }

  function finish(state, key) {
    state.phase = "ended";
    state.ending = key;
    state.event = null;
  }

  function choose(state, idx) {
    const ch = getChapter(state.chapter);
    if (state.phase !== "play") return { ok: false, error: "本局已结束" };
    const ev = eventById(ch, state.event);
    if (!ev || idx < 0 || idx >= ev.choices.length) return { ok: false, error: "无效的选项" };
    const choice = ev.choices[idx];
    const chk = checkReq(state, choice.req || {});
    if (!chk.ok) return { ok: false, error: chk.reason };

    let deltas = {};
    let text = choice.text;

    Object.assign(deltas, applyEffects(state, choice.eff || {}));
    applyItems(state, choice.items_add || [], choice.items_del || []);
    (choice.flags || []).forEach((f) => {
      if (state.flags.indexOf(f) < 0) state.flags.push(f);
    });
    (choice.flags_del || []).forEach((f) => {
      const i = state.flags.indexOf(f);
      if (i >= 0) state.flags.splice(i, 1);
    });

    const risk = choice.risk;
    if (risk) {
      const diff = DATA.difficulties[state.difficulty] || DATA.difficulties[DATA.default_difficulty];
      const p = Math.min(0.98, Math.max(0.05, risk.p / diff.risk));
      if (Math.random() > p) {
        const fail = risk.fail;
        text = fail.text;
        Object.assign(deltas, applyEffects(state, fail.eff || {}));
      }
    }

    state.last = { event: ev.title, choice: choice.name, result: text, deltas: deltas };
    if (!state.choice_log) state.choice_log = {};
    if (!state.choice_log[ev.id]) state.choice_log[ev.id] = {};
    state.choice_log[ev.id][choice.name] = text;
    state.history.push({ turn: state.turn, event: ev.title, choice: choice.name, result: text });

    const up = upkeep(state);
    Object.keys(up).forEach((k) => {
      deltas[k] = (deltas[k] || 0) + up[k];
    });

    state.turn += 1;
    state.event = null;

    if (anyZero(state, ch)) {
      finish(state, ch.id === 5 ? "fail" : "fail");
      return { ok: true, last: state.last };
    }
    if (state.turn > ch.turns) {
      finish(state, judge(state, ch));
      return { ok: true, last: state.last };
    }
    const nxt = drawEvent(state, ch);
    state.event = nxt.id;
    if (state.used.indexOf(nxt.id) < 0) state.used.push(nxt.id);
    return { ok: true, last: state.last };
  }

  /* ---------------- 视图 ---------------- */

  function round1(x) {
    return Math.round(x * 10) / 10;
  }

  function view(state) {
    const ch = getChapter(state.chapter);
    const flags = new Set(state.flags);

    const resList = Object.keys(ch.resources).map((key) => {
      const meta = ch.resources[key];
      const val = state.resources[key];
      return {
        key: key,
        name: meta.name,
        short: meta.short,
        value: val,
        max: meta.max,
        warn: meta.warn,
        pct: round1((val / meta.max) * 100),
        state: val <= meta.warn ? "danger" : "ok",
      };
    });

    const seen = new Set();
    const items = [];
    state.items.forEach((name) => {
      if (seen.has(name)) return;
      seen.add(name);
      const meta = DATA.items[name] || { icon: "▪", desc: "" };
      items.push({
        name: name,
        count: state.items.filter((x) => x === name).length,
        icon: meta.icon,
        desc: meta.desc,
      });
    });

    const ev = eventById(ch, state.event);
    let eventView = null;
    if (ev) {
      const rank = { grant: 0, normal: 1, need_item: 2, locked: 3 };
      const rows = visibleRows(state, ev).sort((a, b) => {
        const ra = rank[a.kind] === undefined ? 9 : rank[a.kind];
        const rb = rank[b.kind] === undefined ? 9 : rank[b.kind];
        return ra - rb || a.index - b.index;
      });
      rows.forEach((r, i) => {
        r.slot = i + 1;
      });
      eventView = { id: ev.id, title: ev.title, body: ev.body, choices: rows };
    }

    let ending = null;
    if (state.ending) {
      const e = ch.endings[state.ending];
      ending = { key: state.ending, name: e.name, text: e.text };
    }

    const objectives = ch.objectives.map((o) => ({ label: o.label, done: flags.has(o.flag) }));
    const labels = ch.flag_labels || {};
    const milestones = Object.keys(labels).map((f) => ({ label: labels[f], done: flags.has(f) }));

    return {
      chapter: {
        id: ch.id,
        code: ch.code,
        title: ch.title,
        place: ch.place,
        tagline: ch.tagline,
        brief: ch.brief,
        illustration: ch.illustration,
        turns: ch.turns,
        objectives: objectives,
        milestones: milestones,
      },
      turn: Math.min(state.turn, ch.turns + 1),
      turns: ch.turns,
      progress: round1(Math.min(1, (state.turn - 1) / ch.turns) * 100),
      difficulty: state.difficulty,
      difficulty_name: (DATA.difficulties[state.difficulty] || {}).name || "标准",
      resources: resList,
      items: items,
      flags: state.flags,
      event: eventView,
      ending: ending,
      last: state.last || null,
      phase: state.phase,
      log: state.history.slice(-30),
    };
  }

  function chapterList(profile) {
    return DATA.order.map((cid) => {
      const ch = getChapter(cid);
      const best = (profile.results || {})[String(cid)] || null;
      const unlocked = (profile.unlocked || [1]).indexOf(cid) >= 0;
      return {
        id: cid,
        code: ch.code,
        title: ch.title,
        place: ch.place,
        tagline: ch.tagline,
        illustration: ch.illustration,
        hidden: !!ch.hidden,
        unlocked: unlocked,
        best: best,
        turns: ch.turns,
      };
    });
  }

  /* ---------------- 成就与档案 ---------------- */

  function recordProgress(profile, state) {
    if (!profile.choice_log) profile.choice_log = {};
    Object.keys(state.choice_log || {}).forEach((evId) => {
      if (!profile.choice_log[evId]) profile.choice_log[evId] = {};
      Object.keys(state.choice_log[evId]).forEach((name) => {
        profile.choice_log[evId][name] = state.choice_log[evId][name];
      });
    });
    const seen = new Set(profile.items_seen || []);
    (state.items || []).forEach((it) => seen.add(it));
    profile.items_seen = Array.from(seen).sort();
  }

  function refreshUnlocks(profile) {
    if (!profile.unlocked) profile.unlocked = [1];
    if (!profile.results) profile.results = {};
    const unlocked = new Set(profile.unlocked);
    [2, 3, 4].forEach((cid) => {
      const r = profile.results[String(cid - 1)];
      if (r === "survive" || r === "perfect") unlocked.add(cid);
    });
    const allPerfect = [1, 2, 3, 4].every((cid) => profile.results[String(cid)] === "perfect");
    if (allPerfect) unlocked.add(5);
    profile.unlocked = Array.from(unlocked).sort((a, b) => a - b);
  }

  function checkAchievements(state, profile, ending) {
    const ch = getChapter(state.chapter);
    const flags = new Set(state.flags);
    const results = profile.results || {};
    const gained = [];

    if (ending === "survive" || ending === "perfect") gained.push("ach_first_clear");
    [1, 2, 3, 4].forEach((cid) => {
      if (results[String(cid)] === "perfect") gained.push("ach_ch" + cid + "_perfect");
    });
    if ([1, 2, 3, 4].every((cid) => results[String(cid)] === "perfect")) gained.push("ach_all_perfect");
    if (ch.id === 5 && (ending === "survive" || ending === "perfect")) gained.push("ach_final");

    const died = Array.from(flags).some((f) => f.endsWith("_dead"))
      || (ch.id === 1 && !flags.has("crew_all_alive"));
    if ((ending === "survive" || ending === "perfect") && !died) gained.push("ach_no_death");

    if (ch.id === 2 && (ending === "survive" || ending === "perfect")) {
      if (flags.has("refused_outsiders") && flags.has("gate_answered")) gained.push("ach_cold_heart");
      if (flags.has("took_outsiders")) gained.push("ach_good_samaritan");
    }
    const low = Object.keys(state.resources).some((k) => state.resources[k] <= 5);
    if ((ending === "survive" || ending === "perfect") && low) gained.push("ach_saving");
    if ((ending === "survive" || ending === "perfect") && new Set(state.items).size >= 8) gained.push("ach_hoarder");
    if (ch.id === 4 && flags.has("opened_door")) gained.push("ach_deep");
    if ((profile.seen_events || []).length >= 100) gained.push("ach_all_events");
    if (state.difficulty === "despair" && (ending === "survive" || ending === "perfect")) gained.push("ach_despair");
    if ((profile.plays || 0) >= 10) gained.push("ach_survivor_3");

    const valid = new Set(DATA.achievements.map((a) => a.id));
    return Array.from(new Set(gained)).filter((a) => valid.has(a));
  }

  function recordFinish(state, profile) {
    const ch = getChapter(state.chapter);
    const ending = state.ending;
    if (!ending) return [];

    profile.plays = (profile.plays || 0) + 1;
    if (!profile.results) profile.results = {};
    const prev = profile.results[String(ch.id)];
    const rank = { fail: 0, survive: 1, perfect: 2 };
    const cur = rank[ending] === undefined ? 0 : rank[ending];
    const old = rank[prev] === undefined ? -1 : rank[prev];
    if (cur >= old) profile.results[String(ch.id)] = ending;

    const endings = new Set(profile.endings || []);
    endings.add(ch.id + ":" + ending);
    profile.endings = Array.from(endings).sort();

    const seen = new Set(profile.seen_events || []);
    (state.used || []).forEach((id) => seen.add(id));
    profile.seen_events = Array.from(seen).sort();

    recordProgress(profile, state);
    refreshUnlocks(profile);

    const got = checkAchievements(state, profile, ending);
    const have = new Set(profile.achievements || []);
    const gained = got.filter((a) => !have.has(a));
    profile.achievements = Array.from(new Set(Array.from(have).concat(gained))).sort();
    return gained;
  }

  function achievementsView(profile) {
    const have = new Set(profile.achievements || []);
    return DATA.achievements.map((a) => Object.assign({}, a, { got: have.has(a.id) }));
  }

  function endingHint(ch, key) {
    if (key === "fail") return "任意一项资源归零，或没撑到最后一回合。";
    if (key === "survive") return "打完第 " + ch.turns + " 回合且没有失败。";
    const parts = ["本章目标全部达成"];
    const m = ch.perfect_min;
    if (m) parts.push(Object.keys(ch.resources).map((k) => ch.resources[k].name + "≥" + m).join("、"));
    const extra = ch.perfect_res || {};
    Object.keys(extra).forEach((k) => parts.push(ch.resources[k].name + "≥" + extra[k]));
    return "存活通关，且" + parts.join("，") + "。";
  }

  function galleryView(profile) {
    const seen = new Set(profile.seen_events || []);
    const endingsHave = new Set(profile.endings || []);
    const choiceLog = profile.choice_log || {};
    const chapters = [];
    let choicesTotal = 0;
    let choicesGot = 0;

    DATA.order.forEach((cid) => {
      const ch = getChapter(cid);
      const events = ch.events.map((e) => {
        const picked = choiceLog[e.id] || {};
        const choices = e.choices.map((c) => {
          choicesTotal += 1;
          if (picked[c.name] !== undefined) choicesGot += 1;
          return {
            name: c.name,
            chosen: picked[c.name] !== undefined,
            text: picked[c.name] || "",
            need: ((((c.req || {}).items) || [])).join("、"),
          };
        });
        return {
          id: e.id,
          title: e.title,
          body: e.body,
          seen: seen.has(e.id),
          choices: choices,
          picked_count: Object.keys(picked).length,
        };
      });
      const endings = Object.keys(ch.endings).map((key) => {
        const e = ch.endings[key];
        const got = endingsHave.has(cid + ":" + key);
        return {
          key: key,
          fan: { fail: "失败", survive: "存活", perfect: "完美" }[key] || key,
          name: e.name,
          text: got ? e.text : "解锁后显示这段结局正文。",
          got: got,
          hint: endingHint(ch, key),
          img: "ch" + cid + "_" + key + ".jpg",
          art: "ch" + cid + "_" + key + ".jpg",
        };
      });
      const unlocked = (profile.unlocked || [1]).indexOf(cid) >= 0;
      chapters.push({
        id: cid,
        title: ch.title,
        place: ch.place || "",
        unlocked: unlocked,
        unlock_hint: unlocked ? "" : (cid === 5 ? "四章全部完美通关后开启" : "以存活或更好成绩走完第 " + (cid - 1) + " 章后开启"),
        events: events,
        endings: endings,
        seen_count: events.filter((e) => e.seen).length,
        total: events.length,
        endings_got: endings.filter((e) => e.got).length,
      });
    });

    return {
      chapters: chapters,
      seen_total: seen.size,
      event_total: allEvents().length,
      endings_total: chapters.reduce((n, c) => n + c.endings.length, 0),
      endings_got: chapters.reduce((n, c) => n + c.endings_got, 0),
      choices_total: choicesTotal,
      choices_got: choicesGot,
    };
  }

  let ITEM_SRC = null;

  function itemSources() {
    if (ITEM_SRC) return ITEM_SRC;
    const src = {};
    DATA.order.forEach((cid) => {
      const ch = getChapter(cid);
      (ch.start_items || []).forEach((name) => {
        (src[name] = src[name] || []).push("第" + cid + "章「" + ch.title + "」起始装备");
      });
      ch.events.forEach((e) => {
        e.choices.forEach((c) => {
          (c.items_add || []).forEach((name) => {
            (src[name] = src[name] || []).push("第" + cid + "章事件「" + e.title + "」");
          });
        });
      });
    });
    ITEM_SRC = src;
    return src;
  }

  function itemsView(profile) {
    const have = new Set(profile.items_seen || []);
    const src = itemSources();
    return Object.keys(DATA.items).map((name) => {
      const meta = DATA.items[name];
      return Object.assign({ name: name }, meta, { got: have.has(name), sources: src[name] || [] });
    });
  }

  /* ---------------- 接口（与 Flask 版返回结构一致） ---------------- */

  function recordIfFinished(state) {
    if (state.phase !== "ended" || state.recorded) return [];
    state.recorded = true;
    const profile = loadProfile();
    const gainedIds = recordFinish(state, profile);
    saveProfile(profile);
    const map = {};
    DATA.achievements.forEach((a) => {
      map[a.id] = a;
    });
    return gainedIds.filter((id) => map[id]).map((id) => map[id]);
  }

  function apiBootstrap() {
    const profile = loadProfile();
    refreshUnlocks(profile);
    saveProfile(profile);
    const state = loadRun();
    let runSummary = null;
    if (state && state.phase === "play") {
      const ch = getChapter(state.chapter);
      runSummary = { chapter: state.chapter, title: ch.title, turn: state.turn, turns: ch.turns };
    }
    return {
      ok: true,
      version: DATA.version,
      client: { label: "本浏览器（存档自动保存在这台设备）", slot: "local" },
      chapters: chapterList(profile),
      difficulties: Object.keys(DATA.difficulties).map((k) => Object.assign({ key: k }, DATA.difficulties[k])),
      default_difficulty: profile.difficulty || DATA.default_difficulty,
      profile: {
        plays: profile.plays || 0,
        unlocked: profile.unlocked || [1],
        results: profile.results || {},
        achievements: profile.achievements || [],
        endings: profile.endings || [],
      },
      achievements: achievementsView(profile),
      gallery: galleryView(profile),
      items: itemsView(profile),
      has_run: !!runSummary,
      run_summary: runSummary,
    };
  }

  function apiStart(payload) {
    const profile = loadProfile();
    refreshUnlocks(profile);
    const chapterId = parseInt(payload.chapter || 1, 10);
    let difficulty = payload.difficulty || profile.difficulty || DATA.default_difficulty;
    if (!DATA.difficulties[difficulty]) difficulty = DATA.default_difficulty;
    if ((profile.unlocked || [1]).indexOf(chapterId) < 0) {
      return { ok: false, error: "该章节尚未解锁" };
    }
    profile.difficulty = difficulty;
    saveProfile(profile);
    const state = newState(chapterId, difficulty);
    saveRun(state);
    return { ok: true, state: view(state) };
  }

  function apiResume() {
    const state = loadRun();
    if (!state) return { ok: false, error: "没有可继续的对局" };
    const gained = recordIfFinished(state);
    saveRun(state);
    return { ok: true, state: view(state), gained: gained };
  }

  function apiChoice(payload) {
    const state = loadRun();
    if (!state) return { ok: false, error: "当前没有进行中的对局" };
    const result = choose(state, parseInt(payload.index, 10));
    if (!result.ok) return { ok: false, error: result.error || "无法执行该选项" };
    const profile = loadProfile();
    recordProgress(profile, state);
    saveProfile(profile);
    const gained = recordIfFinished(state);
    saveRun(state);
    return { ok: true, state: view(state), gained: gained };
  }

  function apiAbandon() {
    clearRun();
    return { ok: true };
  }

  function apiReset() {
    clearRun();
    saveProfile(clone(DEFAULT_PROFILE));
    return { ok: true };
  }

  function apiGallery() {
    const profile = loadProfile();
    return {
      ok: true,
      gallery: galleryView(profile),
      achievements: achievementsView(profile),
      items: itemsView(profile),
    };
  }

  const API = {
    bootstrap: apiBootstrap,
    start: apiStart,
    resume: apiResume,
    choice: apiChoice,
    abandon: apiAbandon,
    reset: apiReset,
    gallery: apiGallery,
  };

  function handle(path, payload) {
    const name = String(path || "").split("?")[0].split("/").filter(Boolean).pop();
    const fn = API[name];
    if (!fn) return { ok: false, error: "未知接口：" + path };
    try {
      return fn(payload || {});
    } catch (err) {
      return { ok: false, error: (err && err.name ? err.name + ": " : "") + (err && err.message ? err.message : String(err)) };
    }
  }

  global.SB = {
    ready: function () {
      if (DATA) return Promise.resolve(DATA);
      // 优先用内嵌数据（<script src="game-data.js"> 写入 window.SB_GAME_DATA），
      // 这样即使浏览器/网络屏蔽了 fetch 或 .json 请求，游戏也能开局。
      if (global.SB_GAME_DATA) {
        DATA = global.SB_GAME_DATA;
        return Promise.resolve(DATA);
      }
      if (!loading) {
        loading = fetch("game.json", { cache: "no-store" })
          .then((r) => {
            if (!r.ok) throw new Error("HTTP " + r.status);
            return r.json();
          })
          .then((d) => {
            DATA = d;
            return d;
          });
      }
      return loading;
    },
    handle: handle,
    view: view,
    loadRun: loadRun,
    loadProfile: loadProfile,
  };
})(window);
