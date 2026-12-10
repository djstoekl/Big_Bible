#!/usr/bin/env python3
"""
uxlc_words_ink.py - set the left and right borders of the word ROIs of a uxlc_align.py word export
(OUT_words.tsv) on the ink of the page image.

Version 1.4 (2026-12-10)
  1.4  right border snapped to the ink: the nearest column within 5 px of the formula border that
       ends the ink of the word (>= 2 dark pixels, followed by 2 empty columns) + 3 px. Fitted on
       911 hand-checked words (p0085, p0370, p0704 regions 1-2): right borders > 4 px off
       13.6 % -> 8.6 %, on each of the three pages. --no-snap = version 1.3.
  1.3  sof pasuq: the colon (׃) after a verse-final word was left out. Now, for words ending with
       U+05C3, a small ink cluster (<= 6 columns) within 18 px left of the border is taken in;
       none found: border 8 px further left. Fitted on 45 verse-final words checked by hand
       (p0085 + p0370): mean error 8.8 -> 2.3 px, > 4 px off 91 % -> 13 %.
  1.2  letter-specific rules, fitted on all 693 words of p0085 + p0370 checked by hand
       (386 corrected, the rest accepted), tested by training on one page and checking the other:
       - words ending with a maqqaf: the left border is found in an ink band starting 0.3 letter
         heights above the hanging line (the maqqaf lies at the top of the letters);
       - words ending with lamed: band starting 0.6 above (the flag), border 2 px further left;
         both may overlap the next word, as in the manuscript (not applied at the end of a line);
       - right border + an offset by the word's first letter (RIGHT_OFFSET: shin +3 ... yod -1.8 px).
       --no-letters = version 1.1.
  1.1  right border from the activations (--right formula, default), fitted on 65 hand-corrected
       words of p0085 (good contrast) and p0370 (weak contrast), mean error 2.2 px (ink: 6.1 px):
           R = f + RA * (p - f) + RB,   capped at p - 1
       f = activation of the word's first letter, p = next activation to the right (last letter of
       the word before); at the start of a line (no p): R = f + RK * letter spacing + RB
       (letter spacing = mean distance between the word's activations, 20 px for one letter).
       RA 0.40, RB 12, RK 0.5. The left border stays on the ink (best: 3.1 px).
       --right ink = version 1.0 behaviour.
  1.0  both borders on the ink

Why
  eScriptorium exports kraken's CTC activations as zero-width Glyphs (one x column per letter,
  somewhere in the left part of the letter, depending on its shape) and spaces as SP boxes that
  run from the space activation to the next letter's activation. uxlc_align.py takes a word from
  the right edge of the SP before it to the left edge of the SP after it; the SP box often lies on
  the first letter of the next word, so the borders are off (mostly too far left).

What it does, per word (glyphs of the word = the Glyphs between its two borders in the HTR line)
  band   = the letter band of the line. kraken's Hebrew "baseline" is the hanging (top) line, so
           from 2 px above it down to 3/4 of the way to the median bottom of the glyph boxes
           (these include the vowels below the letters)
  ink    = columns of the band with dark pixels (Otsu threshold of the line band)
  right  = from the activation of the word's first letter go right through ink until a gap of
           --gap empty columns; not beyond the activation of the last letter of the word before
           (or the end of the line polygon)
  left   = from the activation of the word's last letter go left through ink until a gap of
           --gap empty columns; not beyond the activation of the first letter of the next word
           (or the start of the line polygon)
  border = edge of the ink + --margin px. If no gap is found inside the bounds (touching letters),
           the border is the column with the least ink in the half of the interval next to the
           activation of the last letter of the word on the right (where the two words meet). The word polygon is stretched/shrunk in x to the new borders
           (its shape is kept), word_hpos/width updated; other columns unchanged.

Usage
  python uxlc_words_ink.py WORDS_TSV HTR_ALTO.zip IMAGES_DIR -o NEW_WORDS_TSV [--gap 2 --margin 2]
         [--right formula|ink --ra 0.40 --rb 12 --rk 0.5]
  WORDS_TSV = the space-to-space export of uxlc_align.py (its borders identify the word's glyphs)
"""
__version__ = "1.4"

import argparse, csv, re, sys, zipfile
from collections import defaultdict
from pathlib import Path
import numpy as np
from PIL import Image

csv.field_size_limit(10 ** 9)
TL = re.compile(r'<TextLine\b([^>]*)>(.*?)</TextLine>', re.S)
IT = re.compile(r'<(Glyph|SP)\b[^>]*?\bHPOS="([\d.]+)"[^>]*?\bVPOS="([\d.]+)"[^>]*?\bWIDTH="([\d.]+)"[^>]*?\bHEIGHT="([\d.]+)"')
BAND = 0.75   # letter band = hanging line .. this fraction of the way down to the glyph bottoms
# version 1.2, fitted on all 693 words of p0085 + p0370 checked by hand:
UP = {"maqqaf": 0.3, "lamed": 0.6}      # left border of these words: ink band starts this much higher
LEFT_SHIFT = {"maqqaf": 0, "lamed": -2}  # px added to their left border (lamed flag reaches over the next word)
RIGHT_OFFSET = {"ש": 3.0, "מ": 2.1, "ע": 2.1, "א": 1.4, "ב": 0.7, "ס": -0.5, "ר": -0.5, "פ": -0.5,
                "ל": -0.9, "נ": -1.0, "ו": -1.3, "י": -1.8}   # px added to the right border, by first letter
MAQQAF = "־"
SOF_PASUQ = "׃"
COLON_MAXD, COLON_MAXW, COLON_FALLBACK = 18, 6, 8   # version 1.3, fitted on 45 verse-final words
SNAP_W, SNAP_THR, SNAP_GAP, SNAP_MARGIN = 5, 2, 2, 3   # version 1.4


def snap_right(cnt, x0, nR, first):
    """Nearest column x within SNAP_W of nR (and right of the first activation) where the ink of the
    word ends: >= SNAP_THR dark pixels at x, none in the next SNAP_GAP columns. Return x + margin,
    or nR if there is no such column (touching words)."""
    ink = cnt >= SNAP_THR
    best = None
    for x in range(int(nR - SNAP_W), int(nR + SNAP_W) + 1):
        i = x - x0
        if x > first and 0 <= i < len(ink) - SNAP_GAP and ink[i] and not ink[i + 1:i + 1 + SNAP_GAP].any():
            if best is None or abs(x + SNAP_MARGIN - nR) < abs(best + SNAP_MARGIN - nR):
                best = x
    return best + SNAP_MARGIN if best is not None else nR


def colon_left(cnt, x0, nL, bound):
    """Sof pasuq: the colon after the last letter is a small ink cluster just left of the word.
    From the current left border skip the gap, take one cluster of at most COLON_MAXW columns
    within COLON_MAXD px (not beyond bound = next word's first activation); return its left edge
    - 2, or None if there is none."""
    ink = cnt >= 2
    lim = int(max(bound, nL - COLON_MAXD)) - x0
    i = int(nL) - x0
    if i <= 0 or i > len(ink):
        return None
    while i - 1 > lim and not ink[i - 1]:
        i -= 1
    if i - 1 <= lim:
        return None
    j = i
    while j - 1 > lim and ink[j - 1]:
        j -= 1
    return j + x0 - 2 if 1 <= i - j <= COLON_MAXW else None


def word_kind(t):
    """'maqqaf' if the word ends with a maqqaf, 'lamed' if its last consonant is lamed, else ''."""
    t = t.strip()
    if t.endswith(MAQQAF):
        return "maqqaf"
    cons = [c for c in t if "א" <= c <= "ת"]
    return "lamed" if cons and cons[-1] == "ל" else ""


def first_cons(t):
    return next((c for c in t if "א" <= c <= "ת"), "")


def otsu(a):
    h, _ = np.histogram(a, 256, (0, 256)); h = h.astype(float)
    w = np.cumsum(h); m = np.cumsum(h * np.arange(256)); t = w[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        b = (m[-1] * w / t - m) ** 2 / (w * (t - w))
    return int(np.nanargmax(b))


def line_data(s, img):
    """line_id -> dict(glyphs=[x...] (reading order), sps=[(h, w)], ink=bool array, x0, xmin, xmax)."""
    out = {}
    for m in TL.finditer(s):
        attrs, body = m.group(1), m.group(2)
        lid = re.search(r'\bID="([^"]+)"', attrs)
        bl = re.search(r'BASELINE="([^"]+)"', attrs)
        if not lid or not bl:
            continue
        b = [float(x) for x in bl.group(1).replace(",", " ").split()]
        its = [(k, float(h), float(v), float(w), float(ht)) for k, h, v, w, ht in IT.findall(body)]
        gl = [(h, v + ht) for k, h, v, w, ht in its if k == "Glyph"]
        if not gl:
            continue
        by = float(np.median(b[1::2]))
        bottom = float(np.median([v for _, v in gl]))  # glyph boxes reach down to the vowels
        # kraken's Hebrew "baseline" is the hanging (top) line: the letters lie below it
        y0, y1 = int(max(0, by - 2)), int(by + BAND * (bottom - by))
        poly = re.search(r'<Polygon POINTS="([^"]+)"', body[:2000])
        xs = [float(x) for x in poly.group(1).replace(",", " ").split()[0::2]] if poly else b[0::2]
        x0, x1 = int(max(0, min(xs + b[0::2]))), int(min(img.shape[1], max(xs + b[0::2]) + 1))
        if y1 - y0 < 4 or x1 - x0 < 4:
            continue
        band = img[y0:y1, x0:x1]
        t = otsu(band)
        cnt = (band < t).sum(0)
        # bands reaching higher above the hanging line, for maqqaf and the flag of final lamed
        up = {u: (img[int(max(0, by - u * (bottom - by))):y1, x0:x1] < t).sum(0) for u in set(UP.values())}
        out[lid.group(1)] = {"glyphs": [h for h, _ in gl], "sps": [(h, w) for k, h, v, w, ht in its if k == "SP"],
                             "ink": cnt >= 2, "cnt": cnt, "up": up, "x0": x0, "xmin": x0, "xmax": x1 - 1}
    return out


def walk(ink, x0, start, stop, step, gap):
    """From column start, walk by step through ink; return the last ink column before a run of
    `gap` empty columns, or None if stop is reached first."""
    i, last, empty = start - x0, start - x0, 0
    end = stop - x0
    while (i - end) * step < 0 and 0 <= i < len(ink):
        if ink[i]:
            last, empty = i, 0
        else:
            empty += 1
            if empty >= gap:
                return last + x0
        i += step
    return None


def valley(cnt, x0, start, stop):
    """Column with the least ink strictly between start and stop (the two activations), nearest
    to the middle on ties: where two touching letters are cut."""
    a, b = sorted((int(start) - x0, int(stop) - x0))
    a, b = max(a + 1, 0), min(b - 1, len(cnt) - 1)
    if b < a:
        return None
    seg = cnt[a:b + 1]; mid = (a + b) / 2
    m = seg.min()
    return min((i for i in range(a, b + 1) if cnt[i] == m), key=lambda i: abs(i - mid)) + x0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("words"); ap.add_argument("alto_zip"); ap.add_argument("images", type=Path)
    ap.add_argument("-o", required=True)
    ap.add_argument("--gap", type=int, default=2)
    ap.add_argument("--margin", type=int, default=2)
    ap.add_argument("--right", choices=["formula", "ink"], default="formula")
    ap.add_argument("--ra", type=float, default=0.40)
    ap.add_argument("--rb", type=float, default=12.0)
    ap.add_argument("--rk", type=float, default=0.5)
    ap.add_argument("--no-snap", dest="snap", action="store_false",
                    help="do not snap the right border to the ink (= version 1.3)")
    ap.add_argument("--no-letters", dest="letters", action="store_false",
                    help="no letter-specific rules (= version 1.1)")
    a = ap.parse_args()
    if Path(a.o).exists():
        sys.exit(f"{a.o} exists - choose a new name (earlier outputs are kept)")
    with open(a.words, encoding="utf-8", newline="") as f:
        r = csv.DictReader(f, delimiter="\t"); fields = r.fieldnames; rows = list(r)
    by_page = defaultdict(list)
    for i, row in enumerate(rows):
        by_page[row.get("page", "")].append(i)
    st = defaultdict(int); moved = {"left": [], "right": []}
    z = zipfile.ZipFile(a.alto_zip)
    names = set(z.namelist())
    for pn, (page, idx) in enumerate(sorted(by_page.items())):
        if page not in names:
            st["page not in zip"] += len(idx); continue
        s = z.read(page).decode("utf-8")
        img_name = rows[idx[0]]["image"]
        p = a.images / img_name
        if not p.exists():
            p = next(iter(a.images.glob(Path(img_name).stem + ".*")), None)
        if p is None:
            st["no image"] += len(idx); continue
        img = np.asarray(Image.open(p).convert("L"))
        lines = line_data(s, img)
        for i in idx:
            row = rows[i]
            v = row.get("word_polygon", "").split()
            L = lines.get(row.get("line_id"))
            if len(v) < 6 or L is None:
                st["skipped"] += 1; continue
            pts = [(float(v[k]), float(v[k + 1])) for k in range(0, len(v) - 1, 2)]
            ox0, ox1 = min(p[0] for p in pts), max(p[0] for p in pts)
            g = L["glyphs"]
            own = [x for x in g if ox0 - 1 <= x <= ox1 + 1]
            # glyphs that are really inside the old box: exclude those in the SP areas at its edges
            sp_in = [(h, w) for h, w in L["sps"] if ox0 - 1 <= h <= ox1 + 1]
            own = [x for x in own if not any(h <= x <= h + w and (abs(h - ox0) <= 1 or abs(h + w - ox1) <= 1) for h, w in sp_in)] or own
            if not own:
                st["no glyph"] += 1; continue
            first, last = max(own), min(own)
            right_bound = min([x for x in g if x > first] or [L["xmax"]])
            left_bound = max([x for x in g if x < last] or [L["xmin"]])
            ink, x0 = L["ink"], L["x0"]
            kind = word_kind(row.get("transcription", "")) if a.letters else ""
            if not any(x < last for x in g):
                kind = ""   # end of the line: the higher band would pick up strokes of the line above
            R = walk(ink, x0, int(first), int(right_bound), +1, a.gap)
            if kind:   # maqqaf / final lamed: their strokes lie at or above the hanging line
                cu = L["up"][UP[kind]]
                Lf = walk(cu >= 2, x0, int(last), int(left_bound), -1, a.gap)
                vL = valley(cu, x0, last, (last + left_bound) / 2) if Lf is None else None
                st["left " + kind] += 1
            else:
                Lf = walk(ink, x0, int(last), int(left_bound), -1, a.gap)
                vL = valley(L["cnt"], x0, last, (last + left_bound) / 2) if Lf is None else None
            # touching words: cut at the thinnest column. The junction lies in the half next to the
            # activation of the last letter of the word on the right (activations sit in the left
            # part of letters), i.e. near right_bound for R and near `last` for L.
            vR = valley(L["cnt"], x0, (first + right_bound) / 2, right_bound) if R is None else None
            if a.right == "formula":
                prev = [x for x in g if x > first]
                if prev:
                    nR = min(first + a.ra * (min(prev) - first) + a.rb, min(prev) - 1)
                    st["right formula"] += 1
                else:
                    sp = (first - last) / (len(own) - 1) if len(own) > 1 else 20.0
                    nR = first + a.rk * sp + a.rb
                    st["right formula, line start"] += 1
                if a.letters:
                    nR += RIGHT_OFFSET.get(first_cons(row.get("transcription", "")), 0.0)
                if a.snap:
                    s0 = nR
                    nR = snap_right(L["cnt"], x0, nR, first)
                    st["right snapped to ink" if nR != s0 else "right not snapped"] += 1
            else:
                nR = R + a.margin if R is not None else (vR if vR is not None else right_bound)
                st["right on ink" if R is not None else "right at valley" if vR is not None else "right at bound"] += 1
            nL = Lf - a.margin if Lf is not None else (vL if vL is not None else left_bound)
            if kind:
                nL += LEFT_SHIFT[kind]
            if a.letters and row.get("transcription", "").rstrip().endswith(SOF_PASUQ):
                c = colon_left(L["cnt"], x0, nL, left_bound)
                nL = c if c is not None else nL - COLON_FALLBACK
                st["sof pasuq colon found" if c is not None else "sof pasuq, fixed shift"] += 1
            st["left on ink" if Lf is not None else "left at valley" if vL is not None else "left at bound"] += 1
            if nR - nL < 3:
                st["too narrow, kept"] += 1; continue
            moved["right"].append(nR - ox1); moved["left"].append(nL - ox0)
            sc = (nR - nL) / (ox1 - ox0) if ox1 > ox0 else 1.0
            npts = [(nL + (x - ox0) * sc, y) for x, y in pts]
            row["word_polygon"] = " ".join(f"{int(round(x))} {int(round(y))}" for x, y in npts)
            row["word_hpos"] = int(round(nL)); row["word_width"] = int(round(nR - nL))
        if pn % 100 == 0:
            print(f"  {pn}/{len(by_page)} pages", flush=True)
    with open(a.o, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fields, delimiter="\t", lineterminator="\n"); w.writeheader(); w.writerows(rows)
    q = lambda xs: [round(float(np.percentile(xs, p)), 1) for p in (10, 25, 50, 75, 90)] if xs else []
    print(dict(st))
    print("shift of right border (px, + = to the right) p10 p25 p50 p75 p90:", q(moved["right"]))
    print("shift of left  border (px, + = to the right) p10 p25 p50 p75 p90:", q(moved["left"]))
    print(f"-> {a.o}")


if __name__ == "__main__":
    main()
