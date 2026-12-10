#!/usr/bin/env python3
"""
uxlc_layout.py - find and fix layout-segmentation errors in eScriptorium HTR ALTO exports,
using the line geometry and the alignment with the Bible text (UXLC / words.tsv as GT).

Version 1.1 (2026-11-11)
  1.1  clear message if the uxlc_align.py next to it is too old (needs 1.6 or later)
  1.0  first version

What it does
  1. Geometry, per main-text region: the line spacing of the region, then the rows (lines whose
     baselines are less than --row-tol line spacings apart).
       - several lines on one row = "stuttering" line          -> joined, right to left (fix)
       - file order differs from the rows top-down / right-left -> lines reordered (fix)
       - vertical gap of more than --gap line spacings, or a column with fewer lines than
         its neighbour columns, or empty space at the top/bottom of a region -> missing line? (warning)
       - lines on one row that overlap horizontally          -> double segmentation? (warning)
       - line outside its region; line type not matching the region type     (warning)
  2. The corrected HTR is aligned with the Bible text (uxlc_align.py, main-text lines only) and
     the alignment is checked:
       - main line without Bible text (on a page where most lines have some)  (warning)
       - line whose Bible text comes before that of the line above it        (warning: order)
       - line holding much more Bible text than the HTR reads on it
         (cramped line, or text of a missing line next to it)                (warning)
  Pages where (almost) nothing aligns (e.g. masora lists) only get the geometric checks.

Outputs (OUT = the -o value)
  OUT_issues.tsv          one row per issue: page, issue, action (fixed / warning), region, lines, detail
                          (line numbers are always those of the original HTR file)
  OUT_htr_corrected.zip   the HTR ALTO with stuttering lines joined and lines reordered
  OUT_gt.zip              the corrected layout with the Bible text (GT) on every aligned line,
                          + OUT_gt_report.tsv and OUT_gt_words.tsv as written by uxlc_align.py

Usage
  python uxlc_layout.py HTR_ALTO.zip words.tsv -o OUT [--no-fix] [uxlc_align options ...]
  Needs uxlc_align.py in the same folder (pip install rapidfuzz shapely).
  --no-fix        only report; the "corrected" outputs then keep the original layout
  --row-tol 0.45  lines closer than this (in line spacings) are on the same row
  --gap 1.6       vertical gaps larger than this (in line spacings) are reported
  --extra-text 0.35  report lines with this much more Bible text than HTR letters (and >= 10 letters)
  All uxlc_align.py options apply to the alignment (e.g. --marks, --book-jump, --unmatched empty);
  --main-only is always on.
"""
__version__ = "1.1"

import io
import statistics as st
import sys
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import uxlc_align as ua  # noqa: E402

NEEDS_ALIGN = (1, 6)
_v = tuple(int(x) for x in getattr(ua, "__version__", "0.0").split("."))
if _v < NEEDS_ALIGN or not hasattr(ua, "build_parser"):
    sys.exit(f"uxlc_layout.py {__version__} needs uxlc_align.py {'.'.join(map(str, NEEDS_ALIGN))} or later in the "
             f"same folder; found version {getattr(ua, '__version__', 'unknown (before 1.4)')} at {ua.__file__}")
from shapely.geometry import Polygon, MultiPoint, box  # noqa: E402
from shapely.ops import unary_union  # noqa: E402


# ----------------------------------------------------------------------------- geometry
def nums(s):
    return [float(v) for v in (s or "").replace(",", " ").split()]


def baseline_info(tl):
    v = nums(tl.get("BASELINE"))
    if len(v) < 4:
        return None
    pts = list(zip(v[0::2], v[1::2]))
    xs = [p[0] for p in pts]
    return {"pts": pts, "x0": min(xs), "x1": max(xs), "y": sum(p[1] for p in pts) / len(pts),
            "asc": pts[0][0] <= pts[-1][0]}


def polygon_of(el, q):
    p = el.find(f"{q('Shape')}/{q('Polygon')}")
    v = nums(p.get("POINTS")) if p is not None else []
    if len(v) >= 6:
        return list(zip(v[0::2], v[1::2]))
    h, y, w, ht = (float(el.get(a, 0)) for a in ("HPOS", "VPOS", "WIDTH", "HEIGHT"))
    return [(h, y), (h + w, y), (h + w, y + ht), (h, y + ht)]


def bbox_of(el):
    h, y, w, ht = (float(el.get(a, 0)) for a in ("HPOS", "VPOS", "WIDTH", "HEIGHT"))
    return h, y, h + w, y + ht


def labels(el, tags):
    return [tags.get(r, r) for r in el.get("TAGREFS", "").split()]


def spacing_of(infos, heights):
    ys = sorted(i["y"] for i in infos)
    mh = st.median(heights) if heights else 50
    d = [b - a for a, b in zip(ys, ys[1:]) if b - a > 0.25 * mh]
    return st.median(d) if d else mh


def rows_of(lines, sp, tol):
    """lines: [(elem, info)] -> rows (lists, right to left), rows top-down."""
    rows = []
    for e, i in sorted(lines, key=lambda x: x[1]["y"]):
        if rows and abs(i["y"] - st.mean(x[1]["y"] for x in rows[-1])) < tol * sp:
            rows[-1].append((e, i))
        else:
            rows.append([(e, i)])
    return [sorted(r, key=lambda x: -x[1]["x1"]) for r in rows]


def x_overlap(a, b):
    o = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
    return max(0.0, o) / max(1.0, min(a["x1"] - a["x0"], b["x1"] - b["x0"]))


# ----------------------------------------------------------------------------- fixes
def merge_row(block, row, q):
    """Join the fragments of one row into the first (rightmost) line, right to left."""
    first = row[0][0]
    polys, pts = [], []
    for e, i in row:
        try:
            p = Polygon(polygon_of(e, q)).buffer(0)
            if not p.is_empty:
                polys.append(p)
        except Exception:
            pass
        pts += i["pts"]
    # bridges between neighbouring fragments so that the union is one polygon
    for (ea, ia), (eb, ib) in zip(row, row[1:]):
        ya0, ya1 = bbox_of(ea)[1], bbox_of(ea)[3]
        yb0, yb1 = bbox_of(eb)[1], bbox_of(eb)[3]
        lo, hi = max(ya0, yb0), min(ya1, yb1)
        if hi <= lo:
            lo, hi = min(ya0, yb0), max(ya1, yb1)
        x_lo, x_hi = ib["x1"], ia["x0"]
        if x_hi > x_lo:
            polys.append(box(x_lo - 2, lo, x_hi + 2, hi))
    u = unary_union(polys) if polys else MultiPoint(pts).convex_hull
    if u.geom_type != "Polygon":
        u = u.convex_hull
    coords = [(round(x), round(y)) for x, y in list(u.exterior.coords)[:-1]]
    # new children: Shape, then the fragments' Strings/SPs right to left with an SP between
    children = []
    for k, (e, i) in enumerate(row):
        if k:
            gap_l, gap_r = i["x1"], row[k - 1][1]["x0"]
            sp = ET.Element(q("SP"))
            for a, v in (("HPOS", min(gap_l, gap_r)), ("VPOS", min(c[1] for c in coords)),
                         ("WIDTH", abs(gap_r - gap_l)), ("HEIGHT", max(c[1] for c in coords) - min(c[1] for c in coords))):
                sp.set(a, str(round(v)))
            children.append(sp)
        children += [c for c in e if c.tag in (q("String"), q("SP"), q("HYP"))]
    for c in list(first):
        first.remove(c)
    shape = ET.SubElement(first, q("Shape"))
    ET.SubElement(shape, q("Polygon")).set("POINTS", " ".join(f"{x} {y}" for x, y in coords))
    seg = ch = 0
    for c in children:
        first.append(c)
        if c.tag in (q("String"), q("SP")):
            c.set("ID", f"segment_{seg}")
            seg += 1
        for g in c.iter(q("Glyph")):
            g.set("ID", f"char_{ch}")
            ch += 1
    pts.sort(key=lambda p: p[0], reverse=not row[0][1]["asc"])
    first.set("BASELINE", " ".join(f"{round(x)} {round(y)}" for x, y in pts))
    xs, ys = [c[0] for c in coords], [c[1] for c in coords]
    for a, v in (("HPOS", min(xs)), ("VPOS", min(ys)), ("WIDTH", max(xs) - min(xs)), ("HEIGHT", max(ys) - min(ys))):
        first.set(a, str(v))
    for e, _ in row[1:]:
        block.remove(e)
    return first


def reorder_block(block, ordered, q):
    for e in [c for c in block if c.tag == q("TextLine")]:
        block.remove(e)
    for e in ordered:
        block.append(e)


# ----------------------------------------------------------------------------- analysis
class Issues:
    def __init__(self):
        self.rows = []

    def add(self, page, issue, action, block, tags, lines, detail, order):
        self.rows.append({"page": page, "issue": issue, "action": action,
                          "region_id": block.get("ID", "") if block is not None else "",
                          "region_type": " ".join(labels(block, tags)) if block is not None else "",
                          "line_ids": " ".join(e.get("ID", "") for e in lines),
                          "line_orders": " ".join(str(order.get(id(e), "")) for e in lines),
                          "detail": detail, "page_name": page})
        return self.rows[-1]

    def write(self, path):
        cols = ["page", "issue", "action", "region_id", "region_type", "line_ids", "line_orders", "detail"]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\t".join(cols) + "\n")
            for r in self.rows:
                f.write("\t".join(str(r[c]) for c in cols) + "\n")


ORIG_ORDER = {}  # (page, line ID) -> line number in the original file


def analyse_page(name, root, args, issues, fix):
    ns = root.tag[1:].split("}")[0] if root.tag.startswith("{") else ""
    q = (lambda t: f"{{{ns}}}{t}") if ns else (lambda t: t)
    tags = {t.get("ID"): t.get("LABEL", "") for t in root.iter(q("OtherTag"))}
    blocks = list(root.iter(q("TextBlock")))
    order, n = {}, 0
    for b in blocks:
        for tl in b.findall(q("TextLine")):
            n += 1
            order[id(tl)] = n
            ORIG_ORDER[(name, tl.get("ID"))] = n
    main_r = {x.lower() for x in args.main_regions}
    main_l = {x.lower() for x in args.main_line_types}
    is_main_block = lambda b: any(l.lower() in main_r for l in labels(b, tags))

    # line type vs region type, line outside its region
    for b in blocks:
        bl = labels(b, tags)
        bx = bbox_of(b)
        for tl in b.findall(q("TextLine")):
            lt = labels(tl, tags)
            if lt:
                line_main = any(t.lower() in main_l for t in lt)
                if line_main != is_main_block(b) or (line_main and is_main_block(b) and
                                                     not set(t.lower() for t in lt) & set(x.lower() for x in bl)):
                    issues.add(name, "type mismatch", "warning", b, tags, [tl],
                               f"line type {' '.join(lt)} in region type {' '.join(bl)}", order)
            i = baseline_info(tl)
            if i and bx[2] > bx[0]:
                xm, ym = (i["x0"] + i["x1"]) / 2, i["y"]
                tol = 0.3 * max(30.0, float(tl.get("HEIGHT", 60)))
                if not (bx[0] - tol <= xm <= bx[2] + tol and bx[1] - tol <= ym <= bx[3] + tol):
                    inside = [o for o in blocks if o is not b and bbox_of(o)[0] <= xm <= bbox_of(o)[2]
                              and bbox_of(o)[1] <= ym <= bbox_of(o)[3]]
                    where = (f"; it lies in region {inside[0].get('ID')} ({' '.join(labels(inside[0], tags))})"
                             if inside else "")
                    issues.add(name, "outside region", "warning", b, tags, [tl],
                               f"line centre ({xm:.0f},{ym:.0f}) is outside its region{where}", order)

    rowcounts = []
    for b in blocks:
        if not is_main_block(b):
            continue
        lines = [(tl, baseline_info(tl)) for tl in b.findall(q("TextLine"))]
        if len(lines) < 3 or any(i is None for _, i in lines):
            continue
        sp = spacing_of([i for _, i in lines], [float(tl.get("HEIGHT", 0)) for tl, _ in lines])
        rows = rows_of(lines, sp, args.row_tol)
        rowcounts.append((b, len(rows), sp))
        # rows with several lines: stuttering (no x overlap) or double segmentation (overlap)
        new_rows = []
        for row in rows:
            if len(row) == 1:
                new_rows.append(row)
                continue
            overl = [(a, c) for k, a in enumerate(row) for c in row[k + 1:] if x_overlap(a[1], c[1]) > 0.3]
            if overl:
                issues.add(name, "overlapping lines", "warning", b, tags, [e for e, _ in row],
                           f"{len(row)} lines on one row overlap horizontally (double segmentation?)", order)
                new_rows += [[x] for x in row]
                continue
            types = {" ".join(labels(e, tags)) for e, _ in row}
            if len(types) > 1:
                issues.add(name, "stuttering line", "warning", b, tags, [e for e, _ in row],
                           f"{len(row)} lines on one row (y≈{st.mean(i['y'] for _, i in row):.0f}) with different "
                           f"line types ({', '.join(sorted(types))}): not joined", order)
                new_rows += [[x] for x in row]
                continue
            in_order = [order[id(e)] for e, _ in row] == sorted(order[id(e)] for e, _ in row)
            consecutive = sorted(order[id(e)] for e, _ in row) == list(range(min(order[id(e)] for e, _ in row),
                                                                             min(order[id(e)] for e, _ in row) + len(row)))
            det = (f"{len(row)} pieces of one line (y≈{st.mean(i['y'] for _, i in row):.0f}), x from right: "
                   + ", ".join(f"{i['x1']:.0f}-{i['x0']:.0f}" for _, i in row)
                   + ("" if in_order and consecutive else "; pieces were not in reading order"))
            if fix:
                merge_row(b, row, q)
                issues.add(name, "stuttering line", f"fixed: joined into {row[0][0].get('ID')}", b, tags,
                           [e for e, _ in row], det, order)
                new_rows.append([row[0]])
            else:
                issues.add(name, "stuttering line", "warning", b, tags, [e for e, _ in row], det, order)
                new_rows.append(row)
        # reading order
        expected = [e for row in new_rows for e, _ in row]
        current = [e for e in b.findall(q("TextLine"))]
        if [id(e) for e in expected] != [id(e) for e in current]:
            pos = {id(e): k for k, e in enumerate(current)}
            moved = [e for k, e in enumerate(expected) if
                     (k > 0 and pos[id(expected[k - 1])] > pos[id(e)])]
            for e in moved:
                k = expected.index(e)
                issues.add(name, "line order", "fixed: reordered" if fix else "warning", b, tags,
                           [expected[k - 1], e],
                           f"line {order[id(expected[k - 1])]} is above (or right of) line {order[id(e)]} "
                           f"but came after it", order)
            if fix:
                reorder_block(b, expected, q)
        # vertical gaps and empty space at top / bottom
        ys = [st.mean(i["y"] for _, i in row) for row in new_rows]
        for k in range(len(ys) - 1):
            g = (ys[k + 1] - ys[k]) / sp
            if g > args.gap:
                r = issues.add(name, "gap", "warning", b, tags, [new_rows[k][0][0], new_rows[k + 1][0][0]],
                               f"{g:.1f} line spacings between these lines: missing line(s)?", order)
                r["_gap"] = (new_rows[k][0][0].get("ID"), new_rows[k + 1][0][0].get("ID"), round(g) - 1)
                r["_region"] = b.get("ID")
        bx = bbox_of(b)
        if ys and (bx[3] - ys[-1]) / sp > args.gap:
            issues.add(name, "space at region end", "warning", b, tags, [new_rows[-1][0][0]],
                       f"{(bx[3] - ys[-1]) / sp:.1f} line spacings between the last line and the region's lower edge: "
                       f"missing line(s)?", order)
        if ys and (ys[0] - bx[1]) / sp > args.gap + 0.5:
            issues.add(name, "space at region start", "warning", b, tags, [new_rows[0][0][0]],
                       f"{(ys[0] - bx[1]) / sp:.1f} line spacings between the region's upper edge and the first line: "
                       f"missing line(s)?", order)
    # columns with fewer lines than their neighbours
    big = [x for x in rowcounts if x[1] >= 10]
    if len(big) >= 2:
        mx = max(c for _, c, _ in big)
        for b, c, _ in big:
            if c < mx:
                r = issues.add(name, "fewer lines", "warning", b, tags, [],
                               f"{c} lines, other column(s) on the page {mx}: missing line(s)?", order)
                r["_fewer"] = (b.get("ID"), mx - c)


def alignment_checks(pages, W, args, issues):
    for pg in pages:
        tags = pg["tags"]
        main = [l for l in pg["lines"] if l.status != "skipped"]
        aligned = [l for l in main if l.status == "aligned"]
        order = {id(l.elem): ORIG_ORDER.get((pg["name"], l.id), "") for l in pg["lines"]}
        if not main:
            continue
        if len(aligned) < 0.3 * len(main):
            issues.add(pg["name"], "no Bible text", "info", None, tags, [],
                       f"only {len(aligned)} of {len(main)} main lines align with the Bible text "
                       f"(not running text?) - alignment checks skipped", order)
            continue
        for l in main:
            if l.status != "aligned" and len(l.cons) >= 6:
                issues.add(pg["name"], "no text found", "warning", l.block, tags, [l.elem],
                           f"no Bible text placed on this line ({l.status}); HTR: {l.htr}", order)
        by_block = {}
        for l in aligned:
            by_block.setdefault(id(l.block), []).append(l)
        for ls in by_block.values():
            for a, b in zip(ls, ls[1:]):
                if b.span[0] < a.span[0]:
                    issues.add(pg["name"], "text order", "warning", b.block, tags, [a.elem, b.elem],
                               f"text of line {order[id(b.elem)]} ({W.ref(b.span[0])}) comes before that of line "
                               f"{order[id(a.elem)]} ({W.ref(a.span[0])}): order still wrong?", order)
        for l in [l for l in main if l.status in ("aligned", "low") and l.span]:
            extra = (l.span[1] - l.span[0]) - len(l.cons)
            if extra >= max(10, args.extra_text * len(l.cons)):
                issues.add(pg["name"], "too much text", "warning", l.block, tags, [l.elem],
                           f"{l.span[1] - l.span[0]} Bible letters ({W.ref(l.span[0])} - {W.ref(l.span[1] - 1)}) "
                           f"for {len(l.cons)} HTR letters: cramped line, or the text of a missing line "
                           f"after it?", order)


def extra_letters(l):
    return (l.span[1] - l.span[0]) - len(l.cons) if l.span else 0


def refine_with_alignment(pages, W, args, issues):
    """Gaps between lines: a blank line (paragraph break, no text missing) or a missing line
    (the line before it had to take up Bible text the HTR doesn't show)?"""
    lines = {(pg["name"], l.id): l for pg in pages for l in pg["lines"]}
    blank = {}
    for r in issues.rows:
        if "_gap" not in r:
            continue
        a, b = lines.get((r["page_name"], r["_gap"][0])), lines.get((r["page_name"], r["_gap"][1]))
        if not (a and b and a.span and b.span and a.status in ("aligned", "low") and b.status in ("aligned", "low")):
            continue
        ex = extra_letters(a)
        new_verse = W.tok_ref[W.tok_of[b.span[0]]][3] == 1 and W.is_tok_start(b.span[0])
        if ex < max(10, args.extra_text * len(a.cons)) and b.span[0] - a.span[1] <= 2 and new_verse:
            r["issue"], r["action"] = "blank line", "info"
            r["detail"] += (f" - no: no Bible text missing, a new verse ({W.ref(b.span[0])}) starts after it: "
                            f"blank line / open paragraph")
            blank[(r["page_name"], r["_region"])] = blank.get((r["page_name"], r["_region"]), 0) + r["_gap"][2]
        elif ex >= max(10, args.extra_text * len(a.cons)):
            r["issue"] = "missing line"
            r["detail"] += (f" - likely: the line above holds {ex} more Bible letters than the HTR reads "
                            f"({W.ref(a.span[1] - ex) if ex < a.span[1] - a.span[0] else W.ref(a.span[0])} ...)")
    for r in issues.rows:
        if "_fewer" in r and blank.get((r["page_name"], r["_fewer"][0]), 0) >= r["_fewer"][1]:
            r["action"] = "info"
            r["detail"] += " - explained by blank line(s) in this column"


# ----------------------------------------------------------------------------- main
def main():
    ap = ua.build_parser()
    ap.description = __doc__
    for act in ap._actions:  # --version: this tool's version (and the aligner's)
        if act.dest == "version":
            act.version = f"%(prog)s {__version__} (uxlc_align.py {ua.__version__})"
    ap.add_argument("--no-fix", action="store_true", help="only report, don't change the layout")
    ap.add_argument("--row-tol", type=float, default=0.45, help="same row if baselines closer (line spacings, 0.45)")
    ap.add_argument("--gap", type=float, default=1.6, help="report vertical gaps above this (line spacings, 1.6)")
    ap.add_argument("--extra-text", type=float, default=0.35,
                    help="report lines with this much more Bible text than HTR letters (0.35)")
    args = ap.parse_args()
    args.main_only = True
    print(f"uxlc_layout.py {__version__} (uxlc_align.py {ua.__version__})", file=sys.stderr)
    out = Path(args.out)
    stem = out.with_suffix("") if out.suffix.lower() == ".zip" else out

    # 1. geometry: analyse + fix
    issues = Issues()
    files = ua.read_input(args.alto)
    corrected = []
    for name, data in files:
        if not name.lower().endswith(".xml"):
            corrected.append((name, data))
            continue
        try:
            tree = ET.ElementTree(ET.fromstring(data))
        except ET.ParseError:
            corrected.append((name, data))
            continue
        root = tree.getroot()
        if not root.tag.endswith("alto"):
            corrected.append((name, data))
            continue
        ns = root.tag[1:].split("}")[0]
        ET.register_namespace("", ns)
        ET.register_namespace("xsi", "http://www.w3.org/2001/XMLSchema-instance")
        ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
        analyse_page(name, root, args, issues, fix=not args.no_fix)
        buf = io.BytesIO()
        tree.write(buf, encoding="UTF-8", xml_declaration=True)
        corrected.append((name, buf.getvalue()))
    htr_out = Path(f"{stem}_htr_corrected.zip")
    with zipfile.ZipFile(htr_out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in corrected:
            z.writestr(name, data)
    print(f"  corrected HTR ALTO -> {htr_out}", file=sys.stderr)

    # 2. alignment of the corrected layout + checks
    W, index = ua.load_witness(args)
    pages, others = ua.load_pages(corrected)
    ua.align(pages, W, index, args)
    alignment_checks(pages, W, args, issues)
    refine_with_alignment(pages, W, args, issues)
    gt_out = Path(f"{stem}_gt.zip")
    ua.write_outputs(pages, others, W, args, gt_out, True)

    ip = Path(f"{stem}_issues.tsv")
    issues.write(ip)
    from collections import Counter
    c = Counter((r["issue"], r["action"].split(":")[0]) for r in issues.rows)
    print(f"  {len(issues.rows)} issues -> {ip}", file=sys.stderr)
    for (i, a), v in sorted(c.items()):
        print(f"    {v:4d}  {i} ({a})", file=sys.stderr)


if __name__ == "__main__":
    main()