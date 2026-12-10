#!/usr/bin/env python3
"""
uxlc_view.py - HTML viewer for the word export of uxlc_align.py (OUT_words.tsv).

Version 1.0 (2026-11-11)
  1.0  first version

Shows the transcription of a chapter (choose book + chapter in the page), laid out by
manuscript line, with markers for new pages, regions (columns) and lines. Hovering
  a word          -> the word ROI on the image
  a line marker   -> the line (polygon + baseline)
  a region marker -> the region
  a page marker   -> the whole page with its regions
Click a word or marker to pin the view (click again / Esc to unpin).

Usage
  python uxlc_view.py WORDS_TSV IMAGES_DIR [-o viewer.html] [--book Genesis --chapter 1]
                      [--embed] [--all-chapters]

  WORDS_TSV       e.g. leningrad_aligned2_words.tsv
  IMAGES_DIR      folder with the page images named in the TSV's "image" column
                  (a file with the same name but another extension is also accepted)
  -o              output HTML (default viewer.html). Images are linked relative to it,
                  so keep the HTML and the image folder where they are - or use --embed
  --embed         put the images into the HTML (self-contained, but large)
  --book/--chapter  chapter shown when the page opens (default: the first one)
  --all-chapters  also list chapters with no word found in the manuscript
                  (only matters for a TSV made with --all-words)
"""
__version__ = "1.0"

import argparse
import base64
import csv
import json
import mimetypes
import os
import sys
from pathlib import Path

IMG_EXT = [".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".JPG", ".JPEG", ".PNG", ".TIF", ".TIFF"]


def flat(points):
    return [int(round(float(v))) for v in points.replace(",", " ").split()] if points else []


def find_image(images_dir, image, page):
    cands = [image] if image else []
    for stem in {Path(image).stem if image else None, Path(page).stem if page else None} - {None}:
        cands += [stem + e for e in IMG_EXT]
    for c in cands:
        p = images_dir / c
        if p.is_file():
            return p
    return None


def image_src(path, html_path, embed):
    if embed:
        mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
    try:
        return Path(os.path.relpath(path.resolve(), html_path.resolve().parent)).as_posix()
    except ValueError:  # other drive on Windows
        return path.resolve().as_uri()


def build_data(tsv, images_dir, html_path, embed, all_chapters):
    pages, regions, lines, books, words = [], [], [], [], []
    pidx, ridx, lidx, bidx = {}, {}, {}, {}
    missing = set()
    with open(tsv, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if not rows or "word_polygon" not in rows[0]:
        sys.exit(f"{tsv} doesn't look like a word export of uxlc_align.py")
    with_geom = {(r["book"], r["chapter"]) for r in rows if r.get("line_id")}
    for r in rows:
        if not all_chapters and (r["book"], r["chapter"]) not in with_geom:
            continue
        if r["book"] not in bidx:
            bidx[r["book"]] = len(books)
            books.append(r["book"])
        li = -1
        if r.get("line_id"):
            pk = r["page"]
            if pk not in pidx:
                img = find_image(images_dir, r.get("image", ""), pk)
                if img is None:
                    missing.add(r.get("image") or pk)
                pidx[pk] = len(pages)
                pages.append({"name": pk, "image": r.get("image", ""),
                              "src": image_src(img, html_path, embed) if img else ""})
            rk = (pk, r["region_id"])
            if rk not in ridx:
                ridx[rk] = len(regions)
                regions.append({"p": pidx[pk], "id": r["region_id"], "type": r["region_type"],
                                "order": int(r["region_order"] or 0), "poly": flat(r["region_polygon"])})
            lk = (pk, r["line_id"])
            if lk not in lidx:
                lidx[lk] = len(lines)
                lines.append({"r": ridx[rk], "id": r["line_id"], "order": int(r["line_order"] or 0),
                              "oir": int(r["line_order_in_region"] or 0), "type": r["line_type"],
                              "poly": flat(r["line_polygon"]), "base": flat(r["line_baseline"])})
            li = lidx[lk]
        words.append({"b": bidx[r["book"]], "c": r["chapter"], "v": r["verse"], "w": r["word"],
                      "t": r["transcription"], "h": r.get("htr", ""), "l": li, "poly": flat(r.get("word_polygon", ""))})
    if missing:
        print(f"WARNING: {len(missing)} image(s) not found in {images_dir}: {', '.join(sorted(missing)[:5])}"
              + (" ..." if len(missing) > 5 else ""), file=sys.stderr)
    return {"books": books, "pages": pages, "regions": regions, "lines": lines, "words": words}


HTML = r"""<!doctype html>
<html lang="he">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Manuscript viewer</title>
<style>
:root{--bg:#faf8f4;--panel:#fff;--ink:#222;--muted:#777;--line:#e4dfd6;--accent:#b4521e;
--word:#1d5fa8;--page:#5a3d8a;--region:#2c7a4b;--hl:#ffe9a8;--miss:#aaa}
@media (prefers-color-scheme:dark){:root{--bg:#1c1b19;--panel:#262522;--ink:#e8e4dc;--muted:#9a958c;
--line:#3a3833;--hl:#5a4a1a;--word:#7fb2ee;--page:#b9a0e6;--region:#7fcf9f;--miss:#666}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.4 system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;display:flex;gap:10px;align-items:center;flex-wrap:wrap;
padding:10px 16px;background:var(--panel);border-bottom:1px solid var(--line)}
header h1{font-size:16px;margin:0 12px 0 0}
select,button{font:inherit;padding:4px 8px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink)}
button{cursor:pointer}
#stats{color:var(--muted);margin-inline-start:auto;font-size:12px}
main{display:grid;grid-template-columns:minmax(320px,44%) 1fr;gap:16px;padding:16px;align-items:start}
#viewer{position:sticky;top:64px;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px}
#svgwrap{width:100%;height:calc(100vh - 170px);min-height:240px;display:flex;align-items:center;justify-content:center;
background:repeating-conic-gradient(var(--line) 0 25%,transparent 0 50%) 0 0/16px 16px;border-radius:6px;overflow:hidden}
#svg{width:100%;height:100%}
#caption{margin-top:8px;font-size:13px;min-height:2.6em}
#caption .heb{font-family:"SBL Hebrew","Ezra SIL","Taamey Frank CLM","Times New Roman",serif;font-size:18px}
#caption .k{color:var(--muted)}
#pin{font-size:12px;color:var(--accent);margin-inline-start:6px}
#text{direction:rtl;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:8px 16px 24px}
.pm,.rm{direction:ltr;text-align:left;cursor:pointer;user-select:none;border-radius:6px;padding:4px 10px;margin:14px 0 6px;font-size:12px;font-weight:600}
.pm{background:color-mix(in srgb,var(--page) 14%,transparent);color:var(--page);border-left:4px solid var(--page);font-size:13px}
.rm{background:color-mix(in srgb,var(--region) 12%,transparent);color:var(--region);border-left:4px solid var(--region);margin-left:14px}
.row{display:flex;align-items:baseline;gap:10px;padding:2px 0;border-bottom:1px dashed color-mix(in srgb,var(--line) 60%,transparent)}
.lm{flex:0 0 auto;direction:ltr;min-width:2.6em;text-align:center;cursor:pointer;user-select:none;color:var(--accent);
font-size:11px;font-weight:600;border:1px solid color-mix(in srgb,var(--accent) 40%,transparent);border-radius:10px;padding:0 6px}
.lm.none{visibility:hidden}
.ws{font-family:"SBL Hebrew","Ezra SIL","Taamey Frank CLM","Times New Roman",serif;font-size:24px;line-height:1.7}
.w{cursor:pointer;border-radius:4px;padding:0 1px}
.w.miss{color:var(--miss);cursor:default}
.w.split{text-decoration:underline dotted var(--muted)}
.v{font-family:system-ui,sans-serif;font-size:11px;color:var(--muted);vertical-align:super;margin:0 2px}
.on{background:var(--hl)}
.pm.on,.rm.on,.lm.on{outline:2px solid var(--accent)}
#empty{color:var(--muted);padding:20px;direction:ltr}
@media (max-width:800px){main{grid-template-columns:1fr}#viewer{position:static}#svgwrap{height:45vh}}
</style>
</head>
<body>
<header>
  <h1>Manuscript viewer</h1>
  <label>Book <select id="book"></select></label>
  <label>Chapter <select id="chap"></select></label>
  <button id="prev" title="previous chapter">&#9664;</button><button id="next" title="next chapter">&#9654;</button>
  <span id="stats"></span>
</header>
<main>
  <section id="viewer">
    <div id="svgwrap"><svg id="svg" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid meet"></svg></div>
    <div id="caption">Hover a word, line marker, region marker or page marker.</div>
  </section>
  <section id="text"></section>
</main>
<script>
const D = /*DATA*/;
const INIT = /*INIT*/;
const $ = s => document.querySelector(s);
const NS = "http://www.w3.org/2000/svg";
const dims = {};            // page index -> [w, h]
let pinned = false, current = null;

function loadDims(p) {
  return new Promise(res => {
    if (dims[p]) return res(dims[p]);
    const src = D.pages[p].src;
    if (!src) return res(null);
    const im = new Image();
    im.onload = () => res(dims[p] = [im.naturalWidth, im.naturalHeight]);
    im.onerror = () => res(null);
    im.src = src;
  });
}
const pts = f => { const a = []; for (let i = 0; i + 1 < f.length; i += 2) a.push([f[i], f[i + 1]]); return a; };
function bbox(lists) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const f of lists) for (let i = 0; i + 1 < f.length; i += 2) {
    x0 = Math.min(x0, f[i]); x1 = Math.max(x1, f[i]); y0 = Math.min(y0, f[i + 1]); y1 = Math.max(y1, f[i + 1]);
  }
  return isFinite(x0) ? [x0, y0, x1 - x0, y1 - y0] : null;
}
function el(tag, attrs) { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; }

async function show(kind, idx, captionHTML) {
  if (pinned) return;
  current = [kind, idx];
  let page, shapes = [], box;
  if (kind === "page") {
    page = idx;
    D.regions.forEach((r, i) => { if (r.p === idx) shapes.push({ f: r.poly, c: "var(--region)", w: 2, dash: "6 4" }); });
  } else if (kind === "region") {
    const r = D.regions[idx]; page = r.p; shapes.push({ f: r.poly, c: "var(--region)", w: 3 });
  } else if (kind === "line") {
    const l = D.lines[idx]; page = D.regions[l.r].p;
    shapes.push({ f: l.poly, c: "var(--accent)", w: 2.5 }, { f: l.base, c: "#e0245e", w: 2, open: true });
  } else {
    const w = D.words[idx], l = D.lines[w.l]; page = D.regions[l.r].p;
    shapes.push({ f: l.poly, c: "var(--accent)", w: 1, dash: "4 4", faint: true }, { f: w.poly, c: "var(--word)", w: 3 });
  }
  $("#caption").innerHTML = captionHTML + (pinned ? '<span id="pin">pinned</span>' : "");
  const svg = $("#svg"); svg.innerHTML = "";
  const d = await loadDims(page);
  if (current[0] !== kind || current[1] !== idx) return;   // mouse moved on meanwhile
  if (!d) { svg.innerHTML = '<text x="10" y="30" fill="currentColor">image not found: ' + D.pages[page].image + "</text>"; svg.setAttribute("viewBox", "0 0 400 50"); return; }
  if (kind === "page") box = [0, 0, d[0], d[1]];
  else {
    const main = shapes[shapes.length - (kind === "line" ? 2 : 1)].f;
    box = bbox([main]) || [0, 0, d[0], d[1]];
    const padY = kind === "word" ? Math.max(box[3] * 0.8, 40) : Math.max(box[3] * 0.08, 30);
    const padX = kind === "word" ? Math.max(box[2] * 0.6, box[3] * 1.5, 60) : Math.max(box[2] * 0.04, 30);
    box = [box[0] - padX, box[1] - padY, box[2] + 2 * padX, box[3] + 2 * padY];
  }
  svg.setAttribute("viewBox", box.join(" "));
  svg.appendChild(el("image", { href: D.pages[page].src, x: 0, y: 0, width: d[0], height: d[1] }));
  for (const s of shapes) {
    if (!s.f || s.f.length < 4) continue;
    const a = { points: pts(s.f).map(p => p.join(",")).join(" "), fill: s.open || s.faint ? "none" : "rgba(255,200,0,.12)",
      stroke: s.c, "stroke-width": s.w, "vector-effect": "non-scaling-stroke" };
    if (s.dash) a["stroke-dasharray"] = s.dash;
    svg.appendChild(el(s.open ? "polyline" : "polygon", a));
  }
}

function caption(kind, i) {
  const esc = s => String(s).replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
  if (kind === "page") { const p = D.pages[i]; return `<b>Page</b> ${esc(p.name)} <span class="k">· image</span> ${esc(p.image)}`; }
  if (kind === "region") { const r = D.regions[i]; return `<b>Region ${r.order}</b> <span class="k">(right to left)</span> · ${esc(r.type)} <span class="k">· ${esc(r.id)} · ${esc(D.pages[r.p].name)}</span>`; }
  if (kind === "line") { const l = D.lines[i], r = D.regions[l.r]; return `<b>Line ${l.oir}</b> of region ${r.order} <span class="k">(line ${l.order} on page) · type</span> ${esc(l.type || "—")} <span class="k">· ${esc(l.id)}</span>`; }
  const w = D.words[i];
  const where = w.l >= 0 ? (() => { const l = D.lines[w.l], r = D.regions[l.r]; return ` <span class="k">· ${esc(D.pages[r.p].name)}, region ${r.order}, line ${l.oir}</span>`; })() : "";
  return `<span class="heb">${esc(w.t)}</span> <span class="k">· ${esc(D.books[w.b])} ${w.c}:${w.v}.${w.w} · HTR</span> <span class="heb">${esc(w.h || "—")}</span>${where}`;
}

function hook(node, kind, idx, group) {
  node.addEventListener("mouseenter", () => {
    if (pinned) return;
    document.querySelectorAll(".on").forEach(e => e.classList.remove("on"));
    (group || [node]).forEach(e => e.classList.add("on"));
    show(kind, idx, caption(kind, idx));
  });
  node.addEventListener("click", () => {
    if (pinned) { pinned = false; node.dispatchEvent(new Event("mouseenter")); return; }
    show(kind, idx, caption(kind, idx)).then(() => {}); pinned = true;
    $("#caption").insertAdjacentHTML("beforeend", '<span id="pin">pinned — click again or Esc</span>');
  });
}
document.addEventListener("keydown", e => { if (e.key === "Escape") { pinned = false; $("#pin")?.remove(); } });

function chapters(b) {
  const s = []; for (const w of D.words) if (w.b === b && !s.includes(w.c)) s.push(w.c);
  return s;
}
function render(b, c) {
  const t = $("#text"); t.innerHTML = "";
  const ws = []; D.words.forEach((w, i) => { if (w.b === b && w.c === c) ws.push(i); });
  let curP = null, curR = null, curL = null, row = null, span = null, lastV = null;
  const lineNodes = {}, seen = {};
  const newRow = (li) => {
    row = document.createElement("div"); row.className = "row";
    const m = document.createElement("span"); m.className = "lm" + (li < 0 ? " none" : "");
    m.textContent = li < 0 ? "" : D.lines[li].oir;
    span = document.createElement("span"); span.className = "ws";
    row.append(m, span); t.append(row);
    if (li >= 0) lineNodes[li] = [m];
  };
  let found = 0;
  for (const i of ws) {
    const w = D.words[i];
    if (w.l >= 0) {
      found++;
      const l = D.lines[w.l], r = D.regions[l.r];
      if (r.p !== curP) {
        const d = document.createElement("div"); d.className = "pm";
        d.textContent = `Page ${D.pages[r.p].name}  ·  ${D.pages[r.p].image}`;
        t.append(d); hook(d, "page", r.p); curP = r.p; curR = null;
      }
      if (l.r !== curR) {
        const d = document.createElement("div"); d.className = "rm";
        d.textContent = `Region ${r.order} · ${r.type}`;
        t.append(d); hook(d, "region", l.r); curR = l.r;
      }
      if (w.l !== curL) { newRow(w.l); curL = w.l; }
    } else if (!row) newRow(-1);
    if (w.v !== lastV) {
      const v = document.createElement("span"); v.className = "v"; v.textContent = w.v; span.append(v); lastV = w.v;
    }
    const key = w.b + "|" + w.c + "|" + w.v + "|" + w.w;
    const s = document.createElement("span");
    s.className = "w" + (w.l < 0 ? " miss" : "") + (seen[key] ? " split" : "");
    s.textContent = w.t; span.append(s, " ");
    if (seen[key]) { seen[key].classList.add("split"); }
    seen[key] = s;
    if (w.l >= 0) { hook(s, "word", i); lineNodes[w.l].push(s); }
    else s.title = "not found in the manuscript";
  }
  // a line marker shows the line and highlights all its words
  for (const li in lineNodes) hook(lineNodes[li][0], "line", +li, lineNodes[li]);
  if (!ws.length) t.innerHTML = '<div id="empty">No words for this chapter.</div>';
  $("#stats").textContent = `${ws.length} words · ${found} located in the manuscript`;
  location.hash = encodeURIComponent(D.books[b]) + "/" + c;
}

const bookSel = $("#book"), chapSel = $("#chap");
D.books.forEach((b, i) => bookSel.add(new Option(b, i)));
function fillChaps(b, sel) {
  chapSel.innerHTML = ""; chapters(b).forEach(c => chapSel.add(new Option(c, c)));
  if (sel && chapters(b).includes(sel)) chapSel.value = sel;
}
function go(b, c) { bookSel.value = b; fillChaps(b, c); render(b, chapSel.value); }
bookSel.onchange = () => go(+bookSel.value);
chapSel.onchange = () => render(+bookSel.value, chapSel.value);
function step(d) {
  const all = []; D.books.forEach((_, b) => chapters(b).forEach(c => all.push([b, c])));
  const k = all.findIndex(x => x[0] === +bookSel.value && x[1] === chapSel.value) + d;
  if (k >= 0 && k < all.length) go(...all[k]);
}
$("#prev").onclick = () => step(-1); $("#next").onclick = () => step(1);

let start = [0, null];
const h = decodeURIComponent(location.hash.slice(1)).split("/");
if (h.length === 2 && D.books.includes(h[0])) start = [D.books.indexOf(h[0]), h[1]];
else if (INIT.book && D.books.includes(INIT.book)) start = [D.books.indexOf(INIT.book), INIT.chapter];
if (D.books.length) go(start[0], start[1]);
else $("#text").innerHTML = '<div id="empty">No data.</div>';
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("words_tsv")
    ap.add_argument("images_dir", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=Path("viewer.html"))
    ap.add_argument("--book")
    ap.add_argument("--chapter")
    ap.add_argument("--embed", action="store_true")
    ap.add_argument("--all-chapters", action="store_true")
    args = ap.parse_args()
    print(f"uxlc_view.py {__version__}", file=sys.stderr)
    if not args.images_dir.is_dir():
        sys.exit(f"Image folder not found: {args.images_dir}")

    data = build_data(args.words_tsv, args.images_dir, args.out, args.embed, args.all_chapters)
    html = HTML.replace("/*DATA*/", json.dumps(data, ensure_ascii=False, separators=(",", ":"))) \
               .replace("/*INIT*/", json.dumps({"book": args.book, "chapter": args.chapter}, ensure_ascii=False))
    args.out.write_text(html, encoding="utf-8")
    n_ch = len({(w["b"], w["c"]) for w in data["words"]})
    print(f"{len(data['words'])} words, {n_ch} chapters, {len(data['pages'])} pages -> {args.out}")


if __name__ == "__main__":
    main()
