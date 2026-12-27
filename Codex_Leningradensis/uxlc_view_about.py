#!/usr/bin/env python3
"""
uxlc_view_about.py - add the project logos (MiDRASH, ERC/EU, EPHE-PSL, AOrOc) and an "About"
panel to a viewer made by uxlc_view.py. Writes a NEW file; the input viewer is not touched.

Version 1.5 (2026-12-27)
  1.5  licence section (our work, UXLC text, photographs, software) and a Licence button
  1.4  --logos DIR; default: a "logos" folder next to this script if there is one
  1.3  text of steps 1, 2, 5 revised by DS; credits "Daniel Stökl"
  1.2  project number linked to CORDIS
  1.1  website links for MiDRASH, AOrOc, EPHE (logos and credits)
  1.0  first version

Usage
  python uxlc_view_about.py leningrad_viewer.html -o leningrad_viewer_about.html
Logos are embedded (base64, reduced to 2x display height) from
  C:/E/0_CURRENT_projects/00_MiDRASH/admin/logos/standard_set
"""
import argparse, base64, io, json, sys
from pathlib import Path
from PIL import Image

_HERE_LOGOS = Path(__file__).resolve().parent / "logos"
LOGOS = _HERE_LOGOS if _HERE_LOGOS.is_dir() else Path(r"C:/E/0_CURRENT_projects/00_MiDRASH/admin/logos/standard_set")
LOGO_FILES = [  # (file, alt, link)
    ("MiDRASH_logo.png", "MiDRASH", "https://www.midrash.eu/"),
    ("EU_ERC_flag_combined.png", "Funded by the European Union - European Research Council", "https://erc.europa.eu/"),
    ("EPHE_PSL_2026/DIGITAL/LOGO_EPHE_PSL_RVB_BLUE.png", "EPHE - PSL", "https://www.ephe.psl.eu/"),
    ("AOrOc_CNRS_PSL_logo.png", "AOrOc, UMR 8546 CNRS-PSL", "https://archeo.ens.fr/"),
]
CORDIS = "https://cordis.europa.eu/project/id/101071829"
DISCLAIMER_HTML = ""


def load_disclaimer(folder):
    global DISCLAIMER_HTML
    t = (folder / "ERC_disclaimer.txt").read_text(encoding="utf-8").strip()
    DISCLAIMER_HTML = t.replace("101071829", f'<a href="{CORDIS}" target="_blank" rel="noopener">101071829</a>', 1)


def link(u, alt, l):
    img = f'<img src="{u}" alt="{alt}" title="{alt}">'
    return f'<a href="{l}" target="_blank" rel="noopener">{img}</a>' if l else f'<a>{img}</a>'


def data_uri(path, height=128):
    im = Image.open(path).convert("RGBA")
    if im.height > height:
        im = im.resize((round(im.width * height / im.height), height), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


CSS = """
#logos{display:flex;align-items:center;gap:14px;margin-inline-start:8px}
#logos a{display:flex;align-items:center;background:#fff;border-radius:4px;padding:1px 3px}
#logos img{height:42px;width:auto;display:block}
#aboutbtn{font-weight:600;color:var(--accent)}
#about{max-width:860px;width:calc(100% - 32px);max-height:calc(100vh - 48px);border:1px solid var(--line);border-radius:12px;
padding:0;background:var(--panel);color:var(--ink);box-shadow:0 12px 40px rgba(0,0,0,.25)}
#about::backdrop{background:rgba(0,0,0,.45)}
#about .in{padding:20px 28px 16px;overflow:auto;max-height:calc(100vh - 50px)}
#about h2{margin:0 0 4px;font-size:20px}
#about h3{margin:20px 0 6px;font-size:15px;color:var(--accent)}
#about p,#about li{line-height:1.55}
#about .close{position:sticky;top:0;float:right;font-size:18px;line-height:1;padding:4px 10px}
#about .alogos{display:flex;flex-wrap:wrap;gap:18px;align-items:center;margin:14px 0 4px}
#about .alogos img{height:64px;width:auto;background:#fff;border-radius:4px;padding:3px 5px}
#about .erc{display:flex;gap:12px;align-items:center;margin-top:20px;padding:10px 12px;border:1px solid var(--line);
border-radius:8px;font-size:11.5px;line-height:1.45;color:var(--muted)}
#about .erc img{height:40px;width:auto;background:#fff;border-radius:3px;padding:2px}
#about a{color:var(--accent)}
#about .heb{font-family:"SBL Hebrew","Ezra SIL","Taamey Frank CLM","Times New Roman",serif;font-size:17px}
@media (max-width:1100px){#logos img{height:26px}}
@media (max-width:800px){#logos{display:none}}
"""


def about_html(logos, stats):
    imgs = "".join(link(u, a, l) for u, a, l in logos)
    erc = logos[1][0]
    return f"""<dialog id="about" aria-labelledby="abouttitle"><div class="in">
<button class="close" onclick="document.getElementById('about').close()" title="close (Esc)">&times;</button>
<h2 id="abouttitle">Codex Leningradensis &ndash; manuscript and text, word by word</h2>
<p>This viewer links every word of the Masoretic text of the Hebrew Bible to its place on the pages of the
Leningrad Codex. Choose a book and chapter; hover (or click to pin) a word, a line, a region or a page marker
to see it on the manuscript image.</p>
<div class="alogos">{imgs}</div>

<h3>The manuscript</h3>
<p>The Leningrad Codex (Codex Leningradensis, <span class="heb">כתב יד לנינגרד</span>) is the oldest complete
manuscript of the Hebrew Bible. According to its colophon it was written, pointed and furnished with the
Masora by Samuel ben Jacob in Cairo in 1008/1009&nbsp;CE, after the text of Aaron ben Moses ben Asher.
It is kept today in the <b>National Library of Russia, St Petersburg</b>, shelfmark
<b>MS Firkovich EBP.&nbsp;I&nbsp;B&nbsp;19a</b>.</p>

<h3>The images</h3>
<p>The page images are the colour photographs taken by InscriptiFact / West Semitic Research
(Bruce and Kenneth Zuckerman, with the Ancient Biblical Manuscript Center), as made available on the
Internet Archive (archive.org). For this viewer they are shown at reduced resolution.</p>

<h3>The text</h3>
<p>The vocalized and accented text is the <b>Unicode/XML Leningrad Codex (UXLC 2.6</b>, 19&nbsp;October 2026),
published by Christopher V. Kimball and derived from the Westminster Leningrad Codex (WLC), itself a
transcription of the Leningrad Codex. UXLC gives the text by book, chapter and verse, but not by page, column
and line of the manuscript; establishing this link is what the work described below does.</p>

<h3>Our work: eScriptorium, alignment, vocalized HTR, realignment</h3>
<ol>
<li><b>Layout and HTR in eScriptorium.</b> The page images were imported into eScriptorium. Main text regions
and lines were segmented with kraken and the lines were transcribed automatically
(handwritten text recognition) with a model reading the consonantal text. The result was exported as ALTO XML.</li>
<li><b>Alignment with UXLC.</b> As eScriptorium's own alignment tool did not handle a fully pointed text, a
dedicated aligner was written. Both the HTR and UXLC are reduced to their consonants; each manuscript line gets
candidate places in the Bible from shared letter n&#8209;grams, and a sequence decoding over the whole
manuscript (Viterbi) chooses one place per line, preferring continuous text and allowing for the book order of
the codex and for lines without Bible text (masora, colophons). Each run of lines is then aligned to its passage
(Levenshtein) and the line breaks are snapped to word boundaries. Segmentation errors (lines split in two,
wrong line order, missing or overlapping lines) are detected from the geometry and the alignment, corrected
where possible and reported otherwise.</li>
<li><b>Training vocalized models.</b> The aligned lines carry the fully pointed UXLC text and thus form a very
large ground truth of vocalized Tiberian Hebrew script. With it, kraken recognition models reading
the vowel points were trained, one without and one with the cantillation marks (character accuracy on the
validation set about 98.3&nbsp;% and 97.2&nbsp;%).</li>
<li><b>Realignment.</b> The codex was then transcribed again with the vocalized model and realigned with UXLC,
which improves the placement of lines and words.</li>
<li><b>Word level.</b> Finally each UXLC word was located on its manuscript line (word polygon) using the word
and character activations kraken delivers to eScriptorium, with the left and right borders of each word set on
the ink of the page image (the gap between two words, or the thinnest point where they touch). This is what the
viewer shows.</li>
</ol>
<p>This viewer: {stats}.</p>

<h3 id="licence">Licence</h3>
<ul>
<li><b>Our work</b> (word positions, alignment with the manuscript, viewer and scripts): &copy; Daniel St&ouml;kl and Luigi Bambaci,
<a href="https://creativecommons.org/licenses/by-nc/4.0/" target="_blank" rel="noopener">CC&nbsp;BY-NC&nbsp;4.0</a>: free to share and adapt with attribution, not for commercial purposes.</li>
<li><b>Biblical text:</b> Unicode/XML Leningrad Codex, UXLC 2.6, Tanach.us Inc. The Hebrew text may be viewed or copied
without restriction (<a href="https://tanach.us/License.html" target="_blank" rel="noopener">Tanach.us licence</a>); our licence adds no restriction to it.</li>
<li><b>Photographs:</b> Bruce and Kenneth Zuckerman, West Semitic Research, in collaboration with the Ancient Biblical
Manuscript Center; courtesy National Library of Russia. <b>Not covered by our licence.</b> West Semitic Research provides its images for study
purposes and requires its written permission, and that of the collaborating institutions, for publication
(<a href="https://dornsife.usc.edu/wsrp/" target="_blank" rel="noopener">West Semitic Research</a>). The copy used here comes from the
<a href="https://archive.org/details/Leningrad_Codex_Color_Images" target="_blank" rel="noopener">Internet Archive</a>, where the uploader marked it as public domain.</li>
<li><b>Software used:</b> <a href="https://github.com/mittagessen/kraken" target="_blank" rel="noopener">kraken</a> (Apache&nbsp;2.0) and
<a href="https://gitlab.com/scripta/escriptorium" target="_blank" rel="noopener">eScriptorium</a> (MIT). Neither is part of this page.</li>
</ul>

<h3>Credits</h3>
<p>Daniel St&ouml;kl and Luigi Bambaci (<a href="https://www.ephe.psl.eu/" target="_blank" rel="noopener">EPHE&nbsp;&ndash;&nbsp;PSL</a>, <a href="https://archeo.ens.fr/" target="_blank" rel="noopener">AOrOc UMR&nbsp;8546</a>), ERC Synergy project
<a href="https://www.midrash.eu/" target="_blank" rel="noopener"><b>MiDRASH</b></a> (Migrations of Textual and Scribal Traditions via Large-Scale Computational Analysis of Medieval
Manuscripts in Hebrew Script).</p>

<div class="erc"><img src="{erc}" alt="EU / ERC"><span>{DISCLAIMER_HTML}</span></div>
</div></dialog>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("viewer"); ap.add_argument("-o", required=True)
    ap.add_argument("--logos", type=Path, default=LOGOS, help=f"folder with the logos and ERC_disclaimer.txt (default {LOGOS})")
    a = ap.parse_args()
    load_disclaimer(a.logos)
    src, out = Path(a.viewer), Path(a.o)
    if out.exists():
        sys.exit(f"{out} exists - choose a new name (earlier outputs are kept)")
    s = src.read_text(encoding="utf-8")
    i = s.index("const D = ") + 10; j = s.index("\nconst INIT")
    D = json.loads(s[i:j].rstrip().rstrip(";"))
    stats = (f"{len(D['pages']):,} pages, {len(D['regions']):,} regions, {len(D['lines']):,} lines and "
             f"{sum(1 for w in D['words'] if w['l'] >= 0):,} words located in the manuscript, in {len(D['books'])} books")
    logos = [(data_uri(a.logos / f), alt, link) for f, alt, link in LOGO_FILES]
    header_logos = '<span id="logos">' + "".join(link(u, alt, l) for u, alt, l in logos) + "</span>"

    reps = [
        ("<title>Manuscript viewer</title>", "<title>Codex Leningradensis \u2013 manuscript viewer</title>"),
        ("</style>", CSS + "</style>"),
        ("<h1>Manuscript viewer</h1>", "<h1>Codex Leningradensis</h1>"),
        ('<span id="stats"></span>', '<span id="stats"></span>\n  <button id="aboutbtn" title="about this viewer">About</button>\n  <button id="licbtn" title="licences of the text, images and data">Licence</button>' + header_logos),
        ("</main>", "</main>\n" + about_html(logos, stats)),
        ("<script>\nconst D", '<script>\ndocument.getElementById("aboutbtn").onclick = () => document.getElementById("about").showModal();\n'
                             'document.getElementById("licbtn").onclick = () => { document.getElementById("about").showModal(); document.getElementById("licence").scrollIntoView(); };\n'
                             'if (location.search.includes("about")) document.getElementById("about").showModal();\nconst D'),
    ]
    for old, new in reps:
        if s.count(old) != 1:
            sys.exit(f"anchor not unique/found: {old!r}")
        s = s.replace(old, new)
    out.write_text(s, encoding="utf-8")
    print(f"{out}  ({out.stat().st_size:,} bytes)  {stats}")


if __name__ == "__main__":
    main()
