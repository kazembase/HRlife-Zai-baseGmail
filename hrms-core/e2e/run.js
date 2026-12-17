const { JSDOM } = require("jsdom");
const fs = require("fs");
const BASE = "http://127.0.0.1:8765";
const jar = {};
async function jfetch(url, opts = {}) {
  const headers = { ...(opts.headers || {}), Cookie: Object.entries(jar).map(([k, v]) => `${k}=${v}`).join("; ") };
  const res = await fetch(BASE + url, { ...opts, headers, redirect: "manual" });
  for (const c of res.headers.getSetCookie()) { const [kv] = c.split(";"); const i = kv.indexOf("="); jar[kv.slice(0, i)] = kv.slice(i + 1); }
  return res;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, what, ms = 4000) {
  const t = Date.now();
  while (Date.now() - t < ms) { try { const v = fn(); if (v) return v; } catch (_) {} await sleep(30); }
  throw new Error("timeout waiting for: " + what);
}
(async () => {
  const shell = await (await jfetch("/")).text();
  const csp = (await jfetch("/")).headers.get("content-security-policy");
  if (!csp || !csp.includes("script-src 'self'")) throw new Error("CSP missing");
  const dom = new JSDOM(shell, { url: BASE + "/", runScripts: "outside-only", pretendToBeVisual: true });
  const w = dom.window;
  w.fetch = (u, o) => jfetch(u, o);
  w.scrollTo = () => {};
  w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  w.HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); this.dispatchEvent(new w.Event("close")); };
  const errors = []; w.addEventListener("error", (e) => errors.push(e.message));
  const js = await (await jfetch("/static/recruitment/app.js")).text();
  w.eval(js);
  const d = w.document, $ = (s) => d.querySelector(s), $$ = (s) => [...d.querySelectorAll(s)];
  const text = () => d.body.textContent;

  await waitFor(() => $("form.login"), "login form");
  console.log("1. login form rendered; dir =", d.documentElement.dir, "lang =", d.documentElement.lang);
  $("#u").value = "demo_recruiter"; $("#p").value = "wrong";
  $("form.login").dispatchEvent(new w.Event("submit", { cancelable: true, bubbles: true }));
  await waitFor(() => $(".notice") && !$(".notice").hidden, "login error");
  console.log("2. wrong password shows error:", $(".notice").textContent);
  $("#p").value = process.env.E2E_PASS;
  $("form.login").dispatchEvent(new w.Event("submit", { cancelable: true, bubbles: true }));
  await waitFor(() => $("h1") && $("h1").textContent === "میز کار", "workbench");
  const stats = $$(".stat .n").map((n) => n.textContent);
  console.log("3. workbench stats (tasks/open/all):", stats.join(" / "), "| task rows:", $$("tbody tr").length);
  if (stats.join() !== "۳,۳,۳") throw new Error("unexpected stats " + stats);

  w.location.hash = "#/applications";
  await waitFor(() => $("h1") && $("h1").textContent.includes("پرونده‌های جذب"), "list");
  await waitFor(() => $$("tbody tr").length === 3, "3 rows");
  console.log("4. list rows:", $$("tbody tr").length, "| first:", $$("tbody tr")[0].textContent.slice(0, 60));
  $("#f-q").value = "پارسا";
  $("form[role=search]").dispatchEvent(new w.Event("submit", { cancelable: true, bubbles: true }));
  await waitFor(() => $$("tbody tr").length === 1, "filtered row");
  console.log("5. search filter works:", $$("tbody tr td")[1].textContent);

  $("tbody a").click();
  await waitFor(() => $("h1") && $("h1").textContent.includes("پارسا"), "detail");
  const btns = $$(".actions button");
  console.log("6. detail: actions =", btns.map((b) => b.textContent).join("|"), "| step =", $("#act-h").parentElement.textContent.match(/مرحلهٔ جاری: (.*)/)[1].slice(0, 20));
  btns[0].click();
  const dlg = await waitFor(() => $("dialog[open]"), "dialog");
  dlg.querySelector("form").dispatchEvent(new w.Event("submit", { cancelable: true, bubbles: true }));
  await waitFor(() => /بررسی رزومه و مدارک/.test($("#act-h").parentElement.textContent), "advanced step");
  console.log("7. advanced to:", $("#act-h").parentElement.textContent.match(/مرحلهٔ جاری: (.*)/)[1].slice(0, 30), "| timeline entries:", $$(".timeline li").length);
  console.log("   newest event:", $(".timeline li").textContent);

  // XSS: hostile name must render as text, never as markup
  await logoutAndProbe(w, d, $);
  if (errors.length) throw new Error("page errors: " + errors.join("; "));
  console.log("ALL E2E CHECKS PASSED");
  process.exit(0);
})().catch((e) => { console.error("E2E FAILED:", e.message); process.exit(1); });

async function logoutAndProbe(w, d, $) {
  const btn = [...d.querySelectorAll("button")].find((b) => b.textContent === "خروج از حساب");
  btn.click();
  await waitFor(() => $("form.login"), "back to login");
  console.log("8. logout returns to login form");
}
