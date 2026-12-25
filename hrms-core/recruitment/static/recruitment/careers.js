(() => {
  "use strict";
  const API = "/api/v1";
  const MAX_BYTES = 5 * 1024 * 1024;
  const PHONE = /^[0-9۰-۹+\-\s()]{7,20}$/; // same rule as the server serializer
  const LBL = {
    applicant_name: "نام و نام خانوادگی", phone: "شمارهٔ تماس", email: "ایمیل",
    portfolio_url: "نشانی نمونه‌کار", linkedin_url: "نشانی لینکدین", motivation: "انگیزهٔ همکاری",
    resume: "فایل رزومه", non_field_errors: "",
  };
  const SERVER_MSG = {
    "file too large": "حجم فایل بیش از ۵ مگابایت است.",
    "only PDF is accepted": "فقط فایل PDF پذیرفته می‌شود.",
    "file is not a valid PDF": "فایل ارسالی یک PDF معتبر نیست.",
    "Enter a valid email address.": "نشانی ایمیل معتبر نیست.",
    "Enter a valid URL.": "نشانی واردشده معتبر نیست.",
  };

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

  function mount(node) {
    $("#app").replaceChildren(node);
    $("#app").removeAttribute("aria-busy");
    const m = $("#main");
    if (m) m.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }

  function toast(msg) {
    $("#live").textContent = msg;
    const t = h("div", { class: "toast", role: "presentation" }, msg);
    document.body.append(t);
    setTimeout(() => t.remove(), 4000);
  }

  async function getJobs() {
    const res = await fetch(API + "/portal/jobs/", { headers: { Accept: "application/json" } });
    if (!res.ok) throw new Error("http " + res.status);
    return res.json();
  }

  async function isPdf(file) {
    const head = new Uint8Array(await file.slice(0, 5).arrayBuffer());
    return String.fromCharCode(...head) === "%PDF-";
  }

  const fieldErr = (el, msg) => { el.textContent = msg; el.hidden = !msg; };

  // ---------- apply dialog ----------
  function applyDialog(job, onDone) {
    const errBox = h("div", { class: "notice", role: "alert", hidden: true });
    const errs = {};
    const field = (id, label, input, required) => {
      errs[id] = h("p", { class: "field-err", hidden: true });
      return h("div", { class: "field" },
        h("label", { for: "a-" + id }, label, required ? " *" : ""), input, errs[id]);
    };
    const name = h("input", { id: "a-applicant_name", maxlength: "200", required: true, autocomplete: "name" });
    const phone = h("input", { id: "a-phone", type: "tel", maxlength: "20", required: true, autocomplete: "tel", inputmode: "tel", dir: "ltr" });
    const email = h("input", { id: "a-email", type: "email", autocomplete: "email", dir: "ltr" });
    const portfolio = h("input", { id: "a-portfolio_url", type: "url", dir: "ltr", placeholder: "https://" });
    const linkedin = h("input", { id: "a-linkedin_url", type: "url", dir: "ltr", placeholder: "https://" });
    const motivation = h("textarea", { id: "a-motivation", maxlength: "2000" });
    const resume = h("input", { id: "a-resume", type: "file", accept: ".pdf,application/pdf", required: true });
    const hp = h("input", { id: "a-hp", name: "website", type: "text", tabindex: "-1", autocomplete: "off" });
    const submit = h("button", { class: "btn btn-primary", type: "submit" }, "ثبت درخواست");

    const form = h("form", { onsubmit: async (e) => {
      e.preventDefault();
      Object.values(errs).forEach((el) => fieldErr(el, ""));
      errBox.replaceChildren();
      errBox.hidden = true;
      const f = resume.files[0];
      let bad = false;
      if (!PHONE.test(phone.value.trim())) { fieldErr(errs.phone, "شمارهٔ تماس معتبر نیست."); bad = true; }
      if (!f) { fieldErr(errs.resume, "انتخاب فایل رزومه الزامی است."); bad = true; }
      else if (f.size > MAX_BYTES) { fieldErr(errs.resume, "حجم فایل بیش از ۵ مگابایت است."); bad = true; }
      else if (!/\.pdf$/i.test(f.name)) { fieldErr(errs.resume, "فقط فایل PDF پذیرفته می‌شود."); bad = true; }
      if (bad) return;
      submit.disabled = true;
      if (!(await isPdf(f))) {
        fieldErr(errs.resume, "فایل ارسالی یک PDF معتبر نیست.");
        submit.disabled = false;
        return;
      }
      const fd = new FormData();
      fd.append("applicant_name", name.value.trim());
      fd.append("phone", phone.value.trim());
      for (const [k, v] of [["email", email.value.trim()], ["portfolio_url", portfolio.value.trim()],
        ["linkedin_url", linkedin.value.trim()], ["motivation", motivation.value.trim()], ["website", hp.value]]) {
        if (v) fd.append(k, v);
      }
      fd.append("resume", f);
      try {
        const res = await fetch(`${API}/portal/jobs/${job.id}/apply/`, { method: "POST", body: fd });
        if (res.status === 201) {
          const d = await res.json().catch(() => ({}));
          dlg.close();
          onDone(d.case_number || null);
          return;
        }
        if (res.status === 400) {
          const d = await res.json().catch(() => ({}));
          for (const [k, msgs] of Object.entries(d)) {
            const msg = SERVER_MSG[msgs[0]] || msgs[0];
            if (errs[k]) fieldErr(errs[k], msg);
            else errBox.append(msg, h("br"));
          }
          errBox.hidden = errBox.childNodes.length === 0;
        } else if (res.status === 429) {
          errBox.textContent = "تعداد درخواست‌ها از این آدرس زیاد است؛ کمی بعد دوباره تلاش کنید.";
          errBox.hidden = false;
        } else if (res.status === 404) {
          dlg.close();
          toast("این فرصت دیگر فعال نیست؛ فهرست به‌روز شد.");
          viewJobs();
          return;
        } else {
          errBox.textContent = "خطا در ثبت درخواست؛ دوباره تلاش کنید.";
          errBox.hidden = false;
        }
      } catch (_) {
        errBox.textContent = "ارتباط با سرور برقرار نشد؛ اتصال خود را بررسی کنید.";
        errBox.hidden = false;
      }
      submit.disabled = false;
    } },
      h("h2", { id: "a-t" }, "درخواست همکاری برای «", job.title, "»"),
      h("p", { class: "dlg-hint" }, "رزومه به‌صورت PDF (حداکثر ۵ مگابایت). فیلدهای ستاره‌دار الزامی‌اند."),
      errBox,
      h("div", { class: "dlg-grid" },
        field("applicant_name", "نام و نام خانوادگی", name, true),
        field("phone", "شمارهٔ تماس", phone, true),
        field("email", "ایمیل", email, false),
        field("portfolio_url", "نمونه‌کار", portfolio, false),
        field("linkedin_url", "لینکدین", linkedin, false),
        h("div", { class: "field span-all" }, h("label", { for: "a-motivation" }, "انگیزهٔ همکاری"), motivation)),
      h("div", { class: "field span-all" },
        h("label", { for: "a-resume" }, "فایل رزومه (PDF) *"), resume, errs.resume),
      h("div", { class: "hp-wrap", "aria-hidden": "true" },
        h("label", { for: "a-hp" }, "Website"), hp),
      h("div", { class: "row" }, submit,
        h("button", { class: "btn", type: "button", onclick: () => dlg.close() }, "انصراف")));
    const dlg = h("dialog", { class: "wide", "aria-labelledby": "a-t" }, form);
    dlg.addEventListener("close", () => dlg.remove());
    document.body.append(dlg);
    dlg.showModal();
    name.focus();
  }

  // ---------- views ----------
  function viewSuccess(code) {
    mount(h("main", { id: "main", class: "portal", tabindex: "-1" },
      h("section", { class: "glass success" },
        h("h1", null, "درخواست شما ثبت شد"),
        h("p", null, "مدارک شما به کارشناس جذب رسید و مسیر بررسی آن آغاز شد."),
        code ? h("div", { class: "track" }, h("span", null, "کد پیگیری:"), h("strong", { class: "num" }, code)) : null,
        code ? h("p", { class: "hint" }, "این کد را نزد خود نگه دارید؛ پیگیری‌های بعدی را با همین کد انجام دهید.")
             : h("p", { class: "hint" }, "درخواست شما در صف بررسی قرار گرفت."),
        h("button", { class: "btn", type: "button", onclick: viewJobs }, "بازگشت به فرصت‌های شغلی"))));
  }

  async function viewJobs() {
    let jobs = null;
    try { jobs = await getJobs(); } catch (_) { jobs = null; }
    const body = jobs === null
      ? h("section", { class: "glass job" },
          h("p", { class: "empty" }, "خطا در دریافت فهرست فرصت‌ها؛ دوباره تلاش کنید."),
          h("button", { class: "btn", type: "button", onclick: viewJobs }, "تلاش دوباره"))
      : jobs.length
        ? h("div", { class: "jobs" }, jobs.map((j) => h("article", { class: "glass job" },
            h("h2", null, j.title),
            j.description ? h("p", null, j.description) : null,
            h("button", { class: "btn btn-primary", type: "button", onclick: () => applyDialog(j, viewSuccess) },
              "ارسال درخواست همکاری"))))
        : h("section", { class: "glass job" },
            h("p", { class: "empty" }, "فعلاً فرصت فعالی منتشر نشده است؛ بعداً دوباره سر بزنید."));
    mount(h("main", { id: "main", class: "portal", tabindex: "-1" },
      h("header", { class: "hero" },
        h("div", { class: "brand" }, "HRLIFEIRAN", h("small", null, "سامانهٔ جذب و گزینش")),
        h("h1", null, "فرصت‌های شغلی"),
        h("p", null, "رزومهٔ خود را برای یکی از فرصت‌های زیر بفرستید؛ پس از ثبت، یک کد پیگیری می‌گیرید و روند بررسی پرونده‌تان در سامانه دنبال می‌شود.")),
      body,
      h("footer", { class: "portal-foot" },
        h("a", { href: "/" }, "ورود همکاران"),
        h("span", null, "HRLIFEIRAN · درگاه فرصت‌های شغلی"))));
    const want = new URLSearchParams(location.search).get("job"); // deep link like /careers/{id} in the original system
    if (want) {
      const j = (jobs || []).find((x) => x.id === want);
      if (j) applyDialog(j, viewSuccess);
    }
  }

  viewJobs();
})();
