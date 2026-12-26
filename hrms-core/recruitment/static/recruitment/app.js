(() => {
  "use strict";
  const API = "/api/v1";
  const PAGE_SIZE = 25;
  const fmtNum = new Intl.NumberFormat("fa-IR");
  const fmtDate = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Tehran" });

  const ROLE = { job_owner: "مالک شغل", recruiter: "کارشناس جذب", recruitment_manager: "مدیر جذب",
    hr_deputy: "معاونت منابع انسانی", board_chair: "رئیس هیئت‌مدیره", administration: "امور اداری", it_admin: "مدیر فنی" };
  const STATUS = { open: ["باز", "info"], paused: ["متوقف برای بررسی", "warn"], closed: ["مختومه", "muted"],
    completed: ["تکمیل‌شده", "ok"], rejected: ["ردشده", "bad"] };
  const SOURCE = { manual: "ورود دستی", jobvision: "جاب‌ویژن", jobinja: "جابینجا", portal: "درگاه HRLIFEIRAN" };
  const ERR = {
    stale_step: "این پرونده در این فاصله توسط کاربر دیگری جلو رفته است؛ اطلاعات تازه بارگذاری شد.",
    not_actionable: "این پرونده دیگر قابل اقدام نیست.",
    forbidden_role: "این گام در مسئولیت نقش شما نیست.",
    reason_required: "برای این اقدام نوشتن دلیل الزامی است.",
    unknown_branch: "اقدام انتخاب‌شده معتبر نیست.",
    terminal: "پرونده به پایان رسیده است.",
  };

  const state = { me: null, csrf: "", list: { q: "", status: "", source: "", job: "", step: "", step_name: "", page: 1 }, token: 0 };

  // ---------- helpers (DOM is built from text nodes only: no HTML-string sinks anywhere) ----------
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid == null || kid === false) continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  const $ = (sel) => document.querySelector(sel);
  const num = (n) => h("span", { class: "num" }, fmtNum.format(n));
  const date = (iso) => (iso ? fmtDate.format(new Date(iso)) : "—");
  const pill = (status) => { const [t, c] = STATUS[status] || [status, "muted"]; return h("span", { class: "pill " + c }, t); };
  const safeUrl = (u) => /^https?:\/\//i.test(u || "") ? u : null;

  function toast(msg) {
    $("#live").textContent = msg;
    const t = h("div", { class: "toast", role: "presentation" }, msg);
    document.body.append(t);
    setTimeout(() => t.remove(), 4000);
  }

  async function api(path, { method = "GET", body } = {}) {
    const opts = { method, credentials: "same-origin", headers: { Accept: "application/json" } };
    if (method !== "GET") opts.headers["X-CSRFToken"] = state.csrf;
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    const res = await fetch(API + path, opts);
    let data = null;
    if (res.status !== 204) { try { data = await res.json(); } catch (_) { data = null; } }
    if (!res.ok) { const e = new Error("http " + res.status); e.status = res.status; e.data = data; throw e; }
    return data;
  }

  async function loadMe() {
    const d = await api("/auth/me/");
    state.csrf = d.csrf_token;
    state.me = d.authenticated ? d : null;
    return state.me;
  }

  // ---------- layout ----------
  function layout(active, ...content) {
    const link = (href, label, key) => h("a", { href, "aria-current": active === key ? "page" : null }, label);
    return h("div", { class: "shell" },
      h("aside", { class: "side" },
        h("div", { class: "brand" }, "HRLIFEIRAN", h("small", null, "سامانه جذب")),
        h("nav", { class: "nav", "aria-label": "ناوبری اصلی" },
          link("#/", "میز کار", "home"), link("#/applications", "پرونده‌های جذب", "apps"), link("#/funnel", "داشبورد قیف", "funnel")),
        h("div", { class: "side-foot" },
          h("div", { class: "who" }, state.me.username, " · ", state.me.roles.map((r) => ROLE[r] || r).join("، ")),
          h("button", { class: "btn btn-ghost", type: "button", onclick: logout }, "خروج از حساب"))),
      h("main", { id: "main", class: "main", tabindex: "-1" }, ...content));
  }

  function mount(node) {
    const app = $("#app");
    app.replaceChildren(node);
    app.removeAttribute("aria-busy");
    const m = $("#main");
    if (m) m.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }

  function caseTable(rows, caption) {
    if (!rows.length) return h("div", { class: "empty" }, "موردی برای نمایش وجود ندارد.");
    const row = (r) => h("tr", null,
      h("td", null, h("a", { href: "#/applications/" + r.id }, h("span", { class: "num" }, r.case_number))),
      h("td", null, r.applicant_name), h("td", null, r.job.title), h("td", null, r.current_step_name),
      h("td", null, pill(r.status)), h("td", null, date(r.created_at)));
    return h("div", { class: "table-wrap" }, h("table", null,
      h("caption", { class: "sr-only" }, caption),
      h("thead", null, h("tr", null, ["شناسه پرونده", "متقاضی", "موقعیت شغلی", "مرحله جاری", "وضعیت", "تاریخ ثبت"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", null, rows.map(row))));
  }

  // ---------- views ----------
  async function viewLogin() {
    let errBox = h("div", { class: "notice", role: "alert", hidden: true });
    const user = h("input", { id: "u", name: "username", autocomplete: "username", required: true });
    const pass = h("input", { id: "p", name: "password", type: "password", autocomplete: "current-password", required: true });
    const btn = h("button", { class: "btn btn-primary", type: "submit" }, "ورود");
    const form = h("form", { class: "card login", onsubmit: async (e) => {
      e.preventDefault(); btn.disabled = true; errBox.hidden = true;
      try {
        await api("/auth/login/", { method: "POST", body: { username: user.value, password: pass.value } });
        await loadMe(); redirect("#/"); await route();
      } catch (err) {
        errBox.textContent = err.status === 429 ? "تعداد تلاش‌ها زیاد بود؛ کمی بعد دوباره تلاش کنید." : "نام کاربری یا رمز عبور درست نیست.";
        errBox.hidden = false; btn.disabled = false;
      }
    } },
      h("h1", null, "ورود به سامانه جذب"), errBox,
      h("div", { class: "field" }, h("label", { for: "u" }, "نام کاربری"), user),
      h("div", { class: "field" }, h("label", { for: "p" }, "رمز عبور"), pass), btn);
    const app = $("#app");
    app.replaceChildren(h("div", { class: "login-wrap" }, h("main", { id: "main", tabindex: "-1" }, form)));
    app.removeAttribute("aria-busy");
    user.focus();
  }

  async function logout() {
    try { await api("/auth/logout/", { method: "POST" }); } catch (_) { /* session may already be gone */ }
    await loadMe(); redirect("#/login"); await route();
  }

  async function viewHome() {
    const [all, open, tasks] = await Promise.all([
      api("/applications/"), api("/applications/?status=open"), api("/tasks/")]);
    mount(layout("home",
      h("div", { class: "topline" }, h("h1", null, "میز کار"),
        h("a", { class: "btn", href: "#/applications" }, "همه پرونده‌ها")),
      h("div", { class: "grid" },
        h("div", { class: "stat accent" }, h("div", { class: "n" }, num(tasks.count)), h("div", { class: "l" }, "تصمیم‌های در انتظار من")),
        h("div", { class: "stat" }, h("div", { class: "n" }, num(open.count)), h("div", { class: "l" }, "پرونده‌های باز")),
        h("div", { class: "stat" }, h("div", { class: "n" }, num(all.count)), h("div", { class: "l" }, "پرونده در محدودهٔ دسترسی شما"))),
      h("section", { class: "card", "aria-labelledby": "t-h" },
        h("h2", { id: "t-h" }, "نیازمند اقدام شما"),
        caseTable(tasks.results.slice(0, 10), "پرونده‌های نیازمند اقدام"),
        tasks.count > 10 ? h("p", null, "و ", num(tasks.count - 10), " پرونده دیگر…") : null)));
  }

  async function viewList() {
    const f = state.list;
    const qs = new URLSearchParams();
    for (const k of ["q", "status", "source", "job", "step"]) if (f[k]) qs.set(k, f[k]);
    if (f.page > 1) qs.set("page", f.page);
    let data, jobs;
    try { [data, jobs] = await Promise.all([api("/applications/?" + qs), api("/jobs/")]); }
    catch (e) { if (e.status === 404 && f.page > 1) { f.page = 1; return viewList(); } throw e; }
    const pages = Math.max(1, Math.ceil(data.count / PAGE_SIZE));
    const q = h("input", { id: "f-q", type: "search", value: f.q, placeholder: "نام یا شناسه پرونده" });
    const sel = (id, opts, val) => h("select", { id }, h("option", { value: "" }, "همه"),
      Object.entries(opts).map(([k, v]) => h("option", { value: k, selected: val === k }, Array.isArray(v) ? v[0] : v)));
    const st = sel("f-s", STATUS, f.status), so = sel("f-o", SOURCE, f.source);
    const sj = sel("f-j", Object.fromEntries(jobs.map((j) => [j.id, j.title])), f.job); // only jobs within the user's scope
    const apply = (e) => { e.preventDefault(); Object.assign(f, { q: q.value.trim(), status: st.value, source: so.value, job: sj.value, page: 1 }); viewList(); };
    const go = (p) => { f.page = p; viewList(); };
    mount(layout("apps",
      h("div", { class: "topline" }, h("h1", null, "پرونده‌های جذب"), h("span", null, num(data.count), " پرونده")),
      h("form", { class: "card row", onsubmit: apply, role: "search", "aria-label": "فیلتر پرونده‌ها" },
        h("div", { class: "field" }, h("label", { for: "f-q" }, "جست‌وجو"), q),
        h("div", { class: "field" }, h("label", { for: "f-s" }, "وضعیت"), st),
        h("div", { class: "field" }, h("label", { for: "f-o" }, "منبع"), so),
        h("div", { class: "field" }, h("label", { for: "f-j" }, "موقعیت شغلی"), sj),
        h("button", { class: "btn btn-primary", type: "submit" }, "اعمال فیلتر")),
      f.step ? h("div", { class: "chiprow" },
        h("span", { class: "chip" }, "مرحله: ", f.step_name || f.step,
          h("button", { class: "chip-x", type: "button", "aria-label": "حذف فیلتر مرحله",
            onclick: () => { f.step = ""; f.step_name = ""; viewList(); } }, "×"))) : null,
      caseTable(data.results, "فهرست پرونده‌های جذب"),
      h("nav", { class: "pager", "aria-label": "صفحه‌بندی" },
        h("button", { class: "btn", type: "button", disabled: f.page <= 1, onclick: () => go(f.page - 1) }, "صفحهٔ قبل"),
        h("span", null, "صفحهٔ ", num(f.page), " از ", num(pages)),
        h("button", { class: "btn", type: "button", disabled: f.page >= pages, onclick: () => go(f.page + 1) }, "صفحهٔ بعد"))));
  }

  async function viewFunnel() {
    const rows = await api("/funnel/");
    const STATUS_KEYS = ["open", "paused", "closed", "completed", "rejected"];
    const card = (r) => {
      const openSteps = r.steps.filter((s) => !s.is_terminal);
      const maxOpen = Math.max(1, ...openSteps.map((s) => s.open));
      const bar = (s) => {
        const fill = h("div", { class: "fbar-fill" });
        fill.style.width = Math.round(100 * s.open / maxOpen) + "%"; // CSSOM: CSP-safe, no inline style attr
        return h("li", { class: "fstep" + (s.mine ? " mine" : "") },
          h("div", { class: "fstep-head" },
            h("span", null, s.name),
            s.mine ? h("span", { class: "fmine" }, "نیازمند اقدام شما: ", num(s.mine)) : null,
            h("span", { class: "num" }, fmtNum.format(s.open))),
          h("div", { class: "fbar", role: "presentation" }, fill),
          h("a", { class: "flink", href: "#/applications",
            onclick: (e) => { e.preventDefault();
              Object.assign(state.list, { q: "", status: "open", source: "", job: r.job.id, step: s.key, step_name: s.name, page: 1 });
              redirect("#/applications"); route(); } }, "نمایش پرونده‌های این گام"));
      };
      return h("section", { class: "card fjob", "aria-labelledby": "fj-" + r.job.id },
        h("h2", { id: "fj-" + r.job.id }, r.job.title),
        h("div", { class: "ftotals" },
          STATUS_KEYS.map((k) => h("span", { class: "pill " + STATUS[k][1] }, STATUS[k][0] + ": ", num(r.totals[k])))),
        r.steps.length
          ? h("ol", { class: "fsteps" }, r.steps.map(bar))
          : h("p", { class: "empty" }, "این شغل هنوز گردش‌کار فعالی ندارد."));
    };
    mount(layout("funnel",
      h("div", { class: "topline" }, h("h1", null, "داشبورد قیف"),
        h("a", { class: "btn", href: "#/applications" }, "همه پرونده‌ها")),
      rows.length ? h("div", { class: "fun-grid" }, rows.map(card))
                  : h("div", { class: "card" }, h("p", { class: "empty" }, "شغلی در محدودهٔ دسترسی شما نیست."))));
  }

  function workflowRail(a) {
    const visited = new Set(a.events.map((e) => e.to_step));
    const chip = (s) => {
      const cls = ["rail-chip"];
      if (s.key === a.current_step) cls.push("current");
      else if (visited.has(s.key)) cls.push("visited");
      if (s.is_terminal) cls.push(s.outcome === "accepted" ? "ok" : "bad");
      return h("li", { class: cls.join(" ") },
        h("span", { class: "rail-dot", "aria-hidden": "true" }),
        h("span", null, s.name),
        s.is_terminal ? h("span", { class: "rail-outcome" }, s.outcome === "accepted" ? "پایان موفق" : "پایان با رد") : null);
    };
    return h("ol", { class: "rail", "aria-label": "گام‌های گردش‌کار این پرونده" }, a.workflow.steps.map(chip));
  }

  function openActionDialog(a, act) {
    const reason = h("textarea", { id: "d-r", maxlength: "2000", required: act.requires_reason || null,
      "aria-describedby": "d-hint" });
    const errBox = h("div", { class: "notice", role: "alert", hidden: true });
    const confirm = h("button", { class: "btn " + (act.requires_reason ? "btn-danger" : "btn-primary"), type: "submit" }, "تأیید اقدام");
    const dlg = h("dialog", { "aria-labelledby": "d-t" },
      h("form", { onsubmit: async (e) => {
        e.preventDefault(); confirm.disabled = true; errBox.hidden = true;
        try {
          await api(`/applications/${a.id}/advance/`, { method: "POST",
            body: { branch_label: act.label, expected_step: a.current_step, reason: reason.value } });
          dlg.close(); toast("اقدام ثبت شد."); await route();
        } catch (err) {
          const code = err.data && err.data.error;
          if (code === "stale_step") { dlg.close(); toast(ERR.stale_step); await route(); return; }
          errBox.textContent = ERR[code] || (err.status === 400 ? "ورودی نامعتبر است." : "خطا در ثبت اقدام؛ دوباره تلاش کنید.");
          errBox.hidden = false; confirm.disabled = false;
        }
      } },
        h("h2", { id: "d-t" }, act.label),
        h("p", null, "پرونده «", a.applicant_name, "» از مرحلهٔ «", a.current_step_name, "» جلو می‌رود. این اقدام در تاریخچه ثبت می‌شود."),
        errBox,
        h("div", { class: "field" }, h("label", { for: "d-r" }, act.requires_reason ? "دلیل (الزامی)" : "توضیح (اختیاری)"), reason),
        h("p", { id: "d-hint", class: "sr-only" }, act.requires_reason ? "نوشتن دلیل الزامی است" : "نوشتن توضیح اختیاری است"),
        h("div", { class: "row" }, confirm,
          h("button", { class: "btn", type: "button", onclick: () => dlg.close() }, "انصراف"))));
    dlg.addEventListener("close", () => dlg.remove());
    document.body.append(dlg);
    dlg.showModal();
    reason.focus();
  }

  async function viewDetail(id) {
    const a = await api(`/applications/${id}/`);
    const link = (u) => (safeUrl(u) ? h("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, u) : "—");
    mount(layout("apps",
      h("div", { class: "crumbs" }, h("a", { href: "#/" }, "میز کار"), " / ", h("a", { href: "#/applications" }, "پرونده‌های جذب"), " / ", a.applicant_name),
      h("div", { class: "topline" },
        h("h1", null, a.applicant_name, " ", pill(a.status)),
        a.has_resume ? h("a", { class: "btn", href: `${API}/applications/${a.id}/resume/` }, "دانلود رزومه (PDF)") : null),
      a.workflow ? h("section", { class: "card", "aria-labelledby": "rail-h" },
        h("h2", { id: "rail-h" }, "مسیر گردش‌کار"),
        workflowRail(a)) : null,
      h("section", { class: "card", "aria-labelledby": "act-h" },
        h("h2", { id: "act-h" }, "اقدام روی این پرونده"),
        h("p", null, "مرحلهٔ جاری: ", h("strong", null, a.current_step_name)),
        a.available_actions.length
          ? h("div", { class: "actions" }, a.available_actions.map((act) =>
              h("button", { class: "btn " + (act.requires_reason ? "" : "btn-primary"), type: "button", onclick: () => openActionDialog(a, act) }, act.label)))
          : h("p", { class: "empty" }, a.status === "open" ? "این مرحله در مسئولیت نقش شما نیست." : "پرونده به پایان رسیده یا بسته شده است.")),
      h("section", { class: "card", "aria-labelledby": "inf-h" },
        h("h2", { id: "inf-h" }, "مشخصات"),
        h("dl", { class: "kv" },
          h("dt", null, "شناسه پرونده"), h("dd", null, h("span", { class: "num" }, a.case_number)),
          h("dt", null, "موقعیت شغلی"), h("dd", null, a.job.title),
          h("dt", null, "منبع"), h("dd", null, SOURCE[a.source] || a.source),
          h("dt", null, "شمارهٔ تماس"), h("dd", null, h("span", { class: "num" }, a.phone)),
          h("dt", null, "ایمیل"), h("dd", null, a.email || "—"),
          h("dt", null, "نمونه‌کار"), h("dd", null, link(a.portfolio_url)),
          h("dt", null, "لینکدین"), h("dd", null, link(a.linkedin_url)),
          h("dt", null, "انگیزهٔ همکاری"), h("dd", null, a.motivation || "—"),
          h("dt", null, "تاریخ ثبت"), h("dd", null, date(a.created_at)))),
      h("section", { class: "card", "aria-labelledby": "ev-h" },
        h("h2", { id: "ev-h" }, "تاریخچهٔ پرونده"),
        h("ol", { class: "timeline" }, a.events.slice().reverse().map((e) => h("li", null,
          h("strong", null, e.from_step ? `${e.from_step_name} ← ${e.to_step_name}` : "ثبت پرونده در " + e.to_step_name),
          h("div", { class: "meta" }, e.from_step ? e.branch : null, e.from_step ? " · " : null, e.actor || "سامانه", " · ", date(e.at)),
          e.reason ? h("div", null, "دلیل: ", e.reason) : null))))));
  }

  // ---------- router ----------
  // replaceState changes the URL without firing hashchange (avoids double renders / lost form state)
  const redirect = (hash) => history.replaceState(null, "", hash);
  const routes = [
    [/^#?\/?$/, viewHome], [/^#\/applications$/, viewList], [/^#\/funnel$/, viewFunnel],
    [/^#\/applications\/([0-9a-f-]{36})$/i, viewDetail],
  ];

  async function route() {
    const ticket = ++state.token;
    const hash = location.hash || "#/";
    try {
      if (!state.me) await loadMe();
      if (!state.me) { if (hash !== "#/login") redirect("#/login"); return viewLogin(); }
      if (hash === "#/login") { redirect("#/"); return route(); }
      for (const [re, fn] of routes) {
        const m = hash.match(re);
        if (m) { if (ticket === state.token) await fn(...m.slice(1)); return; }
      }
      mount(layout("", h("h1", null, "صفحه پیدا نشد"), h("p", null, h("a", { href: "#/" }, "بازگشت به میز کار"))));
    } catch (e) {
      if (ticket !== state.token) return;
      if (e.status === 401 || (e.status === 403 && !state.me)) { state.me = null; return route(); }
      const msg = e.status === 404 ? "پرونده‌ای با این مشخصات پیدا نشد." : e.status === 403 ? "دسترسی شما به این بخش مجاز نیست." : "خطا در دریافت اطلاعات؛ دوباره تلاش کنید.";
      const box = h("div", { class: "notice", role: "alert" }, msg, " ", h("a", { href: "#/" }, "بازگشت به میز کار"));
      state.me ? mount(layout("", box)) : $("#app").replaceChildren(box);
    }
  }

  window.addEventListener("hashchange", route);
  route();
})();
