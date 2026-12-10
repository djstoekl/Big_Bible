#!/usr/bin/env python3
"""
Extract text from UXLC (Unicode/XML Leningrad Codex) book files, e.g. 01_Genesis.xml.

Version 1.2 (2026-11-11)
  1.2  --order (book order, e.g. leningrad); a book found twice is used once (warning)
  1.1  --vowels (vocalization without cantillation)
  1.0  first version

Outputs (all input files concatenated, in canonical book order):
  1. ketiv.txt  - the biblical text, ketiv only (<w> + <k>, <q> skipped), one verse per line
  2. words.tsv  - book, chapter, verse, word, transcription  (one row per word, ketiv only)

Usage:
  python uxlc_extract.py XML_DIR [-o OUT_DIR] [--pointed | --vowels] [--refs] [--with-qere]

  --pointed    keep vowels/accents in ketiv.txt (default: consonants only;
               maqaf, sof pasuq and paseq are kept either way)
  --vowels     keep vocalization but drop cantillation (U+0591-U+05AF),
               in BOTH ketiv.txt and words.tsv (meteg is kept)
  --refs       prefix each line of ketiv.txt with "Book c:v<TAB>"
  --with-qere  also write qere rows in the TSV and add a 6th column 'type' (w/k/q)
  --order      book order: "leningrad" (Chronicles after Malachi, then Psalms, Job, Proverbs,
               Ruth, Song, Ecclesiastes, Lamentations, Esther, Daniel, Ezra, Nehemiah) or a
               comma-separated list of book names, e.g. to follow another manuscript
               (a book found twice in XML_DIR is used once, with a warning)
"""
__version__ = "1.2"

import argparse
import re
import sys
import unicodedata
from pathlib import Path
import xml.etree.ElementTree as ET

MAQAF = "־"


def token_text(el):
    """Text of a <w>/<k>/<q>, without the <x> note markers but keeping text after them."""
    parts = [el.text or ""]
    for child in el:
        # child is <x> (note code) -> skip its text, keep its tail
        parts.append(child.tail or "")
    return "".join(parts).strip()


CANTILLATION = re.compile("[֑-֯]")  # te'amim (accents) only


def strip_cantillation(s):
    """Remove accents (U+0591-U+05AF); keep vowels, dagesh, shin/sin dots, meteg, rafe,
    puncta, CGJ, maqaf, sof pasuq and paseq. Original character order is preserved."""
    return CANTILLATION.sub("", s)


def consonantal(s):
    """Remove niqqud, accents, puncta, CGJ etc.; keep letters, maqaf, sof pasuq, paseq, spaces."""
    s = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn" and ch != "͏")


def iter_verses(path):
    """Yield (book_name, book_number, chapter, verse, [(type, text), ...])."""
    root = ET.parse(path).getroot()
    book = root.find("./tanach/book")
    name = book.findtext("./names/name")
    number = int(book.findtext("./names/number"))
    for c in book.findall("c"):
        for v in c.findall("v"):
            tokens = [(t.tag, token_text(t)) for t in v if t.tag in ("w", "k", "q")]
            yield name, number, c.get("n"), v.get("n"), tokens


def join_words(words):
    """Join words with spaces, but no space after a maqaf."""
    out = ""
    for w in words:
        if out and not out.endswith(MAQAF):
            out += " "
        out += w
    return out


# Book order of the Leningrad Codex (Writings: Chronicles first ... Ezra-Nehemiah last)
LENINGRAD_ORDER = [
    "Genesis", "Exodus", "Leviticus", "Numbers", "Deuteronomy",
    "Joshua", "Judges", "1 Samuel", "2 Samuel", "1 Kings", "2 Kings",
    "Isaiah", "Jeremiah", "Ezekiel", "Hosea", "Joel", "Amos", "Obadiah", "Jonah", "Micah",
    "Nahum", "Habakkuk", "Zephaniah", "Haggai", "Zechariah", "Malachi",
    "1 Chronicles", "2 Chronicles", "Psalms", "Job", "Proverbs", "Ruth", "Song of Songs",
    "Ecclesiastes", "Lamentations", "Esther", "Daniel", "Ezra", "Nehemiah"]


def book_number(path):
    root = ET.parse(path).getroot()
    return int(root.findtext("./tanach/book/names/number"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("xml_dir", type=Path)
    ap.add_argument("-o", "--out-dir", type=Path, default=Path("."))
    ap.add_argument("--pointed", action="store_true")
    ap.add_argument("--vowels", action="store_true")
    ap.add_argument("--refs", action="store_true")
    ap.add_argument("--with-qere", action="store_true")
    ap.add_argument("--order", help='book order of the output: "leningrad", or a comma-separated list of '
                    'book names (unlisted books follow in the usual order)')
    args = ap.parse_args()
    print(f"uxlc_extract.py {__version__}", file=sys.stderr)
    if args.pointed and args.vowels:
        sys.exit("Use either --pointed or --vowels, not both.")

    files = sorted(args.xml_dir.glob("*.xml"), key=lambda f: (book_number(f), len(f.name), f.name))
    if not files:
        sys.exit(f"No .xml files in {args.xml_dir}")
    unique, seen = [], {}
    for f in files:  # the same book twice (e.g. a copy of a file) would duplicate its words
        n = book_number(f)
        if n in seen:
            print(f"WARNING: book {n} found twice - using {seen[n].name}, ignoring {f.name}", file=sys.stderr)
            continue
        seen[n] = f
        unique.append(f)
    files = unique
    if args.order:
        names = {f: ET.parse(f).getroot().findtext("./tanach/book/names/name") for f in files}
        wanted = LENINGRAD_ORDER if args.order.lower() == "leningrad" else [b.strip() for b in args.order.split(",")]
        rank = {b.lower(): i for i, b in enumerate(wanted)}
        unknown = [b for b in wanted if b.lower() not in {n.lower() for n in names.values()}]
        if unknown and args.order.lower() != "leningrad":  # a typo in a hand-written list
            print(f"WARNING: --order names not found among the books: {', '.join(unknown)}", file=sys.stderr)
        # listed books in the given order, the others after them in their usual order
        files = sorted(files, key=lambda f: rank.get(names[f].lower(), len(rank) + book_number(f)))
        print("Book order: " + ", ".join(names[f] for f in files), file=sys.stderr)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    txt_path = args.out_dir / "ketiv.txt"
    tsv_path = args.out_dir / "words.tsv"
    n_verses = n_rows = 0
    with open(txt_path, "w", encoding="utf-8") as txt, open(tsv_path, "w", encoding="utf-8") as tsv:
        header = ["book", "chapter", "verse", "word", "transcription"]
        if args.with_qere:
            header.append("type")
        tsv.write("\t".join(header) + "\n")

        for f in files:
            for name, _, ch, vs, tokens in iter_verses(f):
                # --- txt: ketiv only ---
                ketiv = [t for typ, t in tokens if typ in ("w", "k")]
                if args.vowels:
                    ketiv = [strip_cantillation(t) for t in ketiv]
                elif not args.pointed:
                    ketiv = [consonantal(t) for t in ketiv]
                line = join_words(ketiv)
                if args.refs:
                    line = f"{name} {ch}:{vs}\t{line}"
                txt.write(line + "\n")
                n_verses += 1

                # --- tsv ---
                i = 0
                for typ, t in tokens:
                    if typ == "q" and not args.with_qere:
                        continue
                    if typ in ("w", "k"):
                        i += 1          # word number counts ketiv/written words
                    if args.vowels:
                        t = strip_cantillation(t)
                    row = [name, ch, vs, str(i), t]
                    if args.with_qere:
                        row.append(typ)  # a q row shares the number of the k before it
                    tsv.write("\t".join(row) + "\n")
                    n_rows += 1

    print(f"{len(files)} files, {n_verses} verses -> {txt_path}")
    print(f"{n_rows} rows -> {tsv_path}")


if __name__ == "__main__":
    main()
