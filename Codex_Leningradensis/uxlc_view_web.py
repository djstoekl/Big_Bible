#!/usr/bin/env python3
"""
uxlc_view_web.py - turn a full viewer made by uxlc_view.py + uxlc_view_about.py into a web site
that loads quickly: a small index.html, one data file per book (loaded on demand) and reduced
page images. Adds a page menu, so that every page of the codex can be opened, also those without
Bible text (carpet pages, Masora lists, colophons).

Version 1.1 (2026-12-28)
  1.1  --photos 2-6: only these pages get a photograph; the others keep text and word positions (outlines)
  1.0  first version

Usage
  python uxlc_view_web.py leningrad_viewer_about.html IMAGES_DIR OUT_DIR [--width 1600] [--quality 68]
         [--photos 2-6]

Writes OUT_DIR/index.html, OUT_DIR/data/NN.json, OUT_DIR/pages/*.jpg. Existing page images are kept
(not written again); an existing index.html is refused unless --force is given.
The site must be served over http(s): browsers do not load the data files from file://.
"""
import argparse, json, re, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageOps

PAGE_MENU = ('<label>Page <select id="page"></select></label>\n'
             '  <button id="pprev" title="previous page">&#9664;</button><button id="pnext" title="next page">&#9654;</button>\n'
             '  <span id="stats"></span>')

NAV_JS = r"""
const bookSel = $("#book"), chapSel = $("#chap"), pageSel = $("#page");
D.regions = []; D.lines = []; D.words = [];
D.pages.forEach((p, i) => { if (p.w) dims[i] = [p.w, p.h]; });
D.books.forEach((b, i) => bookSel.add(new Option(b, i)));
D.pages.forEach((p, i) => pageSel.add(new Option(p.n + (p.at ? " · " + D.books[p.at[0]] + " " + p.at[1] : " · no Bible text"), i)));
const cache = {};
let ticket = 0;
function loadBook(b) {
  return cache[b] ??= fetch("data/" + String(b + 1).padStart(2, "0") + ".json").then(r => {
    if (!r.ok) throw new Error("HTTP " + r.status); return r.json();
  }).catch(e => { delete cache[b]; throw e; });
}
function unpin() { pinned = false; $("#pin")?.remove(); }
async function go(b, c, page) {
  const t = ++ticket; unpin();
  bookSel.value = b; chapSel.innerHTML = "";
  D.chapters[b].forEach(x => chapSel.add(new Option(x, x)));
  if (c && D.chapters[b].includes(c)) chapSel.value = c;
  const ch = chapSel.value;
  if (!cache[b]) $("#text").innerHTML = '<div id="empty">Loading ' + D.books[b] + " …</div>";
  let data;
  try { data = await loadBook(b); }
  catch (e) { if (t === ticket) $("#text").innerHTML = '<div id="empty">Could not load ' + D.books[b] + " (" + e.message + ").</div>"; return; }
  if (t !== ticket) return;                       // another choice was made meanwhile
  Object.assign(D, data); render(b, ch);
  const first = D.words.find(w => w.c === ch && w.l >= 0);
  const p = page ?? (first ? D.regions[D.lines[first.l].r].p : null);
  if (p === null) return;
  pageSel.value = p; show("page", p, caption("page", p));
  const mark = page == null ? null : [...document.querySelectorAll(".pm")].find(e => +e.dataset.p === p);
  if (mark) { mark.classList.add("on"); scrollTo(0, mark.getBoundingClientRect().top + scrollY - document.querySelector("header").offsetHeight - 8); }
  else scrollTo(0, 0);
}
function goPage(p) {
  const at = D.pages[p].at;
  if (at) return go(at[0], at[1], p);
  ticket++; unpin(); D.regions = []; D.lines = []; D.words = [];
  pageSel.value = p; bookSel.selectedIndex = -1; chapSel.innerHTML = "";
  $("#text").innerHTML = '<div id="empty">No Bible text was located on this page.</div>';
  $("#stats").textContent = ""; show("page", p, caption("page", p));
  location.hash = "page/" + D.pages[p].n; scrollTo(0, 0);
}
bookSel.onchange = () => go(+bookSel.value);
chapSel.onchange = () => go(+bookSel.value, chapSel.value);
pageSel.onchange = () => goPage(+pageSel.value);
const ALL = D.books.flatMap((_, b) => D.chapters[b].map(c => [b, c]));
function step(d) {
  const at = bookSel.selectedIndex < 0 ? null : [+bookSel.value, chapSel.value];
  const k = at ? ALL.findIndex(x => x[0] === at[0] && x[1] === at[1]) + d : 0;
  if (k >= 0 && k < ALL.length) go(...ALL[k]);
}
function pstep(d) { const p = +pageSel.value + d; if (p >= 0 && p < D.pages.length) goPage(p); }
$("#prev").onclick = () => step(-1); $("#next").onclick = () => step(1);
$("#pprev").onclick = () => pstep(-1); $("#pnext").onclick = () => pstep(1);

const h = decodeURIComponent(location.hash.slice(1)).split("/");
const hp = h[0] === "page" ? D.pages.findIndex(p => p.n === +h[1]) : -1;
if (hp >= 0) goPage(hp);
else if (h.length === 2 && D.books.includes(h[0])) go(D.books.indexOf(h[0]), h[1]);
else go(0);
</script>"""


PHOTO_NOTE = "Genesis 1\u20134"


def photo_patch(s, note=PHOTO_NOTE):
    """viewer HTML in which pages without a photograph (src null) show the outlines on an empty page"""
    s = once(s, '$("#caption").innerHTML = captionHTML +', '$("#caption").innerHTML = captionHTML + (D.pages[page].src ? "" : '
             f"' <span class=\"k\">· photograph not online (only {note}); outlines show the position on the page</span>') +")
    s = once(s, 'svg.appendChild(el("image", { href: D.pages[page].src, x: 0, y: 0, width: d[0], height: d[1] }));',
             'svg.appendChild(D.pages[page].src ? el("image", { href: D.pages[page].src, x: 0, y: 0, width: d[0], height: d[1] })\n'
             '    : el("rect", { x: 0, y: 0, width: d[0], height: d[1], fill: "#f3ecdc", stroke: "#b9ab8b", "stroke-width": 2, "vector-effect": "non-scaling-stroke" }));')
    s = once(s, "For this viewer they are shown at reduced resolution.</p>",
             "For this viewer they are shown at reduced resolution.\n"
             f"<b>At present only the pages with {note} are shown as photographs</b>, pending the photographers' permission. For all other pages the\n"
             "viewer gives the text and draws the outlines of regions, lines and words on an empty page.</p>")
    return s


def once(s, old, new):
    if s.count(old) != 1:
        sys.exit(f"anchor not unique/found: {old[:70]!r}")
    return s.replace(old, new)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("viewer", type=Path); ap.add_argument("images", type=Path); ap.add_argument("out", type=Path)
    ap.add_argument("--width", type=int, default=1600); ap.add_argument("--quality", type=int, default=68)
    ap.add_argument("--force", action="store_true", help="replace an existing index.html and data files")
    ap.add_argument("--photos", help="page numbers whose photographs are published, e.g. 2-6 (default: all)")
    a = ap.parse_args()
    online = None
    if a.photos:
        lo, _, hi = a.photos.partition("-"); online = range(int(lo), int(hi or lo) + 1)
    num = lambda f: int(re.search(r"(\d+)$", f.stem).group(1))
    has = lambda f: online is None or num(f) in online
    if (a.out / "index.html").exists() and not a.force:
        sys.exit(f"{a.out / 'index.html'} exists (use --force)")
    s = a.viewer.read_text(encoding="utf-8")
    i = s.index("const D = ") + 10; j = s.index("\nconst INIT")
    D = json.loads(s[i:j].rstrip().rstrip(";"))
    files = sorted(a.images.glob("*.jpg"))
    (a.out / "data").mkdir(parents=True, exist_ok=True); (a.out / "pages").mkdir(exist_ok=True)

    def reduce(f):
        with Image.open(f) as im:
            if im.getexif().get(274, 1) != 1:
                sys.exit(f"{f}: EXIF rotation - coordinates would not fit")
            w, h = im.size
            t = a.out / "pages" / f.name
            if has(f) and not t.exists():
                im = im.convert("RGB")
                if w > a.width:
                    im = im.resize((a.width, round(h * a.width / w)), Image.LANCZOS)
                im.save(t, "JPEG", quality=a.quality, optimize=True, progressive=True)
            return w, h
    with ThreadPoolExecutor(3) as ex:
        sizes = list(ex.map(reduce, files))

    new = {f.name: k for k, f in enumerate(files)}
    mp = [new[p["image"]] for p in D["pages"]]          # old page index -> new one
    pages = [{"n": num(f), "name": f.stem, "image": f.name,
              "src": "pages/" + f.name if has(f) else None, "w": w, "h": h, "at": None} for f, (w, h) in zip(files, sizes)]
    chapters, byp_r, byr_l = [], {}, {}
    for k, r in enumerate(D["regions"]): byp_r.setdefault(r["p"], []).append(k)
    for k, l in enumerate(D["lines"]): byr_l.setdefault(l["r"], []).append(k)
    words = [[] for _ in D["books"]]
    for w in D["words"]: words[w["b"]].append(w)
    for b, ws in enumerate(words):
        chapters.append(list(dict.fromkeys(w["c"] for w in ws)))
        ps = sorted({D["regions"][D["lines"][w["l"]]["r"]]["p"] for w in ws if w["l"] >= 0})
        rs = [k for p in ps for k in byp_r[p]]; mr = {o: n for n, o in enumerate(rs)}
        ls = [k for r in rs for k in byr_l.get(r, [])]; ml = {o: n for n, o in enumerate(ls)}
        for w in ws:
            if w["l"] >= 0:
                p = pages[mp[D["regions"][D["lines"][w["l"]]["r"]]["p"]]]
                p["at"] = p["at"] or [b, w["c"]]
        out = {"regions": [dict(D["regions"][k], p=mp[D["regions"][k]["p"]]) for k in rs],
               "lines": [dict(D["lines"][k], r=mr[D["lines"][k]["r"]]) for k in ls],
               "words": [dict(w, l=ml[w["l"]] if w["l"] >= 0 else -1) for w in ws]}
        (a.out / "data" / f"{b + 1:02d}.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    head = {"books": D["books"], "chapters": chapters, "pages": pages}
    s = s[:i] + json.dumps(head, ensure_ascii=False, separators=(",", ":")) + ";" + s[j:]
    s = once(s, '<span id="stats"></span>', PAGE_MENU)
    s = once(s, 't.append(d); hook(d, "page", r.p);', 'd.dataset.p = r.p; t.append(d); hook(d, "page", r.p);')
    s = once(s, 'd.textContent = `Page ${D.pages[r.p].name}  ·  ${D.pages[r.p].image}`;', 'd.textContent = `Page ${D.pages[r.p].n}  ·  ${D.pages[r.p].image}`;')
    s = once(s, "or a page marker\nto see it on the manuscript image.",
             "or a page marker\nto see it on the manuscript image. The page menu opens any of the "
             f"{len(pages)} photographed pages, also those without Bible text.")
    s = once(s, "<h1>Codex Leningradensis</h1>", '<h1>Codex Leningradensis</h1>')
    if online is not None:
        s = photo_patch(s)
    k = s.index('const bookSel = $("#book")'); e = s.index("</script>", k) + 9
    s = s[:k] + NAV_JS.lstrip() + s[e:]
    (a.out / "index.html").write_text(s, encoding="utf-8", newline="\n")
    n = sum(1 for p in pages if not p["at"])
    mb = lambda g: round(sum(f.stat().st_size for f in g) / 1e6, 1)
    print(f"{len(pages)} pages ({n} without Bible text: {[p['n'] for p in pages if not p['at']]}), {len(D['books'])} books, "
          f"{sum(map(len, chapters))} chapters, {len(D['words'])} words\n"
          f"index {mb([a.out / 'index.html'])} MB, data {mb((a.out / 'data').iterdir())} MB "
          f"(largest {max(f.stat().st_size for f in (a.out / 'data').iterdir()) / 1e6:.1f}), pages {mb((a.out / 'pages').iterdir())} MB")


if __name__ == "__main__":
    main()
