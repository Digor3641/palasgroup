/* Kaydırma ilerlemesini (--p, --q) CSS'e verir. Bağımlılık yok. */
(() => {
  const root = document.documentElement;
  const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
  const btn = document.getElementById("motion-toggle");
  const bar = document.getElementById("prog");
  const scenes = [...document.querySelectorAll("[data-scene]")];
  const clamp = (x) => (x < 0 ? 0 : x > 1 ? 1 : x);
  let saved = null;
  try { saved = localStorage.getItem("palas-motion"); } catch (e) {}
  let off = saved === "off" || (saved !== "on" && mq.matches);

  const parseSweeps = (str) => str.split(",").map((t) => t.split("-").map(Number));
  scenes.forEach((s) => {
    s._els = [...s.querySelectorAll("[data-s]")].map((el) => ({
      el, s: +el.dataset.s, e: +el.dataset.e, draw: el.classList.contains("draw")}));
    s._sweeps = [...s.querySelectorAll("[data-sweep]")].map((el) => ({el, seg: parseSweeps(el.dataset.sweep)}));
  });

  function clear() {
    scenes.forEach((s) => {
      s.style.removeProperty("--p");
      s._els.forEach((o) => { o.el.style.removeProperty("--q"); if (o.draw) o.el.style.strokeDashoffset = ""; });
      s._sweeps.forEach((o) => o.el.style.removeProperty("--q"));
    });
    if (bar) bar.style.transform = "";
  }

  let queued = false;
  function frame() {
    queued = false;
    if (off) return;
    const vh = window.innerHeight;
    for (const s of scenes) {
      const r = s.getBoundingClientRect();
      if (r.bottom < -vh * 0.5 || r.top > vh * 1.5) continue;
      const p = clamp(-r.top / Math.max(1, r.height - vh));
      s.style.setProperty("--p", p.toFixed(4));
      for (const o of s._els) {
        const q = clamp((p - o.s) / (o.e - o.s));
        o.el.style.setProperty("--q", q.toFixed(4));
        if (o.draw) o.el.style.strokeDashoffset = (1 - q).toFixed(4);
      }
      for (const o of s._sweeps) {
        let q = 0;
        for (const [a, b] of o.seg) if (p >= a) q = clamp((p - a) / (b - a));
        o.el.style.setProperty("--q", q.toFixed(4));
      }
    }
    if (bar) {
      const max = root.scrollHeight - vh;
      bar.style.transform = "scaleX(" + (max > 0 ? clamp(window.scrollY / max) : 0).toFixed(4) + ")";
    }
  }
  const queue = () => { if (!queued) { queued = true; requestAnimationFrame(frame); } };

  function apply() {
    root.classList.toggle("no-motion", off);
    if (btn) { btn.setAttribute("aria-pressed", String(off)); btn.textContent = off ? "Animasyonları aç" : "Animasyonları kapat"; }
    if (off) clear(); else queue();
  }
  if (btn) btn.addEventListener("click", () => {
    off = !off;
    try { localStorage.setItem("palas-motion", off ? "off" : "on"); } catch (e) {}
    apply();
  });
  mq.addEventListener && mq.addEventListener("change", (e) => {
    let s = null; try { s = localStorage.getItem("palas-motion"); } catch (x) {}
    if (!s) { off = e.matches; apply(); }
  });
  window.addEventListener("scroll", queue, {passive: true});
  window.addEventListener("resize", queue);
  window.addEventListener("pageshow", queue);
  apply();
  window.__palasStory = {frame, clamp}; // test için
})();
