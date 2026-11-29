// The layout Settings and the admin dashboard share: the settings in named groups, a menu of
// the groups beside them (chips across the top on phones) that follows as you scroll, and a
// search box that keeps to the rows that match.

import { esc } from "./util.js";

/** One group: a heading, an optional "This device" style note, and its rows. */
export function group(id, title, body, { scope = "", hidden = false } = {}) {
  return `
    <section class="set-group" id="set-${id}" data-group="${id}" data-title="${esc(title)}"${hidden ? ' hidden data-off="true"' : ""}>
      <header class="set-head"><h2 class="set-title">${esc(title)}</h2>${scope ? `<span class="set-scope">${esc(scope)}</span>` : ""}</header>
      ${body}
    </section>`;
}

/** The page: a title, the menu of `groups` ([id, label, hidden?]) and a box the groups go in. */
export function shell(title, groups, { cls = "" } = {}) {
  return `
    <div class="page set-page ${cls}">
      <header class="page-head"><h1 class="page-title">${esc(title)}</h1></header>
      <div class="set-layout">
        <nav class="set-nav" aria-label="${esc(title)}">
          <label class="set-search">
            <svg aria-hidden="true"><use href="#i-search"/></svg>
            <input type="search" placeholder="Search ${esc(title.toLowerCase())}" aria-label="Search ${esc(title.toLowerCase())}" autocomplete="off">
          </label>
          <div class="set-links">${groups.map(([id, label, hidden]) => `<button type="button" class="set-link" data-goto="${id}"${hidden ? " hidden" : ""}>${esc(label)}</button>`).join("")}</div>
        </nav>
        <div class="set-body settings"></div>
      </div>
    </div>`;
}

const fold = (s) => (s || "").toLocaleLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "");

/** Brings the menu and search to life on a page made with shell(). `scroller` is the element
 * that scrolls (the app's view). Returns { body, apply, stop }: apply() runs the search again
 * after the body is redrawn, stop() cleans up. */
export function wire(root, scroller) {
  const body = root.querySelector(".set-body");
  const nav = root.querySelector(".set-nav");
  const input = nav.querySelector(".set-search input");
  const links = () => [...nav.querySelectorAll("[data-goto]")];

  const mark = (id) => {
    for (const l of links()) {
      const on = l.dataset.goto === id;
      l.toggleAttribute("aria-current", on);
      // phones: keep the current chip in sight in the row of chips
      const row = l.parentElement;
      if (on && row.scrollWidth > row.clientWidth) {
        const left = l.offsetLeft - row.offsetLeft;
        if (left < row.scrollLeft || left + l.offsetWidth > row.scrollLeft + row.clientWidth) row.scrollTo({ left: Math.max(0, left - 16), behavior: "smooth" });
      }
    }
  };

  nav.addEventListener("click", (e) => {
    const l = e.target.closest("[data-goto]");
    if (!l) return;
    const g = body.querySelector(`#set-${l.dataset.goto}`);
    if (!g) return;
    const top = g.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop - stickyOffset();
    scroller.scrollTo({ top, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    mark(l.dataset.goto);
    pinned = performance.now();
  });

  // The menu marks the group at the top of the page as you scroll.
  const stickyOffset = () => (matchMedia("(max-width: 760px)").matches ? nav.offsetHeight + 8 : 16);
  let pinned = -Infinity, frame = 0;
  const spy = () => {
    frame = 0;
    if (performance.now() - pinned < 700) return; // just jumped there: keep the clicked one
    const line = scroller.getBoundingClientRect().top + stickyOffset() + Math.min(160, scroller.clientHeight / 3);
    const groups = [...body.querySelectorAll(".set-group:not([hidden])")];
    let current = groups[0];
    for (const g of groups) if (g.getBoundingClientRect().top <= line) current = g;
    // at the very bottom, the last group counts even if it's short
    if (scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 4) current = groups.at(-1);
    if (current) mark(current.dataset.group);
  };
  const onScroll = () => { if (!frame) frame = requestAnimationFrame(spy); };
  scroller.addEventListener("scroll", onScroll, { passive: true });

  // Search: a group whose name matches shows whole; otherwise only its rows that match.
  const apply = () => {
    const q = fold(input.value.trim());
    let any = false;
    for (const g of body.querySelectorAll(".set-group")) {
      if (g.dataset.off === "true") continue; // not on this device (the desktop app's group)
      const blocks = [...g.children].filter((c) => !c.classList.contains("set-head"));
      const whole = !q || fold(g.dataset.title).includes(q);
      let shown = 0;
      for (const b of blocks) {
        const on = whole || fold(b.textContent).includes(q);
        b.classList.toggle("set-filtered", !on);
        if (on && b.textContent.trim()) shown++;
      }
      const on = whole || shown > 0;
      g.hidden = !on;
      any ||= on;
      const link = nav.querySelector(`[data-goto="${g.dataset.group}"]`);
      if (link) link.hidden = !on;
    }
    let none = body.querySelector(".set-none");
    if (!none) {
      none = document.createElement("p");
      none.className = "set-none";
      body.append(none);
    }
    none.hidden = any;
    none.innerHTML = any ? "" : `Nothing here matches “${esc(input.value.trim())}”.`;
    if (!frame) frame = requestAnimationFrame(spy);
  };
  input.addEventListener("input", () => { apply(); scroller.scrollTo({ top: 0 }); });
  input.addEventListener("keydown", (e) => { if (e.key === "Escape" && input.value) { e.stopPropagation(); input.value = ""; apply(); } });

  /** Show or hide a group that only some devices have (and its menu link). */
  const toggleGroup = (id, on) => {
    const g = body.querySelector(`#set-${id}`);
    if (g) { g.dataset.off = String(!on); g.hidden = !on; }
    const l = nav.querySelector(`[data-goto="${id}"]`);
    if (l) l.hidden = !on;
    if (on) apply();
  };

  requestAnimationFrame(spy);
  const first = setTimeout(spy, 300); // once the page has drawn and settled
  return {
    body,
    apply,
    toggleGroup,
    stop: () => { clearTimeout(first); scroller.removeEventListener("scroll", onScroll); },
  };
}
