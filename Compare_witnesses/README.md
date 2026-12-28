<p>
<a href="https://www.midrash.eu/"><img src="../Codex_Leningradensis/logos/MiDRASH_logo.png" alt="MiDRASH" height="64"></a>&nbsp;&nbsp;
<a href="https://erc.europa.eu/"><img src="../Codex_Leningradensis/logos/EU_ERC_flag_combined.png" alt="Funded by the European Union - European Research Council" height="64"></a>&nbsp;&nbsp;
<a href="https://www.ephe.psl.eu/"><img src="../Codex_Leningradensis/logos/EPHE_PSL_2026/DIGITAL/LOGO_EPHE_PSL_RVB_BLUE.png" alt="EPHE - PSL" height="64"></a>&nbsp;&nbsp;
<a href="https://archeo.ens.fr/"><img src="../Codex_Leningradensis/logos/AOrOc_CNRS_PSL_logo.png" alt="AOrOc, UMR 8546 CNRS-PSL" height="64"></a>
</p>

# Compare witnesses word by word

An HTML page that compares manuscripts and textual traditions of the Hebrew Bible word by word.
For each verse, the words of every witness are shown side by side from right to left, with parallel
words in the same column. Each word appears as a transcription, as a cut-out from the manuscript page, or both.
Hovering over a cut-out shows it in its line; clicking it opens the page.
Hovering over **Sources** in the header shows where the texts and images of each witness come from; **About** explains the method and carries the ERC disclaimer.

**Live: <https://djstoekl.github.io/Big_Bible/Compare_witnesses/app/>**
(open a verse directly, e.g. [#Exod.20.17](https://djstoekl.github.io/Big_Bible/Compare_witnesses/app/#Exod.20.17)).
The Chester Beatty images come from the library's server and can take about 10 s per page to appear.

At present the Leningrad Codex is shown with photographs only for Genesis 1–4, pending the photographers' permission; elsewhere its
words appear as text.

First version: the **Leningrad Codex** (Masoretic Text) and **MS Chester Beatty 751** (Samaritan Pentateuch),
Genesis–Deuteronomy.

| Witness | Text | Images | Word positions |
|---|---|---|---|
| Leningrad Codex, St Petersburg, NLR, Firkovich Evr. I B 19a ([Wikipedia](https://en.wikipedia.org/wiki/Leningrad_Codex), [Ktiv](https://www.nli.org.il/en/manuscripts/NNL_ALEPH990001516230205171/NLI)) | [UXLC](https://tanach.us/) | InscriptiFact, via the [Internet Archive](https://archive.org/details/Leningrad_Codex_Color_Images) | [Codex_Leningradensis](../Codex_Leningradensis/) |
| Dublin, Chester Beatty Library, Heb 751 | Samaritanus project, Text-Fabric dataset [DT-UCPH/sp](https://github.com/DT-UCPH/sp) ([CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)) | © Chester Beatty Library | alignment made for the Chester Beatty 751 viewer |

See also [Masoretica](https://www.masoretica.org/) by Idan Dershowitz.

## How the words are put in columns

- The Leningrad Codex is the base text, and each other witness is aligned to it verse by verse.
- Words are compared by their consonants. Points, accents, maqqaf and sof pasuq are removed, and
  final letters are folded.
- A dynamic-programming alignment lets a word correspond to one word, to nothing (plus/minus), or to two
  words written as one (e.g. בית אל / ביתאל). The two-into-one case is accepted only if the joined form is at
  least 80 % similar.
- Each column is classified as:
  - same consonants;
  - same apart from ו/י (spelling);
  - different word;
  - word in one witness only.
- Where the Samaritan Pentateuch has a passage at another place, its words are aligned with the Masoretic
  verse and labelled with their Samaritan reference:
  - Exod 30:1–10 stands after Exod 26:35;
  - Deut 34:2–3 is within 34:1.

Pentateuch totals, Leningrad against Chester Beatty 751 (version 1.2):

| Columns | Count |
|---|---|
| Same consonants | 72,474 |
| Different spelling (ו/י) | 3,940 |
| Different word | 3,149 |
| Word in one witness only | 3,190 |

## Usage

Requirements: Python 3, `pip install pillow rapidfuzz`.

```
python compare_build.py --leningrad leningrad_words.tsv --leningrad-images L/jpgs_small \
       --cb-viewer samaritan-script-viewer.html -o compare.html \
       [--img-L ../L/jpgs_small/] [--img-CB file:///F:/.../Chester_Beatty/]
```

- `--leningrad`: the words TSV made with the scripts in `Codex_Leningradensis`.
- `--cb-viewer`: the Chester Beatty 751 viewer page. Its embedded line and word data and the edition text are read from it.
- `--img-L` / `--img-CB`: where the browser finds the page images. Give a path relative to the HTML, or a URL.

For the web edition in `app/`:
- `--cb-iiif viewer.cbl.ie.json` takes the Chester Beatty page images from the library's IIIF server, one
  request per page, 1,400 px wide.
- `--L-web app/L_pages 1100 --img-L L_pages/ --L-photos 2-6` writes reduced copies of these Leningrad pages next to the page.

In the page:
- choose a book, chapter and verse;
- ← next verse, → previous verse, n next verse with a variant;
- "whole chapter" shows all verses of the chapter;
- the remaining options switch text, images, consonants only and witnesses on or off, and set the image height.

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

Daniel Stökl and Luigi Bambaci, [EPHE – PSL](https://www.ephe.psl.eu/), [AOrOc UMR 8546](https://archeo.ens.fr/), [MiDRASH](https://www.midrash.eu/).

---

<table><tr><td><img src="../Codex_Leningradensis/logos/EU_ERC_flag_combined.png" alt="EU / ERC" height="40"></td><td><sub>
Funded by the European Union (ERC, MiDRASH, Project No. <a href="https://cordis.europa.eu/project/id/101071829">101071829</a>).
Views and opinions expressed are however those of the author(s) only and do not necessarily reflect those
of the European Union or the European Research Council Executive Agency. Neither the European Union nor
the granting authority can be held responsible for them.
</sub></td></tr></table>
