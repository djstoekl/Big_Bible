#!/usr/bin/env python3
"""
compare_build.py - token-level comparison of biblical manuscripts and traditions, verse by verse.
Builds one HTML page: for each verse, the words of every witness side by side from right to left,
parallel words in the same column, as transcription and/or as cut-out from the manuscript image.

Version 1.4 (2026-12-28)
  1.4  --L-photos: only these Leningrad pages are published as photographs; words on the others are shown as text
  1.3  sources of the texts and images of each witness (hover "Sources" in the header); ERC disclaimer in About
  1.2  web edition: --cb-iiif MANIFEST (Chester Beatty cut-outs requested from the library's IIIF server)
       and --L-web DIR WIDTH (reduced copies of the Leningrad pages written to DIR, linked as --img-L)
  1.1  GAP 0.45 -> 0.55 (two different words in one slot form one "different" column, not a minus and a
       plus); no 2:1 joins across a Masoretic verse boundary; joins only if similarity >= 0.8
  1.0  first version: Leningrad Codex (UXLC, MT) and MS Chester Beatty 751 (Samaritan Pentateuch)

Witnesses
  L   Leningrad Codex, National Library of Russia, Firkovich Evr. I B 19a. Text: UXLC (vocalized and
      accented), word boxes from the alignment of the eScriptorium HTR (uxlc_*.py, words TSV).
  CB  MS Dublin, Chester Beatty Library, Heb 751 (Samaritan Pentateuch). Text: Samaritanus project
      (Text-Fabric dataset DT-UCPH/sp, CC BY-NC 4.0), word boxes from the alignment made for the
      Chester Beatty 751 viewer (its msData / versesData blocks).

Alignment (per verse; Leningrad is the base text, every other witness is aligned to it)
  Words are compared by their consonants (points, accents, maqqaf, sof pasuq removed; final letters
  folded). Dynamic programming with five moves: 1:1 (cost 1 - similarity), 2:1 and 1:2 (two words
  written as one, e.g. בית אל / ביתאל; cost 1 - similarity of the joined words + 0.15), and a word
  without counterpart (cost GAP). Similarity = 1 - Levenshtein distance / length of the longer word.
  Column classes: same consonants; same without matres lectionis (ו and י dropped) = orthographic;
  different; plus/minus (word only in one witness).
  MT verses the witness does not have at their place (e.g. SP has Exod 30:1-10 after 26:35, and
  Deut 34:2-3 inside 34:1) are aligned with the witness verse that holds them (HOSTS below); their
  columns stay with the MT verse and the witness words are labelled with their own reference.

Usage
  python compare_build.py --leningrad WORDS_TSV --cb-viewer CB_VIEWER_HTML -o compare.html
         [--img-L URL_PREFIX] [--img-CB URL_PREFIX] [--logos DIR] [--books Gen Exod ...]
  --img-L / --img-CB  where the page browsers finds the page images (prefix + file name), relative to
                      the HTML or a file:/// or https:// URL
"""
__version__ = "1.4"

import argparse, base64, csv, io, json, re, sys
from collections import defaultdict
from pathlib import Path
from PIL import Image
from rapidfuzz.distance import Levenshtein

csv.field_size_limit(10 ** 9)
BOOKS = [("Gen", "Genesis"), ("Exod", "Exodus"), ("Lev", "Leviticus"), ("Num", "Numbers"), ("Deut", "Deuteronomy")]
B_OF = {full: ab for ab, full in BOOKS}
FIN = str.maketrans("ךםןףץ", "כמנפצ")
GAP = 0.55
JOIN_MIN = 0.8   # two words count as written as one only if the joined form is this similar
HOSTS = {**{f"Exod.30.{v}": "Exod.26.35" for v in range(1, 11)}, "Deut.34.2": "Deut.34.1", "Deut.34.3": "Deut.34.1"}
LOGO_FILES = [("MiDRASH_logo.png", "MiDRASH", "https://www.midrash.eu/"),
              ("EU_ERC_flag_combined.png", "Funded by the European Union - European Research Council", "https://erc.europa.eu/"),
              ("EPHE_PSL_2026/DIGITAL/LOGO_EPHE_PSL_RVB_BLUE.png", "EPHE - PSL", "https://www.ephe.psl.eu/"),
              ("AOrOc_CNRS_PSL_logo.png", "AOrOc, UMR 8546 CNRS-PSL", "https://archeo.ens.fr/")]


def cons(t):
    return "".join(c for c in t if "\u05d0" <= c <= "\u05ea").translate(FIN)


def nomater(k):
    return k[:1] + k[1:].replace("ו", "").replace("י", "") if k else k


def sim(a, b):
    if not a or not b:
        return 0.0
    return 1 - Levenshtein.distance(a, b) / max(len(a), len(b))


def align(A, B, joinA=None):
    """A, B: lists of consonant keys. Returns columns [(ia list, ib list)] in order."""
    n, m = len(A), len(B)
    INF = 1e9
    C = [[INF] * (m + 1) for _ in range(n + 1)]
    P = [[None] * (m + 1) for _ in range(n + 1)]
    C[0][0] = 0
    for i in range(n + 1):
        for j in range(m + 1):
            c = C[i][j]
            if c >= INF:
                continue
            moves = []
            if i < n and j < m:
                moves.append((1, 1, 1 - sim(A[i], B[j])))
            if i + 1 < n and j < m and (joinA is None or joinA[i]):
                v = sim(A[i] + A[i + 1], B[j])
                if v >= JOIN_MIN:
                    moves.append((2, 1, 1 - v + 0.15))
            if i < n and j + 1 < m:
                v = sim(A[i], B[j] + B[j + 1])
                if v >= JOIN_MIN:
                    moves.append((1, 2, 1 - v + 0.15))
            if i < n:
                moves.append((1, 0, GAP))
            if j < m:
                moves.append((0, 1, GAP))
            for di, dj, k in moves:
                if c + k < C[i + di][j + dj]:
                    C[i + di][j + dj] = c + k; P[i + di][j + dj] = (di, dj)
    cols, i, j = [], n, m
    while i or j:
        di, dj = P[i][j]
        cols.append((list(range(i - di, i)), list(range(j - dj, j))))
        i, j = i - di, j - dj
    return cols[::-1]


def klass(ka, kb):
    if not ka or not kb:
        return 3
    if ka == kb:
        return 0
    if nomater(ka) == nomater(kb):
        return 1
    return 2


def load_leningrad(path, books, img_sizes):
    verses = defaultdict(list); pages = {}
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            ab = B_OF.get(r["book"])
            if ab not in books:
                continue
            t = r["transcription"].strip(); k = cons(t)
            if not k:
                continue
            tok = [t, k]
            if r["word_hpos"]:
                img = r["image"]
                if img not in pages:
                    pages[img] = len(pages)
                tok.append([pages[img], int(r["word_hpos"]), int(r["word_vpos"]), int(r["word_width"]), int(r["word_height"])])
            verses[f"{ab}.{r['chapter']}.{r['verse']}"].append((int(r["word"]), tok))
    plist = [None] * len(pages)
    for img, i in pages.items():
        plist[i] = [img, *img_sizes(img)]
    return {r: [t for _, t in sorted(v, key=lambda x: x[0])] for r, v in verses.items()}, plist


def load_cb(path, books, iiif=None):
    s = Path(path).read_text(encoding="utf-8")
    def blk(i):
        a = s.index(f'id="{i}"'); a = s.index(">", a) + 1
        return s[a:s.index("</script>", a)]
    M = json.loads(blk("msData"))
    V = [l.rstrip("\r").split("\t") for l in blk("versesData").strip().split("\n")]
    boxes = {}
    pages = {}
    for l in M["lines"]:
        x, y, w, h = l["box"]
        for vi, wi, a, b in l["w"]:
            p = l["p"]
            if p not in pages:
                pages[p] = len(pages)
            boxes[(vi, wi)] = [pages[p], round(x + a * w), round(y), round((b - a) * w), round(h)]
    plist = [None] * len(pages)
    for p, i in pages.items():
        d = M["pages"][str(p)]
        plist[i] = [f"Heb_751_Page_{p:03d}_Image_0001.jpg", d["w"], d["h"]]
        if iiif:  # PDF page p = IIIF canvas p: [image service, local w, local h, IIIF w, IIIF h, page]
            c = iiif[p - 1]
            plist[i] = [c["images"][0]["resource"]["service"]["@id"], d["w"], d["h"], c["width"], c["height"], p]
    verses = {}
    for vi, (ref, text) in enumerate(V):
        if ref.split(".")[0] not in books:
            continue
        toks = []
        for wi, t in enumerate(text.split(" ")):
            tok = [t, cons(t)]
            if (vi, wi) in boxes:
                tok.append(boxes[(vi, wi)])
            toks.append(tok)
        verses[ref] = toks
    return verses, plist


def data_uri(p, h=96):
    im = Image.open(p).convert("RGBA")
    im = im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--leningrad", required=True); ap.add_argument("--leningrad-images", required=True, type=Path,
                    help="folder with the Leningrad page images (to read their sizes)")
    ap.add_argument("--cb-viewer", required=True); ap.add_argument("-o", required=True)
    ap.add_argument("--img-L", default="../L/jpgs_small/")
    ap.add_argument("--img-CB", default="file:///F:/MiDRASH/experiment_Samaritan/Chester_Beatty/")
    ap.add_argument("--cb-iiif", help="IIIF sequence/manifest JSON of Chester Beatty 751 (canvas n = PDF page n): "
                                      "cut-outs are then requested from the library's image server")
    ap.add_argument("--L-photos", metavar="FROM-TO", help="Leningrad page numbers published as photographs, e.g. 2-6 (default: all)")
    ap.add_argument("--L-web", nargs=2, metavar=("DIR", "WIDTH"),
                    help="write reduced copies (WIDTH px wide) of the Leningrad pages used to DIR (new files only)")
    here = Path(__file__).resolve().parent
    ap.add_argument("--logos", type=Path, default=next((d for d in (here / "logos", here.parent / "Codex_Leningradensis" / "logos")
                                                         if d.is_dir()), here / "logos"))
    ap.add_argument("--books", nargs="*", default=[b for b, _ in BOOKS])
    a = ap.parse_args()
    if Path(a.o).exists():
        sys.exit(f"{a.o} exists - choose a new name (earlier outputs are kept)")
    online = None
    if a.L_photos:
        lo, _, hi = a.L_photos.partition("-")
        online = [f"Codex_Leningrad_p{n:04d}.jpg" for n in range(int(lo), int(hi or lo) + 1)]
    sizes = lambda img: Image.open(a.leningrad_images / img).size
    L, Lp = load_leningrad(a.leningrad, set(a.books), sizes)
    iiif = None
    if a.cb_iiif:
        d = json.loads(Path(a.cb_iiif).read_text(encoding="utf-8"))
        iiif = d["canvases"] if "canvases" in d else d["sequences"][0]["canvases"]
    S, Sp = load_cb(a.cb_viewer, set(a.books), iiif)
    if a.L_web:
        out, width = Path(a.L_web[0]), int(a.L_web[1]); out.mkdir(parents=True, exist_ok=True); n = 0
        for f, w, h in Lp:
            q = out / f
            if (online is None or f in online) and not q.exists():
                im = Image.open(a.leningrad_images / f).convert("RGB")
                im.resize((width, round(h * width / w)), Image.LANCZOS).save(q, "JPEG", quality=72, optimize=True, progressive=True); n += 1
        print(f"Leningrad web pages: {n} written to {out} ({len(Lp)} used)")
    print(f"Leningrad: {len(L)} verses, {sum(map(len, L.values()))} words; CB 751: {len(S)} verses, {sum(map(len, S.values()))} words")

    order = [r for r in L]  # TSV order = Leningrad order = canonical
    key = lambda r: ([b for b, _ in BOOKS].index(r.split(".")[0]), int(r.split(".")[1]), int(r.split(".")[2]))
    order.sort(key=key)
    units = {r: {"r": r, "t": [[t[:1] + t[2:] for t in L[r]], []], "c": []} for r in order}
    # groups: witness verse -> MT verses aligned with it
    groups = defaultdict(list)
    for r in order:
        groups[HOSTS.get(r, r)].append(r)
    for r in S:
        if r not in groups:
            groups[r] = []  # witness-only verse (none for CB 751, kept for other witnesses)
    st = defaultdict(int)
    for host, mts in groups.items():
        Atok = [(mr, i, t) for mr in mts for i, t in enumerate(L[mr])]
        Btok = S.get(host, [])
        joinA = [i + 1 < len(Atok) and Atok[i][0] == Atok[i + 1][0] for i in range(len(Atok))]
        cols = align([t[1] for _, _, t in Atok], [t[1] for t in Btok], joinA)
        cur = mts[0] if mts else None
        if not mts:
            continue
        for ia, ib in cols:
            if ia:
                cur = Atok[ia[0]][0]
            u = units[cur]
            # witness words of this column go into the unit's witness token list
            bl = []
            for j in ib:
                t = Btok[j]
                tok = t[:1] + t[2:] if len(t) > 2 else t[:1]
                tok = [tok[0], tok[1] if len(tok) > 1 else None]
                if host != cur:
                    tok.append(host)
                u["t"][1].append(tok); bl.append(len(u["t"][1]) - 1)
            ka = "".join(Atok[i][2][1] for i in ia); kb = "".join(Btok[j][1] for j in ib)
            c = klass(ka, kb)
            st[c] += 1
            col = [[Atok[i][1] for i in ia], bl, c]
            u["c"].append(col)
    # tidy: L tokens -> [text, box|None]
    for u in units.values():
        u["t"][0] = [[t[0], t[1] if len(t) > 1 else None] for t in u["t"][0]]
    print("columns: same", st[0], "orthographic", st[1], "different", st[2], "plus/minus", st[3])

    logos = []
    for f, alt, link in LOGO_FILES:
        p = a.logos / f
        if p.exists():
            logos.append([data_uri(p), alt, link])
    disc = (a.logos / "ERC_disclaimer.txt").read_text(encoding="utf-8").strip() if (a.logos / "ERC_disclaimer.txt").exists() else ""
    D = {"v": __version__, "books": dict(BOOKS),
         "wit": [{"id": "L", "name": "Leningrad Codex", "desc": "St Petersburg, National Library of Russia, Firkovich Evr. I B 19a · Masoretic Text (UXLC)",
                  "img": a.img_L, "pages": Lp, "online": online,
                  "text": 'Unicode/XML Leningrad Codex (<a href="https://tanach.us/" target="_blank">UXLC</a> 2.6), Christopher V. Kimball, '
                          'derived from the Westminster Leningrad Codex; word positions: our alignment of the eScriptorium/kraken '
                          'transcription with UXLC (<a href="https://github.com/djstoekl/Big_Bible/tree/main/Codex_Leningradensis" target="_blank">Codex_Leningradensis</a>)',
                  "images": 'Colour photographs by InscriptiFact / West Semitic Research (Bruce and Kenneth Zuckerman, with the Ancient '
                            'Biblical Manuscript Center), via the <a href="https://archive.org/details/Leningrad_Codex_Color_Images" '
                            'target="_blank">Internet Archive</a>; shown here at reduced resolution'
                            + (' <b>At present only the pages with Genesis 1–4 are shown, pending the photographers’ permission.</b>' if online else '')},
                 {"id": "CB", "name": "Chester Beatty 751", "desc": "Dublin, Chester Beatty Library, Heb 751 · Samaritan Pentateuch (Samaritanus)",
                  "img": "" if iiif else a.img_CB, "iiif": bool(iiif), "pages": Sp,
                  "text": 'Samaritanus project (Martin-Luther-Universität Halle-Wittenberg, dir. Stefan Schorch), consonantal text of '
                          'MS Chester Beatty 751 (Gen 1 – Deut 32:36a) and MS Garizim 1 (Deut 32:36b – 34); Text-Fabric dataset by '
                          'C. C. Højgaard, M. Naaijer and S. Schorch, <a href="https://github.com/DT-UCPH/sp" target="_blank">DT-UCPH/sp</a>, '
                          '<a href="https://doi.org/10.5281/zenodo.7734632" target="_blank">doi:10.5281/zenodo.7734632</a>, '
                          '<a href="https://creativecommons.org/licenses/by-nc/4.0/" target="_blank">CC BY-NC 4.0</a>; cf. S. Schorch (ed.), '
                          '<i>The Samaritan Pentateuch: A Critical Editio Maior</i>, Berlin: de Gruyter 2018–; word positions: our alignment '
                          'of the kraken line segmentation with that text',
                  "images": '© Chester Beatty Library, Dublin, MS Heb 751, from the library’s '
                            '<a href="https://viewer.cbl.ie/viewer/object/Heb_751/1/" target="_blank">digital collections</a> (IIIF server)'}],
         "units": [units[r] for r in order], "logos": logos, "disc": disc}
    html = Path(__file__).with_name("compare_template.html").read_text(encoding="utf-8")
    js = json.dumps(D, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    Path(a.o).write_text(html.replace("/*DATA*/null", js), encoding="utf-8")
    print(f"-> {a.o}  ({Path(a.o).stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
