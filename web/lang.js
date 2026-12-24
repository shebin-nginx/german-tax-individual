"use strict";
/* ---- English or German. The English text is the key, de.json has the German one; the program words its own answers (lang.py) ---- */
let lang = localStorage.getItem("lang") || (/^de/i.test(navigator.language) ? "de" : "en"), words = {};
const tr = t => lang !== "de" || typeof t !== "string" ? t : Object.hasOwn(words, t) ? words[t] : t.replace(/^(\d{4})-(\d\d)-(\d\d)$/, "$3.$2.$1");
// A text with values in it: T`${n} papers` is "{} papers" in the table. {2} there stands for the second value.
function T(parts, ...v) { let n = 0; return tr(parts.join("{}")).replace(/\{(\d?)\}/g, (_, k) => tr(v[k ? k - 1 : n++])); }
const dec = v => lang === "de" ? String(v).replace(".", ",") : String(v);         // a plain number, 0.3 or 0,3
async function speak(l) {
  if (l === "de" && !Object.keys(words).length) { const w = await (await fetch("de.json")).json(); words = { ...w.program, ...w.page }; }
  lang = l; localStorage.setItem("lang", l); document.documentElement.lang = l;
}
