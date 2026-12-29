import { markdown } from "./markdown.js";

const $ = (id) => document.getElementById(id);
const view = $("view");

// ---- helpers ---------------------------------------------------------------

/** h("p", {class: "x", onclick: f}, "text", node). Text is always text, never HTML. */
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === false || value == null) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && typeof value !== "string") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c != null && c !== false));
  return node;
}

async function api(path, method = "GET", body) {
  let response;
  try {
    response = await fetch("/api" + path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Error("Could not reach Loggy. Is the container running?");
  }
  if (!response.ok) throw new Error(await problem(response));
  return response;
}
const get = async (path) => (await api(path)).json();

async function problem(response) {
  const { detail } = await response.json().catch(() => ({}));
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join(". ");
  return `Loggy answered with error ${response.status}.`;
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 4500);
}
/** Runs an action and shows what went wrong, if anything. */
const attempt = (action) => async (...args) => {
  try {
    await action(...args);
  } catch (error) {
    toast(error.message);
  }
};

const when = (ms) =>
  new Date(ms).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
const ago = (ms) => {
  const minutes = Math.round((Date.now() - ms) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  return minutes < 2880 ? `${Math.round(minutes / 60)} h ago` : `${Math.round(minutes / 1440)} days ago`;
};
const count = (n, word) => `${n.toLocaleString()} ${word}${n === 1 ? "" : "s"}`;
const money = (usd) => (usd > 0 && usd < 0.01 ? "under $0.01" : `$${usd.toFixed(2)}`);

function show(title, nodes, { actions = [], asking = false } = {}) {
  $("title").textContent = title;
  document.title = title === "Loggy" ? "Loggy" : `${title} · Loggy`;
  $("actions").replaceChildren(...actions);
  $("ask").hidden = !asking;
  view.replaceChildren(...[nodes].flat().filter(Boolean));
}

// ---- routing ---------------------------------------------------------------

let page = 0; // Changes on every navigation, so a slow answer never draws over a newer page.

async function route() {
  const mine = ++page;
  const [name, id] = location.hash.replace(/^#\/?/, "").split("/");
  closeMenu();
  document.querySelectorAll("#side nav a").forEach((a) => a.setAttribute("aria-current", a.hash === `#/${name}` ? "page" : "false"));
  history(name === "c" ? Number(id) : null);
  const pages = { "": home, c: conversation, logs, sources, settings };
  try {
    await (pages[name] ?? home)(() => mine === page, id);
  } catch (error) {
    if (mine === page) show("Loggy", h("p", { class: "notice bad" }, error.message));
  }
}

async function history(current) {
  try {
    const all = await get("/conversations");
    const group = (label, items) =>
      items.length
        ? [h("h2", {}, label), ...items.map((c) => h("a", { href: `#/c/${c.id}`, title: c.title, "aria-current": c.id === current && "page" }, c.title))]
        : [];
    $("history").replaceChildren(
      ...group("Past questions", all.filter((c) => !c.is_archived)),
      ...group("Archived", all.filter((c) => c.is_archived)),
    );
  } catch { /* the page itself reports connection problems */ }
}

// ---- home ------------------------------------------------------------------

async function home(current) {
  const o = await get("/overview");
  if (!current()) return;
  const ideas = ["Is anything wrong right now?", "What changed in the last 24 hours?", "Did any container crash or restart this week?"];
  show("Loggy", [
    !o.has_key &&
      h("p", { class: "notice" }, "To ask questions, ", h("a", { href: "#/settings" }, "add your Anthropic API key"), ". Everything else on this page works without one."),
    o.docker_error && h("p", { class: "notice bad" }, "Container logs are not being collected. ", o.docker_error),
    !o.docker_error && !o.sources && h("p", { class: "notice" }, "No sources are switched on yet. ", h("a", { href: "#/sources" }, "Choose what to collect"), "."),
    ...o.stopped.map((c) => h("p", { class: "notice bad" }, h("b", {}, c.name), ` is not running: ${c.status} `, askButton(`Why did ${c.name} stop? Its status is "${c.status}".`))),
    h("div", { class: "stats" },
      h("div", {}, h("b", { class: o.errors ? "error" : "good" }, o.errors.toLocaleString()), h("span", {}, " errors")),
      h("div", {}, h("b", { class: o.warnings ? "warning" : "good" }, o.warnings.toLocaleString()), h("span", {}, " warnings")),
      h("div", {}, h("b", {}, o.lines.toLocaleString()), h("span", {}, ` lines from ${count(o.sources, "source")}, last 24 hours`))),
    h("div", { class: "suggest" }, ideas.map((text) => h("button", { onclick: () => ask(text) }, text))),
    o.problems.length ? h("h2", {}, "Most serious in the last 24 hours") : o.lines ? h("p", { class: "muted" }, "No warnings or errors in the last 24 hours.") : null,
    ...o.problems.map((p) =>
      h("div", { class: "problem" },
        h("div", {}, h("b", {}, p.source), " ", p.is_new && h("span", { class: "new" }, "New"), " ",
          h("span", { class: p.level >= 40 ? "error" : "warning" }, count(p.count, p.level >= 40 ? "error" : "warning")),
          h("small", {}, `, last ${ago(p.last_ts)}`)),
        h("div", { class: "lines", title: p.example }, p.example),
        askButton(`Why does ${p.source} log this, does it matter, and how do I fix it?\n\n${p.example.slice(0, 600)}`))),
  ], { asking: true });
  if (matchMedia("(min-width: 761px)").matches) $("question").focus();
}
const askButton = (text) => h("button", { onclick: () => ask(text) }, "Ask why");

// ---- conversation ----------------------------------------------------------

let live = null; // The answer being streamed here: {id, abort}

async function conversation(current, id) {
  id = Number(id);
  if (live?.id === id) return; // already on screen
  const c = await get(`/conversations/${id}`);
  if (!current()) return;
  show(c.title, c.messages.map(message), { actions: conversationActions(c), asking: true });
  const last = c.messages.at(-1);
  if (c.running) {
    view.append(h("p", { class: "working muted" }, "Loggy is still working on this"));
    setBusy(id);
    setTimeout(() => current() && route(), 2500);
  } else {
    setBusy(null);
    if (last?.role === "user" || last?.meta.error) view.append(h("p", {}, h("button", { onclick: () => ask("", id) }, "Try again")));
  }
  view.scrollTop = view.scrollHeight;
}

function conversationActions(c) {
  return [
    h("a", { class: "button", href: `/api/conversations/${c.id}/export`, download: "" }, "Export"),
    h("button", { onclick: attempt(async () => { await api(`/conversations/${c.id}`, "PATCH", { is_archived: !c.is_archived }); route(); }) }, c.is_archived ? "Unarchive" : "Archive"),
    confirmButton("Delete", async () => { await api(`/conversations/${c.id}`, "DELETE"); location.hash = "#/"; }),
  ];
}

/** Asks for a second click instead of opening a dialog. */
function confirmButton(label, action) {
  let armed = false;
  const button = h("button", { class: "danger", onclick: attempt(async () => {
    if (armed) return action();
    armed = true;
    button.textContent = `${label} for good?`;
    setTimeout(() => { armed = false; button.textContent = label; }, 4000);
  }) }, label);
  return button;
}

function message(m) {
  if (m.role === "user") return h("div", { class: "msg user" }, m.content);
  return h("div", { class: "msg" }, stepList(m.meta.steps ?? []), markdown(m.content),
    m.meta.error && !m.content.includes(m.meta.error) && h("p", { class: "error" }, m.meta.error),
    m.cost > 0 && h("small", {}, `Cost ${money(m.cost)}`));
}
const stepList = (steps) =>
  steps.length ? h("details", { class: "steps" }, h("summary", {}, `Looked at the logs ${count(steps.length, "time")}`), h("ul", {}, steps.map((s) => h("li", {}, s.note)))) : null;

function setBusy(id) {
  $("send").textContent = id == null ? "Ask" : "Stop";
  $("send").dataset.stop = id ?? "";
}

async function ask(text, id = location.hash.startsWith("#/c/") ? Number(location.hash.slice(4)) : null) {
  if (live) return toast("Loggy is still answering. Stop it first, or wait a moment.");
  const abort = new AbortController();
  live = { id, abort };
  let response;
  try {
    response = await fetch("/api/ask", {
      method: "POST", signal: abort.signal, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conversation_id: id, message: text }),
    });
    if (!response.ok) throw new Error(await problem(response));
  } catch (error) {
    if (abort.signal.aborted) return; // the user moved on; the server carries on
    live = null;
    $("question").value ||= text; // never lose what was typed
    return toast(error instanceof TypeError ? "Could not reach Loggy. Is the container running?" : error.message);
  }

  const steps = [];
  let answer = "", cost = 0, failed = "", finished = false;
  const list = h("ul"), progress = h("div", { class: "steps" }, h("span", { class: "working" }, "Looking"), list);
  const body = h("div");
  const bubble = h("div", { class: "msg" }, progress, body);
  let drawing = false;
  const draw = () => {
    if (drawing) return;
    drawing = true;
    requestAnimationFrame(() => {
      drawing = false;
      const follow = view.scrollHeight - view.scrollTop - view.clientHeight < 120;
      body.replaceChildren(markdown(answer));
      if (follow) view.scrollTop = view.scrollHeight;
    });
  };
  const handle = {
    start(e) {
      if (id == null) {
        show(text.split("\n")[0], [], { asking: true });
      }
      live.id = id = e.conversation_id;
      if (!text) view.querySelectorAll("p:last-child:has(button)").forEach((n) => n.remove());
      if (text) view.append(h("div", { class: "msg user" }, text));
      view.append(bubble);
      setBusy(id);
      location.hash = `#/c/${id}`;
      view.scrollTop = view.scrollHeight;
    },
    text(e) { answer += e.text; draw(); },
    reset() { answer = ""; draw(); },
    step(e) { steps.push(e); list.append(h("li", {}, e.note)); draw(); },
    cost(e) { cost = e.cost; },
    error(e) { failed = e.message; finished = true; },
    done() { finished = true; },
  };
  try {
    let buffer = "";
    for await (const chunk of chunks(response.body.pipeThrough(new TextDecoderStream()))) {
      const events = (buffer + chunk).split("\n\n");
      buffer = events.pop();
      for (const event of events) {
        if (!event.startsWith("data: ")) continue;
        const e = JSON.parse(event.slice(6));
        handle[e.type]?.(e);
      }
    }
  } catch { /* the connection dropped, or the user moved on */ }
  live = null;
  if (abort.signal.aborted) return;
  setBusy(null);
  history(id);
  if (!finished) return route(); // the answer continues on the server, so go and fetch it
  body.replaceChildren(markdown(answer));
  progress.replaceWith(stepList(steps) ?? "");
  if (failed) bubble.append(h("p", { class: "error" }, failed), h("p", {}, h("button", { onclick: () => ask("", id) }, "Try again")));
  if (cost) bubble.append(h("small", {}, `Cost ${money(cost)}`));
  get(`/conversations/${id}`).then((c) => location.hash === `#/c/${id}` && $("actions").replaceChildren(...conversationActions(c)), () => {});
}

async function* chunks(stream) {
  const reader = stream.getReader(); // Safari cannot iterate a stream directly
  for (let r; !(r = await reader.read()).done; ) yield r.value;
}

// ---- logs ------------------------------------------------------------------

const filter = { q: "", source: "", level: "", hours: "24" };

async function logs(current) {
  const { sources: all } = await get("/sources");
  if (!current()) return;
  const status = h("p", { class: "muted", role: "status" });
  const output = h("div", { class: "lines" });
  let turn = 0;
  const load = attempt(async () => {
    const mine = ++turn;
    const result = await get("/logs?" + new URLSearchParams(filter));
    if (mine !== turn || !current()) return;
    status.textContent = !result.total ? "Nothing matched."
      : result.lines.length < result.total ? `The newest ${result.lines.length} of ${result.total.toLocaleString()} matching lines`
      : count(result.total, "matching line");
    output.replaceChildren(...result.lines.reverse().map((l) =>
      h("div", { class: "row" }, h("span", {}, when(l.ts)), h("span", { title: l.source }, l.source), h("span", { class: l.level }, l.msg))));
  });
  let timer;
  const pick = (key, label, options) =>
    h("select", { "aria-label": label, onchange: (e) => { filter[key] = e.target.value; load(); } },
      options.map(([value, text]) => h("option", { value, selected: filter[key] === value }, text)));
  const search = h("input", { type: "search", placeholder: "Text to find", "aria-label": "Text to find",
    oninput: (e) => { filter.q = e.target.value; clearTimeout(timer); timer = setTimeout(load, 300); } });
  search.value = filter.q;
  show("Logs", [
    h("div", { class: "filters wide" }, search,
      pick("source", "Source", [["", "All sources"], ...all.map((s) => [s.name, s.name])]),
      pick("level", "Level", [["", "Every level"], ["warning", "Warnings and errors"], ["error", "Errors only"]]),
      pick("hours", "Time", [["1", "Last hour"], ["24", "Last 24 hours"], ["168", "Last 7 days"], ["8760", "Everything held"]]),
      h("button", { onclick: load }, "Refresh")),
    Object.assign(status, { className: "muted wide" }), Object.assign(output, { className: "lines wide" }),
  ]);
  load();
}

// ---- sources ---------------------------------------------------------------

async function sources(current) {
  const s = await get("/sources");
  if (!current()) return;
  const row = (x) => {
    const id = `source-${x.name}`;
    const details = [x.kind === "file" ? x.target : x.status, x.enabled && count(x.lines_24h, "line") + " in 24 h", x.last_ts && `last ${ago(x.last_ts)}`];
    return h("div", { class: "source" },
      h("input", { type: "checkbox", id, checked: x.enabled, onchange: attempt(async (e) => {
        const box = e.target;
        try { await api(`/sources/${encodeURIComponent(x.name)}`, "PATCH", { enabled: box.checked }); }
        catch (error) { box.checked = !box.checked; throw error; }
      }) }),
      h("label", { for: id }, x.name),
      h("div", { class: "muted" }, details.filter(Boolean).join(" · "), x.error && h("div", { class: "error" }, x.error)),
      x.kind === "file" && x.target !== "/var/log/syslog" && confirmButton("Remove", async () => { await api(`/sources/${encodeURIComponent(x.name)}`, "DELETE"); route(); }));
  };
  const name = h("input", { placeholder: "Name, like nginx", "aria-label": "Name", required: true });
  const path = h("input", { placeholder: `${s.file_roots.at(-1)}/nginx/error.log`, "aria-label": "Path inside the container", required: true });
  show("Sources", [
    s.docker_error && h("p", { class: "notice bad" }, s.docker_error),
    h("p", { class: "muted" }, `Logs are kept on this server and use ${s.used_mb} MB. Lines from the sources you switch on can be sent to Anthropic when you ask a question. Passwords, tokens and keys that Loggy recognises are removed first.`),
    ...s.sources.map(row),
    h("h2", {}, "Add a log file"),
    h("p", { class: "muted" }, `For apps that write to a file. The file has to be inside ${s.file_roots.join(" or ")} in the Loggy container.`),
    h("form", { class: "inline", onsubmit: attempt(async (e) => { e.preventDefault(); await api("/sources", "POST", { name: name.value.trim(), path: path.value.trim() }); route(); }) },
      name, path, h("button", {}, "Add")),
  ]);
}

// ---- settings --------------------------------------------------------------

async function settings(current) {
  const s = await get("/settings");
  if (!current()) return;
  const save = attempt(async (changes) => { await api("/settings", "PUT", changes); toast("Saved"); });
  const key = h("input", { type: "password", autocomplete: "off", placeholder: s.key_hint ? `Saved, ends in ${s.key_hint}` : "sk-ant-…", id: "key" });
  const number = (id, value, name, props) =>
    h("input", { type: "number", id, value: String(value), ...props, onchange: (e) => e.target.reportValidity() && e.target.value && save({ [name]: Number(e.target.value) }) });
  const context = h("textarea", { id: "context", rows: "5", maxlength: "10000", placeholder: "For example: i5-12400, 32 GB, array of 6 disks plus an NVMe cache. Jellyfin uses the Intel GPU." });
  context.value = s.user_context;
  show("Settings", [
    h("fieldset", {},
      h("label", { class: "field", for: "key" }, "Anthropic API key"),
      h("form", { class: "inline", onsubmit: attempt(async (e) => { e.preventDefault(); await api("/settings", "PUT", { api_key: key.value.trim() }); toast("The key works and is saved"); route(); }) }, key, h("button", {}, "Check and save")),
      h("small", {}, s.key_from === "environment" ? "In use from the container's settings. A key saved here takes priority." : "Get one at console.anthropic.com. It stays on this server.")),
    h("fieldset", {}, h("legend", {}, "Model"),
      s.models.map((m) => h("label", { class: "check" },
        h("input", { type: "radio", name: "model", checked: m.id === s.model, onchange: () => save({ model: m.id }) }), h("span", {}, m.name, " ", h("small", {}, m.hint))))),
    h("fieldset", {}, h("label", { class: "field", for: "budget" }, "Spending limit per question, in US dollars"),
      number("budget", s.budget_usd, "budget_usd", { min: "0.01", max: "20", step: "0.01" }),
      h("small", {}, `Near this limit Loggy stops looking and answers with what it has, so a question can end slightly above it. Spent this month: ${money(s.spent_month)}. In total: ${money(s.spent_total)}.`)),
    h("fieldset", {}, h("label", { class: "field", for: "context" }, "About your server"), context,
      h("button", { onclick: () => save({ user_context: context.value }) }, "Save"), h("small", {}, "Sent along with every question.")),
    h("fieldset", {}, h("label", { class: "field", for: "days" }, "Days of logs to keep"),
      number("days", s.retention_days, "retention_days", { min: "1", max: "365" })),
    h("fieldset", {}, h("label", { class: "check" },
      h("input", { type: "checkbox", checked: s.auto_enable, onchange: (e) => save({ auto_enable: e.target.checked }) }), "Collect logs from new containers automatically")),
  ]);
}

// ---- the question box and menu ---------------------------------------------

const box = $("question");
const fit = () => { box.style.height = "auto"; box.style.height = `${box.scrollHeight + 2}px`; };
box.addEventListener("input", fit);
box.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!$("send").dataset.stop) $("ask").requestSubmit(); }
});
$("ask").addEventListener("submit", attempt(async (e) => {
  e.preventDefault();
  if ($("send").dataset.stop) return void (await api(`/conversations/${$("send").dataset.stop}/stop`, "POST"));
  const text = box.value.trim();
  if (!text) return;
  box.value = "";
  fit();
  await ask(text);
}));

function closeMenu() {
  document.body.classList.remove("menu-open");
  $("shade").hidden = true;
  $("menu").setAttribute("aria-expanded", "false");
}
$("menu").addEventListener("click", () => {
  document.body.classList.add("menu-open");
  $("shade").hidden = false;
  $("menu").setAttribute("aria-expanded", "true");
});
$("shade").addEventListener("click", closeMenu);
document.addEventListener("keydown", (e) => e.key === "Escape" && closeMenu());

addEventListener("hashchange", () => {
  // Leaving a running answer: it keeps going on the server and is there on return.
  if (live && location.hash !== `#/c/${live.id}`) { live.abort.abort(); live = null; setBusy(null); }
  route();
});
route();
