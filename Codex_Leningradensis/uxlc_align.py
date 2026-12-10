#!/usr/bin/env python3
"""
uxlc_align.py - align unvocalized HTR transcriptions (eScriptorium ALTO export) with the
vocalized UXLC text, line by line, and write ALTO files carrying the vocalized text.
A stand-in for eScriptorium's passim-based "Align" when the witness is pointed.

Version 1.6 (2026-11-11)
  1.6  code split into reusable parts (used by uxlc_layout.py); no change in results
  1.5  --main-only (only main-text regions and line types); report gives line order,
       region and line types
  1.4  no Bible word for two lines: start/end-of-text costs, re-decoding rounds for text
       claimed twice, final guard ('duplicate'); a book given twice in the witness is used once
  1.3  sequence decoding (Viterbi) with candidates passed between neighbouring lines;
       book boundaries; options --jump, --back-jump, --skip, --window, --book-jump ...
  1.2  word export OUT_words.tsv (improved word ROIs, line and region data)
  1.1  real eScriptorium exports: ⟦...⟧ notes, word-level Strings, words.tsv as witness
  1.0  first version

How it works
  1. The UXLC books are reduced to a string of consonants (ketiv; final letters folded),
     each consonant remembering its fully pointed form and its book/chapter/verse/word.
  2. Every HTR line is reduced the same way (points, punctuation, spaces dropped) and gets
     candidate places in the Bible: from shared 5-letter n-grams, plus the places where the
     candidates of the previous lines end and of the next lines start (passed on in both
     directions). A Viterbi pass over the whole manuscript then picks one place (or none) per
     line: continuing the text is cheap, jumps are expensive, jumps back (re-using text)
     more so, skipping a line (masora, colophon) costs a little, going from one book's end to
     another book's start is cheap (manuscript book order may differ from the witness).
     So a formulaic line (ויולד בנים ובנות, וידבר יהוה אל משה לאמר, Num 7) stays where its
     neighbours are. Consecutive lines that continue each other form a "run".
  3. Each run is aligned to its Bible passage with Levenshtein (rapidfuzz); line breaks
     are then snapped to word boundaries.
     Finally no piece of the Bible is given to two manuscript lines: the weaker one is
     marked 'duplicate' and keeps its HTR text.
  4. The vocalized text for each line is written into a copy of the ALTO file
     (line IDs and geometry untouched -> re-import into eScriptorium as a new
     transcription layer), plus a TSV report of every line.

Output modes (--mode)
  witness   (default) the UXLC text of the passage covered by the line, as is
  transfer  the HTR line "vocalized": letters the HTR has but UXLC lacks (e.g. plene
            spellings) are kept unpointed, letters UXLC has but the line lacks are dropped

Usage
  pip install rapidfuzz
  python uxlc_align.py ALTO_ZIP_OR_DIR UXLC_DIR -o OUT [--books Gen Exod ...]
         [--mode witness|transfer] [--marks all|vowels|none] [--regions MainZone ...]

  ALTO_ZIP_OR_DIR  eScriptorium ALTO export (.zip, or a folder of .xml files)
  UXLC_DIR         folder with the UXLC book files (01_Genesis.xml ...), or the words.tsv
                   made by uxlc_extract.py (its pointing - e.g. --vowels - is used as is)
  -o OUT           output .zip (if input is a zip) or folder; report goes to OUT_report.tsv
  --books          restrict the witness to these books (name, abbrev or number) - faster,
                   fewer false matches
  --marks          all = vowels + accents (default), vowels = no cantillation, none = consonants
  --main-only      only align lines in main-text regions (Main, MainLeft, MainRight, MainZone) whose
                   line type is a main type (Main, MainLeft, MainRight, DefaultLine or none); margin,
                   paratext, NotMain ... lines are 'skipped'. Change the lists with --main-regions and
                   --main-line-types (exact names)
  --regions        only align lines in text blocks whose eScriptorium region type contains one
                   of these labels (e.g. MainZone); other lines are left untouched
  --min-sim        lines aligned with lower similarity keep their HTR text (default 0.5)
  --unmatched      keep (default) or empty: what to write for lines that were not aligned
  --drop-notes     ⟦...⟧ notes in the HTR (marginal masora etc.) are ignored for matching and,
                   by default, copied to the start/end of the output line; this drops them

Word export (OUT_words.tsv; --no-word-export to skip, --all-words to list the whole witness)
  The words.tsv columns (book, chapter, verse, word, transcription) extended per word with:
  htr (HTR letters aligned to the word), page, image, word_polygon + word_hpos/vpos/width/height
  (improved ROI: convex hull of the glyph polygons improved with the algorithm of
  improve_glyph_and_word_boundaries.py, for the glyphs aligned to this word - so it also works
  when the HTR merged or split words), line_id, line_order (on the page), line_order_in_region,
  line_polygon, line_baseline, line_type, region_id, region_type, region_order (right to left),
  region_polygon. A word broken over two lines gets one row per line.
"""
__version__ = "1.6"

import argparse
import io
import re
import sys
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET

import math

try:
    from rapidfuzz import fuzz
    from rapidfuzz.distance import Levenshtein
    from shapely.geometry import LineString, MultiPoint
except ImportError:
    sys.exit("This script needs rapidfuzz and shapely:  pip install rapidfuzz shapely")

FINALS = str.maketrans("ךםןףץ", "כמנפצ")
LIGATURES = {"װ": "וו", "ױ": "וי", "ײ": "יי", "ﭏ": "אל"}
CANTILLATION = re.compile("[֑-֯]")
MAQAF = "־"
NOTE = re.compile("⟦[^⟧]*(?:⟧|$)")


def is_letter(c):
    return "א" <= c <= "ת"


def htr_letters(s):
    """Hebrew letters of an HTR line (points, punctuation, spaces dropped; presentation forms
    and ligatures decomposed). Returns the letters as written (final forms kept)."""
    for k, v in LIGATURES.items():
        s = s.replace(k, v)
    s = unicodedata.normalize("NFD", s)  # e.g. U+FB2A shin-with-dot -> shin + dot
    return [c for c in s if is_letter(c)]


def render(text, marks):
    if marks == "vowels":
        return CANTILLATION.sub("", text)
    if marks == "none":
        return "".join(c for c in text if unicodedata.category(c) != "Mn" and c != "͏")
    return text


# ----------------------------------------------------------------------------- witness
class Witness:
    """UXLC text as a consonant string + per-consonant pointed clusters."""

    def __init__(self, uxlc_dir, books=None):
        self.clusters = []   # pointed text of each consonant (+ following marks/punctuation)
        self.tok_of = []     # token index of each consonant
        self.tok_start = []  # first consonant index of each token
        self.tok_sep = []    # separator after the token ("" after maqaf, else " ")
        self.tok_ref = []    # (book, chapter, verse, word number)
        self.tok_text = []   # the word as given in the witness
        letters = []

        files = []
        for f in (Path(uxlc_dir).glob("*.xml") if Path(uxlc_dir).is_dir() else []):
            names = ET.parse(f).getroot().find("./tanach/book/names")
            if names is None:
                continue
            ids = {names.findtext(t, "").strip().lower() for t in ("name", "abbrev", "number", "filename")}
            if books and not ids & {b.lower() for b in books}:
                continue
            files.append((int(names.findtext("number")), f))
        if Path(uxlc_dir).is_file():  # words.tsv from uxlc_extract.py
            self._load_tsv(uxlc_dir, books, letters)
            self.string = "".join(letters)
            return
        if not files:
            sys.exit(f"No UXLC books found in {uxlc_dir}" + (f" matching {books}" if books else ""))
        by_num = {}
        for num, f in sorted(files, key=lambda x: (x[0], len(x[1].name), x[1].name)):
            if num in by_num:
                print(f"WARNING: book {num} found twice - using {by_num[num].name}, ignoring {f.name}", file=sys.stderr)
            else:
                by_num[num] = f
        files = sorted(by_num.items())

        for _, f in files:
            book = ET.parse(f).getroot().find("./tanach/book")
            abbr = book.findtext("./names/name")  # same book names as uxlc_extract.py's words.tsv
            for c in book.findall("c"):
                for v in c.findall("v"):
                    wnum = 0
                    for el in v:
                        if el.tag not in ("w", "k"):  # <q> (qere) is not written in the MS
                            continue
                        wnum += 1
                        text = (el.text or "") + "".join(x.tail or "" for x in el)  # drop <x> notes
                        text = text.strip()
                        self._add_token(text, (abbr, c.get("n"), v.get("n"), wnum), letters)
        self.string = "".join(letters)

    def _load_tsv(self, path, books, letters):
        wanted = {b.lower() for b in books} if books else None
        with open(path, encoding="utf-8") as f:
            header = f.readline().rstrip("\n").split("\t")
            col = {h: i for i, h in enumerate(header)}
            typ = col.get("type")
            seen, repeated = set(), Counter()
            for row in f:
                r = row.rstrip("\n").split("\t")
                if wanted and r[col["book"]].lower() not in wanted:
                    continue
                if typ is not None and r[typ] == "q":
                    continue
                key = (r[col["book"]], r[col["chapter"]], r[col["verse"]], r[col["word"]])
                if key in seen:  # e.g. a book extracted twice
                    repeated[key[0]] += 1
                    continue
                seen.add(key)
                self._add_token(r[col["transcription"]].strip(),
                                (r[col["book"]], r[col["chapter"]], r[col["verse"]], int(r[col["word"]])), letters)
        for b, cnt in repeated.items():
            print(f"WARNING: {path}: {cnt} words of {b} occur twice in the file - repeats ignored", file=sys.stderr)
        if not self.tok_start:
            sys.exit(f"No words read from {path}" + (f" for {books}" if books else ""))

    def _add_token(self, text, ref, letters):
        clusters, prefix = [], ""
        for ch in text:
            if is_letter(ch):
                clusters.append(prefix + ch)
                prefix = ""
            elif clusters:
                clusters[-1] += ch
            else:
                prefix += ch
        if not clusters:  # token without letters: hang it on the previous consonant
            if self.clusters:
                self.clusters[-1] += prefix
            return
        t = len(self.tok_start)
        self.tok_start.append(len(self.clusters))
        self.tok_sep.append("" if text.endswith(MAQAF) else " ")
        self.tok_ref.append(ref)
        self.tok_text.append(text)
        for cl in clusters:
            letters.append(cl[-1] if is_letter(cl[-1]) else next(c for c in cl if is_letter(c)))
            self.clusters.append(cl)
            self.tok_of.append(t)
        # fold final forms in the matching string
        letters[-len(clusters):] = [l.translate(FINALS) for l in letters[-len(clusters):]]

    def is_tok_start(self, j):
        return j < len(self.tok_of) and self.tok_start[self.tok_of[j]] == j

    def tok_end(self, j):
        t = self.tok_of[j]
        return self.tok_start[t + 1] if t + 1 < len(self.tok_start) else len(self.tok_of)

    def ref(self, j):
        b, c, v, w = self.tok_ref[self.tok_of[j]]
        return f"{b} {c}:{v}.{w}"

    def render_span(self, s, e, marks):
        out = []
        for j in range(s, e):
            out.append(render(self.clusters[j], marks))
            if j + 1 < e and self.tok_of[j + 1] != self.tok_of[j]:
                out.append(self.tok_sep[self.tok_of[j]])
        return "".join(out).strip()

    def build_index(self, k):
        idx = {}
        s = self.string
        for i in range(len(s) - k + 1):
            idx.setdefault(s[i:i + k], []).append(i)
        return idx


# ----------------------------------------------------------------------------- ALTO I/O
class Line:
    def __init__(self, page, elem, strings, block_labels):
        self.page, self.elem, self.strings = page, elem, strings
        self.id = elem.get("ID", "")
        self.htr = " ".join(s.get("CONTENT", "") for s in strings).strip()
        # ⟦...⟧ = marginal/editorial notes transcribed in the line: not part of the text
        self.notes_before, self.notes_after = [], []
        text = self.htr
        for m in NOTE.finditer(self.htr):
            (self.notes_before if not htr_letters(self.htr[:m.start()]) else self.notes_after).append(m.group().strip())
        text = NOTE.sub(" ", text)
        self.orig = htr_letters(text)
        self.cons = "".join(self.orig).translate(FINALS)
        self.labels = block_labels
        self.refs = self._letter_refs()  # (String, Glyph or None) of every letter in self.orig
        self.d = None          # estimated start in witness
        self.pending = False   # added to a run without being located itself
        self.status, self.sim, self.out, self.span, self.pairs = "unmatched", 0.0, None, None, None
        self.block, self.order, self.order_in_block = None, 0, 0

    def _letter_refs(self):
        refs, in_note = [], False
        for s in self.strings:
            glyphs = [g for g in s.iter() if g.tag.endswith("Glyph")]
            units = [(g.get("CONTENT", ""), g) for g in glyphs] if glyphs else [(c, None) for c in s.get("CONTENT", "")]
            for content, g in units:
                for ch in content:
                    if ch == "⟦":
                        in_note = True
                    elif ch == "⟧":
                        in_note = False
                    elif not in_note:
                        refs += [(s, g)] * len(htr_letters(ch))
        return refs if len(refs) == len(self.orig) else None


def read_input(path):
    """Return list of (name, bytes) in export order."""
    p = Path(path)
    if p.is_file() and zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            return [(n, z.read(n)) for n in z.namelist() if not n.endswith("/")]
    files = sorted(p.glob("*.xml"), key=lambda f: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", f.name)])
    return [(f.name, f.read_bytes()) for f in files]


def parse_alto(name, data):
    try:
        tree = ET.ElementTree(ET.fromstring(data))
    except ET.ParseError:
        return None
    root = tree.getroot()
    if not root.tag.endswith("alto"):
        return None
    ns = root.tag[1:].split("}")[0] if root.tag.startswith("{") else ""
    q = (lambda t: f"{{{ns}}}{t}") if ns else (lambda t: t)
    tags = {t.get("ID"): t.get("LABEL", "") for t in root.iter(q("OtherTag"))}
    lines, blocks = [], []
    for block in root.iter(q("TextBlock")):
        blocks.append(block)
        labels = [tags.get(r, r) for r in block.get("TAGREFS", "").split()]
        for i, tl in enumerate(block.findall(q("TextLine"))):
            l = Line(name, tl, tl.findall(q("String")), labels)
            l.block, l.order, l.order_in_block = block, len(lines) + 1, i + 1
            lines.append(l)
    return {"name": name, "tree": tree, "ns": ns, "q": q, "lines": lines, "blocks": blocks, "tags": tags}


def set_line_text(page, line, text):
    q, tl = page["q"], line.elem
    strings = line.strings
    if strings:
        first = strings[0]
        for s in strings[1:]:
            tl.remove(s)
        for t in ("SP", "HYP"):
            for el in tl.findall(q(t)):
                tl.remove(el)
        for g in list(first):  # Glyph children no longer match the text
            first.remove(g)
        first.set("CONTENT", text)
        first.attrib.pop("WC", None)
        if len(strings) > 1:  # one String for the whole line -> give it the line's box
            for a in ("HPOS", "VPOS", "WIDTH", "HEIGHT"):
                if tl.get(a) is not None:
                    first.set(a, tl.get(a))
        line.strings = [first]
    else:
        s = ET.SubElement(tl, q("String"))
        for a in ("HPOS", "VPOS", "WIDTH", "HEIGHT"):
            if tl.get(a) is not None:
                s.set(a, tl.get(a))
        s.set("CONTENT", text)


# ----------------------------------------------------------------------------- alignment
def locate(cons, index, k, maxocc, ncand=5):
    """Candidate start positions of a line in the witness: list of (score, d)."""
    votes = Counter()
    for i in range(len(cons) - k + 1):
        post = index.get(cons[i:i + k])
        if post and len(post) <= maxocc:
            for p in post:
                votes[p - i] += 1
    if not votes:
        return []
    scored = []
    # windowed sum over +-6 (tolerates HTR insertions/deletions inside the line)
    win = Counter()
    for d in votes:
        win[d] = sum(votes.get(x, 0) for x in range(d - 6, d + 7))
    for d in sorted(votes, key=lambda x: (-win[x], -votes[x], x)):
        if all(abs(d - e) > 30 for _, e in scored):
            scored.append((win[d], d))
        if len(scored) == ncand:
            break
    return scored


# ---- sequence decoding ------------------------------------------------------------------
# Every line gets candidate placements (start, end, sim):
#   * from n-gram voting (where in the Bible could this line be?)
#   * passed on from its neighbours: "just after where the previous line's candidates end"
#     and "just before where the next line's candidates start" (chained forward and backward,
#     so that a formulaic line - ויולד בנים ובנות, וידבר יהוה אל משה לאמר - is also tried at
#     the place where the surrounding text actually is)
# Then a Viterbi pass picks one candidate (or none) per line for the whole manuscript:
# continuing the text is almost free, jumps are expensive, jumps back (re-using text) more so,
# skipping a line (masora, colophon, headings) costs a little; moving from the end of one book
# to the beginning of another is cheap in either direction (manuscript book order may differ).

def score_at(cons, W, lo, hi):
    """Best placement of the line inside W.string[lo:hi] -> (sim 0..1, start, end) or None."""
    lo, hi = max(0, lo), min(len(W.string), hi)
    if hi - lo < len(cons):
        hi = min(len(W.string), lo + len(cons))
        lo = max(0, hi - len(cons))
    if hi <= lo or not cons:
        return None
    r = fuzz.partial_ratio_alignment(cons, W.string[lo:hi])
    if r is None:
        return None
    return (r.score / 100.0, lo + r.dest_start, lo + r.dest_end)


def _add_cand(cands, c, limit):
    if c is None:
        return
    for i, o in enumerate(cands):
        if abs(o[1] - c[1]) <= 6:  # same place: keep the better one
            if c[0] > o[0]:
                cands[i] = c
            return
    cands.append(c)
    if len(cands) > limit:
        cands.sort(key=lambda x: -x[0])
        del cands[limit:]


def gather_candidates(lines, W, index, args):
    n = len(lines)
    cands = [[] for _ in lines]
    for i, ln in enumerate(lines):
        L = len(ln.cons)
        if L >= args.k:
            for _, d in locate(ln.cons, index, args.k, args.max_occ, args.cands):
                _add_cand(cands[i], score_at(ln.cons, W, d - 15, d + L + 15), args.max_cands)
    good = lambda c: c[0] >= args.prop_sim
    # forward: continue after the previous line(s)
    for i, ln in enumerate(lines):
        L = len(ln.cons)
        if L < 2:
            continue
        skipped = 0
        for j in range(i - 1, max(-1, i - 4), -1):
            src = [c for c in cands[j] if good(c)]
            if src:
                for c in src:
                    _add_cand(cands[i], score_at(ln.cons, W, c[2] - 8, c[2] + L + 12 + L // 3 + skipped), args.max_cands)
                break
            skipped += int(1.3 * len(lines[j].cons)) + 10
    # backward: end where the next line(s) start
    for i in range(n - 1, -1, -1):
        ln, L = lines[i], len(lines[i].cons)
        if L < 2:
            continue
        skipped = 0
        for j in range(i + 1, min(n, i + 4)):
            src = [c for c in cands[j] if good(c)]
            if src:
                for c in src:
                    _add_cand(cands[i], score_at(ln.cons, W, c[1] - L - 12 - L // 3 - skipped, c[1] + 8), args.max_cands)
                break
            skipped += int(1.3 * len(lines[j].cons)) + 10
    for i, ln in enumerate(lines):  # drop hopeless candidates
        cands[i] = [c for c in cands[i] if c[0] >= args.min_cand_sim]
    return cands


def decode(lines, W, cands, args):
    """Viterbi over the manuscript lines. Returns per line (cand or None, link) where link is
    'cont' if the line continues the text of the previous aligned line, else 'jump'."""
    import bisect
    n = len(lines)
    book_starts = [W.tok_start[t] for t in range(len(W.tok_start))
                   if t == 0 or W.tok_ref[t][0] != W.tok_ref[t - 1][0]]
    book_starts.append(len(W.string))

    def near_book_start(p):
        k = bisect.bisect_right(book_starts, p) - 1
        return k >= 0 and p - book_starts[k] <= args.book_slack

    def near_book_end(p):
        k = bisect.bisect_left(book_starts, p)
        return k < len(book_starts) and book_starts[k] - p <= args.book_slack

    INF = float("inf")
    emit = lambda c: 2.0 * (1.0 - c[0])
    best = [[INF] * len(cands[i]) for i in range(n)]
    back = [[None] * len(cands[i]) for i in range(n)]   # (j, a, link) or None (= path starts here)
    ends_sorted = []                                    # per line: candidates sorted by end
    minline = [(INF, None)] * n                          # per line: (best cost, a)
    restart = (0.0, None)                                # best cost of a path that skips up to here
    lens = [len(l.cons) for l in lines]
    for i in range(n):
        if i > 0:
            # restart through lines older than the window
            o = i - args.window - 1
            if o >= 0 and minline[o][0] < INF:
                v = minline[o][0] + args.skip * (i - o - 1)
                rv = restart[0] + args.skip
                restart = (v, (o, minline[o][1])) if v < rv else (rv, restart[1])
            elif o < 0:
                restart = (args.skip * i, None)
            else:
                restart = (restart[0] + args.skip, restart[1])
        for b, cb in enumerate(cands[i]):
            s_b = cb[1]
            e = emit(cb)
            bstart = near_book_start(s_b)
            # path starting here: free at a book start, else half a jump (no free quotations)
            start_cost = 0.0 if bstart else args.jump / 2
            bv, bp = restart[0] + (args.jump if restart[1] else start_cost) + e, \
                (restart[1][0], restart[1][1], "jump") if restart[1] else None
            gap_allow = 0
            for j in range(i - 1, max(-1, i - args.window - 1), -1):
                sk = args.skip * (i - j - 1)
                if minline[j][0] < INF:
                    # continuation: candidates of line j ending close to s_b
                    es = ends_sorted[j]
                    lo = bisect.bisect_left(es, (s_b - 12 - int(1.3 * gap_allow) - 25,))
                    for q in range(lo, len(es)):
                        e_a, a = es[q]
                        if e_a > s_b + 12:
                            break
                        g = s_b - e_a
                        t = 0.004 * max(0, abs(g) - 3)
                        v = best[j][a] + sk + t + e
                        if v < bv:
                            bv, bp = v, (j, a, "cont")
                    # jump from the best candidate of line j
                    a = minline[j][1]
                    e_a = cands[j][a][2]
                    if bstart and near_book_end(e_a):
                        t = args.book_jump
                    else:
                        t = args.back_jump if e_a > s_b + 12 else args.jump
                    v = minline[j][0] + sk + t + e
                    if v < bv:
                        bv, bp = v, (j, a, "jump")
                    if bstart:  # any candidate of line j at a book end
                        for a2, ca in enumerate(cands[j]):
                            if near_book_end(ca[2]):
                                v = best[j][a2] + sk + args.book_jump + e
                                if v < bv:
                                    bv, bp = v, (j, a2, "jump")
                gap_allow += lens[j] + 10
            best[i][b], back[i][b] = bv, bp
        ends_sorted.append(sorted((c[2], a) for a, c in enumerate(cands[i])))
        if cands[i]:
            a = min(range(len(cands[i])), key=lambda x: best[i][x])
            minline[i] = (best[i][a], a)
    # best end: last aligned line + skipping the rest; ending elsewhere than at a book end
    # costs half a jump (so a quotation in a final colophon isn't free)
    endv, endp = args.skip * n, None
    for i in range(n):
        for a, c in enumerate(cands[i]):
            if best[i][a] < INF:
                v = best[i][a] + args.skip * (n - 1 - i) + (0.0 if near_book_end(c[2]) else args.jump / 2)
                if v < endv:
                    endv, endp = v, (i, a)
    choice = [(None, None)] * n
    cur = endp
    while cur is not None:
        i, a = cur
        bp = back[i][a]
        choice[i] = (cands[i][a], bp[2] if bp else "jump")
        cur = (bp[0], bp[1]) if bp else None
    return choice


def _runs_from_choice(lines, choice):
    for ln in lines:
        ln.d, ln.pending, ln.cand = None, False, None
    runs, cur, pending = [], [], []
    for i, (ln, (c, link)) in enumerate(zip(lines, choice)):
        if c is None:
            if cur:
                pending.append(ln)
            continue
        ln.d, ln.cand, ln.idx = c[1], c, i
        if cur and link == "cont":
            for p in pending:
                p.pending = True
            cur.extend(pending)
            cur.append(ln)
        else:
            if cur:
                runs.append(cur)
            cur = [ln]
        pending = []
    if cur:
        runs.append(cur)
    return runs


def _run_priority(run):
    located = [l for l in run if l.cand]
    return (-len(located), -sum(l.cand[0] for l in located) / max(len(located), 1))


def _resolve_conflicts(runs, W, cands):
    """Bible text claimed by two passages goes to the longer passage (the running text);
    the other passage's lines lose their candidates there. Returns True if anything changed."""
    owner = [0] * (len(W.string) + 1)
    changed = False
    for rid, run in enumerate(sorted(runs, key=_run_priority), 1):
        for l in run:
            if not l.cand:
                continue
            s, e = l.cand[1], l.cand[2]
            other = sum(1 for p in range(s, e) if owner[p] not in (0, rid))
            if other > max(4, 0.25 * (e - s)):
                # banned: every candidate of this line that sits mostly on text owned by others
                keep = []
                for c in cands[l.idx]:
                    o = sum(1 for p in range(c[1], c[2]) if owner[p] not in (0, rid))
                    if o <= max(4, 0.25 * (c[2] - c[1])):
                        keep.append(c)
                cands[l.idx][:] = keep
                changed = True
                continue
            for p in range(s, e):
                if owner[p] == 0:
                    owner[p] = rid
    return changed


def build_runs(lines, W, index, args):
    cands = gather_candidates(lines, W, index, args)
    for rnd in range(args.rounds + 1):
        choice = decode(lines, W, cands, args)
        runs = _runs_from_choice(lines, choice)
        if rnd == args.rounds or not _resolve_conflicts(runs, W, cands):
            break
        print(f"  round {rnd + 2}: re-decoding lines that took text already used elsewhere", file=sys.stderr)
    for rid, run in enumerate(sorted(runs, key=_run_priority), 1):
        for l in run:
            l.run_id, l.run_len = rid, len(run)
    return runs


def dedupe(lines, W, args):
    """Final guarantee that no Bible word goes to two manuscript lines. Passages are served
    in order of length (the running text first); a line overlapping text that another passage
    already has is trimmed to its own words, or marked 'duplicate' (keeps its HTR text)."""
    owner = [0] * (len(W.string) + 1)
    todo = [l for l in lines if l.status == "aligned" and l.span]
    for l in sorted(todo, key=lambda l: (getattr(l, "run_id", 10 ** 9), -l.sim)):
        rid = getattr(l, "run_id", 0) or -1
        s, e = l.span
        taken = [owner[p] not in (0, rid) for p in range(s, e)]
        if any(taken):
            free = [p for p, t in zip(range(s, e), taken) if not t]
            contiguous = free and free[-1] - free[0] + 1 == len(free)
            if len(free) < 0.5 * (e - s) or not contiguous:
                l.status, l.out = "duplicate", None
                continue
            s, e = free[0], free[-1] + 1
            if not W.is_tok_start(s):  # whole words only
                s = W.tok_end(s)
            if e < len(W.tok_of) and not W.is_tok_start(e):
                e = W.tok_start[W.tok_of[e]]
            if e <= s:
                l.status, l.out = "duplicate", None
                continue
            l.span = (s, e)
            if args.mode == "witness":
                l.out = W.render_span(s, e, args.marks)
            else:
                l.out = transfer_text(l, [p for p in l.pairs if p[1] is None or s <= p[1] < e], W, args.marks)
            if not args.drop_notes:
                l.out = " ".join(l.notes_before + [l.out] + l.notes_after)
        for p in range(s, e):
            if owner[p] == 0:
                owner[p] = rid


def semiglobal(a, b):
    """Best alignment of all of a against a substring of b (unit costs).
    Returns (cost, start, end) in b; ties -> latest start, earliest end."""
    m = len(b)
    prev, pst = [0] * (m + 1), list(range(m + 1))
    for i in range(1, len(a) + 1):
        cur, cst = [i] + [0] * m, [0] * (m + 1)
        ai = a[i - 1]
        for j in range(1, m + 1):
            best = (prev[j - 1] + (ai != b[j - 1]), -pst[j - 1])
            up = (prev[j] + 1, -pst[j])
            left = (cur[j - 1] + 1, -cst[j - 1])
            if up < best:
                best = up
            if left < best:
                best = left
            cur[j], cst[j] = best[0], -best[1]
        prev, pst = cur, cst
    end = min(range(m + 1), key=lambda j: (prev[j], j))
    return prev[end], pst[end], end


def align_run(run, W, pad=20):
    """Levenshtein-align the concatenated run against its witness window.
    Returns per-line list of (h_index_in_line or None, witness index or None, is_equal)."""
    R = "".join(l.cons for l in run)
    # exact passage start/end from the first/last line (free end gaps), so that the
    # global alignment of the whole run doesn't have to swallow padding
    f, l = run[0], run[-1]
    a = max(0, f.d - pad)
    ws = a + semiglobal(f.cons, W.string[a:f.d + len(f.cons) + pad])[1]
    a = max(0, l.d - pad)
    we = a + semiglobal(l.cons, W.string[a:l.d + len(l.cons) + pad])[2]
    if we <= ws:
        we = min(len(W.string), ws + len(R))
    owner, off = [], []
    for li, l in enumerate(run):
        owner += [li] * len(l.cons)
        off += list(range(len(l.cons)))
    pairs = [[] for _ in run]
    gap = []  # witness-only stretches waiting for the next HTR letter
    last_li = None
    for tag, i1, i2, j1, j2 in Levenshtein.opcodes(R, W.string[ws:we]):
        if tag in ("equal", "replace"):
            for t in range(i2 - i1):
                li = owner[i1 + t]
                pairs[li].append((off[i1 + t], ws + j1 + t, tag == "equal"))
                last_li = li
        elif tag == "delete":  # letters only in the HTR
            for t in range(i2 - i1):
                li = owner[i1 + t]
                pairs[li].append((off[i1 + t], None, False))
                last_li = li
        else:  # "insert": letters only in the witness; inside a line they belong to it
            for t in range(j2 - j1):
                if last_li is not None:
                    pairs[last_li].append((None, ws + j1 + t, False))
    # witness-only letters trailing a line belong to the gap between lines -> drop them from the line
    for p in pairs:
        while p and p[-1][0] is None:
            p.pop()
    return pairs


def snap_boundaries(run, pairs, W):
    """Witness span [s, e) for each line of a run, line breaks snapped to word boundaries."""
    firsts = [next((w for h, w, _ in p if w is not None and h is not None), None) for p in pairs]
    lasts = [next((w for h, w, _ in reversed(p) if w is not None and h is not None), None) for p in pairs]
    idx = [i for i, f in enumerate(firsts) if f is not None]
    spans = [None] * len(run)
    if not idx:
        return spans
    starts, ends = {}, {}
    s0 = firsts[idx[0]]
    if not W.is_tok_start(s0) and s0 - W.tok_start[W.tok_of[s0]] <= 2:
        s0 = W.tok_start[W.tok_of[s0]]
    starts[idx[0]] = s0
    for a_i, b_i in zip(idx, idx[1:]):
        a, b = lasts[a_i] + 1, firsts[b_i]
        if b < a:
            b = a
        cand = [j for j in range(a, b + 1) if W.is_tok_start(j)]
        if not cand:
            near = [j for j in range(a - 2, b + 3) if 0 <= j < len(W.tok_of) and W.is_tok_start(j)]
            cand = [min(near, key=lambda j: min(abs(j - a), abs(j - b)))] if near else [b]
        cut = max(cand)
        ends[a_i], starts[b_i] = cut, cut
    e = lasts[idx[-1]] + 1
    if e < len(W.tok_of) and not W.is_tok_start(e) and W.tok_end(e) - e <= 2:
        e = W.tok_end(e)
    ends[idx[-1]] = e
    for i in idx:
        if ends[i] > starts[i]:
            spans[i] = (starts[i], ends[i])
    return spans


def transfer_text(line, pairs, W, marks):
    out, last_tok = [], None
    for h, w, _ in pairs:
        if w is not None and h is not None:
            t = W.tok_of[w]
            if last_tok is not None and t != last_tok:
                out.append(W.tok_sep[last_tok])
            out.append(render(W.clusters[w], marks))
            last_tok = t
        elif h is not None:  # letter only in the manuscript: keep it, unpointed
            out.append(line.orig[h])
    return "".join(out).strip()


def process_run(run, W, args):
    pairs = align_run(run, W)
    # lines added to a run without being located that align badly or are much shorter than
    # the text lines around them (e.g. masora, catchwords) -> drop them and realign
    lens = sorted(len(l.cons) for l in run if not l.pending)
    median = lens[len(lens) // 2] if lens else 0
    def suspicious(l, p):
        eq = sum(e for _, _, e in p)
        if eq < args.min_sim * max(len(l.cons), 1):
            return True
        # short line (end of paragraph? or masora/catchword?): accept only a perfect match
        return len(l.cons) < 0.4 * median and not (eq == len(l.cons) and all(e for h, _, e in p if h is not None))
    bad = [i for i, (l, p) in enumerate(zip(run, pairs)) if l.pending and suspicious(l, p)]
    if bad:
        run = [l for i, l in enumerate(run) if i not in bad]
        if not run:
            return
        pairs = align_run(run, W)
    spans = snap_boundaries(run, pairs, W)
    for l, p, sp in zip(run, pairs, spans):
        if sp is None:
            continue
        eq = sum(1 for _, _, e in p if e)
        l.sim = 2 * eq / (len(l.cons) + sp[1] - sp[0])
        l.span, l.pairs = sp, p
        l.out = W.render_span(*sp, args.marks) if args.mode == "witness" else transfer_text(l, p, W, args.marks)
        if not args.drop_notes:
            l.out = " ".join(l.notes_before + [l.out] + l.notes_after)
        # an isolated line (no neighbours continuing the passage) needs stronger evidence
        need = args.min_sim if len(run) > 1 else max(args.min_sim, 0.75)
        l.status = "aligned" if l.sim >= need else "low"


# ----------------------------------------------------------------------------- glyph / word ROIs
# Glyph-boundary improvement from improve_glyph_and_word_boundaries.py (D. Stökl Ben Ezra),
# same geometry, but applied line by line on the elements themselves: eScriptorium repeats
# String/Glyph IDs (segment_0, char_0, ...) in every line, so IDs can't be used to find them.
EXTENSION_FACTOR = 0.3


def _bbox(coords):
    xs, ys = [p[0] for p in coords], [p[1] for p in coords]
    return {"HPOS": math.floor(min(xs)), "VPOS": math.floor(min(ys)),
            "WIDTH": math.ceil(max(xs) - min(xs)), "HEIGHT": math.ceil(max(ys) - min(ys))}


def _baseline(tl):
    s = tl.get("BASELINE")
    if not s:
        return None
    try:
        c = [int(round(float(x))) for x in s.replace(",", " ").split()]
    except ValueError:
        return None
    if len(c) < 4:
        return None
    pts = [(c[i], c[i + 1]) for i in range(0, len(c) - 1, 2)]
    pts.reverse()  # START -> END for right-to-left script
    return LineString(pts)


def _center_point(p1, p2):
    m = LineString([p1, p2]).interpolate(EXTENSION_FACTOR, normalized=True)
    return (m.x, m.y)


def _crossing(baseline, border, beg=True):
    p = baseline.coords[0] if beg else baseline.coords[-1]
    inter = border.intersection(baseline)
    if inter is None or inter.is_empty:
        return p, p
    if inter.geom_type == "Point":
        pc = (inter.x, inter.y)
    else:
        pc = ((inter.bounds[0] + inter.bounds[2]) / 2, (inter.bounds[1] + inter.bounds[3]) / 2)
    top = (round(border.coords[0][0] - pc[0]), round(border.coords[0][1] - pc[1]))
    bot = (round(border.coords[1][0] - pc[0]), round(border.coords[1][1] - pc[1]))
    return (p[0] + top[0], p[1] + top[1]), (p[0] + bot[0], p[1] + bot[1])


def _hull_coords(points):
    h = MultiPoint(points).convex_hull
    if h.geom_type == "Polygon":
        return list(zip(*h.exterior.coords.xy))
    return list(h.coords)


def improve_line(tl, q):
    """Improved glyph polygons of one TextLine: {id(Glyph element): [(x, y), ...]}."""
    baseline = _baseline(tl)
    items = []
    for seg in tl:
        if seg.tag.split("}")[-1] not in ("String", "SP"):
            continue
        glyphs = seg.findall(f".//{q('Glyph')}")
        if glyphs:
            for g in glyphs:
                for poly in g.findall(f".//{q('Shape')}/{q('Polygon')}"):
                    flat = [float(v) for v in poly.get("POINTS", "").replace(",", " ").split()]
                    if len(flat) >= 8:
                        items.append({"c": g.get("CONTENT"), "elem": g,
                                      "coords": [(int(flat[i]), int(flat[i + 1])) for i in range(0, len(flat) - 1, 2)]})
        elif seg.get("CONTENT") == "":
            continue
        else:  # space (or a String without glyphs)
            h, v = round(float(seg.get("HPOS", 0))), round(float(seg.get("VPOS", 0)))
            w, ht = round(float(seg.get("WIDTH", 0))), round(float(seg.get("HEIGHT", 0)))
            items.append({"c": " ", "elem": None, "coords": [(h, v), (h, v + ht), (h + w, v + ht), (h + w, v)]})
    if not items or baseline is None:
        return {}
    p1, p2 = _crossing(baseline, LineString([items[0]["coords"][3], items[0]["coords"][2]]), True)
    p3, p4 = _crossing(baseline, LineString([items[-1]["coords"][0], items[-1]["coords"][1]]), False)
    seq = [{"c": "", "coords": [p1, p2]}] + items + [{"c": "", "coords": [p3, p4]}]
    out = {}
    for j, ci in enumerate(seq[1:-1]):
        if ci["c"] == " " or ci["elem"] is None:
            continue
        prev, nxt = seq[j], seq[j + 2]
        if prev["c"] in (" ", ""):
            pts = prev["coords"] + nxt["coords"]
        elif len(ci["coords"]) == 4:
            pts = [_center_point(ci["coords"][3], prev["coords"][0]),
                   _center_point(ci["coords"][2], prev["coords"][1])] + nxt["coords"]
        else:
            pts = [prev["coords"][0], prev["coords"][1]] + nxt["coords"]
        out[id(ci["elem"])] = _hull_coords(pts)
    return out


def _points(coords):
    return " ".join(f"{int(round(x))} {int(round(y))}" for x, y in coords)


def _shape_points(el, q):
    p = el.find(f"{q('Shape')}/{q('Polygon')}")
    return p.get("POINTS", "") if p is not None else ""


WORD_COLS = ["book", "chapter", "verse", "word", "transcription",
             "htr", "page", "image", "word_polygon", "word_hpos", "word_vpos", "word_width", "word_height",
             "line_id", "line_order", "line_order_in_region", "line_polygon", "line_baseline", "line_type",
             "region_id", "region_type", "region_order", "region_polygon"]


def word_export(pages, W, path, all_words=False):
    """One row per Bible word (per line, if a word is split over two lines) with its improved ROI,
    image, line and region. Must run before the ALTO is rewritten (needs the Glyphs)."""
    rows = {}
    for pg in pages:
        q, root, tags = pg["q"], pg["tree"].getroot(), pg["tags"]
        fn = root.find(f".//{q('sourceImageInformation')}/{q('fileName')}")
        image = fn.text.strip() if fn is not None and fn.text else ""

        def cx(b):
            return float(b.get("HPOS", 0)) + float(b.get("WIDTH", 0)) / 2
        region_order = {id(b): i + 1 for i, b in
                        enumerate(sorted(pg["blocks"], key=lambda b: (-cx(b), float(b.get("VPOS", 0)))))}
        for l in pg["lines"]:
            if l.status != "aligned" or not l.span:
                continue
            improved = improve_line(l.elem, q) if l.refs else {}
            s, e = l.span
            toks = list(dict.fromkeys(W.tok_of[j] for j in range(s, e)))
            assign = {t: [] for t in toks}
            pairs = l.pairs
            for k, (h, w, _) in enumerate(pairs):
                if h is None:
                    continue
                if w is not None:
                    t = W.tok_of[w]
                else:  # letter only in the HTR: give it to the neighbouring word in the same HTR String
                    t, same = None, l.refs[h][0] if l.refs else None
                    for kk in list(range(k - 1, -1, -1)) + list(range(k + 1, len(pairs))):
                        h2, w2, _ = pairs[kk]
                        if h2 is not None and w2 is not None and (same is None or l.refs[h2][0] is same):
                            t = W.tok_of[w2]
                            break
                if t in assign:
                    assign[t].append(h)
            line_info = {
                "page": pg["name"], "image": image, "line_id": l.id, "line_order": l.order,
                "line_order_in_region": l.order_in_block, "line_polygon": _shape_points(l.elem, q),
                "line_baseline": l.elem.get("BASELINE", ""),
                "line_type": " ".join(tags.get(r, r) for r in l.elem.get("TAGREFS", "").split()),
                "region_id": l.block.get("ID", ""), "region_type": " ".join(l.labels),
                "region_order": region_order[id(l.block)], "region_polygon": _shape_points(l.block, q)}
            for t in toks:
                coords, letters = [], []
                for h in assign[t]:
                    letters.append(l.orig[h])
                    if not l.refs:
                        continue
                    st, g = l.refs[h]
                    c = improved.get(id(g)) if g is not None else None
                    if c is None:  # no glyph geometry: fall back on the String's box
                        bx = [float(st.get(a, 0)) for a in ("HPOS", "VPOS", "WIDTH", "HEIGHT")]
                        c = [(bx[0], bx[1]), (bx[0], bx[1] + bx[3]), (bx[0] + bx[2], bx[1] + bx[3]), (bx[0] + bx[2], bx[1])]
                    coords += c
                row = dict(line_info, htr="".join(letters))
                if coords:
                    poly = _hull_coords(coords)
                    bb = _bbox(poly)
                    row.update(word_polygon=_points(poly), word_hpos=bb["HPOS"], word_vpos=bb["VPOS"],
                               word_width=bb["WIDTH"], word_height=bb["HEIGHT"])
                rows.setdefault(t, []).append(row)

    n = 0
    with open(path, "w", encoding="utf-8") as f:
        f.write("\t".join(WORD_COLS) + "\n")
        for t in (range(len(W.tok_start)) if all_words else sorted(rows)):
            b, c, v, w = W.tok_ref[t]
            base = {"book": b, "chapter": c, "verse": v, "word": w, "transcription": W.tok_text[t]}
            for r in rows.get(t, [{}]):
                r = dict(r, **base)
                f.write("\t".join(str(r.get(col, "")) for col in WORD_COLS) + "\n")
                n += 1
    return n


# ----------------------------------------------------------------------------- main
def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("alto")
    ap.add_argument("uxlc_dir")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--books", nargs="*")
    ap.add_argument("--mode", choices=["witness", "transfer"], default="witness")
    ap.add_argument("--marks", choices=["all", "vowels", "none"], default="all")
    ap.add_argument("--regions", nargs="*")
    ap.add_argument("--main-only", action="store_true",
                    help="align only lines in main-text regions whose line type is a main-text type "
                         "(see --main-regions, --main-line-types); others are 'skipped'")
    ap.add_argument("--main-regions", nargs="*", default=["Main", "MainLeft", "MainRight", "MainZone"],
                    help="region types counted as main text (exact names; default Main MainLeft MainRight MainZone)")
    ap.add_argument("--main-line-types", nargs="*", default=["Main", "MainLeft", "MainRight", "DefaultLine"],
                    help="line types counted as main text (default Main MainLeft MainRight DefaultLine; "
                         "lines without a type count as main)")
    ap.add_argument("--min-sim", type=float, default=0.5)
    ap.add_argument("--unmatched", choices=["keep", "empty"], default="keep")
    ap.add_argument("--drop-notes", action="store_true",
                    help="don't carry ⟦...⟧ notes from the HTR line into the output")
    ap.add_argument("--no-word-export", action="store_true", help="don't write OUT_words.tsv")
    ap.add_argument("--all-words", action="store_true",
                    help="OUT_words.tsv: list every witness word, not only those found in the manuscript")
    ap.add_argument("-k", type=int, default=5, help="n-gram length for locating lines (default 5)")
    ap.add_argument("--max-occ", type=int, default=300, help="ignore n-grams more frequent than this")
    g = ap.add_argument_group("sequence decoding (costs; emission = 2*(1-similarity))")
    g.add_argument("--cands", type=int, default=8, help="n-gram candidates per line (default 8)")
    g.add_argument("--max-cands", type=int, default=16, help="max candidates per line incl. neighbours' (16)")
    g.add_argument("--prop-sim", type=float, default=0.6, help="min similarity to pass a candidate on to neighbours (0.6)")
    g.add_argument("--min-cand-sim", type=float, default=0.4, help="drop candidates below this similarity (0.4)")
    g.add_argument("--window", type=int, default=8, help="lines that may be skipped between two aligned lines (8)")
    g.add_argument("--skip", type=float, default=0.8, help="cost of leaving a line unaligned (0.8)")
    g.add_argument("--jump", type=float, default=3.0, help="cost of a forward jump in the text (3)")
    g.add_argument("--back-jump", type=float, default=6.0, help="cost of a backward jump / re-using text (6)")
    g.add_argument("--book-jump", type=float, default=0.5, help="cost of going from a book's end to another book's start (0.5)")
    g.add_argument("--book-slack", type=int, default=20, help="letters from a book start/end that still count (20)")
    g.add_argument("--rounds", type=int, default=3, help="re-decoding rounds to resolve text claimed twice (3)")
    return ap


def load_witness(args):
    print("Loading UXLC ...", file=sys.stderr)
    W = Witness(args.uxlc_dir, args.books)
    index = W.build_index(args.k)
    print(f"  {len(W.tok_start)} words, {len(W.string)} consonants", file=sys.stderr)
    return W, index


def load_pages(files):
    """files: [(name, bytes)] -> (pages, other files)."""
    pages, others = [], []
    for name, data in files:
        pg = parse_alto(name, data) if name.lower().endswith(".xml") else None
        (pages if pg else others).append(pg or (name, data))
    if not pages:
        sys.exit("No ALTO files found in input")
    ET.register_namespace("", pages[0]["ns"])
    ET.register_namespace("xsi", "http://www.w3.org/2001/XMLSchema-instance")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    return pages, others


def is_main_line(l, pg, args):
    ltype = [pg["tags"].get(r, r) for r in l.elem.get("TAGREFS", "").split()]
    mr = {x.lower() for x in args.main_regions}
    ml = {x.lower() for x in args.main_line_types}
    return any(lab.lower() in mr for lab in l.labels) and (not ltype or any(t.lower() in ml for t in ltype))


def align(pages, W, index, args):
    """Align all (selected) lines of the pages; returns the lines that took part."""
    all_lines = []
    for pg in pages:
        for l in pg["lines"]:
            l.line_type = " ".join(pg["tags"].get(r, r) for r in l.elem.get("TAGREFS", "").split())
            if args.main_only and not is_main_line(l, pg, args):
                l.status = "skipped"
                continue
            if args.regions and not any(r.lower() in lab.lower() for r in args.regions for lab in l.labels):
                l.status = "skipped"
                continue
            all_lines.append(l)
    runs = build_runs(all_lines, W, index, args)
    print(f"Aligning {len(all_lines)} lines in {len(runs)} passage(s) ...", file=sys.stderr)
    for run in runs:
        process_run(run, W, args)
    dedupe(all_lines, W, args)
    return all_lines


def serialize(pg):
    buf = io.BytesIO()
    pg["tree"].write(buf, encoding="UTF-8", xml_declaration=True)
    return buf.getvalue()


def write_pages(pages, others, out, as_zip):
    if as_zip:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for pg in pages:
                z.writestr(pg["name"], serialize(pg))
            for name, data in others:
                z.writestr(name, data)
    else:
        out.mkdir(parents=True, exist_ok=True)
        for pg in pages:
            (out / pg["name"]).write_bytes(serialize(pg))


def write_outputs(pages, others, W, args, out, as_zip):
    """Word export, vocalized ALTO and report (in this order: the word export needs the glyphs)."""
    words_path = out.with_name(out.stem + "_words.tsv")
    if not args.no_word_export:
        n = word_export(pages, W, words_path, args.all_words)
        print(f"  {n} word rows -> {words_path}", file=sys.stderr)
    for pg in pages:
        for l in pg["lines"]:
            if l.status == "aligned":
                set_line_text(pg, l, l.out)
            elif l.status in ("unmatched", "low") and args.unmatched == "empty":
                set_line_text(pg, l, "")
    write_pages(pages, others, out, as_zip)
    report = out.with_name(out.stem + "_report.tsv")
    stats = Counter()
    with open(report, "w", encoding="utf-8") as f:
        f.write("page\tline_id\tline_order\tregion_id\tregion_type\tline_type\tstatus\tsimilarity\tfrom\tto\thtr\toutput\n")
        for pg in pages:
            for l in pg["lines"]:
                stats[l.status] += 1
                fr, to = (W.ref(l.span[0]), W.ref(l.span[1] - 1)) if l.span else ("", "")
                f.write(f"{pg['name']}\t{l.id}\t{l.order}\t{l.block.get('ID', '')}\t{' '.join(l.labels)}\t"
                        f"{getattr(l, 'line_type', '')}\t{l.status}\t{l.sim:.2f}\t{fr}\t{to}\t{l.htr}\t{l.out or ''}\n")
    print(f"Done: {dict(stats)}\n  ALTO   -> {out}\n  report -> {report}", file=sys.stderr)
    return report


def main():
    args = build_parser().parse_args()
    print(f"uxlc_align.py {__version__}", file=sys.stderr)
    W, index = load_witness(args)
    pages, others = load_pages(read_input(args.alto))
    align(pages, W, index, args)
    as_zip = Path(args.alto).is_file()
    out = Path(args.out)
    if as_zip and out.suffix.lower() != ".zip":
        out = out.with_suffix(".zip")
    write_outputs(pages, others, W, args, out, as_zip)


if __name__ == "__main__":
    main()