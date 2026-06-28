# Phase 2: Building the Unified Schema

The final goal of the extraction scripts is to mathematically fuse the empirical corpus data (from Phase 1) with standard dictionary data into a single, massive wide-table format (`unified_lemmas.tsv`). Because these datasets originate from completely different ecosystems (academic corpora vs. open-source dictionaries), the data normalization logic is highly complex.

*   **Individual Extraction Scripts (`extract_*.py`)**: We use specialized data-wranglers (e.g., `extract_wiktionary.py`, `extract_moedict.py`) to standardize 5 entirely different file formats into identical intermediate TSVs. Crucially, **Simplified Chinese** is established as the strict, mathematically guaranteed primary key. Regardless of what the source dictionary claims is Simplified, every single extraction script wraps the final key in a strict OpenCC `t2s.convert()` pass to prevent any hardcoded Traditional characters or mixed-scripts from leaking into the `unified_lemmas.tsv`.
    *   **Wiktionary JSONL Parsing (`extract_wiktionary.py`):** Scans massive multi-gigabyte Wiktionary dumps, strictly filtering for `"lang_code": "zh"`. It dives into the deeply nested JSON tree to extract Traditional/Simplified forms, Mandarin Pinyin/Bopomofo tags, translations, synonyms, and **register/dialect tags** (e.g., `archaic`, `slang`, `colloquial`). It anchors the record on the Simplified form by forcing the extracted form through `t2s`.
    *   **CEDICT Parsing (`extract_cedict.py`):** Parses the raw CC-CEDICT text file using a strict regex pattern `^(\S+)\s+(\S+)\s+\[(.*?)\]\s+/(.*)/`. This extracts the Simplified character as the key (further validated via `t2s`), Traditional character as a secondary property, Pinyin string, and the raw English meaning block. It splits multiple meanings by `/` and deduplicates them using a custom `clean_meaning()` function.
    *   **Moedict Parsing (`extract_moedict.py`):** Parses the official Moedict CSV. Because Moedict is natively Traditional, the script uses OpenCC (`t2s`) to dynamically generate and anchor the data on a Simplified key. It also natively extracts Bopomofo (`注音一式`), synonyms, and antonyms. Crucially, Moedict embeds Part-Of-Speech (POS) tags directly inside its definition strings (e.g., `[動]將某種語言文字...`). The script uses regex `\[(.*?)\]` to extract these hidden POS tags into a standalone column, stripping them out of the `meaning_zh` string.
    *   **Corpus Frequency Pruning (`extract_intercorp.py` & `extract_leipzig.py`):** When extracting from the Intercorp and Leipzig frequency lists, it applies aggressive pre-filtering. Any token containing non-Han characters (`^[\u4e00-\u9fff]+$`) or possessing a frequency `< 10` is dropped immediately to prevent parser hallucinations from bloating the pipeline. The script retains the native forms as the primary key but enforces `t2s.convert()` to strip any leaked Traditional subtitle text. It also uses OpenCC `s2t` to calculate the Traditional fallback.
    *   **Pinyin Normalization (`extract_utils.py`):** To prepare for cross-referencing, it executes `normalize_pinyin()`—stripping all tone marks (e.g., `ā` $\rightarrow$ `a`), converting `ü`/`v` to `u`, and dropping non-alphabet characters to yield a "bare" pinyin string.
    *   **Proper Noun Isolation (`extract_utils.py`):** It uses a heuristic `is_proper_noun_or_name()` check to deliberately prevent merging proper nouns (like cities or surnames) with common nouns that happen to share the same characters and pinyin.

*   **`merge_sources.py`**: Performs the massive multi-way horizontal join of all standardized TSVs into `unified_lemmas.tsv`.
    *   **The Composite Key Collision Resolution:** Dictionaries frequently list multiple distinct entries for the exact same word (polyphones). To resolve this, the script does not merge purely on the character. It uses a composite key of `(Simplified Character, Normalized Pinyin)`.
    *   **Handling Asymmetric Data (The Pinyin Gap):** Dictionaries contain Pinyin, but our extracted corpus data (Intercorp/Leipzig) does *not*. The script solves this by processing all Pinyin-bearing dictionaries first. When it encounters corpus frequency data, it dynamically attaches those frequencies to *all* existing dictionary keys that share that Simplified character. If a corpus word is entirely missing from all dictionaries, it creates a new orphan node using an empty pinyin string `(Character, "")`.
    *   **Intelligent Aggregation:** When merging overlapping dictionary entries, if text fields (like definitions, POS tags, or differing Traditional character variants) differ, it deduplicates and concatenates them with `|`. If frequency columns overlap, it parses the integers and mathematically sums them, ensuring zero data loss during the unification.

---

## Final Output Example (`unified_lemmas.tsv`)

After the `merge_sources.py` script executes, the final product of Phase 2 is an incredibly wide table combining lexical definitions, phonetics, and empirical corpus frequencies into a single source of truth. 

Here is a simplified example of what a row looks like for the word `翻譯` (to translate):

| simplified | traditional | cedict_pinyin | cedict_meaning_en | moedict_bopomofo | moedict_meaning_zh | moedict_pos | wiktionary_pos | intercorp_pos | intercorp_freq |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **翻译** | 翻譯 | fanyi | to translate / translator / interpretation | ㄈㄢ ㄧˋ | 將某種語言文字用另外一種語言文字表達。 | 動 | Verb \| Noun | NOUN:3190 \| VERB:2901 | 6091 |

### Column Breakdown:
*   **The Anchor:** `simplified` is the universal key uniting the datasets. Different traditional variants will be mapped and collapsed into `traditional` (separated by `|` if diverse).
*   **Dictionary Extractions:** `cedict_*`, `moedict_*`, and `wiktionary_*` columns contain the parsed and deduplicated definitions, normalized pinyin, bopomofo, and POS tags native to each dictionary. *(Notice how the regex successfully extracted `動` (Verb) into the `moedict_pos` column).*
*   **Corpus Extractions:** `intercorp_pos` and `intercorp_freq` show the exact empirical distribution of the word in the wild. For example, `NOUN:3190 | VERB:2901` proves that in spoken subtitles, `翻譯` acts as a Noun slightly more often than a Verb, giving statistical backing to the Wiktionary POS tag.
