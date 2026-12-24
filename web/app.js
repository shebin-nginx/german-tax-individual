"use strict";
const $ = s => document.querySelector(s);
let S = null, boot = null, cat = null, page = "start", filter = "todo", guideRows = null, byHand = null;

function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "value" || k === "checked" || k === "disabled") e[k] = v;
    else e.setAttribute(k, v === true ? "" : ["aria-label", "placeholder", "label"].includes(k) ? tr(v) : v);
  }
  for (const c of kids.flat(9)) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(tr(c)));
  return e;
}
const eur = v => Number(v).toLocaleString(lang === "de" ? "de-DE" : "en-IE", { style: "currency", currency: "EUR" });
const backOrPay = v => v >= 0 ? T`${eur(v)} back` : T`${eur(-v)} to pay`;
function toast(t) { const x = $("#toast"); x.textContent = tr(t); x.className = "show"; clearTimeout(x.t); x.t = setTimeout(() => x.className = "", 4500); }
if (location.hash.length > 20) { localStorage.setItem("key", location.hash.slice(1)); history.replaceState(null, "", "/"); }
const KEY = () => localStorage.getItem("key") || "", post = (name, body) => fetch("/api/" + name, { method: "POST", headers: { "Content-Type": "application/json", "X-Key": KEY() }, body: JSON.stringify(body || {}), keepalive: name === "profile" && document.hidden });
async function api(name, body) {
  if (name !== "profile") await flush();                 // answers first, so that nothing works with old ones
  let r; try { r = await post(name, body); } catch { running(false); throw new Error("not running"); }
  running(true);
  if (r.status === 403) $("#app").replaceChildren(h("div", { class: "start" }, title("Start Steuermappe again", T`This page belongs to a copy of the app that is no longer running. ${dirty || name === "profile" ? "Your last answer was not saved, everything before it was." : "Everything is saved."} Starting the app opens a new page.`)));
  const j = await r.json().catch(() => ({ error: "The app did not answer. Start Steuermappe again." }));
  if (!r.ok) { toast(j.error); throw new Error(j.error); }
  return j;
}
// The program behind this page can be closed or crash. The page keeps the answers and saves them when it is back.
function running(ok) {
  const off = $("#off"), was = off.hidden; off.hidden = ok;
  if (!ok) off.textContent = T`Steuermappe is not running. ${dirty ? "Your last answers are not saved yet. " : ""}Start it again and leave this page open.`;
  if (ok !== was) ok ? (dirty && touch(turn), pollFolder().catch(() => {}), page === "rules" && draw()) : ping();
}
let beat = null;
async function ping() {                                  // every minute, so that the program knows its page is open. Every 3 seconds while it does not answer
  try { if ((await post("ping")).ok) running(true); } catch { running(false); }
  clearTimeout(beat); beat = setTimeout(ping, $("#off").hidden ? 60000 : 3000);
}
const id = () => S.case.id, P = () => S.case.profile;
const btn = (t, f, c = "") => h("button", { class: "btn " + c, type: "button", onclick: async e => { const b = e.currentTarget; b.disabled = true; try { await f(e); } catch (x) { if (!(x instanceof Error)) throw x; } finally { b.disabled = false; } } }, t);
const uid = () => Math.random().toString(36).slice(2, 9);

/* ---- saving answers: values are kept in S.case.profile and sent after a short pause, one after the other ---- */
let dirty = false, turn = false, timer = null, line = Promise.resolve();         // turn: the page has to be drawn again
function touch(again) { dirty = true; turn ||= !!again; clearTimeout(timer); timer = setTimeout(() => flush().catch(() => {}), again ? 0 : 450); }
function flush() { clearTimeout(timer); return line = line.catch(() => {}).then(send); }
async function send() {
  if (!dirty) return;
  const c = S.case, again = turn; dirty = turn = false;
  let v;
  try { v = await api("profile", { id: c.id, rev: c.rev, profile: c.profile }); }
  catch (e) { dirty = true; turn ||= again; if (!$("#off").hidden) running(false); throw e; }
  if (!S || S.case.id !== c.id) return;
  if (v.newer) { S = v; dirty = false; toast("These answers were changed in another window. This page shows the newest ones now. Please check your last entry."); return draw(); }
  v.case.profile = P(); S = v;
  again ? redraw() : head();
}
// A new view of the tax year on the page. The answers stay as typed here, unless another window saved newer ones.
function take(v) {
  if (!S || S.case.id !== v.case.id) return;
  if (dirty || v.case.rev === S.case.rev) { v.case.profile = P(); v.case.rev = S.case.rev; }
  S = v;
}
async function lookAgain() {
  if (!$("#off").hidden) return ping();
  if (!S || dirty || !PAGES[page]) return;
  const was = JSON.stringify(S.case); take(await api("view", { id: id() })); if (S && JSON.stringify(S.case) !== was) redraw();
}
// amounts the way people write them: 12.000 or 1.234,56 or 1,234.56
const plain = v => { v = v.replace(/[\s€]/g, ""); return (/^0[.,]/.test(v) ? v : v.replace(/[.,'’](?=\d{3}(\D|$))/g, "")).replace(",", "."); };
const whole = v => !v || v >= "1900";                    // a year arrives digit by digit: 0002, 0020, 0201, 2015
function field(o, k, label, opt = {}) {
  const set = v => { o[k] = v; touch(opt.redraw); }, was = String(o[k] ?? ""), amount = opt.type === "amount";
  if (opt.type === "check") return h("label", { class: "chk" }, h("input", { type: "checkbox", checked: !!o[k], onchange: e => set(e.target.checked) }), label);
  if (opt.options) return h("label", {}, label, h("select", { onchange: e => set(e.target.value) },
    [["", opt.none || "Choose"], ...opt.options].map(([v, t]) => { const x = h("option", { value: v }, t); x.selected = String(o[k] ?? opt.def ?? "") === v; return x; })));
  if (opt.type === "date") return h("label", {}, label, h("input", { type: "date", max: "9999-12-31", value: was, onblur: e => { if (!whole(e.target.value)) e.target.value = o[k] || ""; },
    oninput: e => { const v = e.target.value; if (whole(v)) { o[k] = v; touch(opt.redraw && v && v.slice(0, 4) !== was.slice(0, 4)); } } }));
  return h("label", {}, label, h("input", { type: amount ? "text" : opt.type || "text", inputmode: amount ? "decimal" : null, value: amount ? dec(was) : was, placeholder: opt.ph, min: opt.type === "number" ? 0 : null, step: opt.type === "number" ? "any" : null, max: opt.max,
    oninput: e => { const v = amount ? plain(e.target.value) : e.target.value, bad = (amount || opt.type === "number") && !(Number(v) >= 0); e.target.classList.toggle("bad", bad); if (!bad) set(v); } }));
}
const LANDS = "AF AL DZ AD AO AG AR AM AW AU AT AZ BS BH BD BB BY BE BZ BJ BM BT BO BA BW BR BN BG BF BI KH CM CA CV KY CF TD CL CN CO KM CG CD CR CI HR CU CW CY CZ DK DJ DM DO EC EG SV GQ ER EE SZ ET FO FJ FI FR GF PF GA GM GE DE GH GI GR GL GD GP GT GG GN GW GY HT HN HK HU IS IN ID IR IQ IE IM IL IT JM JP JE JO KZ KE KI XK KW KG LA LV LB LS LR LY LI LT LU MO MG MW MY MV ML MT MH MQ MR MU MX FM MD MC MN ME MA MZ MM NA NR NP NL NC NZ NI NE NG KP MK NO OM PK PW PS PA PG PY PE PH PL PT PR QA RE RO RU RW WS SM ST SA SN RS SC SL SG SX SK SI SB SO ZA KR SS ES LK KN LC VC SD SR SE CH SY TW TJ TZ TH TL TG TO TT TN TR TM TC TV UG UA AE GB US UY UZ VU VA VE VN YE ZM ZW".split(" ");
const land = { en: new Intl.DisplayNames(["en"], { type: "region" }), de: new Intl.DisplayNames(["de"], { type: "region" }) };
const countries = () => LANDS.map(c => [c, land[lang].of(c)]).sort((a, b) => (b[0] === "DE") - (a[0] === "DE") || a[1].localeCompare(b[1], lang));
function country(o, label, def) {                        // was typed in older versions: a name or small letters are understood, anything else is asked again
  const v = String(o.country || "").trim().toLowerCase(), c = LANDS.find(x => [x, land.en.of(x), land.de.of(x)].some(t => t.toLowerCase() === v)); o.country = c || (v ? "?" : null);
  return field(o, "country", label, { options: countries(), def, redraw: true });
}
const num = (o, k, l, x) => field(o, k, l, { type: "number", ...x }), amt = (o, k, l) => field(o, k, l, { type: "amount" });
const grid = (...k) => h("div", { class: "grid" }, k);
const card = (t, ...k) => h("section", { class: "card" }, t && h("h2", {}, t), k);
const title = (t, s) => [h("h1", {}, t), s && h("p", { class: "mute" }, s)];
const EEA = "DE AT BE BG HR CY CZ DK EE FI FR GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO CH".split(" ");
const GROUPS = [["1", "Full amount"], ["0.75", "3/4"], ["0.5", "1/2"], ["0.25", "1/4"]];
const RELATIONS = [["spouse", "Husband or wife"], ["parent", "Parent or grandparent"], ["child", "Own child without child benefit"], ["other", "Brother, sister, other relative or friend"]];
function removeRow(list, n) { return btn("Remove", () => { list.splice(n, 1); touch(true); }, "mini"); }
const couple = () => P().status === "married";
const people = () => couple() ? ["A", "B"] : ["A"];
const abroadSpouse = () => P().status === "abroad";
const months = () => [...Array(12)].map((_, n) => new Date(2000, n, 1).toLocaleDateString(lang, { month: "long" }));
const MARKS = [["G", "G: walking is hard"], ["aG", "aG: can hardly walk"], ["H", "H, Bl, TBl, or care grade 4 or 5"]];
const pname = w => (P()[w] || {}).name || (w === "A" ? "You" : "Spouse");

/* ---- pages ---- */
const PAGES = {
  docs: ["Documents", docs], family: ["Family", family], jobs: ["Jobs and commuting", jobs], children: ["Children", children], homes: ["Homes", homes],
  topics: ["Money questions", topics], support: ["Money sent to relatives", support], check: ["Check the amounts", check], missing: ["What is missing", missing], save: ["Ways to save", save], result: ["Result", result],
};
function counts() {
  const c = { check: S.open, missing: S.missing.length };
  for (const m of S.missing) if (!["check"].includes(m.go)) c[m.go] = (c[m.go] || 0) + 1;
  return c;
}
function head() {
  const nav = $("nav"), bar = $(".bar"); if (!nav) return;
  const link = (k, t, f, n) => h("button", { type: "button", "aria-current": k === page ? "page" : null, onclick: f }, t, n ? h("span", { class: "count" }, n) : null), inCase = S && PAGES[page];
  const c = inCase ? counts() : {};
  nav.replaceChildren(...[h("div", { class: "brand" }, "Steuermappe"), F ? link("folder", "Folder and years", () => toFolder()) : null,
    inCase ? [h("label", { class: "yearpick" }, "Tax year", h("select", { onchange: e => openCase(Number(e.target.value)).catch(head) }, S.years.map(y => { const o = h("option", { value: y.year }, y.year); o.selected = y.year === S.case.year; return o; }))),
      Object.entries(PAGES).map(([k, [t]]) => link(k, t, () => go(k), c[k]))] : F ? F.years.filter(y => y.case).map(y => link("y" + y.year, String(y.year), () => openCase(y.year), y.open)) : null,
    h("hr"), link("rules", "Tax rules", () => rulesPage(S ? S.case.year : null)), link("start", "Other folder", start), boot.app ? link("quit", "Quit", quit) : null, h("hr"), langPick()].flat(9).filter(Boolean));
  bar.replaceChildren(); bar.hidden = !inCase; if (!inCase) return;
  const sum = v => h("strong", { class: v >= 0 ? "pos" : "neg" }, backOrPay(v));
  bar.append(h("div", {}, h("span", {}, T`${S.case.year}, from the amounts you accepted`), S.case.facts.some(f => f.status === "ok" && !f.cat.startsWith("office_")) ? sum(Number(S.result.refund)) : h("strong", {}, "Nothing accepted yet")),
    ...(S.open ? [h("div", {}, h("span", {}, "If you accept the open items"), sum(Number(S.draft.refund)))] : []),
    ...(S.rules.final ? [] : [h("div", {}, h("span", {}, "Tax rules"), h("strong", { class: "late" }, "Can still change"))]));
}
const langPick = () => h("div", { class: "row langs" }, [["en", "English"], ["de", "Deutsch"]].map(([l, t]) => h("button", { type: "button", class: "btn mini" + (l === lang ? " on" : ""), lang: l, "aria-pressed": String(l === lang), onclick: () => l === lang || useLang(l).catch(() => {}) }, t)));
async function useLang(l) {                              // the program words its texts anew, the answers stay as they are
  await api("language", { lang: l }); await speak(l);
  if (page === "start") return start();
  boot = await api("start"); guideRows = null; if (R) R = await api("rules", { year: R.year });
  if (F) setF(await api("folder", { id: F.id }));
  if (S) { take(await api("view", { id: id() })); cat = await api("catalog", { year: S.case.year }); }
  draw();
}
async function quit() { await api("quit"); clearTimeout(beat); $("#app").replaceChildren(h("div", { class: "start" }, title("Steuermappe is closed", "You can close this window. Start the app again whenever you like; everything is saved."))); }
function go(p) { if (p === "folder") return toFolder(); page = p; guideRows = null; draw(); window.scrollTo(0, 0); }
// Not under a pressed mouse button: the click that ends a change of an amount would hit nothing.
let down = 0, typing = null;                             // typing: an amount or a day is saved when its box is left, so it must not be drawn anew before
addEventListener("keydown", e => typing = e.key === "Enter" ? null : e.target.closest(".edit input"), true);
addEventListener("pointerdown", () => down = Date.now(), true); addEventListener("click", () => down = 0, true); addEventListener("pointerup", () => setTimeout(() => down = 0), true);
function redraw() {                                      // and leave the cursor where it was
  const all = f => [...(f || $("#page") || document).querySelectorAll("input, select")].filter(e => f || !e.closest(".fact")), now = document.activeElement, f = now?.closest(".fact"), at = all(f).indexOf(now);
  draw(); const to = f && document.getElementById(f.id); if (at >= 0 && !down && (to || !f)) all(to)[at]?.focus({ preventScroll: true });
}
function draw() {
  if (Date.now() - down < 700 || typing && typing === document.activeElement) return void setTimeout(redraw, 40);
  if (!$("nav")) $("#app").replaceChildren(h("div", { class: "shell" }, h("nav", { "aria-label": "Steps" }), h("main", {}, h("div", { class: "bar" }), h("div", { id: "page" }))));
  head(); $("#page").replaceChildren(...(page === "folder" ? folderPage() : page === "rules" ? rules() : PAGES[page][1]()).flat(9).filter(Boolean));
}

function docs() {
  const ds = Object.entries(S.case.docs), j = S.job, failed = ds.filter(([, d]) => d.state === "failed"), good = ds.filter(([, d]) => d.state !== "failed");
  if (j.running) setTimeout(pollFolder);
  return [title(T`Papers of ${S.case.year}`, "Wrong year? Change it on the page Folder and years."),
    j.running ? card(null, h("progress", { max: j.total || 1, value: j.done || 0 }), h("div", { class: "small mute" }, T`${j.text || "Working"}: ${j.done || 0} of ${j.total || "?"}`)) : null,
    failed.length ? card("Not read", h("ul", { class: "list" }, failed.map(([f, d]) => h("li", {}, h("span", {}, f), h("span", { class: "small neg" }, d.summary))))) : null,
    good.length ? card(T`${good.length} papers`, h("div", { class: "scroll" }, h("table", {}, h("tr", {}, ["Paper", "What it is", "Amounts found"].map(t => h("th", {}, t))),
      good.map(([f, d]) => h("tr", {}, h("td", {}, btn(f, () => api("show", { id: id(), file: f }), "mini wrap")), h("td", {}, h("div", {}, d.doc_type), h("div", { class: "small mute" }, d.summary), d.note ? h("span", { class: "tag bad" }, d.note) : null), h("td", { class: "n" }, S.case.facts.filter(x => x.doc === f).length)))))) : card(null, h("p", {}, T`No papers of ${S.case.year} have been read.`)),
    btn(good.length ? "Read new papers" : "Choose papers to read", () => { ticked = new Set([S.case.year]); toFolder(); }, good.length ? "" : "main")];
}

const STATES = [["BW", "Baden-Württemberg"], ["BY", "Bavaria"], ["BE", "Berlin"], ["BB", "Brandenburg"], ["HB", "Bremen"], ["HH", "Hamburg"], ["HE", "Hesse"], ["MV", "Mecklenburg-Vorpommern"], ["NI", "Lower Saxony"], ["NW", "North Rhine-Westphalia"], ["RP", "Rhineland-Palatinate"], ["SL", "Saarland"], ["SN", "Saxony"], ["ST", "Saxony-Anhalt"], ["SH", "Schleswig-Holstein"], ["TH", "Thuringia"]];
function family() {
  const p = P(); p.A ??= {}; if (couple()) p.B ??= {};
  return [title("Family", "Names are used to match papers to people. Tax IDs and bank details are not needed here."),
    S.case.carried ? h("div", { class: "note row between" }, h("p", {}, T`These answers were copied from ${S.case.carried}. Check what was different in ${S.case.year}: jobs, address, children.`), btn("Checked", () => { p.seen = true; touch(true); }, "mini")) : null,
    card("Household", grid(field(p, "status", T`Status in ${S.case.year}`, { redraw: true, options: [["married", "Married, both living in Germany or the EU"], ["abroad", "Married, spouse lives outside the EU and EEA"], ["single", "Single"], ["separated", "Separated all year"], ["divorced", "Divorced"], ["widowed", "Widowed"]] }),
      field(p, "state", "Federal state on 31 December", { options: STATES }), p.status === "widowed" ? num(p, "spouse_died", "Year your spouse died") : null, !couple() && p.status ? field(p, "single_parent", "Single parent, no other adult in the home", { type: "check" }) : null)),
    abroadSpouse() ? h("p", { class: "note" }, "With a spouse outside the EU and EEA the law allows only a single return for you (§ 26, § 1a). Money you send for the household there can count: add your spouse under Money sent to relatives. Children there still give you the child allowance.") : null,
    people().map(w => card(w === "A" ? "You" : "Your spouse", [grid(field(p[w], "name", "First and last name"), field(p[w], "birth_year", "Year of birth", { type: "number" }), field(p[w], "work", "Work", { redraw: true, options: [["employed", "Employed"], ["self", "Self-employed"], ["both", "Employed and self-employed"], ["none", "No work"]] }),
      field(p[w], "tax_class", "Tax class", { options: ["1", "2", "3", "4", "4F", "5", "6"].map(x => [x, x === "4F" ? "4 with factor" : x]) }), field(p[w], "church", "Pays church tax", { type: "check" })), pensionCare(w, p[w])])),
    btn("Next: jobs", () => go("jobs"), "main")];
}
const PC = ["gdb", "mark", "care_level", "pension_from", "pension_free", "wage_pension_from", "wage_pension_months"];
function pensionCare(w, q) {
  const open = PC.some(k => q[k]) || S.case.year - (q.birth_year || S.case.year) >= 60 || S.case.facts.some(f => ["pension_income", "wage_pension"].includes(f.cat) && f.person === w && f.status !== "no");
  return h("details", { class: "mt", open }, h("summary", {}, "Pension, disability, care"), grid(num(q, "pension_from", "Year the pension started"), amt(q, "pension_free", "Tax-free part of the pension, EUR (Rentenfreibetrag)"),
    num(q, "wage_pension_from", "Year an employer or civil service pension started"), num(q, "wage_pension_months", "Months it was paid this year", { max: 12, ph: "12" }),
    num(q, "gdb", "Degree of disability", { max: 100 }), field(q, "mark", "Mark in the disability card (Merkzeichen)", { options: MARKS }), num(q, "care_level", "Care grade of a relative you nurse unpaid", { max: 5 })));
}
function jobs() {
  const p = P();
  return [title("Jobs and commuting", "Count days really travelled, not contract days. Leave out holidays, sick days and home-office days."),
    people().map(w => { const q = p[w] ??= {}; q.jobs ??= []; q.second_home ??= {};
      if (q.work === "none") return card(pname(w), h("p", { class: "mute" }, "No work this year."));
      return [card(pname(w), q.jobs.map((j, n) => h("div", { style: "padding-bottom:16px;margin-bottom:16px;border-bottom:1px solid var(--line)" }, h("div", { class: "row between" }, h("h3", {}, j.employer || T`Job ${n + 1}`), removeRow(q.jobs, n)),
        grid(field(j, "employer", "Employer"), field(j, "mini", "Mini-job, taxed by the employer", { type: "check", redraw: true }), j.mini ? h("p", { class: "small mute" }, "Nothing to enter: its pay and its costs are not part of the tax return.") : [field(j, "city", "Workplace (city)"), num(j, "km", "One way, shortest road, km"), num(j, "office_days", "Days travelled to work", { max: 366 }), num(j, "home_days", "Home-office days", { max: 366 }), amt(j, "ticket", "Public transport cost, EUR per year"), field(j, "car", "By own or company car", { type: "check" }), field(j, "parallel", "At the same time as another job", { type: "check" })]))),
        btn("Add a job", () => { q.jobs.push({}); touch(true); })),
      card(T`${pname(w)}: business trips and second home`, h("p", { class: "small mute" }, "Trips in Germany. Do not count days your employer already paid a meal allowance for."),
        grid(num(q, "trip_days_8h", "Days away over 8 hours"), num(q, "trip_days_travel", "Travel days with overnight stay"), num(q, "trip_days_24h", "Full days away (24 h)"), amt(q, "trip_km", "Km driven with your own car, not refunded"), field(q.second_home, "active", "Second home near the workplace", { type: "check", redraw: true }),
          q.second_home.active ? [num(q.second_home, "months", "Months", { max: 12 }), num(q.second_home, "km", "Km between the two homes"), num(q.second_home, "trips", "Trips home by road or rail", { max: 52 })] : null))]; }),
    btn("Next: children", () => go("children"), "main")];
}
function children() {
  const p = P(); p.children ??= [];
  return [title("Children", "Up to 18, or up to 25 while in school, training or university."),
    card(null, grid(field(p, "has_children", "Do you have children?", { redraw: true, options: [["yes", "Yes"], ["no", "No"]] }), couple() && p.children.length ? [field(p, "died_month", T`Did your husband or wife die in ${S.case.year}?`, { redraw: true, none: "No", options: months().map((m, n) => [String(n + 1), T`Yes, in ${m}`]) }), p.died_month ? field(p, "single_parent", "After that no other adult lived in the home", { type: "check" }) : null] : null)),
    p.has_children === "yes" || p.children.length ? [p.children.map((c, n) => { c.id ??= uid(); if (c.education === true) c.education = "yes"; const age = S.case.year - Number(String(c.birth || "").slice(0, 4)), lives = country(c, "Lives in", "DE"), abroad = (c.country || "DE") !== "DE";
      return card(c.name || T`Child ${n + 1}`, grid(field(c, "name", "First name"), field(c, "birth", "Date of birth", { type: "date", redraw: true }), num(c, "months", "Months that count for child benefit or allowance", { max: 12, ph: "from the date of birth" }), lives,
        abroad ? field(c, "factor", "Country group (Ländergruppe)", { options: GROUPS }) : null, field(c, "share", "Your share of the child allowance", { options: [["1", "Full"], ["0.5", "Half"]], def: couple() || abroadSpouse() || p.status === "widowed" ? "1" : "0.5" }), num(c, "gdb", "Degree of disability", { max: 100 }), field(c, "mark", "Mark in the disability card (Merkzeichen)", { options: MARKS }),
        age <= 14 ? field(c, "childcare", "Paid childcare?", { options: [["yes", "Yes"], ["no", "No"]] }) : null,
        age >= 18 ? [field(c, "education", "In school, training or university", { redraw: true, options: [["yes", "Yes"], ["no", "No"]] }), c.education === "yes" ? [field(c, "study_place", "School or university, and city"), amt(c, "fees", "Fees and room per year, EUR"), field(c, "away", "Lives away from home for it", { type: "check", redraw: true }), c.away ? num(c, "away_months", "Months away", { max: 12, ph: "12" }) : null] : null] : null,
        field(c, "benefit", "Right to German child benefit (Kindergeld)", { redraw: true, options: [["yes", "Yes"], ["no", "No"]], def: c.no_kindergeld || abroad && !EEA.includes(c.country) ? "no" : "yes" }), field(c, "tax_id", "Tax ID is at hand", { type: "check" })),
        abroad && !EEA.includes(c.country) ? h("p", { class: "small mute mt" }, "Children living outside the EU and EEA give no German child benefit (§ 63(1)), so the allowance lowers your income tax directly. If the other parent does not pay tax in Germany, you get the full allowance (§ 32(6)). It shrinks by country group.") : null,
        age >= 18 && c.education === "no" ? h("p", { class: "small mute mt" }, "Over 18 and not in training, a child still counts in a few cases: up to 21 while registered as looking for work, up to 25 in a voluntary year or between school and training, and without a limit if a disability from before the 25th birthday keeps it from supporting itself. Then enter the months.") : null,
        age >= 18 && c.education === "yes" ? h("p", { class: "small mute mt" }, "University tuition and rent are not deductible for parents. What counts: the allowance for living away, the child allowance, and the child's own return. After a first degree or training, a child who works more than 20 hours a week usually no longer counts (§ 32(4)).") : null, h("div", { class: "mt" }, removeRow(p.children, n))); }),
    btn("Add a child", () => { p.children.push({ id: uid() }); touch(true); })] : null, h("div", { class: "mt" }, btn("Next: homes", () => go("homes"), "main"))];
}
function homes() {
  const p = P(); p.homes ??= [];
  return [title("Homes", "Add the home you live in, rented or owned, and every property you let."),
    p.homes.map((x, n) => { x.id ??= uid(); const own = x.use && x.use !== "rented"; return card(x.label || T`Home ${n + 1}`, grid(field(x, "label", "Name or street"), field(x, "use", "Use", { redraw: true, options: [["rented", "We rent it and live there"], ["own", "We own it and live there"], ["let", "We own it and let it"], ["empty", "We own it, empty or used by family"]] }), country(x, "Country", "DE"),
      own ? [couple() ? field(x, "owner", "Owner", { options: [["joint", "Both"], ["A", pname("A")], ["B", pname("B")]] }) : null] : null,
      x.use === "let" ? [field(x, "bought", "Purchase date", { type: "date" }), amt(x, "price", "Price incl. notary, tax, agent"), num(x, "land_pct", "Land share, %", { max: 100 }), num(x, "built", "Year built"), num(x, "market_pct", "Your rent as % of local rent", { ph: "100" })] : null),
      x.use === "own" ? h("p", { class: "small mute mt" }, "Loan interest and repairs of your own home do not count. Labour cost of tradespeople and energy renovation do.") : x.use === "rented" ? h("p", { class: "small mute mt" }, "Rent does not count, but your yearly service charge statement usually does.") : null, h("div", { class: "mt" }, removeRow(p.homes, n))); }),
    p.homes.some(x => x.use === "own") && cat.topics.some(q => q.id === "energy") ? card("Energy renovation", grid(field(p, "energy_year", "Which claim year is this?", { options: [["1", "First year (7%)"], ["2", "Second year (7%)"], ["3", "Third year (6%)"]] }))) : null,
    btn("Add a home", () => { p.homes.push({ id: uid() }); touch(true); }), " ", btn("Next: money questions", () => go("topics"), "main")];
}
function topics() {
  const t = P().topics ??= {};
  return [title("Money questions", T`Everything for ${S.case.year}. If you say yes and there is no paper, the app tells you what to look for.`),
    card(null, h("ul", { class: "list" }, cat.topics.map(q => h("li", {}, h("div", {}, q.q, t[q.id] === "yes" && q.look ? h("div", { class: "small mute" }, T`You need ${q.look}.`) : null),
      h("div", { class: "row", style: "flex-wrap:nowrap" }, ["yes", "no"].map(v => btn(v === "yes" ? "Yes" : "No", () => { t[q.id] = v; touch(true); }, "mini" + (t[q.id] === v ? " on" : "")))))))),
    btn("Next: check the amounts", () => go("check"), "main")];
}
function support() {
  const p = P(); p.support ??= [];
  const above = x => p.support.slice(0, p.support.indexOf(x)), home = x => { const y = above(x).find(y => y.id === x.with); return y ? home(y) : x.id; };
  return [title("Money sent to relatives", "Counts for people you must support by law: a spouse abroad, parents, grandparents, adult children without child benefit. Not brothers, sisters or friends."),
    h("div", { class: "note" }, h("p", {}, "From 2025, only bank transfers to that person's own account count, not cash. The person needs low income and little property, confirmed on the official form."), h("p", {}, "Money sent to one household counts for everybody living there in equal parts. Add each person you support, and choose \"Lives with\" for people in the same household. The shares of others, or of children with a child allowance, do not count."), h("p", {}, "Money for a husband or wife counts for the whole year, for others from the month of the first payment."), h("p", {}, "The country decides whether the full amount, 3/4, 1/2 or 1/4 applies. Look it up in the Finance Ministry list (Ländergruppeneinteilung) for your tax year.")),
    p.support.map((x, n) => { x.id ??= uid(); return card(x.name || T`Person ${n + 1}`, grid(field(x, "name", "Name"), field(x, "relation", "Relation", { options: RELATIONS, redraw: true }), country(x, "Country"), (x.country || "DE") !== "DE" ? field(x, "factor", "Country group", { options: GROUPS }) : null, n ? field(x, "with", "Household", { options: above(x).map(y => [y.id, T`Lives with ${y.name || "the person above"}`]), none: "Own household", redraw: true }) : null, home(x) === x.id ? num(x, "heads", "People living in that household", { ph: "1" }) : null,
        num(x, "months", x.relation === "spouse" ? "Months married and living abroad" : "Months, from the first payment on", { max: 12, ph: "12" }), amt(x, "own_income", "Person's own income in the whole year, EUR"), x.relation === "spouse" ? null : field(x, "all_year", "The first payment also repaid debts for living costs from earlier months", { type: "check" })),
      h("p", { class: "small mute mt" }, T`Linked transfers: ${eur(S.case.facts.filter(f => f.cat === "support" && f.status !== "no" && p.support.some(y => y.id === f.ref && home(y) === home(x))).reduce((a, f) => a + Number(f.amount), 0))}. Link more under "Check the amounts".`), removeRow(p.support, n)); }),
    btn("Add a person", () => { p.support.push({ id: uid() }); touch(true); })];
}

const FLAG = { amount: ["Amount not found in the file text, compare with the paper", "bad"], year: ["Dated in another year", "bad"], currency: ["Not in EUR, convert first", "bad"], unsure: ["Reader was unsure", "bad"], person: ["Whose is it?", ""], duplicate: ["Same amount in another paper, probably the same payment", "bad"], labour: ["Bank line includes material: enter only the labour cost from the invoice", "bad"], payslip: ["Monthly payslip: use the annual wage statement instead", "bad"], in_total: ["A yearly certificate for this exists too", "bad"], changed: ["The paper changed, was read differently, was moved to another year or is gone: check again", "bad"], other_year: ["The same amount is among the papers of the year before or after, probably the same payment. It counts only in the year it was paid", "bad"], which_year: ["The paper covers several years: accept this only in the year it was paid", "bad"], overlap: ["Overlaps in time with another wage certificate. Same job? Then leave this one out", "bad"] };
function catSelect(v, on) {
  const g = {}; for (const [k, c] of Object.entries(cat.cats)) (g[c.group] ??= []).push([k, c.label]);
  return h("select", { "aria-label": "Category", onchange: e => on(e.target.value) }, Object.entries(g).map(([n, l]) => h("optgroup", { label: n }, l.map(([k, t]) => { const o = h("option", { value: k }, t); o.selected = k === v; return o; }))));
}
function whoSelect(v, on) {
  const o = [["A", pname("A")], ...(couple() ? [["B", pname("B")], ["joint", "Both"]] : []), ...(P().children || []).map((c, n) => [`child:${c.id || n}`, c.name || T`Child ${n + 1}`])];
  if (!o.some(x => x[0] === v)) o.push([v, v === "B" ? T`${pname("B")} (not in this return)` : "Not assigned"]);
  return h("select", { "aria-label": "Person", onchange: e => on(e.target.value) }, o.map(([k, t]) => { const x = h("option", { value: k }, t); x.selected = k === v; return x; }));
}
function refSelect(f, on) {
  const l = f.cat.startsWith("rent_") ? (P().homes || []).filter(x => x.use === "let").map(x => [x.id, x.label || "Property"]) : f.cat === "support" ? (P().support || []).map(x => [x.id, x.name || "Relative"]) : null;
  return l && h("select", { "aria-label": "Belongs to", onchange: e => on(e.target.value) }, [["", f.cat === "support" ? "For whom?" : "Which property?"], ...l].map(([k, t]) => { const x = h("option", { value: k }, t); x.selected = k === (f.ref || ""); return x; }));
}
const KAP = ["cap_income", "cap_stock_gain", "cap_stock_loss", "cap_loss"];
function taxSelect(v, on) { return h("select", { "aria-label": "German tax withheld?", onchange: e => on(e.target.value) }, [["", "German tax withheld?"], ["yes", "German bank"], ["no", "No German tax"]].map(([k, t]) => { const x = h("option", { value: k }, t); x.selected = k === v; return x; })); }
async function act(name, body) { take(await api(name, { id: id(), ...body })); redraw(); }
const setFact = f => act("fact", { fact: f }).catch(draw);          // refused: show the value that is saved
const dateBox = (v, label, on) => h("input", { "aria-label": label, type: "date", max: "9999-12-31", value: v, onblur: e => { const x = e.target.value; if (!whole(x)) e.target.value = v; else if (x !== v) on(x); } });
function check() {
  const all = S.case.facts.filter(f => !f.cat.startsWith("office_")), list = all.filter(f => filter === "todo" ? f.status === "new" : filter === "ok" ? f.status === "ok" : f.status === "no"), clean = all.filter(f => f.status === "new" && !f.flags.length && !f.cat.endsWith("_unclear")).length;
  const N = byHand ??= { cat: "work_equipment", amount: "", person: "A", date: `${S.case.year}-06-30`, vendor: "" };
  return [title("Check the amounts", "Only what you accept goes into the result. Compare each amount with the paper."),
    h("div", { class: "row between", style: "margin-bottom:14px" }, h("div", { class: "row" }, [["todo", "To check", "new"], ["ok", "Accepted", "ok"], ["no", "Left out", "no"]].map(([k, t, s]) => btn(T`${t} (${all.filter(f => f.status === s).length})`, () => { filter = k; draw(); }, "mini" + (filter === k ? " on" : "")))),
      filter === "todo" && clean ? btn(T`Accept ${clean} without warnings`, () => act("confirm_clean")) : null),
    card(null, list.length ? list.map(f => h("div", { id: "fact-" + f.id, class: "fact " + (f.status === "no" ? "no" : "") },
      h("div", {}, h("h3", {}, f.vendor || cat.cats[f.cat].label), h("div", { class: "small" }, f.quote && h("q", {}, f.quote), f.note && h("div", { class: "mute" }, f.note)), f.flags.map(x => h("span", { class: "tag " + FLAG[x][1] }, FLAG[x][0])), f.doc ? btn(T`${f.doc}, p. ${f.page}`, () => api("show", { id: id(), file: f.doc }), "mini") : null),
      h("div", {}, h("div", { class: "amt" }, f.currency === "EUR" ? eur(f.amount) : `${dec(f.amount)} ${f.currency}`), h("div", { class: "row", style: "justify-content:flex-end;margin-top:6px" }, f.currency !== "EUR" && btn("Convert to EUR", () => act("convert", { fact: f.id }), "mini main"), f.status !== "ok" && !f.cat.endsWith("_unclear") && btn("Accept", () => setFact({ id: f.id, status: "ok" }), "mini main"), f.status !== "no" && btn("Leave out", () => setFact({ id: f.id, status: "no" }), "mini"), f.status !== "new" && btn("Undo", () => setFact({ id: f.id, status: "new" }), "mini"))),
      h("div", { class: "edit" }, catSelect(f.cat, v => setFact({ id: f.id, cat: v })), whoSelect(f.person, v => setFact({ id: f.id, person: v })),
        h("input", { "aria-label": "Amount in EUR", value: dec(f.amount), onchange: e => setFact({ id: f.id, amount: e.target.value, currency: "EUR" }) }), dateBox(f.date, "Date paid", v => setFact({ id: f.id, date: v })),
        refSelect(f, v => setFact({ id: f.id, ref: v })) || (KAP.includes(f.cat) ? taxSelect(f.de_tax || "", v => setFact({ id: f.id, de_tax: v })) : null) || (f.cat === "work_equipment" ? h("input", { "aria-label": "Years of use", type: "number", min: 1, max: 20, placeholder: "Years of use", value: f.years || "", onchange: e => setFact({ id: f.id, years: e.target.value }) }) : null)),
      h("div", { class: "small mute", style: "grid-column:1/-1" }, [cat.cats[f.cat].form, cat.cats[f.cat].law, cat.cats[f.cat].hint].filter(Boolean).join(" · ")))) : h("p", { class: "mute" }, filter === "todo" ? "Nothing to check. Read the documents, or add an amount below." : "Nothing here.")),
    card("Add an amount by hand", h("div", { class: "grid" }, h("label", {}, "Category", catSelect(N.cat, v => N.cat = v)), h("label", {}, "Person", whoSelect(N.person, v => N.person = v)), h("label", {}, "Amount, EUR", h("input", { inputmode: "decimal", value: N.amount, oninput: e => N.amount = e.target.value })), h("label", {}, "Date paid", h("input", { type: "date", max: "9999-12-31", value: N.date, oninput: e => N.date = e.target.value })), h("label", {}, "Description", h("input", { value: N.vendor, oninput: e => N.vendor = e.target.value })), btn("Add", async () => { take(await api("fact", { id: id(), fact: N })); byHand = null; filter = "ok"; draw(); }, "main")))];
}
function missing() {
  const m = S.missing, part = (l, t) => { const x = m.filter(i => i.level === l); return x.length ? card(T`${t} (${x.length})`, h("ul", { class: "list" }, x.map(i => h("li", {}, h("div", {}, h("h3", {}, i.title), h("div", { class: "small mute" }, i.why)), btn("Answer", () => go(i.go), "mini"))))) : null; };
  const r = S.case.review;
  return [title("What is missing", "Worked out from your answers and the papers found."), part("must", "Needed for a correct return"), part("should", "Could add to your refund"), m.length ? null : card(null, h("p", {}, "Nothing missing by the app's own rules.")),
    card("Second look by the AI", h("p", { class: "small mute" }, "Sends your answers without names, plus totals per category, to the chosen runtime. Its answers are suggestions and never change the calculation."), btn(r ? "Ask again" : "Ask for a second look", () => { toast("Asking. This can take a minute."); return act("review"); }),
      r ? [h("h3", { class: "mt" }, "Questions"), h("ul", { class: "list" }, r.questions.map(q => h("li", {}, h("div", {}, q.ask, h("div", { class: "small mute" }, q.why))))), h("h3", { class: "mt" }, "Ideas to check"), h("ul", { class: "list" }, r.ideas.map(q => h("li", {}, h("div", {}, h("b", {}, q.title), h("div", { class: "small" }, q.detail), h("div", { class: "small mute" }, q.law)))))] : null)];
}
function save() {
  return [title("Ways to save", "Euro figures come from running your own calculation again with the change."), card(null, h("ul", { class: "list" }, S.savings.map(i => h("li", {}, h("div", {}, h("h3", {}, i.title), h("div", { class: "small" }, i.detail), h("div", { class: "small mute" }, i.law)), i.eur != null ? h("strong", { class: "pos n" }, "+" + eur(i.eur)) : null))))];
}
function result() {
  const r = S.result, d = S.deadline;
  if (!guideRows) api("guide", { id: id() }).then(g => { guideRows = g.rows; if (page === "result") draw(); });
  const must = S.missing.filter(m => m.level === "must").length;
  return [title(T`Result for ${S.case.year}`, T`An estimate from the amounts you accepted. The tax office decides the final figure. ${S.rules.basis}`),
    must || S.open ? h("div", { class: "note" }, h("p", {}, T`Not complete: ${must} answers or papers missing, ${S.open} amounts unchecked.`)) : null,
    card("Calculation", h("div", { class: "scroll" }, h("table", {}, r.lines.map(l => h("tr", {}, h("td", {}, l.label, l.note ? h("div", { class: "small mute" }, l.note) : null), h("td", { class: "small mute" }, l.law), h("td", { class: "n" }, eur(l.amount)))), h("tr", { class: "total" }, h("td", {}, Number(r.refund) >= 0 ? "Estimated refund" : "Estimated payment"), h("td"), h("td", { class: "n" }, eur(Math.abs(r.refund)))))),
      r.child_choice ? h("p", { class: "small mute mt" }, T`Children: ${r.child_choice}.`) : null, r.separate_refund ? h("p", { class: "small mute" }, T`Two separate returns would give ${eur(r.separate_refund)}. Better: ${r.better === "joint" ? "file together" : "file separately"}.`) : null),
    S.office.length ? card("Compared with your tax assessment", h("p", { class: "small mute" }, "A tax assessment (Einkommensteuerbescheid) for this year is in your folder. These are its figures next to this calculation."), h("table", {}, h("tr", {}, ["", "Tax office", "This app", "Difference"].map(t => h("th", { class: t ? "n" : "" }, t))), S.office.map(o => h("tr", {}, h("td", {}, o.label), h("td", { class: "n" }, eur(o.office)), h("td", { class: "n" }, eur(o.app)), h("td", { class: "n " + (Math.abs(o.diff) < 1 ? "pos" : "neg") }, Math.abs(o.diff) < 1 ? "same" : eur(o.diff)))))) : null,
    r.warnings.length ? card("Not covered, or check this", h("ul", {}, r.warnings.map(w => h("li", {}, w)))) : null,
    h("details", { class: "card" }, h("summary", {}, "If you want to file later"), h("h3", { class: "mt" }, "Is a return compulsory, and by when?"), d.why.length ? h("ul", {}, d.why.map(w => h("li", {}, w))) : h("p", {}, "Nothing entered so far makes a return compulsory. The tax office can still ask for one."), d.maybe.length ? [h("p", {}, T`These answers could make it compulsory, with ${d.compulsory_due} as the due date:`), h("ul", {}, d.maybe.map(w => h("li", {}, w)))] : null, d.compulsory && d.days_left < 0 ? h("p", { class: "neg" }, "This date has passed. File as soon as you can: a late fee (Verspätungszuschlag) can grow each month.") : null, h("p", {}, d.compulsory ? T`Due ${d.due}. With a tax adviser or Lohnsteuerhilfeverein: ${d.with_adviser}.` : T`A voluntary return must reach the tax office by ${d.due}.`), !d.year_over ? h("p", { class: "neg" }, "This tax year is not over yet. Figures are provisional.") : null, h("h3", { class: "mt" }, "How to file"), h("ol", {}, h("li", {}, "In Mein ELSTER, start the income tax return for this year and turn on Belegabruf. Wage, insurance and pension data then arrive by themselves."), h("li", {}, "Compare them with the entry sheet below and type in the rest."), h("li", {}, "Let ELSTER check and calculate. If its result is far from this estimate, find out why before sending."), h("li", {}, "Send it yourself. Keep receipts; the tax office asks if it wants them."))),
    card("Entry sheet", h("div", { class: "row" }, h("a", { class: "btn main", href: `/export.html?id=${id()}&key=${KEY()}`, target: "_blank", style: "text-decoration:none" }, "Open entry sheet to print"), h("a", { class: "btn", href: `/export.csv?id=${id()}&key=${KEY()}`, style: "text-decoration:none" }, "Download as table (CSV)")), guideRows ? h("div", { class: "scroll" }, h("table", {}, h("tr", {}, ["Form", "Person", "Field", "Value", "Proof"].map(t => h("th", t === "Value" ? { class: "n" } : {}, t))), guideRows.map(g => h("tr", {}, h("td", {}, g.form), h("td", {}, g.person), h("td", {}, g.field, g.note ? h("div", { class: "small mute" }, g.note) : null), h("td", { class: "n" }, g.value), h("td", { class: "small mute" }, g.proof))))) : h("p", { class: "mute" }, "Loading"))];
}

/* ---- start screen ---- */
async function start() {
  boot = await api("start", { lang }); if (boot.lang !== lang) await speak(boot.lang); do await flush(); while (dirty); S = F = ticked = null; page = "start";
  let folder = "";
  const inp = h("input", { placeholder: boot.place === "PC" ? "C:\\Users\\you\\Documents\\Tax" : "/Users/you/Documents/Tax", oninput: e => folder = e.target.value, "aria-label": "Folder" });
  const open = async (f, old) => { if (!f) return toast("Choose a folder first"); setF(await api(old ? "moved" : "open", { folder: f, old })); page = "folder"; draw(); };
  const pick = async old => { const r = await api("pick"); if (r.folder) { inp.value = folder = r.folder; await open(folder, old); } else if (r.manual) old && folder ? await open(folder, old) : toast(old ? "Type or paste the path of the folder above, then press the button again" : "Type or paste the path of the folder above"); };
  $("#app").replaceChildren(h("div", { class: "start" }, langPick(), title("Steuermappe", "Choose the folder with your tax papers. It can hold one year or many, sorted or not. The app sorts them by year, reads the years you tick, asks what is missing and estimates your tax."),
    card("Your papers", h("label", {}, "Folder with PDFs, photos, Excel or Word files"), h("div", { class: "row", style: "flex-wrap:nowrap" }, inp, btn("Choose", () => pick())),
      h("div", { class: "mt" }, btn("Open", () => open(folder), "main"))),
    boot.recent.length ? card("Continue", h("ul", { class: "list" }, boot.recent.map(r => h("li", {}, h("div", {}, h("div", {}, r.folder), h("div", { class: "small mute" }, r.there ? r.years.join(", ") : T`${r.years.join(", ")}. This folder is no longer there`)), r.there ? btn("Open", () => open(r.folder), "mini") : btn("Choose where it is now", () => pick(r.folder), "mini"))))) : null,
    h("p", { class: "small mute" }, T`Nothing is moved unless you say so. Answers stay on this ${boot.place}.`, " ", boot.years.length ? T`Tax rules: ${Math.min(...boot.years)} to ${Math.max(...boot.years)}.` : "No tax rules were found. Please install the app again.", " ", btn("Show the tax rules", () => rulesPage(), "mini"), boot.app ? [" ", btn("Quit", quit, "mini")] : null), h("p", { class: "small mute" }, "This is a calculation aid, not tax advice.")));
}
if (location.pathname === "/") {
  speak(lang).catch(() => {}).then(start); ping();
  addEventListener("focus", () => lookAgain().catch(() => {})); document.addEventListener("visibilitychange", () => document.hidden && dirty && $("#off").hidden && flush().catch(() => {}));
}
