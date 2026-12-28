<p>
<a href="https://www.midrash.eu/"><img src="logos/MiDRASH_logo.png" alt="MiDRASH" height="64"></a>&nbsp;&nbsp;
<a href="https://erc.europa.eu/"><img src="logos/EU_ERC_flag_combined.png" alt="Funded by the European Union - European Research Council" height="64"></a>&nbsp;&nbsp;
<a href="https://www.ephe.psl.eu/"><img src="logos/EPHE_PSL_2026/DIGITAL/LOGO_EPHE_PSL_RVB_BLUE.png" alt="EPHE - PSL" height="64"></a>&nbsp;&nbsp;
<a href="https://archeo.ens.fr/"><img src="logos/AOrOc_CNRS_PSL_logo.png" alt="AOrOc, UMR 8546 CNRS-PSL" height="64"></a>
</p>

# Codex Leningradensis – manuscript and text, word by word

Scripts that link every word of the vocalized and accented Masoretic text (UXLC) to its place on
the pages of the Leningrad Codex: page, column, line and word polygon. They produce an HTML viewer that
shows, for any book and chapter, the text laid out by manuscript line, with each word, line, column and
page highlighted on the manuscript image.

## The manuscript

The Leningrad Codex (Codex Leningradensis, כתב יד לנינגרד) is the oldest complete manuscript of
the Hebrew Bible. According to its colophon, Samuel ben Jacob wrote, pointed and furnished it with the
Masora in Cairo in 1008/1009 CE.

- Library: National Library of Russia, St Petersburg
- Shelfmark: MS Firkovich Evr. I B 19a (Евр. I B 19a)
- [Wikipedia: Leningrad Codex](https://en.wikipedia.org/wiki/Leningrad_Codex)
- [Ktiv (National Library of Israel), record 990001516230205171](https://www.nli.org.il/en/manuscripts/NNL_ALEPH990001516230205171/NLI)
- [Masoretica](https://www.masoretica.org/) by Idan Dershowitz: verse-by-verse lookup and comparison of the
  Leningrad Codex with hundreds of other biblical manuscripts

## Try it

**[Viewer of the whole codex](https://djstoekl.github.io/Big_Bible/Codex_Leningradensis/)**: the text of all 39 books with
the position of every word on the 982 pages. Photographs are shown only for Genesis 1–4 at present, pending the
photographers' permission; on all other pages the viewer draws the outlines of columns, lines and words on an empty page.

Also: [sample viewer](https://djstoekl.github.io/Big_Bible/Codex_Leningradensis/sample/) (Genesis 1, Exodus 15,
Deuteronomy 32, Psalms 23, Song of Songs 1, Esther 9) and the
[word-border calibration tool](https://djstoekl.github.io/Big_Bible/Codex_Leningradensis/sample/calibration.html).
See [sample/](sample/).

## Sources

- **Text:** [Unicode/XML Leningrad Codex (UXLC)](https://tanach.us/) by Christopher V. Kimball, derived
  from the Westminster Leningrad Codex.
- **Images:** colour photographs by InscriptiFact / West Semitic Research (Bruce and Kenneth Zuckerman,
  with the Ancient Biblical Manuscript Center), as made available on the
  [Internet Archive](https://archive.org/details/Leningrad_Codex_Color_Images).
- **Layout and handwritten text recognition:** [eScriptorium](https://gitlab.com/scripta/escriptorium) and
  [kraken](https://github.com/mittagessen/kraken).

This repository holds the code, the generated viewer (`index.html`, `data/`: text and word positions, one file
per book) and the photographs of the five pages with Genesis 1–4, reduced to 1,600 pixels in width (`pages/`). The ALTO exports are not included.

## Method

1. **Layout and HTR in eScriptorium.** The page images were imported into eScriptorium. Main text
   regions and lines were segmented with kraken, and a model reading the consonantal text
   transcribed the lines automatically (handwritten text recognition). The result was exported as ALTO XML.
2. **Alignment with UXLC.** eScriptorium's own alignment tool did not handle a fully pointed text, so a
   dedicated aligner was written (`uxlc_align.py`).
   - Both the HTR and UXLC are reduced to their consonants.
   - Each manuscript line gets candidate places in the Bible from shared letter n-grams.
   - A Viterbi pass over the whole manuscript then picks one place per line. It prefers continuous text
     and allows for the book order of the codex and for lines without Bible text (masora, colophons).
   - Each run of lines is aligned to its passage (Levenshtein), and the line breaks are moved to word
     boundaries.
   - Segmentation errors (split lines, wrong line order, missing or overlapping lines) are detected
     from the geometry and the alignment. They are corrected where possible and reported otherwise
     (`uxlc_layout.py`).
3. **Training vocalized models.** The aligned lines carry the fully pointed UXLC text and form a very
   large ground truth of vocalized Tiberian Hebrew script. Two kraken models were trained on it, one
   reading the vowel points without and one with the cantillation marks. Their character accuracy on
   the validation set is about 98.3 % and 97.2 %.
4. **Realignment.** The codex was transcribed again with the vocalized model and realigned with UXLC.
5. **Word level.** Each UXLC word is located on its manuscript line (word polygon) from the word and
   character activations that kraken delivers to eScriptorium. The word borders are then set on the ink
   of the page image (`uxlc_words_ink.py`).
   - Letter-specific rules handle words ending in a maqqaf or in lamed and the colon of the sof pasuq.
   - The rules were fitted on about 900 word borders corrected by hand with `uxlc_calib.py`.

## Scripts

Requirements: Python 3, `pip install numpy pillow rapidfuzz shapely`.

| Script | Purpose |
|---|---|
| `uxlc_extract.py` | UXLC book files → `ketiv.txt` and `words.tsv` (one row per word; `--vowels` drops the cantillation) |
| `uxlc_align.py` | aligns an eScriptorium ALTO export with UXLC; writes ALTO with the vocalized text, a report and `OUT_words.tsv` (word polygons) |
| `uxlc_layout.py` | detects and fixes segmentation errors, then aligns (needs `uxlc_align.py` next to it) |
| `uxlc_words_ink.py` | sets the left and right word borders on the ink of the page image |
| `uxlc_view.py` | builds the HTML viewer from a words TSV and the page images |
| `uxlc_view_about.py` | adds the logos, the About panel and the ERC acknowledgement to the viewer |
| `uxlc_view_web.py` | turns the viewer into the web version: one data file per book, reduced images, page menu |
| `uxlc_calib.py` | builds a page for correcting word borders by hand on a few pages; the corrections are downloaded as JSON |

Each script documents its options and version history in its header (`python SCRIPT.py -h`).

Typical run:

```
python uxlc_extract.py UXLC_XML_DIR -o uxlc --order leningrad
python uxlc_layout.py export_escriptorium_alto.zip uxlc/words.tsv -o leningrad
#   -> leningrad_htr_corrected.zip, leningrad_gt.zip (ALTO with UXLC text), leningrad_gt_words.tsv, leningrad_issues.tsv
python uxlc_words_ink.py leningrad_gt_words.tsv export_escriptorium_alto.zip IMAGES_DIR -o leningrad_words_ink.tsv
python uxlc_view.py leningrad_words_ink.tsv IMAGES_DIR -o leningrad_viewer.html --all-chapters
python uxlc_view_about.py leningrad_viewer.html -o leningrad_viewer_about.html
python uxlc_view_web.py leningrad_viewer_about.html IMAGES_DIR SITE_DIR --photos 2-6   # photographs of these pages only
```

## Licence

[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) (see [LICENSE](../LICENSE)): our code, alignments and data
in this repository. The text of the Leningrad Codex is the Unicode/XML Leningrad Codex (UXLC), which may be viewed or
copied without restriction ([Tanach.us licence](https://tanach.us/License.html)). The Samaritan text comes from the Samaritanus project's Text-Fabric dataset
([DT-UCPH/sp](https://github.com/DT-UCPH/sp)), itself under CC BY-NC 4.0.
The manuscript images are not covered by this licence; the rights remain with their holders:
- Leningrad Codex: photographs by Bruce and Kenneth Zuckerman, West Semitic Research, in collaboration with the Ancient
  Biblical Manuscript Center; courtesy National Library of Russia. West Semitic Research provides its images for study
  purposes and requires written permission for publication ([West Semitic Research](https://dornsife.usc.edu/wsrp/)).
  The copy used here comes from the [Internet Archive](https://archive.org/details/Leningrad_Codex_Color_Images), where
  the uploader marked it as public domain. Pending the photographers' permission, only the five pages with Genesis 1–4 are shown;
- Chester Beatty 751: © Chester Beatty Library, Dublin. Its images are not stored here; the pages load them
  from the library's IIIF server.

## Credits

Daniel Stökl and Luigi Bambaci, [EPHE – PSL](https://www.ephe.psl.eu/), [AOrOc UMR 8546](https://archeo.ens.fr/),
[MiDRASH](https://www.midrash.eu/).

---

<table><tr><td><img src="logos/EU_ERC_flag_combined.png" alt="EU / ERC" height="40"></td><td><sub>
Funded by the European Union (ERC, MiDRASH, Project No. <a href="https://cordis.europa.eu/project/id/101071829">101071829</a>).
Views and opinions expressed are however those of the author(s) only and do not necessarily reflect those
of the European Union or the European Research Council Executive Agency. Neither the European Union nor
the granting authority can be held responsible for them.
</sub></td></tr></table>
