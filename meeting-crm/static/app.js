// Meeting CRM frontend: plain JS, no build step.
const $ = (s, el = document) => el.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isoDate = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const today = () => isoDate(new Date());
const STAGES = ["New", "Scoping", "Proposal", "Negotiation", "Won", "Lost"];
const TAGLINES = {
  overview: "Every call gets a score.",
  calls: "Take the call. The notes take themselves.",
  deals: "Deals move when the client says yes.",
  promises: "Every promise is tracked, both ways.",
  followups: "Every call gets its follow-up.",
  people: "Everyone you've met, in one place.",
  ask: "Ask anything about your calls.",
};

let S = null;          // last /api/state
let view = "overview";
let openCallId = null;
const chat = [];

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (bad ? " bad" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), bad ? 6000 : 2500);
}

function ring(score, status, big = false) {
  if (status === "pending") return `<div class="ring pending ${big ? "big" : ""}"><span class="spin"></span></div>`;
  if (status === "error" || score == null) return `<div class="ring pending ${big ? "big" : ""}">-</div>`;
  const c = score >= 80 ? "var(--good)" : score >= 60 ? "var(--warn)" : "var(--accent)";
  return `<div class="ring ${big ? "big" : ""}" style="--v:${score};--c:${c}">${score}</div>`;
}
const overdue = (p) => !p.done && p.due && p.due < today();
const kindTag = (k) => (k ? `<span class="tag ${esc(k)}">${esc(k)}</span>` : "");

// ---------- data ----------

async function refresh() {
  S = await api("/api/state");
  $("#companyList").innerHTML = S.companies.map((c) => `<option value="${esc(c.name)}">`).join("");
  render();
  if (openCallId) openCall(openCallId, true);
  // keep polling while any call is still being analysed
  clearTimeout(refresh._t);
  if (S.calls.some((c) => c.status === "pending")) refresh._t = setTimeout(refresh, 2500);
}

// ---------- views ----------

function render() {
  $("#tagline").textContent = TAGLINES[view];
  document.querySelectorAll("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  const el = $("#view");
  if (!S.calls.length && view !== "ask") { el.innerHTML = emptyState(); return; }
  el.innerHTML = { overview, calls, deals, promises, followups, people, ask: askView }[view]();
  if (view === "ask") wireAsk();
}

function emptyState() {
  return `<div class="card empty">
    <h2>No calls yet</h2>
    <p>Log your first call: paste a transcript or notes, or dictate it. Claude scores it, pulls out every promise, drafts the follow-up email and updates the deal.</p>
    <div class="row" style="justify-content:center">
      <button class="primary" onclick="openNew()">+ Log a call</button>
      <button onclick="loadDemo()">Load sample data</button>
    </div></div>`;
}

function statRow() {
  const s = S.stats;
  const tiles = [
    [s.calls, "Calls logged"], [s.avg_score ?? "-", "Avg call score"], [s.open_promises, "Open promises"],
    [s.emails_drafted, "Follow-ups drafted"], [s.deals_open, "Open deals"], [s.deals_won, "Deals won"],
  ];
  return `<div class="stats">${tiles.map(([v, l]) => `<div class="card stat"><b>${esc(v)}</b><span>${l}</span></div>`).join("")}</div>`;
}

function weekCalendar() {
  const now = new Date();
  const monday = new Date(now);
  monday.setDate(now.getDate() - ((now.getDay() + 6) % 7));
  const days = [...Array(7)].map((_, i) => { const d = new Date(monday); d.setDate(monday.getDate() + i); return d; });
  return `<div class="week">${days.map((d) => {
    const iso = isoDate(d);
    const calls = S.calls.filter((c) => c.call_date === iso);
    const due = S.promises.filter((p) => !p.done && p.due === iso);
    return `<div class="day ${iso === today() ? "today" : ""}">
      <div class="d">${d.toLocaleDateString(undefined, { weekday: "short" })} ${d.getDate()}</div>
      ${calls.map((c) => `<div class="ev" onclick="openCall(${c.id})" title="${esc(c.title)}">${esc(c.title)}</div>`).join("")}
      ${due.map((p) => `<div class="ev due" title="${esc(p.text)}">${p.owner === "me" ? "You" : esc(p.person)}: ${esc(p.text)}</div>`).join("")}
    </div>`;
  }).join("")}</div>`;
}

function callItem(c) {
  return `<div class="item click" onclick="openCall(${c.id})">
    ${ring(c.score, c.status)}
    <div class="grow">
      <div class="ellipsis"><b>${esc(c.title)}</b></div>
      <div class="muted small ellipsis">${esc(c.company || "")} · ${esc(c.call_date)}
        ${c.status === "error" ? ` · <span class="tag err">analysis failed</span>` : ""}
        ${c.status === "pending" ? " · analysing…" : ""}</div>
    </div>
    ${kindTag(c.company_kind)}
  </div>`;
}

function promiseItem(p) {
  return `<div class="check ${p.done ? "done" : ""}">
    <input type="checkbox" ${p.done ? "checked" : ""} onchange="togglePromise(${p.id}, this.checked)">
    <div class="grow">${esc(p.text)}
      <div class="muted small">${p.owner === "them" ? esc(p.person) + " · " : ""}${esc(p.company || "")}</div></div>
    ${p.due ? `<span class="tag ${overdue(p) ? "overdue" : ""}">${overdue(p) ? "overdue " : ""}${esc(p.due)}</span>` : ""}
  </div>`;
}

function overview() {
  const mine = S.promises.filter((p) => !p.done && p.owner === "me").slice(0, 6);
  const theirs = S.promises.filter((p) => !p.done && p.owner === "them").slice(0, 6);
  const counts = Object.fromEntries(STAGES.map((s) => [s, S.deals.filter((d) => d.stage === s).length]));
  const next = S.calls.find((c) => c.status === "done");
  return `${statRow()}
  <div class="grid">
    <div class="card"><h3>This week</h3>${weekCalendar()}</div>
    <div class="grid g-overview">
      <div class="card"><h3>Recent calls</h3><div class="list">${S.calls.slice(0, 6).map(callItem).join("")}</div></div>
      <div class="card"><h3>Prepare for your next call</h3>${next ? `<div class="muted small" style="margin-bottom:6px">${esc(next.company || next.title)} · ${esc(next.title)}</div><div id="prepSlot" data-id="${next.id}"><span class="spin"></span></div>` : `<p class="muted">No analysed calls yet.</p>`}</div>
      <div class="card"><h3>Pipeline</h3>
        <div class="mini-pipe">${STAGES.map((s) => `<div><b>${counts[s]}</b>${s}</div>`).join("")}</div>
        <h3 style="margin-top:18px">Ask Meeting CRM</h3>
        <form class="ask-box" onsubmit="event.preventDefault(); view='ask'; render(); sendAsk(this.q.value)">
          <input name="q" placeholder="What did I promise this week?"><button>Ask</button></form>
      </div>
    </div>
    <div class="grid g-2">
      <div class="card"><h3>You promised</h3>${mine.map(promiseItem).join("") || `<p class="muted">Nothing open.</p>`}</div>
      <div class="card"><h3>They promised</h3>${theirs.map(promiseItem).join("") || `<p class="muted">Nothing open.</p>`}</div>
    </div>
  </div>`;
}

function calls() {
  return `<div class="card"><div class="list">${S.calls.map(callItem).join("")}</div></div>`;
}

function deals() {
  return `<div class="kanban">${STAGES.map((s) => {
    const ds = S.deals.filter((d) => d.stage === s);
    return `<div class="col"><h3><span>${s}</span><span>${ds.length}</span></h3>
      ${ds.map((d) => `<div class="deal">
        <b>${esc(d.title)}</b>
        <div class="muted small">${esc(d.company)}${d.value ? " · " + esc(d.value) : ""}</div>
        ${d.next_step ? `<div class="small" style="margin-top:6px">→ ${esc(d.next_step)}</div>` : ""}
        <select onchange="moveDeal(${d.id}, this.value)">${STAGES.map((x) => `<option ${x === s ? "selected" : ""}>${x}</option>`).join("")}</select>
      </div>`).join("")}</div>`;
  }).join("")}</div>`;
}

function promises() {
  const col = (owner, title) => {
    const ps = S.promises.filter((p) => p.owner === owner);
    return `<div class="card"><h3>${title} · ${ps.filter((p) => !p.done).length} open</h3>${ps.map(promiseItem).join("") || `<p class="muted">None yet.</p>`}</div>`;
  };
  return `<div class="grid g-2">${col("me", "You promised")}${col("them", "They promised")}</div>`;
}

function followups() {
  return `<div class="grid g-2">${S.followups.map((f) => `<div class="card email-edit">
    <div class="row between"><div><b>To: ${esc(f.to_name)}</b><div class="muted small">${esc(f.company || "")} · ${esc(f.call_title)}</div></div>
      ${f.sent ? `<span class="tag them">sent</span>` : `<span class="tag">draft</span>`}</div>
    <label style="margin-top:10px">Subject<input id="fs${f.id}" value="${esc(f.subject)}"></label>
    <label style="margin-top:8px">Body<textarea id="fb${f.id}" rows="9">${esc(f.body)}</textarea></label>
    <div class="row" style="margin-top:10px">
      <button onclick="saveFollowup(${f.id})">Save</button>
      <button onclick="copyFollowup(${f.id})">Copy</button>
      <button onclick="mailFollowup(${f.id})">Open in email</button>
      <button onclick="markSent(${f.id}, ${f.sent ? "false" : "true"})">${f.sent ? "Mark unsent" : "Mark sent"}</button>
    </div></div>`).join("") || `<p class="muted">No follow-ups yet.</p>`}</div>`;
}

function people() {
  const group = (kind, title) => {
    const cos = S.companies.filter((c) => c.kind === kind);
    return `<div class="card"><h3>${title} · ${cos.length}</h3>${cos.map((c) => `<div class="item">
      <div class="grow"><b>${esc(c.name)}</b>
        <div class="muted small">${S.people.filter((p) => p.company_id === c.id).map((p) => esc(p.name) + (p.role ? ` (${esc(p.role)})` : "")).join(", ") || "-"}</div></div>
      <span class="muted small">${c.calls} call${c.calls === 1 ? "" : "s"}</span></div>`).join("") || `<p class="muted">None yet.</p>`}</div>`;
  };
  return `<div class="grid g-2">${group("client", "Clients")}${group("partner", "Partners")}${group("prospect", "Prospects")}</div>`;
}

function askView() {
  const chips = ["What did I promise this week?", "Which deals are stuck?", "Who owes me something overdue?", "How can I improve my calls?"];
  return `<div class="card" style="max-width:860px">
    <div class="chat" id="chat">${chat.map((m) => `<div class="msg ${m.role}">${esc(m.text)}</div>`).join("")}</div>
    <form class="ask-box" id="askForm"><input name="q" placeholder="Ask about your calls, clients, promises, deals…" autocomplete="off"><button class="primary">Ask</button></form>
    ${chat.length ? "" : `<div class="chips">${chips.map((c) => `<button type="button" data-q="${esc(c)}">${esc(c)}</button>`).join("")}</div>`}
  </div>`;
}

function wireAsk() {
  const f = $("#askForm");
  f.onsubmit = (e) => { e.preventDefault(); sendAsk(f.q.value); };
  document.querySelectorAll(".chips button").forEach((b) => (b.onclick = () => sendAsk(b.dataset.q)));
  f.q.focus();
}

async function sendAsk(q) {
  q = (q || "").trim();
  if (!q) return;
  chat.push({ role: "q", text: q }, { role: "a", text: "Thinking…" });
  render();
  try {
    const { answer } = await api("/api/ask", { method: "POST", body: { question: q } });
    chat[chat.length - 1].text = answer;
  } catch (e) {
    chat[chat.length - 1].text = "⚠ " + e.message;
  }
  if (view === "ask") render();
}

// fill the "prepare for next call" card lazily
const _render = render;
render = function () {
  _render();
  const slot = $("#prepSlot");
  if (slot) api(`/api/calls/${slot.dataset.id}`).then((c) => {
    slot.innerHTML = c.prep.length ? `<ul class="clean">${c.prep.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : `<p class="muted">-</p>`;
  });
};

// ---------- call drawer ----------

async function openCall(id, silent = false) {
  openCallId = id;
  const c = await api(`/api/calls/${id}`).catch((e) => (toast(e.message, true), null));
  if (!c) return closeDrawer();
  const d = c.score_detail || {};
  const bar = (k, label) => d[k] == null ? "" : `<div class="bar"><span>${label}</span><div class="track"><div class="fill" style="width:${d[k]}%"></div></div><span>${d[k]}</span></div>`;
  const body = $("#drawerBody");
  body.innerHTML = `
    <div class="row between"><div><h2>${esc(c.title)}</h2><div class="muted">${esc(c.company || "")} · ${esc(c.call_date)}</div></div>
      <button onclick="closeDrawer()">Close</button></div>
    ${c.status === "pending" ? `<div class="card"><span class="spin"></span> Agents are reading this call…</div>` : ""}
    ${c.status === "error" ? `<div class="card" style="border-color:var(--accent)"><b>Analysis failed.</b><div class="muted">${esc(c.error)}</div></div>` : ""}
    ${c.status === "done" ? `
    <div class="card row" style="align-items:flex-start;gap:20px">
      ${ring(c.score, c.status, true)}
      <div class="grow bars">${bar("discovery", "Discovery")}${bar("next_steps", "Next steps")}${bar("pricing", "Pricing")}${bar("rapport", "Rapport")}</div>
    </div>
    <div class="grid g-2">
      <div class="card"><h3>Went well</h3><ul class="clean">${(d.went_well || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
      <div class="card"><h3>Do better next time</h3><ul class="clean">${(d.improve || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
    </div>
    <div class="card"><h3>Summary</h3>${esc(c.summary)}</div>
    <div class="card"><h3>Promises</h3>${c.promises.map((p) => `<div class="check ${p.done ? "done" : ""}">
        <input type="checkbox" ${p.done ? "checked" : ""} onchange="togglePromise(${p.id}, this.checked)">
        <div class="grow">${esc(p.text)} <span class="muted small">${p.owner === "them" ? "· " + esc(p.person) : ""}</span></div>
        <span class="tag ${p.owner}">${p.owner === "me" ? "you" : "them"}</span>${p.due ? ` <span class="tag ${overdue(p) ? "overdue" : ""}">${esc(p.due)}</span>` : ""}
      </div>`).join("") || `<p class="muted">No commitments found.</p>`}</div>
    ${c.deal ? `<div class="card"><h3>Deal</h3><div class="row between"><div><b>${esc(c.deal.title)}</b>
        <div class="muted small">${esc(c.deal.value || "")} ${c.deal.next_step ? "→ " + esc(c.deal.next_step) : ""}</div></div>
        <select style="width:auto" onchange="moveDeal(${c.deal.id}, this.value)">${STAGES.map((s) => `<option ${s === c.deal.stage ? "selected" : ""}>${s}</option>`).join("")}</select></div></div>` : ""}
    ${c.followup ? `<div class="card"><h3>Follow-up email ${c.followup.sent ? `<span class="tag them">sent</span>` : ""}</h3>
        <div class="muted small" style="margin-bottom:6px">To: ${esc(c.followup.to_name)} · ${esc(c.followup.subject)}</div>
        <pre class="email">${esc(c.followup.body)}</pre>
        <div class="row" style="margin-top:10px"><button onclick="view='followups';closeDrawer();render()">Edit</button>
        <button onclick="copyFollowup(${c.followup.id})">Copy</button><button onclick="mailFollowup(${c.followup.id})">Open in email</button></div></div>` : ""}
    <div class="card"><h3>Prepare for the next call</h3><ul class="clean">${c.prep.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
    <details class="card"><summary>Transcript</summary><pre>${esc(c.transcript)}</pre></details>
    <div class="row"><button onclick="reanalyze(${c.id})">Re-run agents</button><button class="link" onclick="deleteCall(${c.id})">Delete call</button></div>`;
  if (!silent) body.parentElement.scrollTop = 0;
  $("#drawer").classList.remove("hidden");
  $("#scrim").classList.remove("hidden");
}

function closeDrawer() {
  openCallId = null;
  $("#drawer").classList.add("hidden");
  $("#scrim").classList.add("hidden");
}

// ---------- actions ----------

async function act(fn, ok) {
  try { await fn(); if (ok) toast(ok); await refresh(); } catch (e) { toast(e.message, true); }
}
const togglePromise = (id, done) => act(() => api(`/api/promises/${id}`, { method: "PATCH", body: { done } }));
const moveDeal = (id, stage) => act(() => api(`/api/deals/${id}`, { method: "PATCH", body: { stage } }), `Moved to ${stage}`);
const markSent = (id, sent) => act(() => api(`/api/followups/${id}`, { method: "PATCH", body: { sent } }));
const reanalyze = (id) => act(() => api(`/api/calls/${id}/analyze`, { method: "POST" }), "Agents re-running…");
const loadDemo = () => act(() => api("/api/demo", { method: "POST" }), "Sample data loaded");
function deleteCall(id) {
  if (!confirm("Delete this call and its promises and follow-up?")) return;
  closeDrawer();
  act(() => api(`/api/calls/${id}`, { method: "DELETE" }), "Call deleted");
}
function followupText(id) {
  const f = S.followups.find((x) => x.id === id);
  const subj = $(`#fs${id}`)?.value ?? f.subject;
  const body = $(`#fb${id}`)?.value ?? f.body;
  return { f, subj, body };
}
const saveFollowup = (id) => { const { subj, body } = followupText(id); act(() => api(`/api/followups/${id}`, { method: "PATCH", body: { subject: subj, body } }), "Saved"); };
async function copyFollowup(id) {
  const { subj, body } = followupText(id);
  try { await navigator.clipboard.writeText(`Subject: ${subj}\n\n${body}`); toast("Copied"); } catch { toast("Clipboard blocked by the browser", true); }
}
function mailFollowup(id) {
  const { subj, body } = followupText(id);
  location.href = `mailto:?subject=${encodeURIComponent(subj)}&body=${encodeURIComponent(body)}`;
}

// ---------- new call ----------

function openNew() {
  const f = $("#newCallForm");
  f.reset();
  f.call_date.value = today();
  $("#newCall").showModal();
  f.title.focus();
}
$("#newCallBtn").onclick = openNew;
$("#cancelNew").onclick = () => { stopDictation(); $("#newCall").close(); };
$("#newCallForm").onsubmit = async (e) => {
  e.preventDefault();
  stopDictation();
  const f = e.target;
  const body = Object.fromEntries(new FormData(f));
  $("#submitNew").disabled = true;
  try {
    const { id } = await api("/api/calls", { method: "POST", body });
    $("#newCall").close();
    toast("Call logged, the agents are on it");
    await refresh();
    openCall(id);
  } catch (err) { toast(err.message, true); }
  $("#submitNew").disabled = false;
};

$("#fileInput").onchange = async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  let text = await file.text();
  if (/\.(vtt|srt)$/i.test(file.name)) {  // strip cue numbers and timestamps
    text = text.split(/\r?\n/).filter((l) => l.trim() && l.trim() !== "WEBVTT" && !/^\d+$/.test(l.trim()) && !/-->/.test(l)).join("\n");
  }
  const f = $("#newCallForm");
  f.transcript.value = (f.transcript.value ? f.transcript.value + "\n" : "") + text;
  if (!f.title.value) f.title.value = file.name.replace(/\.[^.]+$/, "");
};

// Dictation via the browser's built-in speech recognition (Chrome, Edge, Safari).
let rec = null;
function stopDictation() { if (rec) { rec.onend = null; rec.stop(); rec = null; } $("#dictateBtn").classList.remove("rec"); $("#dictateBtn").textContent = "● Dictate"; $("#dictateStatus").textContent = ""; }
$("#dictateBtn").onclick = () => {
  if (rec) return stopDictation();
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) return toast("This browser has no built-in dictation. Try Chrome, or paste the transcript.", true);
  rec = new SR();
  rec.continuous = true;
  rec.interimResults = true;
  rec.lang = navigator.language || "en-IN";
  const ta = $("#newCallForm").transcript;
  const base = ta.value ? ta.value + "\n" : "";
  let finalText = "";
  rec.onresult = (ev) => {
    let interim = "";
    for (let i = ev.resultIndex; i < ev.results.length; i++) {
      const r = ev.results[i];
      if (r.isFinal) finalText += r[0].transcript.trim() + "\n"; else interim += r[0].transcript;
    }
    ta.value = base + finalText + interim;
    ta.scrollTop = ta.scrollHeight;
  };
  rec.onerror = (ev) => { toast("Dictation error: " + ev.error, true); stopDictation(); };
  rec.onend = () => rec && rec.start();  // keep listening through pauses
  rec.start();
  $("#dictateBtn").classList.add("rec");
  $("#dictateBtn").textContent = "■ Stop";
  $("#dictateStatus").textContent = "Listening…";
};

// ---------- boot ----------

document.querySelectorAll("#nav button").forEach((b) => (b.onclick = () => { view = b.dataset.view; render(); }));
$("#scrim").onclick = closeDrawer;
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });
refresh().catch((e) => toast(e.message, true));
