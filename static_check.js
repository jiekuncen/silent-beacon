/* 纯前端引擎自检：不依赖浏览器，用 node 跑完整对局，验证规则与 Python 版一致。

   node tools/static_check.js
*/

const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
const store = new Map();

global.window = global;
global.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};
global.fetch = (url) =>
  Promise.resolve({
    ok: true,
    json: () => Promise.resolve(JSON.parse(fs.readFileSync(path.join(ROOT, "web_static", url), "utf-8"))),
  });

const code = fs.readFileSync(path.join(ROOT, "web_static/static/js/engine.js"), "utf-8");
eval(code);

const DATA = eval("0"); // 占位，下面通过 SB.ready 拿数据

function fail(msg) {
  console.error("✗ " + msg);
  process.exitCode = 1;
}

(async () => {
  const data = await SB.ready();
  const chapters = data.chapters;

  /* 1) 数据口径 */
  let events = 0;
  let choices = 0;
  let gatedEvents = 0;
  let gatedChoices = 0;
  data.order.forEach((cid) => {
    const ch = chapters[String(cid)];
    events += ch.events.length;
    ch.events.forEach((ev) => {
      choices += ev.choices.length;
      let hasGate = false;
      ev.choices.forEach((c) => {
        const items = (c.req || {}).items || [];
        if (items.length) {
          gatedChoices += 1;
          hasGate = true;
        }
      });
      if (hasGate) gatedEvents += 1;
    });
  });
  console.log(`事件 ${events} / 选项 ${choices} / 含道具要求的事件 ${gatedEvents} / 需要道具的选项 ${gatedChoices}`);
  if (events !== 118) fail(`事件数不是 118，而是 ${events}`);
  if (gatedEvents !== 45) fail(`含道具要求的事件不是 45，而是 ${gatedEvents}`);
  if (gatedChoices !== 52) fail(`需要道具的选项不是 52，而是 ${gatedChoices}`);

  /* 2) 随机跑对局：每次抽到的事件，其所有选项的道具要求都必须已满足 */
  let plays = 0;
  let ended = 0;
  let violations = 0;
  let unknownChoice = 0;
  const endings = { fail: 0, survive: 0, perfect: 0 };

  for (let round = 0; round < 400; round += 1) {
    store.clear();
    const cid = (round % 5) + 1;
    // 直接构造解锁状态，避免被前置章节卡住
    const p = { ...JSON.parse(JSON.stringify({
      version: 1, difficulty: "standard", unlocked: [1, 2, 3, 4, 5], results: {},
      endings: [], achievements: [], plays: 0, seen_events: [], choice_log: {}, items_seen: [], updated: "",
    })) };
    store.set("sb_profile_v2", JSON.stringify(p));

    const started = SB.handle("/api/start", { chapter: cid, difficulty: ["cruise", "standard", "despair"][round % 3] });
    if (!started.ok) {
      fail(`开局失败（第 ${cid} 章）：${started.error}`);
      break;
    }
    plays += 1;
    let state = SB.loadRun();
    let guard = 0;
    while (state.phase === "play" && guard < 200) {
      guard += 1;
      const ch = chapters[String(state.chapter)];
      const ev = ch.events.find((e) => e.id === state.event);
      if (!ev) {
        fail("抽到了不存在的事件 id：" + state.event);
        break;
      }
      for (const c of ev.choices) {
        for (const it of (c.req || {}).items || []) {
          if (state.items.indexOf(it) < 0) {
            violations += 1;
            console.log(`  违规：第${cid}章「${ev.title}」需要「${it}」却没有，说明门槛失效`);
          }
        }
      }
      const v = SB.view(state);
      const usable = v.event.choices.filter((c) => !c.locked);
      if (!usable.length) {
        unknownChoice += 1;
        break;
      }
      const pick = usable[Math.floor(Math.random() * usable.length)];
      const res = SB.handle("/api/choice", { index: pick.index });
      if (!res.ok) {
        fail(`选项执行失败：${res.error}`);
        break;
      }
      state = SB.loadRun();
    }
    if (state.phase === "ended") {
      ended += 1;
      endings[state.ending] = (endings[state.ending] || 0) + 1;
    }
  }

  console.log(`跑了 ${plays} 局，正常收局 ${ended} 局：失败 ${endings.fail} / 存活 ${endings.survive} / 完美 ${endings.perfect}`);
  if (violations) fail(`道具门槛被违反 ${violations} 次`);
  if (unknownChoice) fail(`有 ${unknownChoice} 次抽到整题不可选的事件`);
  if (ended !== plays) fail(`有 ${plays - ended} 局没能收局`);

  /* 3) 图鉴 / 成就 / 道具 的统计口径 */
  store.clear();
  const boot = SB.handle("/api/bootstrap", {});
  const g = boot.gallery;
  console.log(`图鉴：事件 ${g.seen_total}/${g.event_total} · 结局 ${g.endings_got}/${g.endings_total} · 选项 ${g.choices_got}/${g.choices_total} · 成就 ${boot.achievements.length} · 道具 ${boot.items.length}`);
  if (g.event_total !== 118) fail("图鉴事件总数不对：" + g.event_total);
  if (g.endings_total !== 15) fail("图鉴结局总数不对：" + g.endings_total);
  if (g.choices_total !== 354) fail("图鉴选项总数不对：" + g.choices_total);
  if (boot.achievements.length !== 16) fail("成就数量不对：" + boot.achievements.length);
  if (boot.items.length !== 17) fail("道具数量不对：" + boot.items.length);

  /* 4) 每个结局都配了图 */
  let missingArt = 0;
  g.chapters.forEach((ch) => {
    ch.endings.forEach((e) => {
      if (!fs.existsSync(path.join(ROOT, "web_static", e.img))) {
        missingArt += 1;
        console.log("  缺图：" + e.img);
      }
    });
  });
  if (missingArt) fail(`缺 ${missingArt} 张结局图`);

  /* 5) 按顺序打通关：验证“通关上一章才解锁下一章”和隐藏章的解锁链路 */
  store.clear();
  const unlockTrace = [];
  for (let cid = 1; cid <= 4; cid += 1) {
    const boot0 = SB.handle("/api/bootstrap", {});
    if (!boot0.profile.unlocked.includes(cid)) {
      fail(`第 ${cid} 章没解锁，链路断了（已解锁：${boot0.profile.unlocked.join(",")}）`);
      break;
    }
    let best = null;
    for (let attempt = 0; attempt < 8; attempt += 1) {
      SB.handle("/api/start", { chapter: cid, difficulty: "cruise" });
      let st = SB.loadRun();
      let guard = 0;
      while (st.phase === "play" && guard < 200) {
        guard += 1;
        const v = SB.view(st);
        const usable = v.event.choices.filter((c) => !c.locked);
        // 有能拿道具的先拿，其次随便选一个，尽量活下来
        const pick = usable.find((c) => c.grants && c.grants.length) || usable[0];
        SB.handle("/api/choice", { index: pick.index });
        st = SB.loadRun();
      }
      best = st.ending;
      if (st.ending !== "fail") break;
    }
    unlockTrace.push(`第${cid}章:${best}`);
    if (best === "fail") {
      fail(`第 ${cid} 章 8 次都没能通关，解锁链路无法继续`);
      break;
    }
  }
  const after = SB.handle("/api/bootstrap", {});
  console.log("逐章通关结果：" + unlockTrace.join(" / "));
  console.log(`累计游玩 ${after.profile.plays} 次 · 解锁章节 ${after.profile.unlocked.join(",")} · 成就 ${after.profile.achievements.length} 个 · 结局收集 ${after.profile.endings.length}`);
  if (after.profile.plays < 4) fail("游玩次数没有累计");
  if (!after.profile.unlocked.includes(4)) fail("第四关没有按预期解锁");
  if (after.profile.unlocked.includes(5)) fail("隐藏终章不该在四章未全完美时解锁");

  // 强行把四章都记成完美，隐藏章应当开启；再实际打一局终章
  const prof = JSON.parse(store.get("sb_profile_v2"));
  prof.results = { 1: "perfect", 2: "perfect", 3: "perfect", 4: "perfect" };
  store.set("sb_profile_v2", JSON.stringify(prof));
  const hidden = SB.handle("/api/bootstrap", {});
  if (!hidden.profile.unlocked.includes(5)) fail("四章全完美后隐藏终章仍未解锁");
  SB.handle("/api/start", { chapter: 5, difficulty: "cruise" });
  let st5 = SB.loadRun();
  let guard5 = 0;
  while (st5.phase === "play" && guard5 < 200) {
    guard5 += 1;
    const v = SB.view(st5);
    const usable = v.event.choices.filter((c) => !c.locked);
    SB.handle("/api/choice", { index: usable[0].index });
    st5 = SB.loadRun();
  }
  console.log(`隐藏终章一局：${st5.ending}（回合 ${st5.turn}）· 成就 ${SB.handle("/api/bootstrap", {}).profile.achievements.length} 个`);
  if (!st5.ending) fail("隐藏终章没有收局");

  console.log(process.exitCode ? "\n有失败项，见上面 ✗" : "\n全部通过");
})();
