# What is the jieba dictionary, and is it an "ICTCLAS / 人民日報-derived lexicon"?

*Sinemorph working note — Pavel Straňák, compiled 2026-09-18. All measurements taken on `fxsjy/jieba` master as of that date (last release 0.42.1, Changelog dated 2019-01-20).*

## Summary

Partly, but not in the sense the phrase implies.

- The **word list and frequencies** in `jieba/dict.txt` are, by the author's own account, counted from **1998 人民日報 (PKU segmented corpus) + MSR (SIGHAN icwb2) gold data, plus a private collection of TXT novels auto-segmented with ICTCLAS**.
- The **POS tagset** is the ICTCLAS / 计算所 tagset ("采用和 ictclas 兼容的标记法"), not the plain PKU-1998 set.
- The **ICTCLAS lexicon itself is not claimed to have been copied**; ICTCLAS was used as an automatic *segmenter* for the fiction part, and its tagset was adopted.
- Everything in `extra_dict/` is **derivative of those two files** (`dict.txt`, `analyse/idf.txt`) — traditional-character expansions and subsets, no new corpus evidence.
- The data is **undocumented as to licence**, **frozen since 2012/2014**, and by the author's own admission noisy. It is not a citable frequency norm.

## 1. What `extra_dict/` actually contains

| File | Entries | Format | Added |
|---|---|---|---|
| `dict.txt.big` | 583,280 | word ␣ freq ␣ POS | 2013-02-18, fxsjy ("extra dictionary"); 2013-06-26 "add mix words" |
| `dict.txt.small` | 109,750 | word ␣ freq ␣ POS | 2013-02-18, fxsjy |
| `idf.txt.big` | 176,109 (176,238 lines, 129 dupes) | word ␣ IDF | 2014-08-05, **fukuball** ("讓 jieba 可以切換 idf 語料庫") |
| `stop_words.txt` | 50 | word | 2014-08-05, fukuball |

For reference, the shipped defaults are `jieba/dict.txt` (349,045 entries) and `jieba/analyse/idf.txt` (270,132 entries).

**No file in `extra_dict/` has been modified since 2014-08-05.** `jieba/analyse/idf.txt` has not been modified since its introduction on **2012-10-16** ("new feature: tag extraction") — a single commit, never updated.

## 2. Documented provenance

The only first-hand statement is fxsjy's reply in [issue #7](https://github.com/fxsjy/jieba/issues/7), which the README's FAQ gives as the answer to 「模型的数据是如何生成的？」:

> 来源主要有两个，一个是网上能下载到的1998人民日报的切分语料还有一个msr的切分语料。另一个是我自己收集的一些txt小说，用ictclas把他们切分（可能有一定误差）。然后用python脚本统计词频。

Caveat: that answer is literally about the HMM tables in `finalseg/prob_*.py`. The provenance of `dict.txt` is nowhere separately documented, but the README routes the general "model data" question here, and the file's own statistics (§3) are consistent with the same recipe.

On tagging, the README states: 「标注句子分词后每个词的词性，采用和 ictclas 兼容的标记法。」

Author's own quality assessment, same thread:

> 如果你看看dict.txt，随处可以看见一些不像词的词，高质量的训练数据不好搞啊。

## 3. What the files themselves show

**Tagset.** The 55 tags in `dict.txt` are the 计算所/ICTCLAS inventory, not PKU-1998: the split particle tags `uj ul uz uv ud ug` (的/了/着/地/得/过), plus `nrt, nrfg, zg, mq, df, rr, rz, rg, mg, vi, vq, vg, ng, ag, tg`. PKU-1998 uses `Ng/Vg/Ag/Dg/Tg` and a single `u`; the subdivisions are an ICTCLAS/NLPIR trait.

**Genre mix.** Total token count behind the frequencies is **60,101,964** — far more than the 1998 People's Daily material alone. The frequency profile is fiction-dominated rather than newspaper-dominated:

| 了 | 是 | 在 | 和 | 有 | 他 | 我 | 你 | 说 |
|---|---|---|---|---|---|---|---|---|
| 883,634 | 796,991 | 727,915 | 555,815 | 423,765 | 401,339 | 328,841 | 234,587 | 219,817 |

`他` at 401k and `你` at 235k alongside `说` at 220k is a novel signature, consistent with the auto-segmented fiction being the bulk of the counts. This also means the mixed-genre frequencies carry ICTCLAS's segmentation decisions (and errors) for the largest part of the data.

**`dict.txt.big` is `dict.txt` + machine traditional conversion.**

- 349,044 of the 349,045 `dict.txt` entries are present verbatim (the single exception, `吉林`, appears to be a duplicate-key artefact); 348,549 of them byte-identical in freq *and* POS.
- The 234,236 additional entries are traditional forms: for 233,741 of them the `t2s` conversion is an existing `dict.txt` entry, and for 233,589 the frequency **and** POS tag are copied unchanged from the simplified entry.
- So the traditional half carries **no independent frequency evidence and no independently assigned POS tags**. Conversion appears to be OpenCC-like with Taiwanese phrase mapping (世界坐标 → 世界座標, 台风 → 颱風).
- One-to-many mappings are handled unevenly: 头发 → 頭髮 ✓, 干净 → 乾淨 ✓, 松树 → 松樹 ✓, but **面条 → 麵條 is absent** — the whole file contains exactly one entry with 麵 (the bare character). Traditional text using 麵 will miss the dictionary.
- ~495 added entries do not `t2s`-map back to a `dict.txt` entry (乙醯乙酸乙酯, 中度颱風, 三輪車伕 …), i.e. a small genuinely Taiwan-specific increment, presumably the 2013-06-26 "add mix words" commit.

**`idf.txt.big` is a truncated traditional expansion of `idf.txt`.**

- 107,293 of its keys are in `idf.txt`; 107,057 of those carry a byte-identical IDF value.
- Of the 68,816 keys not in `idf.txt`, 68,512 have a simplified counterpart in `idf.txt` and 68,493 copy its IDF value exactly.
- The 162,839 `idf.txt` words absent from `idf.txt.big` are **not** a principled filter — they are a tail cut. Kept entries per decile of `idf.txt` (decile = 27,013 entries):

  `27014, 27013, 27013, 26082, 37, 26, 25, 29, 26, 28`

  i.e. the expansion covers the **first ~106k lines (≈40%) of `idf.txt`** and then stops. The generating script (or its output) was truncated.
- Consequence: for any word past that point, `jieba.analyse` with `idf.txt.big` falls back to the median IDF (11.9548) rather than a real value. Keyword extraction with the "big" IDF file is materially worse-conditioned than with the default.
- The IDF corpus had exactly **1,088,899 documents** (exp(13.900677652) = 1,088,899.00, the df=1 ceiling). Its identity and composition are undocumented; minimum IDF is 0.8847 (的).

**`dict.txt.small`** is a 105,151-entry subset of `dict.txt` (105,148 byte-identical), plus ~4,600 entries not in current `dict.txt` — presumably residue of an older revision.

## 4. Implications for use as a research resource

1. **Licence.** jieba's *code* is MIT. The *data* carries no licence statement. The PKU 1998 人民日報 corpus and the SIGHAN/MSR Bakeoff data both have their own research-use terms, and jieba's word list is a derivative of them. Redistribution (e.g. inside a LINDAT deposit) needs thought.
2. **Not a frequency norm.** Counts come from an undocumented, unbalanced, partly auto-segmented mixture. For frequency evidence use SUBTLEX-CH, BCC, LCMC, or Sinica (traditional) instead.
3. **Type counts are inflated** if `dict.txt.big` is used naively: ~40% of its entries are script variants of other entries, not distinct lexemes.
4. **POS tags on traditional entries are inherited**, not assigned; several are wrong wherever the conversion is wrong.
5. **Frozen.** 2012 (IDF) / 2013–2014 (dictionaries). No neologisms of the last decade.
6. **Segmentation standard.** Because most of the counted material was segmented by ICTCLAS, the implicit word-hood standard is ICTCLAS's, which matters directly for any word-formation study that takes jieba output as a word list.

## 5. Open questions worth settling

- Which exact edition of the 1998 人民日報 corpus (PKU 1-month release? 6-month? the 2000s re-release?) and which MSR training file were used, and are both **hand-segmented and hand-POS-tagged**? (The PKU corpus is manually segmented and tagged; the MSR Bakeoff training data is segmented but not POS-tagged — so the POS tags in `dict.txt` cannot come from MSR, and for the fiction part they come from ICTCLAS output.)
- How were the counts merged across the three sources — raw sum, or weighted? Nothing in the repo says.
- Is there an extractable subset of `dict.txt` that is attested in the hand-annotated portion only? That subset would be the only part with defensible provenance.

## Appendix — reproducing the measurements

```bash
mkdir jieba && cd jieba
base=https://raw.githubusercontent.com/fxsjy/jieba/master
for f in extra_dict/idf.txt.big extra_dict/dict.txt.big extra_dict/dict.txt.small \
         extra_dict/stop_words.txt jieba/dict.txt jieba/analyse/idf.txt Changelog; do
  curl -sSO "$base/$f" ; done
pip install opencc-python-reimplemented
```

```python
from opencc import OpenCC
t2s = OpenCC('t2s')

def load(p, n=2):
    d = {}
    for line in open(p, encoding='utf-8'):
        q = line.split()
        if len(q) >= n:
            d[q[0]] = tuple(q[1:n])
    return d

# dict.txt.big = dict.txt + converted traditional forms, freq/POS copied
d, b = load('dict.txt', 3), load('dict.txt.big', 3)
only_b = [w for w in b if w not in d]
print(len(d), len(b), len(only_b),
      sum(1 for w in only_b if t2s.convert(w) in d),
      sum(1 for w in only_b if d.get(t2s.convert(w)) == b[w]))

# idf.txt.big covers only the head of idf.txt
order = [l.split()[0] for l in open('idf.txt', encoding='utf-8') if l.split()]
big = set(l.split()[0] for l in open('idf.txt.big', encoding='utf-8') if l.split())
n = len(order)
print([sum(1 for w in order[i*n//10:(i+1)*n//10] if w in big) for i in range(10)])

# corpus size behind the IDF values
import math; print(math.exp(13.900677652))
```

## Sources

- [fxsjy/jieba issue #7 — 模型的数据是如何生成的？](https://github.com/fxsjy/jieba/issues/7)
- [jieba README](https://github.com/fxsjy/jieba/blob/master/README.md) (algorithm, ictclas-compatible tagset, FAQ)
- [Commit history, `extra_dict/`](https://github.com/fxsjy/jieba/commits/master/extra_dict)
- [Commit history, `jieba/analyse/idf.txt`](https://github.com/fxsjy/jieba/commits/master/jieba/analyse/idf.txt)
- [Changelog](https://github.com/fxsjy/jieba/blob/master/Changelog)
- All quantitative figures: measured directly on the files listed in §1 on 2026-09-18.
