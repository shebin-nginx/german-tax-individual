"use strict";
/* ---- Folder and years: sort the papers, choose the years, read them ---- */
let F = null, ticked = null, showPlan = false, fileFilter = "";
const rtDefault = () => boot.runtimes.find(r => r.id === (F && F._rt || F && F.runtime)) || boot.runtimes.find(r => r.ready) || boot.runtimes[0];
function readerPick(o, redraw) {
  const cur = boot.runtimes.find(r => r.id === o._rt) || rtDefault(); o._rt = cur.id;
  if (!cur.models.includes(o._m)) o._m = cur.models.includes(o.model) ? o.model : cur.models[0];
  return [h("div", { class: "pick" }, boot.runtimes.map(r => h("label", { class: (r.id === cur.id ? "sel " : "") + (r.ready ? "" : "off") },
    h("span", { class: "row" }, h("input", { type: "radio", name: "rt", checked: r.id === cur.id, disabled: !r.ready, onchange: () => { o._rt = r.id; o._m = null; redraw(); } }), h("b", {}, r.name)), h("span", { class: "small mute" }, T`Runs at: ${r.where}. ${r.note}`)))),
    h("div", { class: "row mt" }, h("label", {}, "Model", h("select", { onchange: e => o._m = e.target.value }, cur.models.map(m => { const x = h("option", { value: m }, m); x.selected = m === o._m; return x; }))))];
}
function mayRead(o) {
  const cur = boot.runtimes.find(r => r.id === o._rt);
  if (cur.id === "ollama" || o._ok === cur.id || F && F.runtime === cur.id) return true;
  if (!confirm(T`The content of the papers will be sent to ${cur.where} to be read. Continue?`)) return false;
  o._ok = cur.id; return true;
}
function setF(v) { const k = F && F.id === v.id ? { _rt: F._rt, _m: F._m, _ok: F._ok } : {}; F = Object.assign(v, k); const s = v.sorted, bad = s && s.failed[0]; if (s) toast(bad ? T`${s.moved} files moved, ${s.failed.length} not: ${bad.file}: ${bad.why}.` : T`${s.moved} files moved.`); }
const same = (a, b) => JSON.stringify([a.files, a.years, a.skipped, a.job.running, a.undo]) === JSON.stringify([b.files, b.years, b.skipped, b.job.running, b.undo]);
let pollingF = false;
async function pollFolder() {
  if (pollingF) return; pollingF = true;
  try {
    while (F && F.job.running) {
      await new Promise(r => setTimeout(r, 1000));
      const fid = F.id, v = await api("folder", { id: fid }); if (!F || F.id !== fid) return;
      const changed = !same(F, v); setF(v);
      if (page === "folder") { if (changed) draw(); else progress(); }
      else if (S && S.folder === fid) { const was = P(); take(await api("view", { id: id() })); if (S && PAGES[page]) P() !== was || page === "docs" || !F.job.running ? redraw() : head(); }
    }
    if (F && F.job.error) toast(F.job.error);
  } finally { pollingF = false; }
}
function progress() {
  const j = F.job, p = $("#progress"); if (!p) return;
  const what = { look: T`Looking through the folder on this ${boot.place}`, ask: "Asking the AI for the year", read: j.text || "Reading the papers" }[j.kind] || "";
  p.replaceChildren(h("progress", { max: j.total || 1, value: j.total ? j.done || 0 : null }), h("div", { class: "row between" }, h("span", { class: "small mute" }, j.total ? T`${what}: ${j.done || 0} of ${j.total}` : what), btn(j.stop ? "Stopping" : "Stop", async () => { setF(await api("stop", { id: F.id })); progress(); }, "mini")));
}
const files = () => F.files.filter(f => !f.copy_of);
function folderPage() {
  const j = F.job, ys = F.years, usableY = ys.filter(y => y.rules !== "none");
  if (j.running) setTimeout(() => { progress(); pollFolder(); });
  ticked ??= null; const tick = ticked || new Set(usableY.filter(y => y.files).map(y => y.year));
  const n = files().filter(f => f.group !== "none" && (f.years.some(y => tick.has(y)) || !f.years.length)).length, unsure = files().filter(f => !f.sure), copies = F.files.length - files().length;
  const set = (y, on) => { ticked = new Set(tick); (Array.isArray(y) ? y : [y]).forEach(v => on ? ticked.add(v) : ticked.delete(v)); draw(); };
  const open = async y => { await openCase(y); };
  return [title("Folder and years", F.folder),
    j.running ? card(null, h("div", { id: "progress" })) : j.error ? h("div", { class: "note" }, h("p", {}, j.error)) : null,
    j.running && j.kind === "look" && !ys.length ? null : [
    card("Which years do you want to do?",
      ys.length ? h("div", { class: "scroll" }, h("table", {}, h("tr", {}, h("th", {}, h("label", { class: "chk" }, h("input", { type: "checkbox", checked: usableY.length > 0 && usableY.every(y => tick.has(y.year)), onchange: e => set(usableY.map(y => y.year), e.target.checked) }), "All years")), ["Papers", "Read", "To check", "Estimate so far", ""].map(t => h("th", {}, t))),
        ys.map(y => h("tr", {}, h("td", {}, h("label", { class: "chk" }, h("input", { type: "checkbox", checked: tick.has(y.year), disabled: y.rules === "none", onchange: e => set(y.year, e.target.checked) }), String(y.year)), y.rules === "none" ? h("div", { class: "small mute" }, "No tax rules for this year. Papers can still be sorted.") : y.rules === "look up" ? h("div", { class: "small mute" }, "New year: the AI looks up its tax rules first.") : null),
          h("td", {}, y.files), h("td", {}, y.read ?? 0), h("td", {}, y.open ?? 0), h("td", {}, y.refund != null ? h("span", { class: Number(y.refund) >= 0 ? "pos" : "neg" }, backOrPay(Number(y.refund))) : "–"), h("td", {}, y.rules === "ready" ? btn("Open", () => open(y.year), "mini") : null))))) : h("p", { class: "mute" }, F.files.length ? "No year could be read from these papers. Choose the years below." : "No readable papers in this folder."),
      h("div", { class: "row mt" }, h("label", {}, "Another year", h("select", { onchange: e => e.target.value && open(Number(e.target.value)) }, h("option", { value: "" }, "Choose"), F.all_years.filter(y => !ys.some(x => x.year === y)).map(y => h("option", { value: y }, y)))))),
    unsure.length && !j.running ? h("div", { class: "note" }, h("p", {}, unsure.length === 1 ? "1 paper needs your eye: the year is not certain. Choose it in the list below, or let the AI look." : T`${unsure.length} papers need your eye: the year is not certain. Choose it in the list below, or let the AI look.`), btn(unsure.length === 1 ? "Ask the AI about it" : T`Ask the AI about these ${unsure.length}`, async () => { if (!mayRead(F)) return; setF(await api("ask", { id: F.id, runtime: F._rt, model: F._m })); draw(); })) : null,
    card("Who reads your papers?", readerPick(F, draw),
      h("div", { class: "row mt" }, btn(tick.size === 1 ? T`Read ${n} papers of this year` : T`Read ${n} papers of these ${tick.size} years`, async () => { if (!tick.size) return toast("Tick at least one year"); if (!mayRead(F)) return; setF(await api("read", { id: F.id, years: [...tick], runtime: F._rt, model: F._m })); draw(); }, "main" + (j.running ? " off" : "")), h("span", { class: "small mute" }, "Papers that were read before are not read again."))),
    card("Sort the files into folders",
      h("p", {}, !F.plan.length ? "Every file whose year is certain already lies in the right folder." : F.plan.length === 1 ? T`1 of ${F.files.length} files is not in a folder for its year and kind. The app can move it, like ${F.plan[0].to}.` : T`${F.plan.length} of ${F.files.length} files are not in a folder for their year and kind. The app can move them, like ${F.plan[0].to}.`), copies ? h("p", { class: "small mute" }, copies === 1 ? "1 file is an exact copy of another one. It counts only once and goes to the folder \"duplicates\". Nothing is deleted." : T`${copies} files are exact copies of another one. They count only once and go to the folder "duplicates". Nothing is deleted.`) : null,
      h("div", { class: "row" }, F.plan.length ? btn(showPlan ? "Hide the list" : "Show what would move", () => { showPlan = !showPlan; draw(); }) : null, F.plan.length && showPlan ? btn(T`Move ${F.plan.length} files`, async () => { showPlan = false; setF(await api("sort", { id: F.id })); draw(); }, "main") : null, F.undo ? btn(T`Undo the last sorting (${F.undo} files)`, async () => { setF(await api("unsort", { id: F.id })); draw(); }) : null),
      showPlan ? h("div", { class: "scroll tall mt" }, h("table", {}, h("tr", {}, h("th", {}, "Now"), h("th", {}, "New place")), F.plan.map(p => h("tr", {}, h("td", {}, p.from), h("td", {}, p.to))))) : null),
    fileList()]];
}
function fileList() {
  const list = files().sort((a, b) => a.sure - b.sure || (b.years[0] || 0) - (a.years[0] || 0) || a.group.localeCompare(b.group) || a.file.localeCompare(b.file)), tabs = [["", "All"], ["?", "Not certain"], ...F.years.map(y => [String(y.year), String(y.year)])];
  const shown = list.filter(f => !fileFilter || (fileFilter === "?" ? !f.sure : f.years.includes(Number(fileFilter))));
  const all = [...new Set([...F.all_years, ...F.years.map(y => y.year)])].sort((a, b) => b - a);
  const put = async (f, b) => { setF(await api("assign", { id: F.id, files: [f.file], ...b })); draw(); };
  const pickYear = f => h("select", { "aria-label": "Year", onchange: async e => { const v = e.target.value; if (v === "none") return put(f, { group: "none" }); let y = v === "many" ? (prompt(tr("Which years does it cover? For example: 2022, 2023"), f.years.join(", ")) || "").match(/20\d\d/g) : v ? [v] : []; if (!y) return draw(); put(f, { years: y.map(Number), ...(f.group === "none" ? { group: "other" } : {}) }); } },
    [["", "Year?"], ...all.map(y => [String(y), y]), ["many", f.years.length > 1 ? f.years.join(", ") : "Several years"], ["none", "Not for taxes"]].map(([v, t]) => { const o = h("option", { value: v }, t); o.selected = v === (f.group === "none" ? "none" : f.years.length > 1 ? "many" : String(f.years[0] ?? "")); return o; }));
  const pickGroup = f => h("select", { "aria-label": "Kind of paper", onchange: e => put(f, { group: e.target.value }) }, f.group === "none" ? h("option", { value: "none" }, "–") : null, Object.entries(F.groups).map(([k, t]) => { const o = h("option", { value: k }, t); o.selected = k === f.group; return o; }));
  return [card(T`${files().length} papers`, h("div", { class: "row" }, tabs.map(([k, t]) => btn(t, () => { fileFilter = k; draw(); }, "mini" + (fileFilter === k ? " on" : "")))),
    h("div", { class: "scroll mt" }, h("table", { class: "files" }, h("tr", {}, ["Paper", "Year", "Type"].map(t => h("th", {}, t))), shown.map(f => h("tr", {}, h("td", {}, btn(f.file, () => api("show", { folder: F.id, file: f.file }), "mini wrap"), h("div", { class: "small " + (f.sure ? "mute" : "late") }, f.why, " ", !f.sure && f.years.length ? btn("Yes, this is right", () => put(f, { years: f.years }), "mini") : null)), h("td", {}, pickYear(f)), h("td", {}, pickGroup(f))))))),
    F.skipped.length ? card(T`${F.skipped.length} files the app cannot read`, h("ul", { class: "list" }, F.skipped.map(s => h("li", {}, h("span", {}, s.file), h("span", { class: "small mute" }, s.why))))) : null];
}
async function openCase(y) { const v = await api("case", { id: F.id, year: y }), k = await api("catalog", { year: y }); do await flush(); while (dirty); if (!F) return; S = v; cat = k; guideRows = byHand = null; page = S.case.profile.status ? "missing" : "family"; draw(); window.scrollTo(0, 0); }
async function toFolder(fid) { setF(await api("folder", { id: fid || F.id })); page = "folder"; draw(); }

/* ---- Tax rules ---- */
let R = null, ruleTimer = null;
const show = (v, kind) => kind === "eur" ? eur(v).replace(/[.,]00(?=\D*$)/, "") : kind === "pct" ? T`${dec(+(Number(v) * 100).toFixed(2))}%` : kind === "bool" ? (v ? "yes" : "no") : typeof v === "object" ? null : dec(v);
// a short form for lists: the tax table by its basic allowance, child benefit by its monthly amounts
const brief = (v, kind) => kind === "tariff" ? T`tax-free up to ${show(v.free, "eur")}` : kind === "kindergeld" ? each(Array.isArray(v[0]) ? v[11] : v) : show(v, kind) ?? "table";
const each = v => v.length === 1 ? T`${show(v[0], "eur")} per child` : v.map(a => show(a, "eur")).join(" / ");
// the tables of the law, for people
function lawTable(v, kind) {
  const E = x => show(x, "eur"), P = x => show(x, "pct"), years = Object.keys(v).sort(), t = (head, rows) => h("table", { class: "rates" }, h("tr", {}, head.map(x => h("th", {}, x))), rows.map(r => h("tr", {}, r.map(x => h("td", {}, x)))));
  if (kind === "tariff") {
    let from = v.free;
    return t(["Taxable income above", "Tax on each further euro"], [[E(0), P(0)], ...v.zones.map(z => {
      const lo = from, end = z.rate ? 0 : (2 * z.a * (z.to - lo) / 1e4 + Number(z.b)) / 1e4;
      from = z.to;
      return [E(lo), z.rate ? P(z.rate) : T`rises from ${Math.round(z.b / 100)}% to ${Math.round(end * 100)}%`];
    })]);
  }
  if (kind === "kindergeld") {
    if (!Array.isArray(v[0])) return each(v);
    const n = v.findIndex(m => String(m) !== String(v[0]));
    return t(["", "1st / 2nd / 3rd / each further child"], n < 0 ? [["All year", each(v[0])]] : [[T`Month 1 to ${n}`, each(v[0])], [T`Month ${n + 1} to 12`, each(v[11])]]);
  }
  if (kind === "burden") return t(["Share of the income", T`up to ${E(v.steps[0])}`, T`up to ${E(v.steps[1])}`, "above"], [["One person", v.single], ["Couple", v.couple], ["1 or 2 children", v.kids], ["3 children or more", v.many]].map(([a, b]) => [a, ...b.map(P)]));
  if (kind === "afa") return t(["Building completed", "Per year"], v.map((x, n) => [x.from ? T`from ${x.from}` : T`before ${v[n + 1].from}`, P(x.rate)]));
  if (kind === "degrees" || kind === "levels") return t([kind === "levels" ? "Care level" : "Degree of disability", "Per year"], years.sort((a, b) => a - b).map(k => [k, E(v[k])]));
  const n = Number(kind.slice(-1));          // cohort1, cohort2, cohort3: a value for life, set by the year it began
  return t([n === 2 ? "Year after the 64th birthday" : "First year of the pension", ...(n === 1 ? ["Taxable share"] : ["Share", "At most", "Extra"].slice(0, n))], years.map(k => [k, ...[v[k]].flat().map((x, i) => i ? E(x) : P(x))]));
}
async function rulesPage(y) { R = await api("rules", { year: y || (R && R.year) || (S && S.case.year) || boot.years[0] }); page = "rules"; draw(); }
function rules() {
  const r = R, now = Number(boot.today.slice(0, 4)), o = F || (R._o ??= boot._o ??= {}), ys = [...new Set([...boot.years, ...r.years, now, now + 1])].sort((a, b) => b - a);
  clearTimeout(ruleTimer);
  if (r.job.running) ruleTimer = setTimeout(async () => { if (page !== "rules") return; R = await api("rules", { year: r.year }); if (!R.job.running) boot = await api("start"); draw(); }, 1500);
  const src = v => v.u ? h("a", { href: v.u, target: "_blank", rel: "noreferrer" }, "Source") : null, laws = {};
  if (r.ready) for (const v of r.values) (laws[`${v.law}: ${v.title}`] ??= []).push(v);
  const part = (t, l, f) => l && l.length ? card(t, h("ul", { class: "list" }, l.map(f))) : null;
  return [title("Tax rules", "Every amount this app calculates with, and the sentence of the law it comes from."),
    card(null, h("div", { class: "row between" }, h("label", {}, "Tax year", h("select", { onchange: e => rulesPage(Number(e.target.value)) }, ys.map(y => { const x = h("option", { value: y }, y); x.selected = y === r.year; return x; }))),
      h("div", {}, r.ready ? [h("span", { class: "tag " + (r.final ? "ok" : "") }, r.final ? "Final" : "Can still change"), h("span", { class: "small mute" }, " ", T`Checked on ${r.checked}`)] : h("span", { class: "tag bad" }, "No rules yet")), r.can_undo ? btn("Undo the last change", async () => { R = await api("rules_undo", { year: r.year }); draw(); }, "mini") : null),
      r.ready && !r.final ? h("p", { class: "small mute mt" }, r.early ? "The law may have changed since these rules were checked. Look again." : T`Parliament can change the rules of ${r.year} until the year is over, sometimes later.`) : null,
      !r.ready && !r.possible ? h("p", { class: "mt" }, T`The official law site shows only the law of today, so the rules for ${r.year} cannot be looked up.`) : null),
    r.possible ? card(r.ready ? "Look for changes" : T`Look up the rules for ${r.year}`, h("p", { class: "small mute" }, "The app downloads the official law text. Two AI readings must find the same amount in the same sentence, or the amount is not used. Nothing about you is sent."), readerPick(o, draw),
      h("div", { class: "row mt" }, r.job.running ? btn("Stop", async () => { R = await api("rules_stop", { year: r.year }); draw(); }) : btn(r.ready ? "Check the law now" : "Look up now", async () => { R = await api("rules_update", { year: r.year, runtime: o._rt, model: o._m }); draw(); }, "main")),
      r.job.log.length ? h("pre", { class: "log" }, r.job.log.join("\n")) : null, r.job.running ? h("progress", {}) : null, r.job.error ? h("p", { class: "neg" }, r.job.error) : null,
      r.job.diff && r.job.diff.length ? h("ul", {}, r.job.diff.map(d => h("li", {}, `${d.label}: ${brief(d.old, d.kind)} → ${brief(d.new, d.kind)}`))) : null,
      r.job.open && Object.keys(r.job.open).length ? h("p", { class: "late small" }, T`${Object.keys(r.job.open).length} amounts could not be proven and were taken from the year before. They are marked below.`) : null) : null,
    !r.ready ? null : [
    part("New laws and plans, not calculated yet", r.pending, p => h("li", {}, h("div", {}, h("h3", {}, p.title), h("div", { class: "small" }, p.what)), p.url ? src({ u: p.url }) : null)),
    part("New reliefs this app asks about", r.extra, x => h("li", {}, h("div", {}, h("h3", {}, x.label), h("div", { class: "small mute" }, `${x.law || ""} ${x.q || ""}`)), h("label", { class: "chk" }, h("input", { type: "checkbox", checked: x.on !== false, onchange: async e => { R = await api("rule_switch", { year: r.year, rule: x.id, on: e.target.checked }); draw(); } }), "Use this"))),
    part(T`What changed for ${r.year}`, r.changes, c => h("li", {}, h("div", {}, h("h3", {}, c.title), h("div", { class: "small" }, c.what), h("div", { class: "small mute" }, c.law)), c.u ? src(c) : null)),
    r.moved.length ? card(null, h("details", {}, h("summary", {}, T`${r.moved.length} amounts differ from ${r.year - 1}`), h("div", { class: "scroll" }, h("table", {}, r.moved.map(d => h("tr", {}, h("td", {}, d.label), h("td", { class: "n" }, brief(d.old, d.kind)), h("td", { class: "n" }, "→ ", brief(d.new, d.kind)))))))) : null,
    part("In the law, but not calculated by this app", r.not_covered, c => h("li", {}, h("div", {}, h("h3", {}, c.title), h("div", { class: "small" }, c.what), h("div", { class: "small mute" }, [c.law, c.why].filter(Boolean).join(". "))), c.u ? src(c) : null)),
    card(T`Amounts for ${r.year}`, Object.entries(laws).map(([t, vs]) => h("details", {}, h("summary", {}, t), h("div", { class: "scroll" }, h("table", {}, vs.map(v => h("tr", {}, h("td", {}, v.label, v.q ? h("div", { class: "small" }, h("q", {}, v.q)) : null, v.n ? h("div", { class: "small " + (v.s === "unproven" ? "late" : "mute") }, v.n) : null, src(v)), h("td", { class: "n" }, show(v.v, v.kind) ?? (v.kind === "kindergeld" && !Array.isArray(v.v[0]) ? each(v.v) : h("details", {}, h("summary", {}, "Table"), lawTable(v.v, v.kind)))))))))))]];
}
