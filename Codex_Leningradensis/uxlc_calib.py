#!/usr/bin/env python3
"""
uxlc_calib.py - make an HTML page to correct word borders by hand (drag left/right edges) on a few
manuscript pages, showing kraken's character activations, so a border formula can be fitted.

Version 1.2 (2026-12-10)
  1.2  alternating box colours; enlarged word cut-out above the hovered box; --store-as
  1.1  saved work is kept per output file (a new calibration page starts empty)
  1.0  first version

Usage
  python uxlc_calib.py WORDS_TSV HTR_ALTO.zip PAGE [PAGE ...] -o calib.html [--orig ORIG_WORDS_TSV]
  e.g. python uxlc_calib.py leningrad_aligned_words_ink.tsv export_doc138_..._20261110214609.zip \
         Codex_Leningrad_p0085.xml Codex_Leningrad_p0370.xml -o leningrad_word_calibration.html \
         --orig leningrad_aligned_words.tsv
The page images are linked as ../jpgs_small/IMAGE (keep the HTML in the xmls folder).
In the page: drag the edges of a word box; double-click a box = "both edges correct as shown";
the corrections are saved in the browser and downloaded as JSON with the button.
"""
__version__ = "1.2"

import argparse, csv, json, re, sys, zipfile
from collections import defaultdict
from pathlib import Path
from PIL import Image

csv.field_size_limit(10 ** 9)
TL = re.compile(r'<TextLine\b([^>]*)>(.*?)</TextLine>', re.S)
IT = re.compile(r'<(Glyph|SP)\b([^>]*)>')
A = lambda s, k: re.search(rf'\b{k}="([^"]*)"', s)


def alto_lines(s):
    out = {}
    for m in TL.finditer(s):
        attrs, body = m.group(1), m.group(2)
        lid = A(attrs, "ID").group(1)
        bl = A(attrs, "BASELINE")
        g, sp = [], []
        for k, at in IT.findall(body):
            h, v, w, ht = (float(A(at, x).group(1)) for x in ("HPOS", "VPOS", "WIDTH", "HEIGHT"))
            if k == "Glyph":
                c = A(at, "CONTENT")
                g.append({"x": round(h), "w": round(w), "y0": round(v), "y1": round(v + ht), "c": c.group(1) if c else ""})
            else:
                sp.append({"x": round(h), "w": round(w)})
        poly = re.search(r'<Polygon POINTS="([^"]+)"', body)
        pv = [float(x) for x in poly.group(1).replace(",", " ").split()] if poly else []
        out[lid] = {"glyphs": g, "sps": sp, "baseline": bl.group(1) if bl else "",
                    "poly": [round(x) for x in pv]}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("words"); ap.add_argument("alto_zip"); ap.add_argument("pages", nargs="+")
    ap.add_argument("-o", required=True); ap.add_argument("--orig")
    ap.add_argument("--store-as", help="browser storage name (default: the output file name); give the name of an "
                    "earlier calibration page made from the same words TSV to carry its saved corrections over")
    a = ap.parse_args()
    if Path(a.o).exists():
        sys.exit(f"{a.o} exists - choose a new name (earlier outputs are kept)")
    want = set(a.pages)

    def load(path):
        rows = defaultdict(list)
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r["page"] in want and r["word_hpos"]:
                    rows[r["page"]].append(r)
        return rows
    rows = load(a.words)
    orig = load(a.orig) if a.orig else {}
    z = zipfile.ZipFile(a.alto_zip)
    pages = []
    for p in a.pages:
        al = alto_lines(z.read(p).decode("utf-8"))
        okey = {}
        for r in orig.get(p, []):
            okey[(r["line_id"], r["book"], r["chapter"], r["verse"], r["word"])] = (int(r["word_hpos"]), int(r["word_hpos"]) + int(r["word_width"]))
        lines = {}
        for r in rows[p]:
            lid = r["line_id"]
            if lid not in lines:
                L = al.get(lid, {"glyphs": [], "sps": [], "baseline": "", "poly": []})
                lines[lid] = {"id": lid, "order": int(r["line_order"]), "region": int(r["region_order"]),
                              "oir": int(r["line_order_in_region"]), "words": [], **L}
            x0, w = int(r["word_hpos"]), int(r["word_width"])
            y0, h = int(r["word_vpos"]), int(r["word_height"])
            o = okey.get((lid, r["book"], r["chapter"], r["verse"], r["word"]))
            lines[lid]["words"].append({
                "ref": f'{r["book"]} {r["chapter"]}:{r["verse"]}.{r["word"]}', "t": r["transcription"], "htr": r["htr"],
                "L0": x0, "R0": x0 + w, "y0": y0, "y1": y0 + h,
                "Lorig": o[0] if o else None, "Rorig": o[1] if o else None})
        ls = sorted(lines.values(), key=lambda l: (l["region"], l["oir"]))
        iw, ih = Image.open(Path(a.o).resolve().parent.parent / "jpgs_small" / rows[p][0]["image"]).size
        pages.append({"page": p, "image": "../jpgs_small/" + rows[p][0]["image"], "w": iw, "h": ih, "lines": ls})
        print(f"{p}: {len(ls)} lines, {sum(len(l['words']) for l in ls)} words")
    html = TEMPLATE.replace("__DATA__", json.dumps({"version": __version__, "words_tsv": a.words, "out": Path(a.o).name, "store": a.store_as or Path(a.o).name, "pages": pages},
                                                    ensure_ascii=False, separators=(",", ":")))
    Path(a.o).write_text(html, encoding="utf-8")
    print(f"-> {a.o}")


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Codex Leningradensis - word border calibration</title>
<style>
:root{--bg:#f6f4ef;--panel:#fff;--ink:#222;--muted:#777;--line:#ddd6ca;--acc:#b4521e}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--panel);border-bottom:1px solid var(--line);padding:8px 16px;
display:flex;flex-wrap:wrap;gap:10px;align-items:center}
header h1{font-size:15px;margin:0 8px 0 0}
button,select{font:inherit;padding:4px 10px;border:1px solid var(--line);border-radius:6px;background:#fff;cursor:pointer}
button.primary{background:var(--acc);color:#fff;border-color:var(--acc)}
#count{color:var(--muted)}
#help{font-size:12.5px;color:var(--muted);padding:8px 16px 0;max-width:1100px}
#help b{color:var(--ink)}
.legend span{display:inline-block;width:14px;height:10px;vertical-align:middle;margin:0 4px 0 10px}
main{padding:8px 16px 60px}
h2{font-size:15px;margin:22px 0 6px;color:var(--acc)}
.ln{background:var(--panel);border:1px solid var(--line);border-radius:8px;margin:8px 0;padding:4px 6px;overflow-x:auto;direction:rtl}
.ln .lab{direction:ltr;font-size:11px;color:var(--muted)}
.ln svg{display:block;direction:ltr;touch-action:none;user-select:none;-webkit-user-select:none}
.box{fill:rgba(29,95,168,.06);stroke:#1d5fa8;stroke-width:1.5;cursor:pointer}
.box.alt{fill:rgba(214,120,0,.07);stroke:#d67800}
.box.conf{fill:rgba(30,150,70,.20);stroke-width:2.5}
.box.edit{fill:rgba(224,36,94,.13);stroke-width:2.5}
.h{fill:#1d5fa8;opacity:.55;cursor:ew-resize}
.h.alt{fill:#d67800}
.h:hover,.h.sel{opacity:1;fill:#e0245e}
.h.ed{opacity:.95}
.wl.alt{fill:#a35b00}
#cut{position:fixed;z-index:20;display:none;pointer-events:none;background:#fff;border:1px solid #999;border-radius:8px;
box-shadow:0 6px 22px rgba(0,0,0,.3);padding:6px 8px 4px}
#cut svg{display:block}
#cut .ct{font-size:12px;color:#444;text-align:center;margin-top:3px}
#cut .ct b{font-family:"SBL Hebrew","Ezra SIL","Times New Roman",serif;font-size:20px;font-weight:normal;color:#000}
.act{stroke:#e0245e;stroke-width:1.2}
.sp{fill:#2c7a4b;opacity:.55}
.wl{font-family:"SBL Hebrew","Ezra SIL","Times New Roman",serif;fill:#333;pointer-events:none}
#ref{position:fixed;bottom:10px;left:16px;background:#222;color:#fff;padding:5px 10px;border-radius:6px;font-size:13px;display:none}
</style></head><body>
<header>
  <h1>Word border calibration</h1>
  <label>Zoom <select id="zoom"><option>2</option><option selected>3</option><option>4</option><option>5</option></select></label>
  <label><input type="checkbox" id="showlab" checked> words</label>
  <label><input type="checkbox" id="showact" checked> activations</label>
  <span id="count"></span>
  <button class="primary" id="dl">Download corrections (JSON)</button>
  <button id="copy">Copy JSON</button>
  <button id="reset">Reset all</button>
</header>
<div id="help"><b>Drag</b> the left or right edge of a word box to where the word really begins/ends
(or click an edge and use <b>&larr; &rarr;</b>, Shift = 5 px). <b>Double-click</b> a box if both edges are
already right. <b>Hover</b> a box to see the word enlarged above it (red lines = its edges).
You don't need to do every word: a few dozen words per page, from different lines, is enough.
Work is kept in this browser; when done, press <b>Download</b> and tell Claude where the file is.
<span class="legend"><span style="background:#e0245e"></span>character activation (x of each Glyph)
<span style="background:#2c7a4b"></span>space (SP box)
<span style="border:2px solid #1d5fa8"></span><span style="border:2px solid #d67800;margin-left:0"></span>words, alternating
<span style="background:rgba(224,36,94,.35)"></span>edited
<span style="background:rgba(30,150,70,.45)"></span>confirmed</span></div>
<main id="main"></main>
<div id="ref"></div>
<div id="cut"><svg id="cutsvg" xmlns="http://www.w3.org/2000/svg"></svg><div class="ct" id="cuttxt"></div></div>
<script>
const D = __DATA__;
const KEY = "uxlc_calib_" + D.store + "_" + D.pages.map(p => p.page).join("_");
const NS = "http://www.w3.org/2000/svg";
const W = [];  // flat list of words
D.pages.forEach((p, pi) => p.lines.forEach((l, li) => l.words.forEach((w, wi) => {
  w.pi = pi; w.li = li; w.L = w.L0; w.R = w.R0; w.eL = false; w.eR = false; w.conf = false; W.push(w);
})));
try { const s = JSON.parse(localStorage.getItem(KEY) || "{}");
  W.forEach(w => { const k = s[w.pi + "|" + w.ref + "|" + w.L0]; if (k) Object.assign(w, k); }); } catch (e) {}
function save() {
  const s = {}; W.forEach(w => { if (w.eL || w.eR || w.conf) s[w.pi + "|" + w.ref + "|" + w.L0] = { L: w.L, R: w.R, eL: w.eL, eR: w.eR, conf: w.conf }; });
  localStorage.setItem(KEY, JSON.stringify(s)); count();
}
function count() {
  const e = W.filter(w => w.eL || w.eR).length, c = W.filter(w => w.conf).length;
  document.getElementById("count").textContent = `${e} edited · ${c} confirmed · ${W.length} words`;
}
const el = (t, a, p) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; };
let sel = null;  // [word, "L"|"R", handle]
function draw() {
  const z = +document.getElementById("zoom").value, main = document.getElementById("main");
  const showLab = document.getElementById("showlab").checked, showAct = document.getElementById("showact").checked;
  main.innerHTML = "";
  D.pages.forEach((p, pi) => {
    const h2 = document.createElement("h2"); h2.textContent = `${p.page}`; main.appendChild(h2);
    p.lines.forEach(l => {
      const xs = l.words.flatMap(w => [w.L0, w.R0, w.L, w.R]).concat(l.glyphs.map(g => g.x), l.sps.flatMap(s => [s.x, s.x + s.w]));
      const ys = l.words.flatMap(w => [w.y0, w.y1]).concat(l.glyphs.flatMap(g => [g.y0, g.y1]));
      const x0 = Math.min(...xs) - 40, x1 = Math.max(...xs) + 40, y0 = Math.min(...ys) - 22, y1 = Math.max(...ys) + 6;
      const div = document.createElement("div"); div.className = "ln";
      div.innerHTML = `<div class="lab">region ${l.region}, line ${l.oir} · ${l.id}</div>`;
      const svg = el("svg", { viewBox: `${x0} ${y0} ${x1 - x0} ${y1 - y0}`, width: (x1 - x0) * z, height: (y1 - y0) * z });
      el("image", { href: p.image, x: 0, y: 0, width: p.w, height: p.h }, svg);
      if (showAct) {
        l.sps.forEach(s => el("rect", { class: "sp", x: s.x, y: y1 - 6, width: Math.max(s.w, 1), height: 4 }, svg));
        l.glyphs.forEach(g => el("line", { class: "act", x1: g.x, x2: g.x, y1: y0 + 12, y2: y0 + 20, "vector-effect": "non-scaling-stroke" }, svg));
      }
      l.words.forEach((w, wi) => {
        const alt = wi % 2 ? " alt" : "";   // alternating colours: neighbouring words are easy to tell apart
        const g = el("g", {}, svg);
        const r = el("rect", { y: w.y0, height: w.y1 - w.y0, "vector-effect": "non-scaling-stroke" }, g);
        const hw = 7 / z;
        const hL = el("rect", { class: "h" + alt, y: w.y0, height: w.y1 - w.y0, width: hw * 2 }, g);
        const hR = el("rect", { class: "h" + alt, y: w.y0, height: w.y1 - w.y0, width: hw * 2 }, g);
        const t = showLab ? el("text", { class: "wl" + alt, y: y0 + 10, "font-size": 11, "text-anchor": "middle" }, g) : null;
        if (t) t.textContent = w.t;
        w.rEl = r; w.page = p;
        const upd = () => {
          r.setAttribute("x", w.L); r.setAttribute("width", Math.max(1, w.R - w.L));
          r.setAttribute("class", "box" + alt + (w.eL || w.eR ? " edit" : w.conf ? " conf" : ""));
          hL.setAttribute("x", w.L - hw); hR.setAttribute("x", w.R - hw);
          hL.classList.toggle("ed", w.eL); hR.classList.toggle("ed", w.eR);
          if (t) t.setAttribute("x", (w.L + w.R) / 2);
        };
        w.upd = upd; upd();
        r.addEventListener("dblclick", () => { w.conf = !w.conf; upd(); save(); showCut(w); });
        [r, hL, hR].forEach(n => {
          n.addEventListener("mouseenter", () => { showRef(w); showCut(w); });
          n.addEventListener("mouseleave", () => { if (!dragging) hideCut(); });
        });
        [[hL, "L"], [hR, "R"]].forEach(([hd, side]) => {
          hd.addEventListener("pointerdown", e => {
            e.preventDefault(); hd.setPointerCapture(e.pointerId); select(w, side, hd); dragging = true;
            const m = svg.getScreenCTM().inverse();
            const mv = ev => { const pt = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(m);
              setEdge(w, side, Math.round(pt.x)); };
            const up = () => { hd.removeEventListener("pointermove", mv); hd.removeEventListener("pointerup", up);
              dragging = false; save(); };
            hd.addEventListener("pointermove", mv); hd.addEventListener("pointerup", up);
          });
        });
      });
      div.appendChild(svg); main.appendChild(div);
      div.scrollLeft = div.scrollWidth;  // Hebrew: start at the right
    });
  });
  count();
}
function setEdge(w, side, x) {
  if (side === "L") { w.L = Math.min(x, w.R - 3); w.eL = w.L !== w.L0; }
  else { w.R = Math.max(x, w.L + 3); w.eR = w.R !== w.R0; }
  w.upd(); showRef(w); showCut(w);
}
let dragging = false;
// enlarged cut-out of the word, shown above the hovered box; the red lines are the current edges
function showCut(w) {
  const pad = 8, bw = w.R - w.L + 2 * pad, bh = w.y1 - w.y0 + 2 * pad;
  const H = 260, sc = Math.min(H / bh, 900 / bw), svg = document.getElementById("cutsvg");
  svg.setAttribute("viewBox", `${w.L - pad} ${w.y0 - pad} ${bw} ${bh}`);
  svg.setAttribute("width", bw * sc); svg.setAttribute("height", bh * sc);
  svg.innerHTML = "";
  el("image", { href: w.page.image, x: 0, y: 0, width: w.page.w, height: w.page.h }, svg);
  [w.L, w.R].forEach(x => el("line", { x1: x, x2: x, y1: w.y0 - pad, y2: w.y1 + pad, stroke: "#e0245e",
    "stroke-width": 1.5, "vector-effect": "non-scaling-stroke" }, svg));
  document.getElementById("cuttxt").innerHTML = `<b>${w.t}</b> &nbsp;${w.ref}`;
  const c = document.getElementById("cut"); c.style.display = "block";
  const rb = w.rEl.getBoundingClientRect(), cw = c.offsetWidth, ch = c.offsetHeight;
  let top = rb.top - ch - 10;
  if (top < 50) top = rb.bottom + 10;   // no room above (under the header): show below
  const left = Math.max(6, Math.min(window.innerWidth - cw - 6, rb.left + rb.width / 2 - cw / 2));
  c.style.top = top + "px"; c.style.left = left + "px";
}
function hideCut() { document.getElementById("cut").style.display = "none"; }
document.addEventListener("scroll", hideCut, true);
function select(w, side, hd) {
  document.querySelectorAll(".h.sel").forEach(e => e.classList.remove("sel"));
  sel = [w, side, hd]; hd.classList.add("sel");
}
function showRef(w) {
  const r = document.getElementById("ref"); r.style.display = "block";
  r.textContent = `${w.ref} ${w.t} · HTR ${w.htr} · left ${w.L} (start ${w.L0}) · right ${w.R} (start ${w.R0})`;
}
document.addEventListener("keydown", e => {
  if (!sel || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  e.preventDefault(); const [w, side] = sel, d = (e.key === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 5 : 1);
  setEdge(w, side, (side === "L" ? w.L : w.R) + d); save();
});
function exportJSON() {
  return JSON.stringify({ tool: "uxlc_calib " + D.version, words_tsv: D.words_tsv, saved: new Date().toISOString(),
    pages: D.pages.map(p => p.page),
    words: W.filter(w => w.eL || w.eR || w.conf).map(w => {
      const l = D.pages[w.pi].lines[w.li];
      return { page: D.pages[w.pi].page, line_id: l.id, ref: w.ref, t: w.t, htr: w.htr, L0: w.L0, R0: w.R0,
        Lorig: w.Lorig, Rorig: w.Rorig, L: w.L, R: w.R, editedL: w.eL, editedR: w.eR, confirmed: w.conf };
    }) }, null, 1);
}
document.getElementById("dl").onclick = () => {
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([exportJSON()], { type: "application/json" }));
  a.download = D.out.replace(".html", "_")  + new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "") + ".json"; a.click();
};
document.getElementById("copy").onclick = () => navigator.clipboard.writeText(exportJSON()).then(() => alert("JSON copied"));
document.getElementById("reset").onclick = () => { if (confirm("Discard all corrections on these pages?")) { localStorage.removeItem(KEY); location.reload(); } };
["zoom", "showlab", "showact"].forEach(id => document.getElementById(id).onchange = draw);
draw();
</script></body></html>
"""

if __name__ == "__main__":
    main()
