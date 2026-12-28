"""Build a small, self-contained sample of the Leningrad viewer for GitHub Pages.

Reads (never modifies):
  C:/E/0_CURRENT_projects/00_REK/L/xmls/leningrad_viewer_ink4_about.html
  C:/E/0_CURRENT_projects/00_REK/L/xmls/leningrad_word_calibration_v7_p0002_p0003.html
  C:/E/0_CURRENT_projects/00_REK/L/jpgs_small/Codex_Leningrad_pNNNN.jpg
Only the pages in PHOTOS get a photograph; the others keep text and outlines.
Writes into sample/ next to this script:
  index.html (sample viewer), calibration.html (word-box calibration demo), jpgs_small/*.jpg
"""
import json, os, shutil, sys

from uxlc_view_web import photo_patch

L = os.environ.get("LENINGRAD_DIR", "C:/E/0_CURRENT_projects/00_REK/L")
SRC_VIEWER = f"{L}/xmls/leningrad_viewer_ink4_about.html"
SRC_CALIB = f"{L}/xmls/leningrad_word_calibration_v7_p0002_p0003.html"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample")
PHOTOS = {f"Codex_Leningrad_p{n:04d}.jpg" for n in range(2, 7)}   # pages with Genesis 1-4
SAMPLE = [("Genesis", "1"), ("Exodus", "15"), ("Deuteronomy", "32"),
          ("Psalms", "23"), ("Song of Songs", "1"), ("Esther", "9")]

with open(SRC_VIEWER, encoding="utf-8") as fh:
    lines = fh.read().split("\n")
di = next(i for i, l in enumerate(lines) if l.startswith("const D = "))
D = json.loads(lines[di][len("const D = "):].rstrip().rstrip(";"))

keep_w = []
for bn, c in SAMPLE:
    b = D["books"].index(bn)
    keep_w += [i for i, w in enumerate(D["words"]) if w["b"] == b and w["c"] == c]
keep_l = sorted({D["words"][i]["l"] for i in keep_w if D["words"][i]["l"] >= 0})
keep_r = sorted({D["lines"][i]["r"] for i in keep_l})
keep_p = sorted({D["regions"][i]["p"] for i in keep_r})
# keep every line and region of the kept pages so that page/region views are complete
keep_r = sorted({i for i, r in enumerate(D["regions"]) if r["p"] in set(keep_p)})
keep_l = sorted({i for i, l in enumerate(D["lines"]) if l["r"] in set(keep_r)})
mp = {o: n for n, o in enumerate(keep_p)}
mr = {o: n for n, o in enumerate(keep_r)}
ml = {o: n for n, o in enumerate(keep_l)}
books = [bn for bn, _ in SAMPLE]
books = [b for b in D["books"] if b in books]          # canonical order
mb = {D["books"].index(b): n for n, b in enumerate(books)}

S = {"books": books, "pages": [], "regions": [], "lines": [], "words": []}
os.makedirs(f"{OUT}/jpgs_small", exist_ok=True)
for o in keep_p:
    p = dict(D["pages"][o]); p["src"] = "jpgs_small/" + p["image"] if p["image"] in PHOTOS else None
    if p["src"]: shutil.copy2(f"{L}/jpgs_small/{p['image']}", f"{OUT}/jpgs_small/{p['image']}")
    S["pages"].append(p)
for o in keep_r:
    r = dict(D["regions"][o]); r["p"] = mp[r["p"]]; S["regions"].append(r)
for o in keep_l:
    l = dict(D["lines"][o]); l["r"] = mr[l["r"]]; S["lines"].append(l)
for o in keep_w:
    w = dict(D["words"][o]); w["b"] = mb[w["b"]]
    w["l"] = ml[w["l"]] if w["l"] >= 0 else -1
    S["words"].append(w)

from PIL import Image
DIMS = {n: Image.open(f"{L}/jpgs_small/{p['image']}").size for n, p in enumerate(S["pages"])}
lines[di] = "const D = " + json.dumps(S, ensure_ascii=False, separators=(",", ":")) + ";"
html = photo_patch("\n".join(lines))
old = "const dims = {};"
assert html.count(old) == 1
html = html.replace(old, "const dims = " + json.dumps(DIMS) + ";")   # sizes known without the photographs
html = html.replace("<title>Codex Leningradensis – manuscript viewer</title>",
                    "<title>Codex Leningradensis – manuscript viewer (sample)</title>")
html = html.replace("<h1>Codex Leningradensis</h1>",
                    '<h1>Codex Leningradensis <span style="font-weight:400;color:var(--muted);font-size:13px">sample: '
                    + ", ".join(f"{b} {c}" for b, c in SAMPLE)
                    + ' · <a href="calibration.html" style="color:var(--accent)">word-box calibration demo</a></span></h1>')
with open(f"{OUT}/index.html", "w", encoding="utf-8", newline="\n") as fh:
    fh.write(html)

with open(SRC_CALIB, encoding="utf-8") as fh:
    cal = fh.read()
for p in ("Codex_Leningrad_p0002.jpg", "Codex_Leningrad_p0003.jpg"):
    cal = cal.replace("../jpgs_small/" + p, "jpgs_small/" + p)
    shutil.copy2(f"{L}/jpgs_small/{p}", f"{OUT}/jpgs_small/{p}")
cal = cal.replace("when done, press <b>Download</b> and tell Claude where the file is.",
                  "when done, press <b>Download</b> to save your corrections as JSON. "
                  '<a href="index.html">Back to the viewer</a>.')
with open(f"{OUT}/calibration.html", "w", encoding="utf-8", newline="\n") as fh:
    fh.write(cal)

print("pages", len(S["pages"]), "regions", len(S["regions"]), "lines", len(S["lines"]), "words", len(S["words"]))
print("index.html", os.path.getsize(f"{OUT}/index.html") // 1024, "KB;",
      "images", sum(os.path.getsize(f"{OUT}/jpgs_small/{f}") for f in os.listdir(f"{OUT}/jpgs_small")) // 2**20, "MB")
