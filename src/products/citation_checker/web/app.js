import { $, action, api as call, busy, el, say, showUser } from "/static/common.js";

const api = (path, ...rest) => call("/citation-checker" + path, ...rest);
const PAGE = 50, POLL_MS = 1500;
const VERDICTS = { "missing-source": "Source missing", unsupported: "Not supported", "needs-review": "Needs review", partial: "Partly supported", "not-judged": "Not judged", supported: "Supported" };
let list = [], check = null, shown = [], filter = "", sources = {}, timer = 0;

const plural = (n, one) => `${n.toLocaleString()} ${one}${n === 1 ? "" : "s"}`;
const total = (c) => Object.values(c.verdicts).reduce((a, b) => a + b, 0);
const waiting = (c) => c.status === "working" || c.ai_status === "working";
const note = (textContent) => el("p", { className: "note", textContent });

// The page is drawn again while it waits for news. The keyboard focus stays where it was.
function keepFocus(box, draw) {
  const all = () => [...box.querySelectorAll("button, summary")], at = all().indexOf(document.activeElement);
  draw();
  if (at >= 0) all()[at]?.focus({ preventScroll: true });
}

// Saved checks
async function loadList(older = false) {
  const page = await api(`/checks?limit=${PAGE}` + (older ? `&before=${list.at(-1).id}` : ""));
  list = older ? [...list, ...page] : page;
  $("older").hidden = page.length < PAGE;
  renderList();
}
function renderList() {
  keepFocus($("checks"), () => $("checks").replaceChildren(...list.map((c) => {
    const state = { working: "Reading", failed: "Could not be checked" }[c.status] ?? plural(total(c), "citation");
    const b = action("", () => openCheck(c.id));
    b.append(el("span", { textContent: c.title }), el("small", { textContent: `${state}, ${new Date(c.created_at).toLocaleDateString()}` }));
    if (check?.id === c.id) b.setAttribute("aria-current", "true");
    return el("li", {}, b);
  })));
  if (!list.length) $("checks").append(el("li", { className: "soft", textContent: "No checks yet." }));
}

// New check
function showStart() {
  check = null; clearTimeout(timer);
  $("start").hidden = false; $("check").hidden = true;
  renderList(); renderSources();
}
function renderSources() {
  $("sources").replaceChildren(...Object.entries(sources).map(([key, text]) =>
    el("li", {}, el("span", {}, el("strong", { textContent: key }), ` ${plural(text.length, "character")}`), action("Remove", () => { delete sources[key]; renderSources(); }))));
  if (!Object.keys(sources).length) $("sources").append(el("li", { className: "soft", textContent: "No sources yet. Citations without a source are listed as missing." }));
}
function fill({ title, draft, sources: found }) {
  const form = $("add").elements;
  form.title.value = title; form.draft.value = draft; sources = { ...found };
  renderSources();
}
$("files").onchange = async (event) => {
  const problems = [];
  for (const file of event.target.files) {
    try { sources[file.name.replace(/\.[^.]+$/, "").normalize("NFC")] = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer()); }
    catch { problems.push(`${file.name} is not UTF-8 text. Convert it to a text file first.`); }
  }
  say(problems.join(" "), true);
  event.target.value = "";
  renderSources();
};
$("add-source").onclick = () => {
  const key = $("key").value.trim().replace(/^\[?@/, "").replace(/\]$/, ""), text = $("body").value;
  if (!key || !text.trim()) return say("Write the citation key and paste the text of the source.", true);
  sources[key] = text; $("key").value = $("body").value = ""; say(""); renderSources();
};
$("example").onclick = (e) => busy(e.target, "Loading…", async () => fill(await api("/example")));
$("add").onsubmit = (event) => {
  event.preventDefault();
  const form = event.target.elements;
  busy(event.submitter, "Saving…", async () => {
    if ($("body").value.trim()) throw new Error("You pasted a source but did not add it. Choose “Add source” first.");
    const saved = await api("/checks", "POST", { title: form.title.value, draft: form.draft.value, sources, ai: form.ai.checked });
    event.target.reset(); sources = {};
    list = [saved, ...list]; await show(saved);
  });
};

// One check
async function openCheck(id) {
  say("Loading…");
  try { await show(await api(`/checks/${id}`)); $("check").focus({ preventScroll: innerWidth > 680 }); say(""); } catch (e) { say(e.message, true); }
}
async function show(fresh) {
  if (check?.id !== fresh.id) { filter = ""; shown = []; }
  check = fresh;
  list = list.map((c) => (c.id === fresh.id ? fresh : c));
  $("start").hidden = true; $("check").hidden = false;
  renderList(); renderCheck();
  await loadCitations(Math.max(shown.length, PAGE));
  follow();
}
function follow() {
  clearTimeout(timer);
  if (!check || !waiting(check)) return;
  const id = check.id;
  timer = setTimeout(async () => {
    try {
      const fresh = await api(`/checks/${id}`);
      if (check?.id === id) await show(fresh);
    } catch (e) { if (check?.id === id) { say(e.message, true); follow(); } }
  }, POLL_MS);
}
async function loadCitations(count, from = []) {
  const { id } = check, wanted = filter;
  let found = from, page = [];
  if (check.status === "ready") do {
    page = await api(`/checks/${id}/citations?limit=${PAGE}&after=${found.at(-1)?.position ?? 0}` + (wanted ? `&verdict=${wanted}` : ""));
    found = [...found, ...page];
  } while (page.length === PAGE && found.length < count);
  if (check?.id !== id || wanted !== filter) return;
  shown = found;
  $("more").hidden = page.length < PAGE;
  draw(id);
  if (check.status === "ready" && !shown.length) $("citations").append(el("li", { className: "soft", textContent: "No citations with this result." }));
}
// What a person opened stays open.
function draw(id) {
  const old = $("citations").dataset.check === id ? [...$("citations").querySelectorAll("details")] : [];
  const open = new Map(old.map((d) => [d.dataset.position, d.open]));
  $("citations").dataset.check = id;
  keepFocus($("citations"), () => $("citations").replaceChildren(...shown.map(citation)));
  for (const d of $("citations").querySelectorAll("details")) {
    if (open.has(d.dataset.position)) d.open = open.get(d.dataset.position);
  }
}
function renderCheck() {
  const c = check;
  $("title").textContent = c.title;
  $("added").textContent = `Checked ${new Date(c.created_at).toLocaleString()} by ${c.created_by}, with ${plural(c.sources, "source")}`;
  $("state").replaceChildren(...state(c).filter(Boolean));
  const names = Object.keys(VERDICTS).filter((v) => c.verdicts[v] || v === filter);
  $("filters").hidden = c.status !== "ready";
  keepFocus($("filters"), () => $("filters").replaceChildren(...["", ...names].map((v) => {
    const b = action(v ? `${VERDICTS[v]} ${c.verdicts[v] ?? 0}` : `All ${total(c)}`, () => { filter = v; renderCheck(); loadCitations(PAGE).catch((e) => say(e.message, true)); });
    b.setAttribute("aria-pressed", v === filter);
    return b;
  })));
}
function state(c) {
  if (c.status === "working") return [note("Reading the draft and its sources. This takes a few seconds.")];
  if (c.status === "failed") return [note(c.error)];
  const open = c.verdicts["not-judged"] ?? 0;
  if (c.ai_status === "working") return [note(`The AI is judging. ${plural(open, "citation")} to go.`)];
  const ask = open > 0 && el("div", { className: "row" }, action(c.ai_status === "failed" ? "Let the AI go on" : "Let the AI judge", (e) => busy(e.target, "Starting…", async () => show(await api(`/checks/${c.id}/judgements`, "POST"))), "main"),
    el("small", { textContent: "This sends the cited sentences and sources to Anthropic." }));
  return [c.ai_error && note(`The AI stopped: ${c.ai_error}`),
    open > 0 && el("p", { textContent: "“Not judged” means that evidence was collected, but nobody has decided whether it supports the sentence." }), ask,
    c.ai_status !== "none" && el("p", { className: "soft", textContent: "Quotes with a green line were found in the source. That does not prove that the AI is right, so read the quote in its context." })];
}
const quote = (textContent, className = "") => el("blockquote", { textContent, className });
function citation(c) {
  const parts = [el("span", { className: `verdict ${c.verdict}`, textContent: VERDICTS[c.verdict] }), ` · ${c.key}`, el("p", { className: "claim", textContent: c.claim })];
  if (c.explanation) parts.push(el("p", { textContent: `AI: ${c.explanation}` }));
  parts.push(...c.quotes.map((q) => quote(q, "found")), ...c.warnings.map((w) => note(`${w}.`)));
  if (c.rejected_quotes.length) parts.push(el("p", { textContent: "AI quotes that are not in the source:" }), ...c.rejected_quotes.map((q) => quote(q, "rejected")));
  if (c.passages.length) {
    const nearest = c.passages.map((p) => quote(p.text));
    const details = el("details", { open: !c.quotes.length }, el("summary", { textContent: "Closest passages in the source" }), ...nearest);
    details.dataset.position = c.position;
    parts.push(details);
  }
  return el("li", {}, ...parts);
}

$("more").onclick = (e) => busy(e.target, "Loading…", () => loadCitations(shown.length + PAGE, shown));
$("older").onclick = (e) => busy(e.target, "Loading…", () => loadList(true));
$("new").onclick = () => { say(""); $("add").reset(); sources = {}; showStart(); };
$("again").onclick = (e) => busy(e.target, "Loading…", async () => { const { title } = check, material = await api(`/checks/${check.id}/material`); showStart(); fill({ title, ...material }); });
$("delete").onclick = (e) => { if (confirm(`Delete “${check.title}” with its draft and sources?`)) busy(e.target, "Deleting…", async () => { await api(`/checks/${check.id}`, "DELETE"); await loadList(); showStart(); }); };

async function start() {
  await loadList();
  if (list.length) await show(await api(`/checks/${list[0].id}`)); else showStart();
}
say("Loading…");
showUser().then(start).then(() => say(""), (e) => say(e.message, true));
