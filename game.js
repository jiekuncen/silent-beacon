/* ============================================================
   沉默的四方 · 前端
   所有规则都在 Python 端，这里只负责渲染与交互。
   ============================================================ */

const $ = (sel) => document.querySelector(sel);
const app = {
  boot: null,
  view: null,
  screen: "home",
  difficulty: "standard",
  tab: "gallery",
};

/* ---------------- 基础工具 ---------------- */

/* 每个浏览器一个玩家令牌：公网访问时分档，谁也覆盖不了别人的存档 */
function playerToken() {
  try {
    let t = localStorage.getItem("sb_player");
    if (!t || !/^[a-z0-9]{8,24}$/.test(t)) {
      const buf = new Uint8Array(10);
      (window.crypto || window.msCrypto).getRandomValues(buf);
      t = Array.from(buf, (b) => b.toString(16).padStart(2, "0")).join("");
      localStorage.setItem("sb_player", t);
    }
    return t;
  } catch (e) {
    return "";
  }
}

async function api(path, options) {
  let body = {};
  try {
    body = options && options.body ? JSON.parse(options.body) : {};
  } catch (e) {
    body = {};
  }
  try {
    await SB.ready();
  } catch (e) {
    return { ok: false, error: "读取 data/game.json 失败：" + e.message };
  }
  return SB.handle(path, body);
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function toast(text, kind) {
  const el = document.createElement("div");
  el.className = "toast" + (kind ? " " + kind : "");
  el.textContent = text;
  $("#toast-area").appendChild(el);
  setTimeout(() => {
    el.style.transition = "opacity .3s, transform .3s";
    el.style.opacity = "0";
    el.style.transform = "translateY(6px)";
    setTimeout(() => el.remove(), 320);
  }, kind === "err" ? 4200 : 3000);
}

/* 图片缺失时降级为渐变底，避免出现破图 */
function guardImages(root) {
  (root || document).querySelectorAll("img").forEach((img) => {
    const hide = () => { img.style.display = "none"; };
    if (img.dataset.guarded) {
      if (img.complete && img.naturalWidth === 0) hide();
      return;
    }
    img.dataset.guarded = "1";
    if (img.complete && img.naturalWidth === 0) hide();
    img.addEventListener("error", hide);
  });
}

/* ---------------- 首页 ---------------- */

function renderHome() {
  const b = app.boot;
  const achGot = (b.profile.achievements || []).length;
  const perfects = Object.values(b.profile.results || {}).filter((r) => r === "perfect").length;
  const seen = b.gallery.seen_total;

  $("#hero-stats").innerHTML = `
    <span class="stat-chip">已解锁章节 <b>${b.profile.unlocked.length}</b>/5</span>
    <span class="stat-chip">结局 <b>${b.gallery.endings_got}</b>/${b.gallery.endings_total}</span>
    <span class="stat-chip">完美通关 <b>${perfects}</b>/4</span>
    <span class="stat-chip">事件图鉴 <b>${seen}</b>/${b.gallery.event_total}</span>
    <span class="stat-chip">选项结果 <b>${b.gallery.choices_got}</b>/${b.gallery.choices_total}</span>
    <span class="stat-chip">成就 <b>${achGot}</b>/${b.achievements.length}</span>
    <span class="stat-chip">累计游玩 <b>${b.profile.plays}</b> 次</span>
    <span class="stat-chip">存档 <b>${esc((b.client && b.client.label) || "本机")}</b></span>`;

  // 章节卡片
  $("#chapter-grid").innerHTML = b.chapters.map((c) => {
    const badge = c.best === "perfect" ? '<span class="badge perfect">完美</span>'
      : c.best === "survive" ? '<span class="badge survive">存活</span>'
        : c.best === "fail" ? '<span class="badge fail">失败</span>' : "";
    const lock = !c.unlocked;
    const lockText = lock
      ? (c.id === 5 ? '<span class="badge lock">四章全完美后解锁</span>' : '<span class="badge lock">需先通关上一章</span>')
      : "";
    return `
      <article class="ch-card ${lock ? "locked" : ""} ${c.hidden ? "hidden-ch" : ""}" data-chapter="${c.id}">
        <div class="ch-thumb">
          <span class="ch-code">${esc(c.code)}</span>
          <img src="${esc(c.illustration)}" alt="${esc(c.title)}">
        </div>
        <div class="ch-body">
          <h4>${c.hidden ? "隐藏 · " : ""}${esc(c.title)}</h4>
          <p class="ch-place">${esc(c.place)}</p>
          <p class="ch-tag">${esc(c.tagline)}</p>
          <div class="ch-foot">
            <span>${c.turns} 回合</span>
            <span>${badge}${lockText}</span>
          </div>
        </div>
      </article>`;
  }).join("");

  $("#chapter-grid").querySelectorAll(".ch-card").forEach((card) => {
    card.addEventListener("click", () => {
      const id = Number(card.dataset.chapter);
      const meta = app.boot.chapters.find((c) => c.id === id);
      if (!meta.unlocked) {
        toast(meta.id === 5 ? "隐藏终章需要四章全部完美通关。" : "先活着走完上一章，这扇门才会打开。", "err");
        return;
      }
      if (app.boot.has_run) {
        const run = app.boot.run_summary;
        if (!confirm(`当前还有一局未完成（${run.title} · 第 ${run.turn} 回合）。\n开新局会覆盖它，继续？`)) return;
      }
      startChapter(id);
    });
  });

  // 难度
  $("#diff-block").innerHTML = b.difficulties.map((d) => `
    <button class="diff-btn ${d.key === app.difficulty ? "on" : ""}" data-diff="${d.key}">${esc(d.name)}</button>
  `).join("");
  $("#diff-block").querySelectorAll(".diff-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      app.difficulty = btn.dataset.diff;
      renderHome();
    });
  });
  const cur = b.difficulties.find((d) => d.key === app.difficulty);
  $("#diff-desc").textContent = cur ? cur.desc : "";

  // 继续对局
  if (b.has_run && b.run_summary) {
    const r = b.run_summary;
    $("#resume-block").innerHTML = `
      <span class="resume-info">${esc(r.title)} · 第 <b>${r.turn}</b>/${r.turns} 回合</span>
      <button class="btn primary" id="btn-resume">继续这一局</button>
      <button class="btn ghost" id="btn-discard">放弃</button>`;
    $("#btn-resume").addEventListener("click", resumeRun);
    $("#btn-discard").addEventListener("click", async () => {
      if (!confirm("确定放弃当前这一局？进度会丢失，档案里的成绩不受影响。")) return;
      await api("/api/abandon", { method: "POST", body: "{}" });
      await refreshBoot();
      toast("已放弃当前对局");
    });
  } else {
    $("#resume-block").innerHTML = `<span class="muted">没有进行中的对局。选一章开始。</span>`;
  }

  // 顶栏中间信息
  $("#topbar-mid").innerHTML = `SECTOR <b>${b.profile.unlocked.length}</b>/5 · 难度 <b>${esc(app.difficulty)}</b> · 已收录事件 <b>${seen}</b>/${b.gallery.event_total}`;

  guardImages($("#screen-home"));
  showScreen("home");
}

function showScreen(name) {
  app.screen = name;
  $("#screen-home").classList.toggle("hidden", name !== "home");
  $("#screen-game").classList.toggle("hidden", name !== "game");
  $("#btn-home").style.visibility = name === "home" ? "hidden" : "visible";
}

async function refreshBoot() {
  const data = await api("/api/bootstrap");
  if (data.ok) {
    app.boot = data;
    if (!app.difficulty || app.difficulty === "standard") app.difficulty = data.default_difficulty || "standard";
  }
}

/* ---------------- 开局 / 继续 ---------------- */

async function startChapter(id) {
  const data = await api("/api/start", {
    method: "POST",
    body: JSON.stringify({ chapter: id, difficulty: app.difficulty }),
  });
  if (!data.ok) return;
  app.view = data.state;
  renderGame(data.gained);
}

async function resumeRun() {
  const data = await api("/api/resume");
  if (!data.ok) return;
  app.view = data.state;
  renderGame(data.gained);
}

/* ---------------- 游戏界面 ---------------- */

function renderGame(gained) {
  const v = app.view;
  const ch = v.chapter;

  $("#game-code").textContent = `${ch.code} · ${ch.place}`;
  $("#game-title").textContent = ch.title;
  $("#game-art").src = `${ch.illustration || "ch1.jpg"}`;
  $("#game-art-cap").textContent = ch.tagline || ch.place;
  $("#turn-label").textContent = `TURN ${String(v.turn).padStart(2, "0")}/${v.turns}`;
  $("#progress-fill").style.width = v.progress + "%";
  $("#progress-text").textContent = `${Math.round(v.progress)}%`;

  // 资源
  $("#res-list").innerHTML = v.resources.map((r) => `
    <div class="res-item ${r.state === "danger" ? "danger" : ""}">
      <div class="res-top">
        <span class="res-name">${esc(r.name)}<small>${esc(r.short)}</small></span>
        <span class="res-val">${r.value}<span>/${r.max}</span></span>
      </div>
      <div class="bar"><i style="width:${r.pct}%"></i><div class="ticks"></div></div>
    </div>`).join("");

  // 目标 + 里程碑
  const objHtml = ch.objectives.map((o) => `
    <li class="${o.done ? "done" : ""}"><span class="tick">✓</span><span>${esc(o.label)}</span></li>`).join("");
  const msHtml = (ch.milestones || []).map((m) => `
    <li class="milestone ${m.done ? "done" : ""}"><span class="tick">✓</span><span>${esc(m.label)}</span></li>`).join("");
  $("#objective-list").innerHTML = objHtml + msHtml;

  // 背包
  $("#item-count").textContent = v.items.length ? `${v.items.length} 类` : "";
  $("#item-list").innerHTML = v.items.length
    ? v.items.map((it) => `
        <span class="item-chip" title="${esc(it.desc)}">
          <span>${it.icon}</span>${esc(it.name)}${it.count > 1 ? `<span class="n">×${it.count}</span>` : ""}
        </span>`).join("")
    : `<span class="empty">背包是空的。缺工具时，有些事（选择题）暂时不会找上你。</span>`;

  // 上一回合结果
  const last = v.last;
  let html = "";
  if (last) {
    const names = {};
    v.resources.forEach((r) => { names[r.key] = r.short || r.name; });
    const deltas = Object.entries(last.deltas || {}).filter(([, d]) => d !== 0).map(([k, d]) => `
      <span class="delta ${d > 0 ? "up" : "down"}">${d > 0 ? "+" : ""}${d} ${esc(names[k] || k)}</span>`).join("");
    html += `
      <div class="result-box">
        <p class="rb-head">上一回合 · ${esc(last.event)}</p>
        <p class="rb-choice">▶ ${esc(last.choice)}</p>
        <p class="rb-text">${esc(last.result)}</p>
        <div class="deltas">${deltas}</div>
      </div>`;
  }

  // 当前事件或结局
  if (v.event) {
    const ev = v.event;
    html += `
      <div class="event-card">
        <p class="event-index">EVENT · ${String(v.turn).padStart(2, "0")}/${v.turns}</p>
        <h3>${esc(ev.title)}</h3>
        <p class="event-body">${esc(ev.body)}</p>
        <div class="choices">
          ${ev.choices.map((c) => `
            <button class="choice ${c.locked ? "locked" : ""}" data-index="${c.index}" data-slot="${c.slot}" data-need="${esc(c.reason || "")}">
              <span class="ci">${c.slot}</span>
              <span class="ct">${esc(c.name)}${c.locked ? `<span class="lock-reason">🔒 ${esc(c.reason)}</span>` : ""}</span>
              ${c.req_items && c.req_items.length ? `<span class="tag need">需要 ${c.req_items.map((it) => "「" + esc(it) + "」").join("")}</span>` : ""}
              ${c.grants && c.grants.length ? `<span class="tag gain">可得 ${c.grants.map(esc).join(" · ")}</span>` : ""}
              ${c.risky ? '<span class="tag risk">风险</span>' : ""}
            </button>`).join("")}
        </div>
      </div>`;
  } else if (v.ending) {
    html += `<div class="event-card"><p class="event-index">FINAL</p><h3>本局结束</h3>
      <p class="event-body">${esc(v.ending.text)}</p></div>`;
  }

  $("#event-wrap").innerHTML = html;

  // 日志
  $("#log-list").innerHTML = (v.log || []).slice().reverse().map((row) => `
    <div class="log-row"><span class="lt">T${String(row.turn).padStart(2, "0")}</span>
      <span><span class="lc">${esc(row.event)}</span> — ${esc(row.choice)}</span></div>`).join("")
    || `<span class="empty">还没有记录。</span>`;

  $("#event-wrap").querySelectorAll(".choice").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.classList.contains("locked")) {
        toast(btn.dataset.need || "这个选项暂时不可选。", "err");
        return;
      }
      choose(Number(btn.dataset.index));
    });
  });

  showScreen("game");
  $("#screen-game").scrollIntoView({ block: "start" });

  if (gained && gained.length) {
    gained.forEach((a, i) => setTimeout(() => toast(`成就解锁 ${a.icon} ${a.name}`, "ach"), 400 + i * 700));
  }

  if (v.ending) setTimeout(() => showEnding(), 380);
}

function choose(index) {
  const btns = $("#event-wrap").querySelectorAll(".choice");
  btns.forEach((b) => (b.disabled = true));
  api("/api/choice", { method: "POST", body: JSON.stringify({ index }) }).then((data) => {
    if (!data.ok) {
      renderGame();
      return;
    }
    app.view = data.state;
    renderGame(data.gained);
  });
}

/* ---------------- 结局 ---------------- */

function showEnding() {
  const v = app.view;
  const e = v.ending;
  if (!e) return;
  const obj = v.chapter.objectives.map((o) => `
    <span class="badge ${o.done ? "perfect" : "lock"}">${o.done ? "✓" : "—"} ${esc(o.label)}</span>`).join("");
  const nextChapter = app.boot.chapters.find((c) => c.id === v.chapter.id + 1);
  const canNext = nextChapter && nextChapter.unlocked;

  $("#overlay-ending").innerHTML = `
    <div class="ending-card ${e.key}">
      <div class="ending-art">
        <img src="ch${v.chapter.id}_${e.key}.jpg" alt="${esc(e.name)}">
      </div>
      <p class="ending-key">${esc(v.chapter.code)} · 结局 · ${{ perfect: "PERFECT", survive: "SURVIVE", fail: "LOST" }[e.key] || ""}</p>
      <h2>${esc(e.name)}</h2>
      <p class="etext">${esc(e.text)}</p>
      <div class="ending-meta">${obj}</div>
      <div class="ending-actions">
        <button class="btn primary" id="btn-retry">重玩本章</button>
        ${canNext ? `<button class="btn primary" id="btn-next">进入 ${esc(nextChapter.title)}</button>` : ""}
        <button class="btn ghost" id="btn-back">返回章节</button>
      </div>
    </div>`;
  $("#overlay-ending").classList.remove("hidden");

  $("#btn-retry").addEventListener("click", () => {
    closeOverlay();
    startChapter(v.chapter.id);
  });
  const next = $("#btn-next");
  if (next) {
    next.addEventListener("click", () => {
      closeOverlay();
      startChapter(v.chapter.id + 1);
    });
  }
  $("#btn-back").addEventListener("click", async () => {
    closeOverlay();
    await refreshBoot();
    renderHome();
  });
}

function closeOverlay() {
  $("#overlay-ending").classList.add("hidden");
}

/* ---------------- 图鉴 / 成就 ---------------- */

function openModal() {
  const b = app.boot;
  const g = b.gallery;
  const ach = b.achievements;
  const items = b.items || [];
  const got = ach.filter((a) => a.got).length;
  const itemsGot = items.filter((i) => i.got).length;

  const summaryHtml = `
    <div class="gal-summary">
      <span>结局 <b>${g.endings_got}</b>/${g.endings_total}</span>
      <span>事件 <b>${g.seen_total}</b>/${g.event_total}</span>
      <span>选项结果 <b>${g.choices_got}</b>/${g.choices_total}</span>
      <span>成就 <b>${got}</b>/${ach.length}</span>
      <span>道具 <b>${itemsGot}</b>/${items.length}</span>
    </div>`;

  const galleryHtml = summaryHtml + g.chapters.map((ch) => `
    <div class="gal-chapter">
      <h3>${esc(ch.title)} <span>${ch.seen_count}/${ch.total} 事件 · 结局 ${ch.endings_got}/3</span></h3>
      ${ch.unlocked ? "" : `<p class="gal-lock-note">章还没开：${esc(ch.unlock_hint || "")}</p>`}
      <div class="gal-endings">
        ${ch.endings.map((e) => `
          <div class="gal-end ${e.got ? "got" : ""}">
            <div class="gal-end-img" ${e.got ? "" : 'data-locked="1"'}>
              ${e.got ? `<img src="${e.img}" alt="${esc(e.name)}" loading="lazy">` : '<span>未解锁</span>'}
              <em>${esc(e.fan)}</em>
              <span class="gal-end-tag ${e.got ? "on" : ""}">${e.got ? "已解锁" : "未解锁"}</span>
            </div>
            <h5>${esc(e.name)}</h5>
            <p>${esc(e.text)}</p>
            <p class="gal-end-hint">解锁条件：${esc(e.hint)}</p>
          </div>`).join("")}
      </div>
      <div class="gal-events">
        ${ch.events.map((e, i) => `
          <div class="gal-ev-block ${e.seen ? "seen" : ""}">
            <button class="gal-ev ${e.seen ? "seen" : ""}" data-ev="${esc(e.id)}" data-open="0"
              ${e.seen ? "" : `title="这个事件还没遇到，遇到后会在这里记录"`}>
              ${e.seen ? esc(e.title) : "？？？"}${e.seen ? `<i>${e.picked_count}/${e.choices.length}</i>` : `<i class="muted">未遇到</i>`}
            </button>
            ${e.seen ? `<div class="gal-ev-body hidden" id="ev-body-${esc(e.id)}">
              <p class="gal-body-text">${esc(e.body)}</p>
              ${e.choices.map((c) => `
                <div class="gal-choice ${c.chosen ? "chosen" : ""}">
                  <span class="gc-name">${c.chosen ? "✔ " : ""}${esc(c.name)}${c.need ? `<em>需要 ${esc(c.need)}</em>` : ""}</span>
                  ${c.chosen ? `<span class="gc-result">${esc(c.text)}</span>` : '<span class="gc-result muted">还没选过这项。</span>'}
                </div>`).join("")}
            </div>` : ""}
          </div>`).join("")}
      </div>
    </div>`).join("");

  const achHtml = `
    <p class="muted" style="margin:0 0 14px">已解锁 ${got}/${ach.length} 个成就 · 全部成就的条件都写在下面</p>
    <div class="ach-grid">
      ${ach.map((a) => `
        <div class="ach ${a.got ? "got" : ""}">
          <div class="ai">${a.got ? a.icon : "◇"}</div>
          <div>
            <h5>${esc(a.name)}<span class="gal-flag ${a.got ? "on" : ""}">${a.got ? "已解锁" : "未解锁"}</span></h5>
            <p>${esc(a.desc)}</p>
          </div>
        </div>`).join("")}
    </div>`;

  const itemHtml = `
    <p class="muted" style="margin:0 0 14px">已拿到 ${itemsGot}/${items.length} 件道具 · 没拿到的也写着能在哪一章拿到</p>
    <div class="item-grid">
      ${items.map((it) => `
        <div class="gal-item ${it.got ? "got" : ""}">
          <div class="gi">${it.got ? it.icon : "？"}</div>
          <div>
            <h5>${esc(it.name)}<span class="gal-flag ${it.got ? "on" : ""}">${it.got ? "已获得" : "未获得"}</span></h5>
            <p>${it.got ? esc(it.desc) : "还没拿到过这件东西。"}</p>
            <p class="gi-src">来路：${
              (it.sources && it.sources.length) ? esc(it.sources.slice(0, 2).join(" · ")) : "章节起始装备或事件选项"
            }</p>
          </div>
        </div>`).join("")}
    </div>`;

  $("#modal-card").innerHTML = `
    <div class="modal-head">
      <h2>档案 · 图鉴 · 成就</h2>
      <button class="btn ghost" id="btn-close-modal">关闭</button>
    </div>
    <div class="tabs">
      <button class="tab ${app.tab === "gallery" ? "on" : ""}" data-tab="gallery">事件与结局</button>
      <button class="tab ${app.tab === "ach" ? "on" : ""}" data-tab="ach">成就</button>
      <button class="tab ${app.tab === "items" ? "on" : ""}" data-tab="items">道具</button>
    </div>
    <div id="modal-body">${app.tab === "ach" ? achHtml : app.tab === "items" ? itemHtml : galleryHtml}</div>`;

  $("#modal").classList.remove("hidden");
  $("#btn-close-modal").addEventListener("click", () => $("#modal").classList.add("hidden"));
  $("#modal-card").querySelectorAll(".tab").forEach((t) => {
    t.addEventListener("click", () => {
      app.tab = t.dataset.tab;
      openModal();
    });
  });
  $("#modal-card").querySelectorAll(".gal-ev").forEach((btn) => {
    btn.addEventListener("click", () => {
      const body = $("#ev-body-" + btn.dataset.ev);
      if (!body) return;
      const open = btn.dataset.open === "1";
      btn.dataset.open = open ? "0" : "1";
      body.classList.toggle("hidden", open);
    });
  });
}

/* ---------------- 事件绑定 ---------------- */

$("#btn-gallery").addEventListener("click", async () => {
  const data = await api("/api/gallery");
  if (data.ok) {
    app.boot.gallery = data.gallery;
    app.boot.achievements = data.achievements;
    app.boot.items = data.items;
  }
  openModal();
});

$("#btn-home").addEventListener("click", async () => {
  if (app.view && app.view.phase === "play" && !confirm("返回章节选择？本局已自动存档，可以之后继续。")) return;
  await refreshBoot();
  renderHome();
});

$("#btn-reset").addEventListener("click", async () => {
  if (!confirm("清空所有存档：章节解锁、结局收集、成就、图鉴全部归零。\n这个操作不能撤销，确定吗？")) return;
  if (!confirm("最后确认一次：真的要清空吗？")) return;
  await api("/api/reset", { method: "POST", body: "{}" });
  await refreshBoot();
  renderHome();
  toast("存档已清空");
});

$("#modal").addEventListener("click", (e) => {
  if (e.target.id === "modal") $("#modal").classList.add("hidden");
});
$("#overlay-ending").addEventListener("click", (e) => {
  if (e.target.id === "overlay-ending") closeOverlay();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    $("#modal").classList.add("hidden");
    closeOverlay();
  }
  // 数字键 1-4 快速选择
  if (app.screen === "game" && !$("#screen-game").classList.contains("hidden")) {
    const n = Number(e.key);
    if (n >= 1 && n <= 4) {
      const btn = $("#event-wrap").querySelector(`.choice[data-slot="${n}"]`);
      if (btn && !btn.classList.contains("locked")) btn.click();
      else if (btn) toast(btn.dataset.need || "这个选项暂时不可选。", "err");
    }
  }
});

/* ---------------- 启动 ---------------- */

(async function init() {
  await refreshBoot();
  if (!app.boot) {
    document.body.insertAdjacentHTML("beforeend",
      `<div class="overlay"><div class="ending-card"><h2>无法连接后端</h2>
       <p class="etext">请确认 web/app.py 正在运行，然后在浏览器打开命令行里显示的地址。</p></div></div>`);
    return;
  }
  renderHome();
  // 有存档时提示可以继续
  if (app.boot.has_run) {
    setTimeout(() => toast("发现未完成的对局，可在首页点「继续这一局」。"), 600);
  }
  // 章节封面预载失败时首页依然完整
  guardImages(document);
})();
