"""Site taraması: python tests/tara.py http://127.0.0.1:8765  (playwright gerekir)."""
import sys, pathlib
from urllib.parse import urljoin, urlparse
from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip("/")
AXE = sys.argv[2] if len(sys.argv) > 2 else ""
bulgu, gorulen, sira = [], set(), ["/", "/terms", "/privacy", "/kvkk", "/hizmetler", "/iletisim"]
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1366, "height": 860}, reduced_motion="reduce")
    yer = [""]
    pg.on("pageerror", lambda e: bulgu.append(f"JS hatası {yer[0]}: {e}"))
    pg.on("response", lambda r: r.status >= 400 and bulgu.append(f"{r.status} {r.url} ({yer[0]})"))
    while sira:
        u = sira.pop(0)
        if u in gorulen or u.startswith("/admin"):
            continue
        gorulen.add(u); yer[0] = u
        pg.goto(BASE + u, wait_until="networkidle")
        for h in pg.eval_on_selector_all("a[href]", "a=>a.map(x=>x.getAttribute('href'))"):
            x = urlparse(urljoin(BASE + u, h))
            if x.scheme in ("http", "https") and x.netloc == urlparse(BASE).netloc:
                sira.append(x.path)
        n = pg.evaluate("document.querySelectorAll('h1').length")
        if n != 1: bulgu.append(f"h1 sayısı {n}: {u}")
        if pg.evaluate("document.querySelectorAll('img:not([alt])').length"): bulgu.append(f"alt yok: {u}")
    for w in (360, 768, 1366):
        pg.set_viewport_size({"width": w, "height": 800})
        for u in sorted(gorulen):
            if u.endswith((".xml", ".txt")): continue
            yer[0] = u; pg.goto(BASE + u)
            if pg.evaluate("document.documentElement.scrollWidth>innerWidth"): bulgu.append(f"yatay taşma {w}px: {u}")
    pg.goto(BASE + "/")
    pg.fill("#teklif input[name=name]", "Deneme Kişi"); pg.fill("#teklif input[name=phone]", "05320000000")
    pg.select_option("#teklif select[name=service]", "Şap"); pg.fill("#teklif input[name=district]", "Gebze"); pg.click("#teklif button[type=submit]")
    pg.wait_for_load_state("networkidle")
    print("form:", "tamam" if pg.locator("#teklif .ok").count() else "BAŞARISIZ")
    if AXE:
        kod = pathlib.Path(AXE).read_text()
        for u in ["/", "/hizmetler", "/iletisim", "/hizmet/sap", "/living", "/terms"]:
            pg.goto(BASE + u); pg.evaluate(kod)
            for v in pg.evaluate("axe.run().then(r=>r.violations.map(v=>[v.id,v.impact,v.nodes.length,v.nodes[0].target.join(' ')]))"):
                bulgu.append(f"erişilebilirlik {u}: {v}")
    b.close()
print(len(gorulen), "sayfa tarandı;", len(bulgu), "bulgu")
print("\n".join(sorted(set(bulgu))[:60]))
