"use strict";
const $ = s => document.querySelector(s);
let S = null, boot = null, cat = null, page = "docs", filter = "todo", guideRows = null, timer = null, saving = 0;

function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "value" || k === "checked" || k === "disabled") e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(9)) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(c));
  return e;
}
const eur = v => Number(v).toLocaleString("en-IE", { style: "currency", currency: "EUR" });
function toast(t) { const x = $("#toast"); x.textContent = t; x.className = "show"; clearTimeout(x.t); x.t = setTimeout(() => x.className = "", 4500); }
async function api(name, body) {
  const r = await fetch("/api/" + name, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  const j = await r.json().catch(() => ({ error: "The app did not answer. Is it still running in Terminal?" }));
  if (!r.ok) { toast(j.error); throw new Error(j.error); }
  return j;
}
const id = () => S.case.id, P = () => S.case.profile;
const btn = (t, f, c = "") => h("button", { class: "btn " + c, type: "button", onclick: async e => { const b = e.currentTarget; b.disabled = true; try { await f(e); } catch (x) { if (!(x instanceof Error)) throw x; } finally { b.disabled = false; } } }, t);
const uid = () => Math.random().toString(36).slice(2, 9);

/* ---- saving answers: values are kept in S.case.profile and sent after a short pause ---- */
function touch(redraw) {
  clearTimeout(timer);
  timer = setTimeout(async () => {
    const n = ++saving, sent = P();
    const v = await api("profile", { id: id(), profile: sent });
    if (n !== saving) return;
    v.case.profile = sent; S = v; head();
    if (redraw) draw();
  }, redraw ? 0 : 450);
}
function field(o, k, label, opt = {}) {
  const set = v => { o[k] = v; touch(opt.redraw); };
  if (opt.type === "check") return h("label", { class: "chk" }, h("input", { type: "checkbox", checked: !!o[k], onchange: e => set(e.target.checked) }), label);
  if (opt.options) return h("label", {}, label, h("select", { onchange: e => set(e.target.value) },
    [["", "Choose"], ...opt.options].map(([v, t]) => { const x = h("option", { value: v }, t); x.selected = String(o[k] ?? opt.def ?? "") === v; return x; })));
  return h("label", {}, label, h("input", { type: opt.type || "text", value: o[k] ?? "", placeholder: opt.ph, min: opt.type === "number" ? 0 : null, step: opt.type === "number" ? "any" : null, max: opt.max, oninput: e => set(e.target.value) }));
}
const num = (o, k, l, x) => field(o, k, l, { type: "number", ...x });
const grid = (...k) => h("div", { class: "grid" }, k);
const card = (t, ...k) => h("section", { class: "card" }, t && h("h2", {}, t), k);
const title = (t, s) => [h("h1", {}, t), s && h("p", { class: "mute" }, s)];
const COUNTRY = "2-letter code, DE = Germany";
const GROUPS = [["1", "Full amount"], ["0.75", "3/4"], ["0.5", "1/2"], ["0.25", "1/4"]];
function removeRow(list, n) { return btn("Remove", () => { list.splice(n, 1); touch(true); }, "mini"); }
const couple = () => P().status === "married";
const people = () => couple() ? ["A", "B"] : ["A"];
const pname = w => (P()[w] || {}).name || (w === "A" ? "You" : "Spouse");

/* ---- pages ---- */
const PAGES = {
  docs: ["Documents", docs], family: ["Family", family], jobs: ["Jobs and commuting", jobs], children: ["Children", children], homes: ["Homes", homes],
  topics: ["Money questions", topics], support: ["Money sent to relatives", support], check: ["Check the amounts", check], missing: ["What is missing", missing], save: ["Ways to save", save], result: ["Result and filing", result],
};
function counts() {
  const c = { check: S.open, missing: S.missing.length };
  for (const m of S.missing) if (!["check"].includes(m.go)) c[m.go] = (c[m.go] || 0) + 1;
  return c;
}
function head() {
  const c = counts(), nav = $("nav"), bar = $(".bar");
  if (!nav) return;
  nav.replaceChildren(h("div", { class: "brand" }, "Steuermappe"), h("div", { class: "year" }, `Tax year ${S.case.year}`),
    ...Object.entries(PAGES).map(([k, [t]]) => h("button", { type: "button", "aria-current": k === page ? "page" : null, onclick: () => go(k) }, t, c[k] ? h("span", { class: "count" }, c[k]) : null)),
    h("button", { type: "button", onclick: () => { S = null; start(); } }, "Other folder or year"));
  const r = Number(S.result.refund), d = Number(S.draft.refund), dl = S.deadline;
  const show = v => h("strong", { class: v >= 0 ? "pos" : "neg" }, eur(Math.abs(v)) + (v >= 0 ? " back" : " to pay"));
  bar.replaceChildren(h("div", {}, h("span", {}, "Confirmed so far"), S.case.facts.some(f => f.status === "ok") ? show(r) : h("strong", {}, "Nothing confirmed yet")),
    S.open ? h("div", {}, h("span", {}, "If you accept the open items"), show(d)) : null,
    h("div", {}, h("span", {}, dl.compulsory ? "Return is compulsory, due" : dl.maybe.length ? `Could be compulsory (due ${dl.compulsory_due}). If not` : "Voluntary return, must arrive by"), h("strong", { class: dl.days_left < 60 ? "late" : "" }, dl.due, dl.days_left < 0 ? " (overdue)" : dl.days_left < 60 ? ` (${dl.days_left} days)` : "")));
}
function go(p) { page = p; guideRows = null; draw(); window.scrollTo(0, 0); }
function draw() {
  if (!$("nav")) $("#app").replaceChildren(h("div", { class: "shell" }, h("nav", { "aria-label": "Steps" }), h("main", {}, h("div", { class: "bar" }), h("div", { id: "page" }))));
  head(); $("#page").replaceChildren(...PAGES[page][1]().flat(9).filter(Boolean));
}

function docs() {
  const c = S.case, ds = Object.entries(c.docs), j = S.job;
  const rt = boot.runtimes.find(r => r.id === (c.runtime || (boot.runtimes.find(r => r.ready) || {}).id)) || boot.runtimes[0];
  c._rt = c._rt || rt.id; const cur = boot.runtimes.find(r => r.id === c._rt), model = cur.models.includes(c._m) ? c._m : cur.models.includes(c.model) ? c.model : cur.models[0];
  if (j.running) poll();
  const failed = ds.filter(([, d]) => d.state === "failed"), skipped = c.skipped || [];
  return [title("Documents", c.folder),
    card("Who reads your documents?",
      h("div", { class: "pick" }, boot.runtimes.map(r => h("label", { class: (r.id === c._rt ? "sel " : "") + (r.ready ? "" : "off") },
        h("span", { class: "row" }, h("input", { type: "radio", name: "rt", checked: r.id === c._rt, disabled: !r.ready, onchange: () => { c._rt = r.id; draw(); } }), h("b", {}, r.name)), h("span", { class: "small mute" }, `Runs at: ${r.where}. ${r.note}`)))),
      h("div", { class: "row mt" }, h("label", {}, "Model", h("select", { onchange: e => c._m = e.target.value }, cur.models.map(m => { const o = h("option", { value: m }, m); o.selected = m === model; return o; }))),
        j.running ? btn("Stop", async () => { S = await api("stop", { id: id() }); }) : btn(ds.length ? "Read new and changed files" : "Read all files", async () => {
          if (cur.id !== "ollama" && !c.runtime && !confirm(`The content of every document in this folder will be sent to ${cur.where} to be read. Continue?`)) return;
          if (ds.some(([, d]) => d.by && d.by !== `${c._rt} ${cur.models.includes(c._m) ? c._m : model}`) && !confirm("You chose a different reader, so every file is read again. Amounts you already accepted or left out keep your decision. Continue?")) return;
          S = await api("scan", { id: id(), runtime: c._rt, model: cur.models.includes(c._m) ? c._m : model }); draw();
        }, "main")),
      j.running && h("div", { class: "mt" }, h("progress", { max: j.total || 1, value: j.done || 0 }), h("div", { class: "small mute" }, `${j.done || 0} of ${j.total || "?"} files read`))),
    failed.length || skipped.length ? card("Not read", h("ul", { class: "list" }, failed.map(([f, d]) => h("li", {}, h("span", {}, f), h("span", { class: "small neg" }, d.summary))), skipped.map(s => h("li", {}, h("span", {}, s.file), h("span", { class: "small mute" }, s.why))))) : null,
    ds.length ? card(`${ds.length} files`, h("div", { class: "scroll" }, h("table", {}, h("tr", {}, ["File", "What it is", "Amounts found"].map(t => h("th", {}, t))),
      ds.filter(([, d]) => d.state !== "failed").map(([f, d]) => h("tr", {}, h("td", {}, btn(f, () => api("show", { id: id(), file: f }), "mini")), h("td", {}, h("div", {}, d.doc_type), h("div", { class: "small mute" }, d.summary), d.note && h("span", { class: "tag bad" }, d.note)), h("td", { class: "n" }, S.case.facts.filter(x => x.doc === f).length)))))) : null,
  ];
}
let polling = false;
async function poll() {
  if (polling) return; polling = true;
  try { while (S && S.job.running) { await new Promise(r => setTimeout(r, 1500)); if (!S) return; const pr = P(), rt = S.case._rt, m = S.case._m; const v = await api("view", { id: id() }); v.case.profile = pr; v.case._rt = rt; v.case._m = m; S = v; page === "docs" ? draw() : head(); } if (S) toast("Reading finished. Next: check the amounts."); } finally { polling = false; }
}

const STATES = [["BW", "Baden-Württemberg"], ["BY", "Bavaria"], ["BE", "Berlin"], ["BB", "Brandenburg"], ["HB", "Bremen"], ["HH", "Hamburg"], ["HE", "Hesse"], ["MV", "Mecklenburg-Vorpommern"], ["NI", "Lower Saxony"], ["NW", "North Rhine-Westphalia"], ["RP", "Rhineland-Palatinate"], ["SL", "Saarland"], ["SN", "Saxony"], ["ST", "Saxony-Anhalt"], ["SH", "Schleswig-Holstein"], ["TH", "Thuringia"]];
function family() {
  const p = P(); p.A ??= {}; if (couple()) p.B ??= {};
  return [title("Family", "Names are used to match papers to people. Tax IDs and bank details are not needed here."),
    card("Household", grid(field(p, "status", `Status in ${S.case.year}`, { redraw: true, options: [["married", "Married, lived together at some point in the year"], ["single", "Single"], ["separated", "Separated all year"], ["divorced", "Divorced"], ["widowed", "Widowed"]] }),
      field(p, "state", "Federal state on 31 December", { options: STATES }), !couple() && p.status ? field(p, "single_parent", "Single parent, no other adult in the home", { type: "check" }) : null)),
    people().map(w => card(w === "A" ? "You" : "Your spouse", grid(field(p[w], "name", "First and last name"), field(p[w], "birth_year", "Year of birth", { type: "number" }), field(p[w], "work", "Work", { redraw: true, options: [["employed", "Employed"], ["self", "Self-employed"], ["both", "Both"], ["none", "No work"]] }),
      field(p[w], "tax_class", "Tax class", { options: ["1", "2", "3", "4", "4F", "5", "6"].map(x => [x, x === "4F" ? "4 with factor" : x]) }), num(p[w], "gdb", "Degree of disability", { max: 100 }), num(p[w], "care_level", "Care level of a relative you nurse unpaid", { max: 5 }), field(p[w], "church", "Pays church tax", { type: "check" })))),
    btn("Next: jobs", () => go("jobs"), "main")];
}
function jobs() {
  const p = P();
  return [title("Jobs and commuting", "Count days really travelled, not contract days. Leave out holidays, sick days and home-office days."),
    people().map(w => { const q = p[w] ??= {}; q.jobs ??= []; q.second_home ??= {};
      if (q.work === "none") return card(pname(w), h("p", { class: "mute" }, "No work this year."));
      return [card(pname(w), q.jobs.map((j, n) => h("div", { style: "padding-bottom:16px;margin-bottom:16px;border-bottom:1px solid var(--line)" }, h("div", { class: "row between" }, h("h3", {}, j.employer || `Job ${n + 1}`), removeRow(q.jobs, n)),
        grid(field(j, "employer", "Employer"), field(j, "city", "Workplace (city)"), num(j, "km", "One way, shortest road, km"), num(j, "office_days", "Days travelled to work", { max: 366 }), num(j, "home_days", "Home-office days", { max: 366 }), num(j, "ticket", "Public transport cost, EUR per year"), field(j, "car", "By own or company car", { type: "check" }), field(j, "parallel", "At the same time as another job", { type: "check" })))),
        btn("Add a job", () => { q.jobs.push({}); touch(true); })),
      card(`${pname(w)}: business trips and second home`, h("p", { class: "small mute" }, "Trips in Germany. Do not count days your employer already paid a meal allowance for."),
        grid(num(q, "trip_days_8h", "Days away over 8 hours"), num(q, "trip_days_travel", "Travel days with overnight stay"), num(q, "trip_days_24h", "Full days away (24 h)"), field(q.second_home, "active", "Second home near the workplace", { type: "check", redraw: true }),
          q.second_home.active ? [num(q.second_home, "months", "Months", { max: 12 }), num(q.second_home, "km", "Km between the two homes"), num(q.second_home, "trips", "Trips home by road or rail", { max: 52 })] : null))]; }),
    btn("Next: children", () => go("children"), "main")];
}
function children() {
  const p = P(); p.children ??= [];
  return [title("Children", "Up to 18, or up to 25 while in school, training or university."),
    card(null, grid(field(p, "has_children", "Do you have children?", { redraw: true, options: [["yes", "Yes"], ["no", "No"]] }))),
    p.has_children === "yes" || p.children.length ? [p.children.map((c, n) => { c.id ??= uid(); const age = S.case.year - Number(String(c.birth || "").slice(0, 4)); const abroad = (c.country || "DE").toUpperCase() !== "DE";
      return card(c.name || `Child ${n + 1}`, grid(field(c, "name", "First name"), field(c, "birth", "Date of birth", { type: "date", redraw: true }), num(c, "months", "Months entitled to child benefit", { max: 12, ph: "12" }), field(c, "country", "Lives in", { ph: COUNTRY, redraw: true }),
        abroad ? field(c, "factor", "Country group (Ländergruppe)", { options: GROUPS }) : null, field(c, "share", "Your share of the child allowance", { options: [["1", "Full"], ["0.5", "Half"]], def: couple() ? "1" : "0.5" }), num(c, "gdb", "Degree of disability", { max: 100 }),
        age <= 14 ? field(c, "childcare", "Paid childcare?", { options: [["yes", "Yes"], ["no", "No"]] }) : null,
        age >= 18 ? [field(c, "education", "In school, training or university", { type: "check", redraw: true }), c.education ? [field(c, "study_place", "School or university, and city"), num(c, "fees", "Fees and room per year, EUR"), field(c, "away", "Lives away from home for it", { type: "check", redraw: true }), c.away ? num(c, "away_months", "Months away", { max: 12, ph: "12" }) : null] : null] : null,
        field(c, "no_kindergeld", "No child benefit entitlement, only the allowance", { type: "check" }), field(c, "tax_id", "Tax ID is at hand", { type: "check" })),
        age >= 18 && c.education ? h("p", { class: "small mute mt" }, "University tuition and rent are not deductible for parents. What counts: the allowance for living away, the child allowance, and the child's own return. After a first degree or training, a child who works more than 20 hours a week usually no longer counts (§ 32(4)).") : null, h("div", { class: "mt" }, removeRow(p.children, n))); }),
    btn("Add a child", () => { p.children.push({ id: uid() }); touch(true); })] : null, h("div", { class: "mt" }, btn("Next: homes", () => go("homes"), "main"))];
}
function homes() {
  const p = P(); p.homes ??= [];
  return [title("Homes", "Add the home you live in, rented or owned, and every property you let."),
    p.homes.map((x, n) => { x.id ??= uid(); const own = x.use && x.use !== "rented"; return card(x.label || `Home ${n + 1}`, grid(field(x, "label", "Name or street"), field(x, "use", "Use", { redraw: true, options: [["rented", "We rent it and live there"], ["own", "We own it and live there"], ["let", "We own it and let it"], ["empty", "We own it, empty or used by family"]] }), field(x, "country", "Country", { ph: COUNTRY }),
      own ? [couple() ? field(x, "owner", "Owner", { options: [["joint", "Both"], ["A", pname("A")], ["B", pname("B")]] }) : null] : null,
      x.use === "let" ? [field(x, "bought", "Purchase date", { type: "date" }), num(x, "price", "Price incl. notary, tax, agent"), num(x, "land_pct", "Land share, %", { max: 100 }), num(x, "built", "Year built"), num(x, "market_pct", "Your rent as % of local rent", { ph: "100" })] : null),
      x.use === "own" ? h("p", { class: "small mute mt" }, "Loan interest and repairs of your own home do not count. Labour cost of tradespeople and energy renovation do.") : x.use === "rented" ? h("p", { class: "small mute mt" }, "Rent does not count, but your yearly service charge statement usually does.") : null, h("div", { class: "mt" }, removeRow(p.homes, n))); }),
    p.homes.some(x => x.use === "own") ? card("Energy renovation", grid(field(p, "energy_year", "Which claim year is this?", { options: [["1", "First year (7%)"], ["2", "Second year (7%)"], ["3", "Third year (6%)"]] }))) : null,
    btn("Add a home", () => { p.homes.push({ id: uid() }); touch(true); }), " ", btn("Next: money questions", () => go("topics"), "main")];
}
function topics() {
  const t = P().topics ??= {};
  return [title("Money questions", `Everything for ${S.case.year}. If you say yes and there is no paper, the app tells you what to look for.`),
    card(null, h("ul", { class: "list" }, cat.topics.map(q => h("li", {}, h("div", {}, q.q, t[q.id] === "yes" && q.look ? h("div", { class: "small mute" }, "You need ", q.look, ".") : null),
      h("div", { class: "row", style: "flex-wrap:nowrap" }, ["yes", "no"].map(v => btn(v === "yes" ? "Yes" : "No", () => { t[q.id] = v; touch(true); }, "mini" + (t[q.id] === v ? " on" : "")))))))),
    btn("Next: check the amounts", () => go("check"), "main")];
}
function support() {
  const p = P(); p.support ??= [];
  return [title("Money sent to relatives", "Counts for people you must support by law: parents, grandparents, adult children without child benefit, a separated spouse. Not brothers, sisters or friends."),
    h("div", { class: "note" }, h("p", {}, "From 2025, only bank transfers to that person's own account count, not cash. The person needs low income and little property, confirmed on the official form."), h("p", {}, "The country decides whether the full amount, 3/4, 1/2 or 1/4 applies. Look it up in the Finance Ministry list (Ländergruppeneinteilung) for your tax year.")),
    p.support.map((x, n) => { x.id ??= uid(); return card(x.name || `Person ${n + 1}`, grid(field(x, "name", "Name"), field(x, "relation", "Relation"), field(x, "country", "Country", { ph: COUNTRY }), field(x, "factor", "Country group", { options: GROUPS }), num(x, "months", "Months supported", { max: 12, ph: "12" }), num(x, "own_income", "Person's own income per year, EUR")),
      h("p", { class: "small mute mt" }, `Linked transfers: ${eur(S.case.facts.filter(f => f.cat === "support" && f.ref === x.id && f.status !== "no").reduce((a, f) => a + Number(f.amount), 0))}. Link more under "Check the amounts".`), removeRow(p.support, n)); }),
    btn("Add a person", () => { p.support.push({ id: uid() }); touch(true); })];
}

const FLAG = { amount: ["Amount not found in the file text, compare with the paper", "bad"], year: ["Dated in another year", "bad"], currency: ["Not in EUR, convert first", "bad"], unsure: ["Reader was unsure", "bad"], person: ["Whose is it?", ""], duplicate: ["Same amount in another paper, probably the same payment", "bad"], labour: ["Bank line includes material: enter only the labour cost from the invoice", "bad"], payslip: ["Monthly payslip: use the annual wage statement instead", "bad"], in_total: ["A yearly certificate for this exists too", "bad"], changed: ["The paper changed or is gone, check again", "bad"] };
function catSelect(v, on) {
  const g = {}; for (const [k, c] of Object.entries(cat.cats)) (g[c.group] ??= []).push([k, c.label]);
  return h("select", { "aria-label": "Category", onchange: e => on(e.target.value) }, Object.entries(g).map(([n, l]) => h("optgroup", { label: n }, l.map(([k, t]) => { const o = h("option", { value: k }, t); o.selected = k === v; return o; }))));
}
function whoSelect(v, on) {
  const o = [["A", pname("A")], ...(couple() ? [["B", pname("B")], ["joint", "Both"]] : []), ...(P().children || []).map((c, n) => [`child:${c.id || n}`, c.name || `Child ${n + 1}`])];
  if (!o.some(x => x[0] === v)) o.push([v, "Not assigned"]);
  return h("select", { "aria-label": "Person", onchange: e => on(e.target.value) }, o.map(([k, t]) => { const x = h("option", { value: k }, t); x.selected = k === v; return x; }));
}
function refSelect(f, on) {
  const l = f.cat.startsWith("rent_") ? (P().homes || []).filter(x => x.use === "let").map(x => [x.id, x.label || "Property"]) : f.cat === "support" ? (P().support || []).map(x => [x.id, x.name || "Relative"]) : null;
  return l && h("select", { "aria-label": "Belongs to", onchange: e => on(e.target.value) }, [["", f.cat === "support" ? "For whom?" : "Which property?"], ...l].map(([k, t]) => { const x = h("option", { value: k }, t); x.selected = k === (f.ref || ""); return x; }));
}
const KAP = ["cap_income", "cap_stock_gain", "cap_stock_loss", "cap_loss"];
function taxSelect(v, on) { return h("select", { "aria-label": "German tax withheld?", onchange: e => on(e.target.value) }, [["", "German tax withheld?"], ["yes", "German bank"], ["no", "No German tax"]].map(([k, t]) => { const x = h("option", { value: k }, t); x.selected = k === v; return x; })); }
async function setFact(f) { const pr = P(); try { S = await api("fact", { id: id(), fact: f }); S.case.profile = pr; } finally { draw(); } }
function check() {
  const all = S.case.facts, list = all.filter(f => filter === "todo" ? f.status === "new" : filter === "ok" ? f.status === "ok" : f.status === "no"), clean = all.filter(f => f.status === "new" && !f.flags.length && !f.cat.endsWith("_unclear")).length;
  const N = { cat: "work_equipment", amount: "", person: "A", date: `${S.case.year}-06-30`, vendor: "" };
  return [title("Check the amounts", "Only what you accept goes into the result. Compare each amount with the paper."),
    h("div", { class: "row between", style: "margin-bottom:14px" }, h("div", { class: "row" }, [["todo", "To check", "new"], ["ok", "Accepted", "ok"], ["no", "Left out", "no"]].map(([k, t, s]) => btn(`${t} (${all.filter(f => f.status === s).length})`, () => { filter = k; draw(); }, "mini" + (filter === k ? " on" : "")))),
      filter === "todo" && clean ? btn(`Accept ${clean} without warnings`, async () => { const pr = P(); S = await api("confirm_clean", { id: id() }); S.case.profile = pr; draw(); }) : null),
    card(null, list.length ? list.map(f => h("div", { class: "fact " + (f.status === "no" ? "no" : "") },
      h("div", {}, h("h3", {}, f.vendor || cat.cats[f.cat].label), h("div", { class: "small" }, f.quote && h("q", {}, f.quote), f.note && h("div", { class: "mute" }, f.note)), f.flags.map(x => h("span", { class: "tag " + FLAG[x][1] }, FLAG[x][0])), f.doc ? btn(`${f.doc}, p. ${f.page}`, () => api("show", { id: id(), file: f.doc }), "mini") : null),
      h("div", {}, h("div", { class: "amt" }, f.currency === "EUR" ? eur(f.amount) : `${f.amount} ${f.currency}`), h("div", { class: "row", style: "justify-content:flex-end;margin-top:6px" }, f.currency !== "EUR" && btn("Convert to EUR", async () => { const pr = P(); S = await api("convert", { id: id(), fact: f.id }); S.case.profile = pr; draw(); }, "mini main"), f.status !== "ok" && !f.cat.endsWith("_unclear") && btn("Accept", () => setFact({ id: f.id, status: "ok" }), "mini main"), f.status !== "no" && btn("Leave out", () => setFact({ id: f.id, status: "no" }), "mini"), f.status !== "new" && btn("Undo", () => setFact({ id: f.id, status: "new" }), "mini"))),
      h("div", { class: "edit" }, catSelect(f.cat, v => setFact({ id: f.id, cat: v })), whoSelect(f.person, v => setFact({ id: f.id, person: v })),
        h("input", { "aria-label": "Amount in EUR", value: f.amount, onchange: e => setFact({ id: f.id, amount: e.target.value, currency: "EUR" }) }), h("input", { "aria-label": "Date paid", type: "date", value: f.date, onchange: e => setFact({ id: f.id, date: e.target.value }) }),
        refSelect(f, v => setFact({ id: f.id, ref: v })) || (KAP.includes(f.cat) ? taxSelect(f.de_tax || "", v => setFact({ id: f.id, de_tax: v })) : null) || (f.cat === "work_equipment" ? h("input", { "aria-label": "Years of use", type: "number", min: 1, max: 20, placeholder: "Years of use", value: f.years || "", onchange: e => setFact({ id: f.id, years: e.target.value }) }) : null)),
      h("div", { class: "small mute", style: "grid-column:1/-1" }, [cat.cats[f.cat].form, cat.cats[f.cat].law, cat.cats[f.cat].hint].filter(Boolean).join(" · ")))) : h("p", { class: "mute" }, filter === "todo" ? "Nothing to check. Read the documents, or add an amount below." : "Nothing here.")),
    card("Add an amount by hand", h("div", { class: "grid" }, h("label", {}, "Category", catSelect(N.cat, v => N.cat = v)), h("label", {}, "Person", whoSelect("A", v => N.person = v)), h("label", {}, "Amount, EUR", h("input", { oninput: e => N.amount = e.target.value })), h("label", {}, "Date paid", h("input", { type: "date", value: N.date, onchange: e => N.date = e.target.value })), h("label", {}, "Description", h("input", { oninput: e => N.vendor = e.target.value })), btn("Add", async () => { filter = "ok"; await setFact(N); }, "main")))];
}
function missing() {
  const m = S.missing, part = (l, t) => { const x = m.filter(i => i.level === l); return x.length ? card(`${t} (${x.length})`, h("ul", { class: "list" }, x.map(i => h("li", {}, h("div", {}, h("h3", {}, i.title), h("div", { class: "small mute" }, i.why)), btn("Answer", () => go(i.go), "mini"))))) : null; };
  const r = S.case.review;
  return [title("What is missing", "Worked out from your answers and the papers found."), part("must", "Needed for a correct return"), part("should", "Could add to your refund"), m.length ? null : card(null, h("p", {}, "Nothing missing by the app's own rules.")),
    card("Second look by the AI", h("p", { class: "small mute" }, "Sends your answers without names, plus totals per category, to the chosen runtime. Its answers are suggestions and never change the calculation."), btn(r ? "Ask again" : "Ask for a second look", async () => { const pr = P(); toast("Asking. This can take a minute."); S = await api("review", { id: id() }); S.case.profile = pr; draw(); }),
      r ? [h("h3", { class: "mt" }, "Questions"), h("ul", { class: "list" }, r.questions.map(q => h("li", {}, h("div", {}, q.ask, h("div", { class: "small mute" }, q.why))))), h("h3", { class: "mt" }, "Ideas to check"), h("ul", { class: "list" }, r.ideas.map(q => h("li", {}, h("div", {}, h("b", {}, q.title), h("div", { class: "small" }, q.detail), h("div", { class: "small mute" }, q.law)))))] : null)];
}
function save() {
  return [title("Ways to save", "Euro figures come from running your own calculation again with the change."), card(null, h("ul", { class: "list" }, S.savings.map(i => h("li", {}, h("div", {}, h("h3", {}, i.title), h("div", { class: "small" }, i.detail), h("div", { class: "small mute" }, i.law)), i.eur != null ? h("strong", { class: "pos n" }, "+" + eur(i.eur)) : null))))];
}
function result() {
  const r = S.result, d = S.deadline;
  if (!guideRows) api("guide", { id: id() }).then(g => { guideRows = g.rows; if (page === "result") draw(); });
  const must = S.missing.filter(m => m.level === "must").length;
  return [title("Result and filing", "An estimate from the amounts you accepted. The tax office decides the final figure."),
    must || S.open ? h("div", { class: "note" }, h("p", {}, `Not ready to file: ${must} answers or papers missing, ${S.open} amounts unchecked.`)) : null,
    card("Calculation", h("div", { class: "scroll" }, h("table", {}, r.lines.map(l => h("tr", {}, h("td", {}, l.label, l.note ? h("div", { class: "small mute" }, l.note) : null), h("td", { class: "small mute" }, l.law), h("td", { class: "n" }, eur(l.amount)))), h("tr", { class: "total" }, h("td", {}, Number(r.refund) >= 0 ? "Estimated refund" : "Estimated payment"), h("td"), h("td", { class: "n" }, eur(Math.abs(r.refund)))))),
      r.child_choice ? h("p", { class: "small mute mt" }, `Children: ${r.child_choice}.`) : null, r.separate_refund ? h("p", { class: "small mute" }, `Two separate returns would give ${eur(r.separate_refund)}. Better: ${r.better === "joint" ? "file together" : "file separately"}.`) : null),
    r.warnings.length ? card("Not covered, or check this", h("ul", {}, r.warnings.map(w => h("li", {}, w)))) : null,
    card("Do you have to file, and by when?", d.why.length ? h("ul", {}, d.why.map(w => h("li", {}, w))) : h("p", {}, "Nothing entered so far makes a return compulsory. The tax office can still ask for one."), d.maybe.length ? [h("p", {}, `These answers could make it compulsory, with ${d.compulsory_due} as the due date:`), h("ul", {}, d.maybe.map(w => h("li", {}, w)))] : null, d.compulsory && d.days_left < 0 ? h("p", { class: "neg" }, "This date has passed. File as soon as you can: a late fee (Verspätungszuschlag) can grow each month.") : null, h("p", {}, d.compulsory ? `Due ${d.due}. With a tax adviser or Lohnsteuerhilfeverein: ${d.with_adviser}.` : `A voluntary return must reach the tax office by ${d.due}.`), !d.year_over ? h("p", { class: "neg" }, "This tax year is not over yet. Figures are provisional.") : null),
    card("How to file", h("ol", {}, h("li", {}, "In Mein ELSTER, start the income tax return for this year and turn on Belegabruf. Wage, insurance and pension data then arrive by themselves."), h("li", {}, "Compare them with the entry sheet below and type in the rest."), h("li", {}, "Let ELSTER check and calculate. If its result is far from this estimate, find out why before sending."), h("li", {}, "Send it yourself. Keep receipts; the tax office asks if it wants them.")),
      h("div", { class: "row" }, h("a", { class: "btn main", href: `/export.html?id=${id()}`, target: "_blank", style: "text-decoration:none" }, "Open entry sheet to print"), h("a", { class: "btn", href: `/export.csv?id=${id()}`, style: "text-decoration:none" }, "Download as table (CSV)"))),
    card("Entry sheet", guideRows ? h("div", { class: "scroll" }, h("table", {}, h("tr", {}, ["Form", "Person", "Field", "Value", "Proof"].map(t => h("th", {}, t))), guideRows.map(g => h("tr", {}, h("td", {}, g.form), h("td", {}, g.person), h("td", {}, g.field, g.note ? h("div", { class: "small mute" }, g.note) : null), h("td", { class: "n" }, g.value), h("td", { class: "small mute" }, g.proof))))) : h("p", { class: "mute" }, "Loading"))];
}

/* ---- start screen ---- */
async function start() {
  boot = await api("start"); cat ??= await api("catalog");
  const o = { folder: "", year: String(boot.years.find(y => y < Number(boot.today.slice(0, 4)))) };
  const inp = h("input", { placeholder: "/Users/you/Documents/Tax 2025", oninput: e => o.folder = e.target.value, "aria-label": "Folder" });
  const open = async () => { if (!o.folder) return toast("Choose a folder first"); S = await api("open", o); page = "docs"; draw(); };
  const last = h("p", { class: "small mute" }), yr = () => { const d = boot.deadlines[o.year]; const n = Math.round((new Date(d[2]) - new Date(boot.today)) / 864e5); last.textContent = `Compulsory return: due ${d[0]}, with an adviser ${d[1]}. Voluntary return: must arrive by ${d[2]}${n >= 0 && n < 60 ? `, only ${n} days left` : ""}.`; };
  yr();
  $("#app").replaceChildren(h("div", { class: "start" }, title("Steuermappe", "Choose the folder with your tax papers. The app reads them, asks what is missing, estimates your refund and gives you a sheet to type into ELSTER."),
    card("New or continue", h("label", {}, "Folder with this year's documents (PDF, photos, Excel, Word)"), h("div", { class: "row", style: "flex-wrap:nowrap" }, inp, btn("Choose", async () => { const r = await api("pick"); if (r.folder) inp.value = o.folder = r.folder; })),
      h("div", { class: "mt" }, h("label", {}, "Tax year", h("select", { onchange: e => { o.year = e.target.value; yr(); } }, boot.years.map(y => { const x = h("option", { value: y }, y); x.selected = String(y) === o.year; return x; }))), h("div", { style: "height:8px" }), last), btn("Open", open, "main")),
    boot.recent.length ? card("Recent", h("ul", { class: "list" }, boot.recent.map(r => h("li", {}, h("span", {}, `${r.year}: ${r.folder}`), btn("Continue", async () => { S = await api("open", r); page = "missing"; draw(); }, "mini"))))) : null,
    h("p", { class: "small mute" }, `Your folder is never changed. Answers stay on this Mac. Yearly tax amounts last reviewed ${boot.checked}; sources are in docs/SOURCES.md. This is a calculation aid, not tax advice.`)));
}
start();
