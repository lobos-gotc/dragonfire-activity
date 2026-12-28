"use strict";
const $ = s => document.querySelector(s);
const fmt = n => n == null ? "—" : Math.round(n).toLocaleString("en-US");
const short = n => n == null ? "—" : Math.abs(n) >= 1e6 ? (n / 1e6).toFixed(2) + "M" : Math.abs(n) >= 1e3 ? (n / 1e3).toFixed(1) + "K" : fmt(n);
const signed = n => n == null ? "—" : (n > 0 ? "+" : "") + fmt(n);
const pct = n => n == null ? "—" : (n > 0 ? "+" : "") + n.toFixed(2) + "%";
const tone = n => n > 0 ? "up" : n < 0 ? "down" : "";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const day = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });

const buckets = [
  { key: "fresh", label: "Within 1 hour", color: "var(--fresh)", max: 60 },
  { key: "warm", label: "1–6 hours", color: "var(--warm)", max: 360 },
  { key: "cool", label: "6–24 hours", color: "var(--cool)", max: 1440 },
  { key: "stale", label: "Over 24 hours", color: "var(--stale)", max: Infinity },
  { key: "unknown", label: "Unknown", color: "var(--unknown)" },
];

let snaps = [], selected = null, view = "overview", query = "", sort = "power";

const current = () => snaps.find(s => s.date === selected) ?? snaps.at(-1);
const first = () => snaps[0];
const before = () => snaps.filter(s => s.date < current().date).at(-1);
const total = s => s ? s.players.reduce((t, p) => t + p.power, 0) : null;
const byId = (s, id) => s?.players.find(p => p.id === id);
const gain = (p, s) => { const o = byId(s, p.id); return o ? p.power - o.power : null; };
const rankOf = (s, p) => [...s.players].sort((a, b) => b.power - a.power).findIndex(x => x.id === p.id) + 1;

function minutes(login) {
  if (!login) return null;
  if (login === "online") return 0;
  const units = { d: 1440, h: 60, m: 1, s: 1 / 60 };
  let t = 0, any = false;
  for (const [, n, u] of login.matchAll(/(\d+)\s*([dhms])/g)) { t += n * units[u]; any = true; }
  return any ? t : null;
}
const bucketOf = p => { const m = minutes(p.login); return m == null ? buckets[4] : buckets.find(b => m <= b.max); };

const card = (label, value, note, cls = "") =>
  `<div class="card"><div class="label">${label}</div><div class="value ${cls}">${value}</div><div class="note">${note}</div></div>`;
const panel = (title, desc, body, extra = "") =>
  `<section class="panel"><div class="panel-head"><div><h2>${title}</h2><p class="desc">${desc}</p></div>${extra}</div>${body}</section>`;
const empty = text => `<p class="empty">${text}</p>`;

function cards() {
  const s = current(), prev = before(), base = first();
  const recent = s.players.filter(p => { const m = minutes(p.login); return m != null && m <= 360; }).length;
  const dayGain = prev ? total(s) - total(prev) : null;
  const sinceStart = s.date === base.date ? null : total(s) - total(base);
  return `<div class="cards">
    ${card("Total power", short(total(s)), `${fmt(total(s))} · ${s.players.length} / 50 members`)}
    ${card("Change since last snapshot", signed(dayGain), prev ? "vs. " + day(prev.date) : "Needs a second snapshot", tone(dayGain))}
    ${card("Since first snapshot", signed(sinceStart), sinceStart == null ? "Starting point" : pct(100 * sinceStart / total(base)) + " vs. " + day(base.date), tone(sinceStart))}
    ${card("Seen in the last 6h", `${recent} / ${s.players.length}`, "From the Last Login column")}
  </div>`;
}

function chart() {
  const list = snaps.filter(s => s.date <= current().date);
  if (list.length < 2) return empty("The trend line starts once a second snapshot is saved.");
  const vals = list.map(total), lo = Math.min(...vals) * 0.98, hi = Math.max(...vals) * 1.02;
  const W = 560, H = 210, L = 64, R = 540, T = 14, B = 180;
  const x = i => L + (R - L) * i / (list.length - 1), y = v => B - (B - T) * (v - lo) / (hi - lo);
  const grid = [0, .5, 1].map(f => { const v = lo + f * (hi - lo);
    return `<line x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke="#2c323a" stroke-dasharray="3 4"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end" fill="#9a9890" font-size="12">${short(v)}</text>`; }).join("");
  const pts = list.map((s, i) => [x(i), y(vals[i])]);
  const step = Math.ceil(list.length / 6);
  const labels = list.map((s, i) => i % step && i !== list.length - 1 ? "" :
    `<text x="${x(i)}" y="200" text-anchor="middle" fill="#9a9890" font-size="12">${day(s.date).slice(0, 6)}</text>`).join("");
  return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Total power by snapshot">${grid}
    <polyline fill="none" stroke="#c9a45c" stroke-width="3" points="${pts.map(p => p.join(",")).join(" ")}"/>
    ${pts.map((p, i) => `<circle cx="${p[0]}" cy="${p[1]}" r="4.5" fill="#c9a45c"><title>${day(list[i].date)}: ${fmt(vals[i])}</title></circle>`).join("")}
    ${labels}</svg></div>`;
}

function ranked(players, value, render) {
  const rows = players.map(p => ({ p, v: value(p) })).filter(r => r.v != null).sort((a, b) => b.v - a.v).slice(0, 5);
  return rows.length ? rows.map(({ p, v }, i) =>
    `<div class="list-row" data-player="${esc(p.id)}"><span class="rank">${String(i + 1).padStart(2, "0")}</span><span>${esc(p.name)}</span><span class="num ${render === signed ? tone(v) : ""}">${render(v)}</span></div>`).join("") : null;
}

function activityBody(players) {
  const counts = buckets.map(b => ({ ...b, n: players.filter(p => bucketOf(p) === b).length }));
  return `<div class="bar">${counts.map(b => `<span title="${b.label}: ${b.n}" style="background:${b.color};width:${100 * b.n / players.length}%"></span>`).join("")}</div>
    ${counts.map(b => `<div class="bucket"><span><i class="dot" style="background:${b.color}"></i>${b.label}</span><b>${b.n}</b></div>`).join("")}`;
}

function changes() {
  const prev = before(), s = current();
  if (!prev) return empty("Joins, departures and renames show up from the second snapshot.");
  const joined = s.players.filter(p => !byId(prev, p.id));
  const left = prev.players.filter(p => !byId(s, p.id));
  const renamed = s.players.filter(p => { const o = byId(prev, p.id); return o && o.name !== p.name; });
  if (!joined.length && !left.length && !renamed.length) return empty("Same members as the previous snapshot.");
  const row = (p, what) => `<div class="list-row" data-player="${esc(p.id)}"><span></span><span>${esc(p.name)}</span><span class="pill">${what}</span></div>`;
  return `<p class="changes"><span>Joined <b>${joined.length}</b></span><span>Left <b>${left.length}</b></span><span>Renamed <b>${renamed.length}</b></span></p>
    ${joined.map(p => row(p, "joined")).join("")}${left.map(p => row(p, "left")).join("")}
    ${renamed.map(p => row(p, "was " + esc(byId(prev, p.id).name))).join("")}`;
}

function overview() {
  const s = current(), prev = before(), base = s.date === first().date ? null : first();
  return `<h1>Alliance overview</h1><p class="sub">${esc(s.alliance)} · captured ${esc(s.captured_at?.replace("T", " ") ?? day(s.date))}</p>
    ${cards()}
    <div class="grid2">${panel("Power over time", "Total alliance power at each snapshot", chart())}
      ${panel("Login activity", "Last Login column at capture time", activityBody(s.players), `<button class="link" data-go="activity">Details</button>`)}</div>
    <div class="grid2">${panel("Top gains since last snapshot", prev ? "Compared with " + day(prev.date) : "Needs a second snapshot",
        (prev && ranked(s.players, p => gain(p, prev) > 0 ? gain(p, prev) : null, signed)) || empty(prev ? "No gains recorded." : "Comparison starts tomorrow."))}
      ${panel("Top gains overall", base ? "Since " + day(base.date) : "Since the first snapshot",
        (base && ranked(s.players, p => gain(p, base) > 0 ? gain(p, base) : null, signed)) || empty(base ? "No gains recorded." : "This is the first snapshot."))}</div>
    <div class="grid2">${panel("Strongest members", "Highest power right now", ranked(s.players, p => p.power, fmt), `<button class="link" data-go="rankings">Full rankings</button>`)}
      ${panel("Roster changes", "Compared with the previous snapshot", changes())}</div>`;
}

function rows() {
  const s = current(), prev = before(), base = s.date === first().date ? null : first();
  const q = query.trim().toLowerCase();
  const value = p => ({ power: p.power, daily: gain(p, prev), overall: gain(p, base),
    percent: byId(base, p.id) ? 100 * gain(p, base) / byId(base, p.id).power : null, login: minutes(p.login) })[sort];
  const list = s.players.filter(p => !q || p.name.toLowerCase().includes(q));
  if (sort === "name") return list.sort((a, b) => a.name.localeCompare(b.name));
  return list.sort((a, b) => {
    const x = value(a), y = value(b);
    if (x == null || y == null) return (x == null) - (y == null);
    return sort === "login" ? x - y : y - x;
  });
}

function table() {
  const s = current(), prev = before(), base = s.date === first().date ? null : first();
  const body = rows().map(p => { const g = gain(p, base), d = gain(p, prev), b = byId(base, p.id), k = bucketOf(p);
    return `<tr data-player="${esc(p.id)}"><td class="rank">${rankOf(s, p)}</td><td>${esc(p.name)}</td><td class="num">${fmt(p.power)}</td>
      <td class="num ${tone(d)}">${signed(d)}</td><td class="num ${tone(g)}">${signed(g)}</td><td class="num ${tone(g)}">${pct(b ? 100 * g / b.power : null)}</td>
      <td><span class="pill ${k.key}">${esc(p.login || "Unknown")}</span></td></tr>`; }).join("");
  return `<section class="panel"><div class="controls"><input type="search" id="search" placeholder="Search members" value="${esc(query)}">
    <select id="sort">${[["power", "Power"], ["daily", "Gain since last snapshot"], ["overall", "Gain overall"], ["percent", "Gain overall %"], ["login", "Most recent login"], ["name", "Name A–Z"]]
      .map(([v, l]) => `<option value="${v}" ${sort === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>
    <table><thead><tr><th>#</th><th>Name</th><th class="num">Power</th><th class="num">Since last</th><th class="num">Overall</th><th class="num">Overall %</th><th>Last login</th></tr></thead>
    <tbody>${body}</tbody></table>${body ? "" : empty("No members match.")}</section>`;
}

function activity() {
  const list = snaps.filter(s => s.date <= current().date).slice().reverse();
  const hist = `<table><thead><tr><th>Date</th>${buckets.map(b => `<th class="num">${b.label}</th>`).join("")}</tr></thead><tbody>
    ${list.map(s => `<tr><td>${day(s.date)}</td>${buckets.map(b => `<td class="num">${s.players.filter(p => bucketOf(p) === b).length}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const s = current();
  const inactive = s.players.filter(p => (minutes(p.login) ?? 0) > 1440).sort((a, b) => minutes(b.login) - minutes(a.login));
  return `<h1>Activity</h1><p class="sub">Last Login is when the member last opened the game, not how long they played.</p>
    <div class="grid2">${panel("Login activity", "At capture time", activityBody(s.players))}
      ${panel("Away more than a day", `${inactive.length} member(s)`, inactive.map(p => `<div class="list-row" data-player="${esc(p.id)}"><span></span><span>${esc(p.name)}</span><span class="pill stale">${esc(p.login)}</span></div>`).join("") || empty("Everyone logged in within the last day."))}</div>
    ${panel("History", "Login buckets per snapshot", hist)}`;
}

function history() {
  return `<h1>Snapshots</h1><p class="sub">One per night, saved by the roster capture on the tablet.</p>
    ${panel("Saved snapshots", `${snaps.length} in total`, snaps.slice().reverse().map(s =>
      `<div class="snap"><div><b>${day(s.date)}</b><div class="desc">${s.players.length} members · ${short(total(s))} power${s.notes ? " · " + esc(s.notes) : ""}</div></div>
       <button class="link" data-snapshot="${s.date}">View</button></div>`).join(""),
      `<button class="link" id="export">Download JSON</button>`)}`;
}

function showPlayer(id) {
  const s = current(), p = byId(s, id) ?? byId(before(), id);
  if (!p) return;
  const prev = before(), base = s.date === first().date ? null : first();
  const hist = snaps.filter(x => x.date <= s.date).map(x => ({ x, p: byId(x, id) })).filter(r => r.p).reverse();
  $("#playerBody").innerHTML = `<h2>${esc(p.name)}</h2>
    <div class="cards">${card("Power", fmt(p.power), byId(s, id) ? `Rank #${rankOf(s, p)} of ${s.players.length}` : "Not in this snapshot")}
      ${card("Last login", esc(p.login || "Unknown"), bucketOf(p).label)}
      ${card("Since last snapshot", signed(gain(p, prev)), prev ? day(prev.date) : "—", tone(gain(p, prev)))}
      ${card("Overall", signed(gain(p, base)), base ? (byId(base, id) ? "Since " + day(base.date) : "Joined later") : "—", tone(gain(p, base)))}</div>
    <table><thead><tr><th>Date</th><th>Name</th><th class="num">Power</th><th>Last login</th></tr></thead><tbody>
    ${hist.map(({ x, p }) => `<tr><td>${day(x.date)}</td><td>${esc(p.name)}</td><td class="num">${fmt(p.power)}</td><td>${esc(p.login || "—")}</td></tr>`).join("")}</tbody></table>
    ${p.note ? `<p class="desc">${esc(p.note)}</p>` : ""}`;
  $("#player").showModal();
}

function render() {
  if (!snaps.length) { $("#content").innerHTML = empty("No snapshots yet. They appear after the first nightly run."); return; }
  selected = current().date;
  $("#allianceName").textContent = current().alliance;
  $("#snapshot").innerHTML = snaps.slice().reverse().map(s => `<option value="${s.date}" ${s.date === selected ? "selected" : ""}>${day(s.date)}</option>`).join("");
  document.querySelectorAll("nav button").forEach(b => b.classList.toggle("active", b.dataset.view === view));
  $("#content").innerHTML = view === "overview" ? overview() : view === "rankings" ? `<h1>Rankings</h1><p class="sub">Every member, sortable.</p>${cards()}${table()}` : view === "activity" ? activity() : history();
}

function go(v) { view = v; query = ""; sort = v === "rankings" ? "power" : sort; render(); }

document.addEventListener("click", e => {
  const b = e.target.closest("button"), row = e.target.closest("[data-player]");
  if (b?.dataset.view) go(b.dataset.view);
  else if (b?.dataset.go) go(b.dataset.go);
  else if (b?.dataset.snapshot) { selected = b.dataset.snapshot; go("overview"); }
  else if (b?.id === "export") {
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([JSON.stringify(snaps, null, 1)], { type: "application/json" })), download: "roster-snapshots.json" });
    a.click(); URL.revokeObjectURL(a.href);
  }
  else if (row) showPlayer(row.dataset.player);
});
document.addEventListener("input", e => {
  if (e.target.id !== "search") return;
  query = e.target.value;
  const pos = e.target.selectionStart;
  render();
  const box = $("#search"); box.focus(); box.setSelectionRange(pos, pos);
});
document.addEventListener("change", e => {
  if (e.target.id === "snapshot") { selected = e.target.value; render(); }
  else if (e.target.id === "sort") { sort = e.target.value; render(); }
});

// data.json holds the snapshots encrypted (AES-GCM, key from PBKDF2-SHA256), written by
// `python -m capture publish`. Only someone with the password can read them.
const bytes = b64 => Uint8Array.from(atob(b64), c => c.charCodeAt(0));

async function decrypt(box, password) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: bytes(box.salt), iterations: box.iter },
    base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes(box.iv) }, key, bytes(box.ct));
  return JSON.parse(new TextDecoder().decode(plain));
}

async function unlock(password) {
  const box = await fetch("data.json", { cache: "no-store" }).then(r => { if (!r.ok) throw Error("no data"); return r.json(); });
  snaps = (await decrypt(box, password)).sort((a, b) => a.date.localeCompare(b.date));
  sessionStorage.setItem("pw", password);
  document.body.classList.remove("locked");
  $("#lock").hidden = false;
  render();
}

$("#unlock").addEventListener("submit", async e => {
  e.preventDefault();
  const btn = e.target.querySelector("button");
  btn.disabled = true;
  $("#unlockError").textContent = "";
  try { await unlock($("#password").value); }
  catch (err) { $("#unlockError").textContent = err.message === "no data" ? "No data published yet." : "Wrong password."; btn.disabled = false; }
});
$("#lock").addEventListener("click", () => { sessionStorage.removeItem("pw"); location.reload(); });

document.body.classList.add("locked");
if (sessionStorage.getItem("pw")) unlock(sessionStorage.getItem("pw")).catch(() => sessionStorage.removeItem("pw"));
