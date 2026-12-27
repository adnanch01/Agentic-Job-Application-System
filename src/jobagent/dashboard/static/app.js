const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

/* theme */
$("#theme").addEventListener("click", () => {
  const root = document.documentElement;
  const now = root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  root.dataset.theme = now === "dark" ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch {}
});

/* toast: message, plus an optional {label, run} button or {label, href} link */
let toastTimer;
function toast(message, action) {
  const box = $("#toast"), btn = $("button", box), link = $("a", box);
  $("span", box).textContent = message;
  btn.hidden = !action?.run; link.hidden = !action?.href;
  if (action?.run) { btn.textContent = action.label; btn.onclick = () => { box.hidden = true; action.run(); }; }
  if (action?.href) { link.textContent = action.label; link.href = action.href; }
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 8000);
}

async function send(url, data) {
  let res;
  try {
    res = await fetch(url, { method: "POST", body: new URLSearchParams(data) });
  } catch {
    throw new Error("Can't reach the dashboard. Check that it's still running.");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(body.detail || "Something went wrong. Try again."), { status: res.status });
  return body;
}

/* jobs */
const split = $(".split");
if (split) {
  const list = $("#list"), detail = $("#detail"), empty = $("#empty");
  const mobile = matchMedia("(max-width: 900px)");
  let latest = 0;

  const showCounts = counts => { for (const el of $$("[data-count]")) el.textContent = counts[el.dataset.count]; };

  async function open(card, { push = true, reveal = true } = {}) {
    const ticket = ++latest;
    detail.setAttribute("aria-busy", "true");
    try {
      const res = await fetch(`/jobs/${card.dataset.job}`);
      if (!res.ok) throw new Error();
      const html = await res.text();
      if (ticket !== latest) return; // a newer click won
      detail.innerHTML = html;
      detail.scrollTop = 0;
      for (const c of $$(".card[aria-current]")) c.removeAttribute("aria-current");
      card.setAttribute("aria-current", "true");
      card.scrollIntoView({ block: "nearest" });
      if (reveal) document.body.classList.add("show-detail");
      if (push) history.pushState({}, "", card.href);
      if (reveal && mobile.matches) $("h2", detail).focus();
    } catch {
      if (ticket === latest) toast("Couldn't open that job. Check that the dashboard is still running.");
    } finally {
      if (ticket === latest) detail.removeAttribute("aria-busy");
    }
  }

  async function setStatus(id, status, previous) {
    const { counts } = await send(`/jobs/${id}/status`, { status });
    showCounts(counts);
    const card = $(`[data-job="${id}"]`);
    if (status !== split.dataset.tab && card) {
      const row = card.closest("li");
      const next = (row.nextElementSibling || row.previousElementSibling)?.firstElementChild;
      row.remove();
      if (next) await open(next, { push: false, reveal: !mobile.matches });
      else { list.hidden = detail.hidden = true; empty.hidden = false; }
      document.body.classList.toggle("show-detail", !mobile.matches && !!next);
    }
    const said = { shortlisted: "Saved", applied: "Marked as applied", skipped: "Skipped", new: "Moved to New", filled: "Moved to Filled" }[status];
    toast(said, { label: "Undo", run: async () => {
      try { await send(`/jobs/${id}/status`, { status: previous }); location.reload(); } catch (e) { toast(e.message); }
    } });
  }

  list.addEventListener("click", e => {
    const card = e.target.closest(".card");
    if (!card || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
    e.preventDefault();
    open(card);
  });

  detail.addEventListener("click", async e => {
    const btn = e.target.closest("button");
    if (!btn) return;
    if ("back" in btn.dataset) {
      document.body.classList.remove("show-detail");
      $(".card[aria-current]")?.focus();
      return;
    }
    const { id, status } = $("article", detail).dataset;
    btn.disabled = true;
    try {
      if (btn.dataset.set) await setStatus(id, btn.dataset.set, status);
      else if ("fill" in btn.dataset) {
        const r = await send(`/jobs/${id}/fill`, {});
        showCounts(r.counts);
        toast(r.started ? "Opening the application in Chrome. The job moved to Saved." : "Auto-fill is already running for this job.");
      }
    } catch (err) {
      toast(err.message, err.status === 409 ? { label: "Open profile", href: "/profile" } : undefined);
    } finally { btn.disabled = false; }
  });

  addEventListener("popstate", () => location.reload());
  for (const s of $$("[data-submit]")) s.addEventListener("change", () => s.form.requestSubmit());

  /* discovery runs for minutes in the background, so check on it now and then */
  const find = $("#discover");
  const watch = () => setTimeout(async () => {
    try {
      const s = await (await fetch("/discover")).json();
      if (s.running) return watch();
      find.disabled = false; find.textContent = "Find new jobs";
      if (s.failed) toast("The search stopped early. Details are in data/logs/discover.log.");
      else toast(`Search finished. ${s.new} new ${s.new === 1 ? "job" : "jobs"}.`, { label: "Show", href: "/" });
    } catch { watch(); }
  }, 5000);
  find.addEventListener("click", async () => {
    find.disabled = true;
    try {
      await send("/discover", {});
      find.textContent = "Searching…";
      toast("Searching every source. This takes a few minutes.");
      watch();
    } catch (e) { find.disabled = false; toast(e.message); }
  });
  if ("running" in find.dataset) watch();
}

/* profile */
const form = $("#profile-form");
if (form) {
  let dirty = !!$(".banner.bad");
  const mark = () => { dirty = true; $("#dirty").textContent = "Unsaved changes"; $(".banner.good")?.remove(); };
  if (dirty) { mark(); $("[aria-invalid]")?.focus(); }
  if (location.search) history.replaceState({}, "", location.pathname); // "saved" shouldn't survive a refresh
  form.addEventListener("input", mark);
  form.addEventListener("submit", () => { dirty = false; });
  addEventListener("beforeunload", e => { if (dirty) e.preventDefault(); });
  form.addEventListener("click", e => {
    const btn = e.target.closest("button");
    if (!btn) return;
    if ("add" in btn.dataset) {
      const section = btn.closest("section"), entries = $("[data-entries]", section);
      entries.append($("template", section).content.cloneNode(true));
      $("input", entries.lastElementChild).focus();
    } else if ("remove" in btn.dataset) {
      const add = $("[data-add]", btn.closest("section"));
      btn.closest(".entry").remove();
      mark();
      add.focus();
    }
  });
}
