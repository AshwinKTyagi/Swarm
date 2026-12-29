// Swarm UI: talks to the Swarm API (server/api.py) over HTTP only.
"use strict";

const API = (window.SWARM_API || "http://localhost:8765").replace(/\/$/, "");
const $ = (sel) => document.querySelector(sel);
const LONG_RESULT = 600; // tool results longer than this start collapsed

const state = { agents: [], runs: [], current: null, source: null };

// --- api -----------------------------------------------------------------

async function api(path, init) {
  const res = await fetch(API + path, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `${res.status} ${res.statusText}`);
  return data;
}

// --- helpers -------------------------------------------------------------

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children) if (c != null) node.append(c);
  return node;
}

function fmtTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function fmtSeconds(s) {
  if (s == null) return "—";
  return s < 60 ? `${s.toFixed(1)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
}

function totalTokens(usage = {}) {
  const n = (usage.input_tokens || 0) + (usage.output_tokens || 0);
  return n ? n.toLocaleString() : "—";
}

// --- history -------------------------------------------------------------

async function loadHistory() {
  try {
    state.runs = await api("/api/runs");
  } catch (e) {
    $("#history").replaceChildren(el("li", { class: "sub error", text: `API unreachable: ${e.message}` }));
    return;
  }
  renderHistory();
}

function renderHistory() {
  const items = state.runs.map((r) => {
    const li = el("li", { "aria-current": r.id === state.current ? "true" : "false", "data-id": r.id },
      el("div", { class: "top" },
        el("span", { class: "name", text: r.agent }),
        el("span", { class: `badge ${r.status}`, text: r.status })),
      el("span", { class: "sub", text: `${r.model} · ${fmtTime(r.started_at)}` }),
      r.request ? el("span", { class: "sub", text: r.request }) : null);
    li.addEventListener("click", () => openRun(r.id));
    return li;
  });
  $("#history").replaceChildren(...(items.length ? items : [el("li", { class: "sub", text: "No runs yet." })]));
}

// --- new run form ----------------------------------------------------------

async function loadForm() {
  const [agents, models] = await Promise.all([api("/api/agents"), api("/api/models")]);
  state.agents = agents;

  $("#agent").replaceChildren(...agents.map((a) => el("option", { value: a.name, text: a.name })));
  $("#model").replaceChildren(...Object.entries(models.tiers).map(([tier, names]) =>
    el("optgroup", { label: tier },
      ...names.map((n) => el("option", { value: n, text: n, selected: n === models.default })))));
  renderOptions();
}

function renderOptions() {
  const agent = state.agents.find((a) => a.name === $("#agent").value);
  $("#agent-desc").textContent = agent ? agent.description : "";
  const fields = (agent ? agent.options : []).map((o) => {
    const id = `opt-${o.name}`;
    const value = o.default == null ? "" : String(o.default);
    const input = o.kind === "textarea"
      ? el("textarea", { id, name: o.name, placeholder: o.help }, value)
      : el("input", { id, name: o.name, type: o.kind === "int" ? "number" : "text", value,
                      min: o.kind === "int" ? "1" : null, placeholder: o.help });
    return el("label", { for: id }, o.label, input, o.help ? el("small", { class: "muted", text: o.help }) : null);
  });
  $("#options").replaceChildren(...fields);
}

async function submitRun(event) {
  event.preventDefault();
  const button = event.submitter || $("#run-form button[type=submit]");
  const agent = state.agents.find((a) => a.name === $("#agent").value);
  const options = {};
  for (const o of agent.options) options[o.name] = $(`#opt-${o.name}`).value;

  $("#form-error").textContent = "";
  button.disabled = true;
  try {
    const { id } = await api("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ agent: agent.name, model: $("#model").value, repo: $("#repo").value, options }),
    });
    await loadHistory();
    openRun(id);
  } catch (e) {
    $("#form-error").textContent = e.message;
  } finally {
    button.disabled = false;
  }
}

// --- run view --------------------------------------------------------------

function showView(name) {
  $("#view-new").hidden = name !== "new";
  $("#view-run").hidden = name !== "run";
}

function selectTab(name) {
  for (const b of document.querySelectorAll(".tabs button")) b.setAttribute("aria-selected", b.dataset.tab === name);
  for (const t of ["transcript", "report", "meta"]) $(`#tab-${t}`).hidden = t !== name;
}

function closeStream() {
  if (state.source) state.source.close();
  state.source = null;
}

async function openRun(id) {
  closeStream();
  state.current = id;
  location.hash = `run=${encodeURIComponent(id)}`;
  renderHistory();
  showView("run");
  selectTab("transcript");
  $("#transcript").replaceChildren();
  $("#report").hidden = true;
  $("#report").removeAttribute("src");

  let meta;
  try {
    meta = await api(`/api/runs/${encodeURIComponent(id)}`);
  } catch (e) {
    $("#run-title").textContent = "Run not found";
    $("#run-sub").textContent = e.message;
    return;
  }
  renderMeta(meta);

  const live = el("li", { class: "live", text: "Running…" });
  const source = new EventSource(`${API}/api/runs/${encodeURIComponent(id)}/events`);
  state.source = source;
  source.addEventListener("message", (e) => {
    if (state.current !== id) return;
    const msg = JSON.parse(e.data);
    $("#transcript").insertBefore(renderMessage(msg), live.isConnected ? live : null);
    if (meta.status === "running") window.scrollTo({ top: document.body.scrollHeight });
  });
  source.addEventListener("status", (e) => {
    source.close();
    if (state.current !== id) return;
    live.remove();
    const wasRunning = meta.status === "running";
    meta = JSON.parse(e.data);
    renderMeta(meta);
    if (wasRunning) {
      loadHistory();
      if (meta.report) selectTab("report");
    }
  });
  // The stream replays from the start on reconnect, so never let it reconnect.
  source.onerror = () => {
    source.close();
    if (state.current === id && live.isConnected) live.textContent = "Connection lost. Select the run again to resume.";
  };
  if (meta.status === "running") $("#transcript").append(live);
}

function renderMeta(meta) {
  const s = meta.settings || {};
  $("#run-title").textContent = `${meta.agent} · ${meta.model}`;
  $("#run-sub").textContent = [s.request || "(default request)", s.repo].filter(Boolean).join(" — ");
  const status = $("#run-status");
  status.textContent = meta.status;
  status.className = `badge ${meta.status}`;

  const stats = [
    ["Started", fmtTime(meta.started_at)],
    ["Steps", meta.steps ?? "—"],
    ["Messages", meta.messages ?? "—"],
    ["Tokens", totalTokens(meta.usage)],
    ["Model time", fmtSeconds(meta.model_seconds)],
    ["Total time", fmtSeconds(meta.total_seconds)],
  ];
  $("#run-stats").replaceChildren(...stats.map(([k, v]) => el("div", {}, el("dt", { text: k }), el("dd", { text: String(v) }))));

  const reportUrl = `${API}/api/runs/${encodeURIComponent(meta.id)}/report`;
  const hasReport = Boolean(meta.report);
  $("#report-empty").hidden = hasReport;
  $("#report-empty").textContent = meta.status === "running" ? "The report appears when the run finishes." : "This run wrote no report.";
  $("#report").hidden = !hasReport;
  $("#report-link").hidden = !hasReport;
  if (hasReport && $("#report").getAttribute("src") !== reportUrl) $("#report").src = reportUrl;
  $("#report-link").href = reportUrl;
  $("#meta").textContent = JSON.stringify(meta, null, 2);
}

function renderMessage(m) {
  const classes = ["msg", m.role, m.is_error ? "is-error" : ""].join(" ");
  const label = m.role === "tool" ? `tool result${m.is_error ? " (error)" : ""}` : m.role;
  const item = el("li", { class: classes }, el("div", { class: "role" }, el("span", { text: label })));
  const content = m.content || "";

  if (m.role === "system" || (m.role === "tool" && content.length > LONG_RESULT)) {
    const preview = m.role === "system" ? "System prompt" : `${content.slice(0, 120).replace(/\s+/g, " ")}…`;
    item.append(el("details", {}, el("summary", { text: preview }), el("div", { class: "content", text: content })));
  } else if (content) {
    item.append(el("div", { class: "content", text: content }));
  }
  for (const tc of m.tool_calls || []) {
    const call = el("div", { class: "call" }, el("b", { text: tc.name }), " " + JSON.stringify(tc.arguments, null, 2));
    item.append(call);
  }
  return item;
}

// --- boot ------------------------------------------------------------------

function route() {
  const match = location.hash.match(/run=([^&]+)/);
  if (match) {
    const id = decodeURIComponent(match[1]);
    if (id !== state.current) openRun(id);
  }
  else { closeStream(); state.current = null; renderHistory(); showView("new"); }
}

$("#new-run").addEventListener("click", () => { location.hash = ""; route(); });
$("#refresh").addEventListener("click", loadHistory);
$("#agent").addEventListener("change", renderOptions);
$("#run-form").addEventListener("submit", submitRun);
for (const b of document.querySelectorAll(".tabs button")) b.addEventListener("click", () => selectTab(b.dataset.tab));
window.addEventListener("hashchange", route);

loadHistory();
loadForm().catch((e) => { $("#form-error").textContent = `Could not reach the API at ${API}: ${e.message}`; });
route();
