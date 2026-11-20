# Neo4j Graph Database Setup & Ingestion for Sinemorph

This directory contains the pipeline for modeling **Sinemorph 0.6** as a Chinese morphological graph in Neo4j.

The graph models words, their constituent morphemes (character + Pinyin syllable pairings), and the morphological relations connecting them, with rule-based affixation detection.

---

## 1. Architecture & Pipeline Overview

The pipeline runs in ordered stages (Steps 1–7):

```mermaid
flowchart TD
    TSV["sinemorph-0.6.tsv"] --> S1["1. import_words.py"]
    TSV --> S2["2. import_morphemes.py"]
    TSV --> S3["3. connect_words_to_morphemes.py"]

    S1 --> W["(:word)"]
    S2 --> M["(:morpheme)"]
    S3 --> REL1["[:contains_morph]"]
    W --> REL1
    REL1 --> M

    M --> S4["4. connect_ambiguous_morphemes.py"]
    S4 --> U1["(:morpheme {pinyin: '#AMBIGUOUS'})"]
    U1 -->|":morph_ambiguity"| M

    W --> S5["5. split_ambiguous_words.py"]
    S5 --> U2["(:word {pinyin: '#AMBIGUOUS'})"]
    U2 -->|":word_ambiguity"| W_CHILD["(:word {reading})"]

    W --> S5b["5b. split_pos_ambiguous_words.py"]
    S5b --> U3["(:word {main_pos: '#AMBIGUOUS'})"]
    U3 -->|":pos_ambiguity"| W_POS["(:word {pos})"]

    M --> S6["6. connect_bound_morphemes.py"]
    S6 --> M_CRAN["(:morpheme {char_length: 2})"]
    M -->|":combines_into"| M_CRAN

    W --> S7["7. connect_word_derivations.py"]
    S7 -->|":derived_from / :compound_of"| W
```

| Step | Script | Target | Count | Description |
| :---: | :--- | :---: | :---: | :--- |
| **1** | `neo4j/import_words.py` | Nodes: `:word` | **123,407** | Headword lexical entries with `ambiguous_construction` attribute |
| **2** | `neo4j/import_morphemes.py` | Nodes: `:morpheme` | **10,732** | Tone-merged character-syllable pairings across 9,553 characters |
| **3** | `neo4j/connect_words_to_morphemes.py` | Edges: `[:contains_morph]` | **298,394** | Word-to-morpheme relations with position & affix type (291,849 root, 5,757 suffix, 698 infix, 90 prefix) |
| **4** | `neo4j/connect_ambiguous_morphemes.py` | Nodes & Edges | **1,050** umbrella nodes<br>**2,229** `[:morph_ambiguity]` | Connects polyphonic morphemes (letter differences) under umbrella parent nodes |
| **5** | `neo4j/split_ambiguous_words.py` | Nodes & Edges | **1,631** ambiguous parents<br>**3,381** child `:word` nodes<br>**3,381** `[:word_ambiguity]` | Splits letter-differing words by pronunciation; resolves POS via Moedict |
| **5b**| `neo4j/split_pos_ambiguous_words.py` | Nodes & Edges | **34,657** ambiguous parents<br>**83,490** child `:word` nodes<br>**82,579** `[:pos_ambiguity]` | Splits multi-POS words into umbrella parents (`main_pos: '#AMBIGUOUS'`) and child POS nodes |
| **6** | `neo4j/connect_bound_morphemes.py` | Nodes & Edges | **2,482** bound morpheme flags<br>**299** combined 2-char `:morpheme` nodes<br>**598** `[:combines_into]`<br>**39** `[:abbreviation_of]` | Merges 2-char cranberry morphemes (连绵词) and connects constituent morphemes |
| **7** | `neo4j/connect_word_derivations.py` | Edges: `:word` $\rightarrow$ `:word` | **1,440** `[:derived_from]`<br>**16,033** `[:compound_of]` | Links complex words to constituent base words (Signal 1 WFS; **8,648** connect to POS umbrella parents, **8,825** connect to specific reading nodes with phonetic precision) |

---

## 2. Graph Schema & Attributes

### A. Node Label `:word`
* **Uniqueness Constraint**: `(:word {word_id})` is unique.
* **Search Index**: Indexed on `w.headword` for fast lookup.
* **Word Ambiguity**: Headwords with pronunciations differing in base letters are transformed into ambiguous umbrella parents (`pinyin = '#AMBIGUOUS'`), with separate child `:word` nodes for each pronunciation variant. Tone-only differences (e.g. `ma4` vs `ma5`, `kan1` vs `kan4`) are preserved combined without splitting.

| Property | Type | Example | Description |
| :--- | :---: | :---: | :--- |
| `word_id` | `String` | `"中国_Zhong1 guo2"`, `"行_#AMBIGUOUS"`, `"行_hang2"` | Unique identifier (`{headword}_{pinyin}`) |
| `headword` | `String` | `"中国"`, `"行"` | Headword character string |
| `pinyin` | `String` | `"Zhong1 guo2"`, `"#AMBIGUOUS"`, `"hang2"` | Specific Pinyin reading or `'#AMBIGUOUS'` |
| `is_ambiguous` | `Boolean` | `false`, `true` | `true` only for parent umbrella word nodes |
| `freq_ppm` | `Float` | `1563.42` | Corpus frequency in Parts Per Million |
| `main_pos` | `String` | `"NOUN"`, `"VERB"` | Part-of-Speech tag (resolved via Moedict for child nodes) |
| `pos_distrib`| `String` | `"NOUN:0.98 | PROPN:0.02"` | Corpus POS distribution breakdown |
| `ambiguous_construction` | `Boolean` | `false`, `true` | `true` for 3-char words with structural ambiguity (both AB & BC exist or neither exists), and all 4- & 5-char words. `false` for 1- & 2-char words and resolved 3-char compounds. |

### B. Node Label `:morpheme`
* **Uniqueness Constraint**: `(:morpheme {morpheme_id})` is unique.
* **Tone-Merging**: Syllable pronunciations differing *only* in tone digits (1–5) are unified into a single `:morpheme` node (e.g. `个_ge3 / ge4 / ge5`, `中_zhong1 / zhong4`, `行_hang2 / hang4 / hang5`).
* **Parent Ambiguity**: Characters whose readings differ *only* by tone do **not** have an `#AMBIGUOUS` parent node. Only true polyphonic characters (多音字 with distinct base letters, e.g. `行` as `hang`, `heng`, `xing`) possess an umbrella parent morpheme (`pinyin = '#AMBIGUOUS'`).
* **Multi-Character Morphemes (连绵词 / 双音节单纯词)**: Disyllabic monomorphemic units (e.g. `玻璃`, `蜘蛛`, `噢咻`, `狴犴`) are represented as 2-character `:morpheme` nodes with `char_length = 2`. Their constituent single characters are bound forms (`is_bound = true`) that are bound together into this composite morpheme via `[:combines_into]`.

| Property | Type | Example | Description |
| :--- | :---: | :---: | :--- |
| `morpheme_id` | `String` | `"行_hang2 / hang4 / hang5"`, `"玻璃_bo1 li5"` | Unique identifier (`{morph}_{pinyin}`) |
| `morph` | `String` | `"行"`, `"玻璃"` | Chinese character(s) |
| `pinyin` | `String` | `"hang2 / hang4 / hang5"`, `"bo1 li5"` | Pinyin syllable(s) or `'#AMBIGUOUS'` |
| `is_ambiguous` | `Boolean` | `false`, `true` | `true` only for umbrella parent morphemes |
| `is_bound` | `Boolean / String` | `true`, `'contextual'` | Boundness status (`true` for bound characters/roots) |
| `char_length` | `Integer` | `1`, `2` | Character length (2 for multi-character morphemes) |

### C. Relationship `[:contains_morph]`
* Direction: `(:word)-[:contains_morph]->(:morpheme)`
* **Factorization on Split Words**:
  - **Common Morphemes**: If a character position has the exact same pronunciation across all readings of a headword (e.g. `创_chuang1 / chuang4` in `重创`), it connects directly to the ambiguous parent node `(:word {pinyin: '#AMBIGUOUS'})`.
  - **Differentiating Morphemes**: If a character position varies across readings (e.g. `重_chong2` vs `重_zhong4` in `重创`), each variant connects strictly to its corresponding child word node.
* **Cranberry Monomorphemic Words (3-Tier Hierarchy)**:
  - For cranberry words (连绵词 / 单纯词, e.g. `萐莆`, `玻璃`, `蜘蛛`), the word node `(:word)` connects via `[:contains_morph {position: 0, morpheme_type: 'root'}]` strictly to the unified 2-character `:morpheme` node (`char_length = 2`).
  - The word is purely monomorphemic (contains 1 root morpheme), and its constituent characters connect to the 2-character morpheme via `[:combines_into]`.

| Property | Type | Example | Description |
| :--- | :---: | :---: | :--- |
| `position` | `Integer` | `0, 1, 2...` | 0-indexed position of the morpheme in the word |
| `morpheme_type`| `String` | `'root'`, `'bound_root'` | Morphological classification: `'root'`, `'bound_root'`, `'prefix'`, `'suffix'`, `'infix'` |

### D. Relationship `[:morph_ambiguity]`
* Direction: `(:morpheme {pinyin: '#AMBIGUOUS'})-[:morph_ambiguity]->(:morpheme {pinyin: <reading>})`
* Connects the general character umbrella node to all its concrete base-letter pronunciation variants.

### E. Relationship `[:word_ambiguity]`
* Direction: `(:word {pinyin: '#AMBIGUOUS'})-[:word_ambiguity]->(:word {pinyin: <reading>})`
* Connects an ambiguous headword umbrella node to its pronunciation-specific child lexical entries.

### E2. Relationship `[:pos_ambiguity]`
* Direction: `(:word {is_ambiguous: true, main_pos: '#AMBIGUOUS'})-[:pos_ambiguity {pos: <pos>, weight: <float>}]->(:word {is_ambiguous: false})`
* Connects an umbrella parent word node with ambiguous POS to its individual part-of-speech child nodes (e.g. `怎么_#AMBIGUOUS` $\longrightarrow$ `怎么_zen3 me5_ADV` and `怎么_zen3 me5_PRON`).
* Child nodes have singular `main_pos` and `pos_distrib: null`. Compounds and derivations connect directly to the umbrella parent node.

### F. Relationship `[:combines_into]`
* Direction: `(:morpheme {char_length: 1, is_bound: true})-[:combines_into {position: 0|1, word: <host_word>}]->(:morpheme {char_length: 2})`
* Connects the constituent bound single-character morphemes to their unified 2-character morpheme node (連綿詞, e.g. `玻_bo1` (pos 0) $\longrightarrow$ `玻璃_bo1 li5` $\longleftarrow$ `璃_li5` (pos 1); `噢_yu3` (pos 0) $\longrightarrow$ `噢咻_yu3 xu3` $\longleftarrow$ `咻_xu3` (pos 1)).
* **Linguistic & Graph Precision**: Matches strictly against pronunciation-specific concrete morphemes, completely excluding `#AMBIGUOUS` umbrella nodes and preventing combinatorial cross-product clutter between unrelated phonetic readings.

### G. Relationship `[:abbreviation_of]`
* Direction: `(:word)-[:abbreviation_of {components: <segmented_string>}]->(:word)`
* Connects abbreviated compound headwords directly to their expanded full-form word entries (e.g. `中科院` $\longrightarrow$ `中國社會科學院`, `世博會` $\longrightarrow$ `世界博覽會`).

### H. Relationship `[:derived_from]`
* Direction: `(:word {headword: compound})-[:derived_from {affix: <char>, affix_type: <prefix|suffix>, branching: <left|right>}]->(:word {headword: base})`
* Connects complex words formed via affixation to their free base words (e.g. `(:word {headword: '人性化'})-[:derived_from {affix: '化', affix_type: 'suffix', branching: 'left'}]->(:word {headword: '人性'})`).
* **Phonetic Precision Targeting**: Connects directly to the specific pronunciation child node (e.g. `(:word {word_id: '说得_shuo1 de5'})-[:derived_from]->(:word {word_id: '说_shuo1'})`) matching the constituent's reading. Connects to the umbrella parent node (`{base}_#AMBIGUOUS`) only for POS-ambiguous words or if the pronunciation variant is genuinely unresolved.

### I. Relationship `[:compound_of]`
* Direction: `(:word {headword: compound})-[:compound_of {attached_morpheme: <char>, branching: <left|right>, rule_reason: <reason>}]->(:word {headword: base})`
* Connects complex words formed by root combining, bound morphemes, or cranberry units to their base words (e.g. `(:word {headword: '碎玻璃'})-[:compound_of {attached_morpheme: '碎', branching: 'right'}]->(:word {headword: '玻璃'})`).
* **Phonetic Precision Targeting**: Connects directly to the specific pronunciation child node (e.g. `(:word {word_id: '垃圾桶_la1 ji1 tong3'})-[:compound_of]->(:word {word_id: '垃圾_la1 ji1'})`) matching the constituent's reading. Connects to the umbrella parent node (`{base}_#AMBIGUOUS`) only for POS-ambiguous words or if the pronunciation variant is genuinely unresolved.


---

## 3. Affix Rules & Safeguards

The classification of `morpheme_type` is determined by position and affix inventories:

### Affix Inventories (Configurable via `.env` / `affix_config.py`)
Canonical simplified Chinese affix inventory (aligned with COLING specification):
* **Prefixes**: `第`, `啊`
* **Infixes** (polysemous / free roots): `得`, `不`
* **Derivational Suffixes**:
  * *Polysemous / free roots (verbs)*: `子`, `儿`, `化`, `性`
  * *Non-polysemous*: `头`, `巴`, `者`
* **Grammatical Suffixes**:
  * *Polysemous / free roots (verbs)*: `了`, `过`
  * *Non-polysemous*: `着`, `们`

### Rules & Parsing Logic
1. **Single-Character Words**: Always marked as `'root'`.
2. **Prefix Peeling (Forward)**:
   - Starting from `position = 0` up to `len - 2`, characters matching prefixes are marked as `'prefix'`.
3. **Suffix Peeling (Backward)**:
   - Starting from the last character `position = len - 1` backwards down to `1`, characters matching the suffix list are marked as `'suffix'`.
   - Supports stacked suffixes (e.g. `人性化` $\rightarrow$ `化` is suffix, `性` is suffix; `老头儿` $\rightarrow$ `儿` is suffix, `头` is suffix).
4. **Infix Detection**:
   - For characters strictly inside a word (`0 < position < len - 1`), if matching `得` or `不` and not already marked as an affix, marked as `'infix'` (e.g. `吃不消`, `对得起`).
   - **Special rules for `不`**:
     - `不` is only treated as an infix in **3-character words** (in 4+ character idioms like `痛不欲生` or `截然不同`, it functions as a negation `'root'`).
     - In 3-character words, if `不` is followed by `是` (`.不是`, e.g. `可不是`, `是不是`, `莫不是`), `不` is marked as `'root'` rather than `'infix'`.
5. **Default**: All other positions are marked as `'root'`.

### Safeguard: Root Preservation
Characters like `儿`, `子`, `头`, `性`, `过` are polysemous—they function as suffixes in compounds, but also as free roots.
* **Safeguard**: `position = 0` can **never** be marked as a `suffix`.
* This prevents words like `儿子` (`er2 zi5`), `头儿` (`tou2 r5`), `性子` (`xing4 zi5`), or `儿化` (`er2 hua4`) from losing their root. In `儿子`, `儿` (position 0) remains `'root'` while `子` (position 1) is `'suffix'`. Every word is guaranteed to possess at least one root.

---

## 4. Execution Guide

### Prerequisites
```bash
pip install neo4j python-dotenv
```

Configure `neo4j/.env` with your instance credentials:
```ini
NEO4J_URI=neo4j+s://<instance-id>.databases.neo4j.io
NEO4J_USER=UFAL
NEO4J_PASSWORD=your_password
NEO4J_DATABASE=neo4j
```

### Dry Runs (Validate Data Parsing Offline)
```bash
# 1. Test word parsing & construction ambiguity
python neo4j/import_words.py --dry-run

# 2. Test morpheme extraction
python neo4j/import_morphemes.py --dry-run

# 3. Test relationship extraction & affix rules
python neo4j/connect_words_to_morphemes.py --dry-run

# 4. Test ambiguous umbrella morphemes (requires Neo4j connection)
python neo4j/connect_ambiguous_morphemes.py --dry-run

# 5. Test ambiguous word splitting & review files generation
python neo4j/split_ambiguous_words.py --dry-run

# 5b. Test multi-POS word splitting & review files generation
python neo4j/split_pos_ambiguous_words.py --dry-run

# 6. Test bound morphemes, cranberry pairs, and abbreviation ingestion
python neo4j/connect_bound_morphemes.py --dry-run

# 7. Test word derivation and compounding pairs ingestion
python neo4j/connect_word_derivations.py --dry-run

# 8. Test word ambiguous construction attribute classification
python neo4j/set_ambiguous_construction.py --dry-run
```

### Automated Full Pipeline Execution & Database Reset
You can reset the database and execute all ingestion stages automatically with a single command using [`neo4j/run_pipeline.py`](file:///e:/sinemorph/neo4j/run_pipeline.py):

```bash
# Wipe database completely and rerun the entire pipeline from scratch:
python neo4j/run_pipeline.py --clear

# Run ingestion without wiping (updates in-place):
python neo4j/run_pipeline.py

# Wipe the database only (leaves it blank):
python neo4j/run_pipeline.py --wipe-only
```

### Manual Ingestion Step-by-Step
Alternatively, execute the individual scripts in sequence:
```bash
# Step 1: Import 123,407 :word nodes (with ambiguous_construction attribute)
python neo4j/import_words.py

# Step 2: Import 10,732 tone-merged :morpheme nodes
python neo4j/import_morphemes.py

# Step 3: Connect words to morphemes (298,394 edges)
python neo4j/connect_words_to_morphemes.py

# Step 4: Connect polyphonic morphemes to umbrella parents (1,050 umbrella nodes, 2,229 edges)
python neo4j/connect_ambiguous_morphemes.py

# Step 5: Split ambiguous words into parent + child nodes (1,631 parents, 3,381 children, 3,381 edges)
python neo4j/split_ambiguous_words.py

# Step 5b: Split multi-POS words into parent + child nodes (16,411 parents, 35,696 children, 35,696 edges)
python neo4j/split_pos_ambiguous_words.py

# Step 6: Connect bound morphemes, cranberry pairs, and abbreviations
python neo4j/connect_bound_morphemes.py

# Step 7: Connect word derivations & compounds (17,943 edges: 3,374 derived_from, 14,569 compound_of)
python neo4j/connect_word_derivations.py

# Optional: Backfill / verify ambiguous construction attribute on live graph
python neo4j/set_ambiguous_construction.py
```

---

## 5. Cypher Exploration Queries

```cypher
// 1. Inspect a compound word and all its constituent morphemes
MATCH (w:word {headword: '人性化'})-[r:contains_morph]->(m:morpheme)
RETURN w.headword, r.position, r.morpheme_type, m.morph, m.pinyin
ORDER BY r.position;

// 2. Find words containing an infix
MATCH (w:word)-[r:contains_morph {morpheme_type: 'infix'}]->(m:morpheme)
RETURN w.headword, w.pinyin, m.morph
LIMIT 10;

// 3. Find words with stacked suffixes (words with more than 1 suffix)
MATCH (w:word)-[r:contains_morph {morpheme_type: 'suffix'}]->(m:morpheme)
WITH w, count(r) AS suffix_count
WHERE suffix_count > 1
RETURN w.headword, w.pinyin, suffix_count
ORDER BY suffix_count DESC
LIMIT 15;

// 4. Explore an umbrella morpheme and all its pronunciation readings
MATCH (u:morpheme {morph: '行', pinyin: '#AMBIGUOUS'})-[r:morph_ambiguity]->(variant:morpheme)
RETURN u.morph, variant.pinyin, variant.morpheme_id;

// 5. Explore an ambiguous word and its specific pronunciation child nodes with resolved POS
MATCH (parent:word {headword: '重创', pinyin: '#AMBIGUOUS'})-[r:word_ambiguity]->(child:word)
RETURN parent.headword, child.pinyin, child.main_pos, child.word_id;

// 6. Traverse from a specific child word directly to its constituent morpheme readings
MATCH (child:word {headword: '重创'})-[r:contains_morph]->(m:morpheme)
RETURN child.word_id, child.pinyin, child.main_pos, r.position, r.morpheme_type, m.morpheme_id;

// 7. Find top polyphonic words split in the dictionary
MATCH (parent:word {pinyin: '#AMBIGUOUS'})-[r:word_ambiguity]->(child:word)
RETURN parent.headword AS headword, count(child) AS num_readings, collect(child.pinyin + ' [' + child.main_pos + ']') AS readings
ORDER BY num_readings DESC;

// 8. Query cranberry morphemes and their combined 2-character units (連綿詞)
MATCH (m1:morpheme)-[r1:combines_into {position: 0}]->(cran:morpheme)<-[r2:combines_into {position: 1}]-(m2:morpheme)
RETURN m1.morph AS char1, m1.pinyin AS py1, m2.morph AS char2, m2.pinyin AS py2, cran.morph AS combined, cran.pinyin AS word_pinyin
LIMIT 15;

// 9. Query compound word abbreviations and their expanded forms
MATCH (w_abbr:word)-[r:abbreviation_of]->(w_full:word)
RETURN w_abbr.headword AS abbreviation, w_full.headword AS full_form, r.components AS components
ORDER BY abbreviation;

// 10. Query word derivations with their affix and base word
MATCH (c:word)-[r:derived_from]->(b:word)
RETURN c.headword AS compound, r.affix AS affix, r.affix_type AS type, r.branching AS branching, b.headword AS base
LIMIT 15;

// 11. Query compounds formed from bound roots or cranberry pairs
MATCH (c:word)-[r:compound_of]->(b:word)
RETURN c.headword AS compound, r.attached_morpheme AS morph, r.morpheme_type AS type, r.rule_reason AS reason, b.headword AS base
LIMIT 15;

// 12. Find complex words that connect to an ambiguous umbrella parent (#AMBIGUOUS)
MATCH (c:word)-[r]->(b:word)
WHERE type(r) IN ['derived_from', 'compound_of'] AND b.is_ambiguous = true
RETURN c.headword AS compound, type(r) AS rel, b.headword AS base, b.word_id AS umbrella_id
LIMIT 15;

// 13. Trace a derivational chain from 3-char word to base word to character morphemes
MATCH (c:word {headword: '人性化'})-[:derived_from]->(base:word)-[r:contains_morph]->(m:morpheme)
RETURN c.headword, base.headword, r.position, m.morph, m.pinyin;

// 14. Query words by construction ambiguity status
MATCH (w:word)
WHERE w.ambiguous_construction = true
RETURN size(w.headword) AS char_len, count(w) AS ambiguous_count
ORDER BY char_len;
```

---

## 6. Moedict & Multi-Source Reference Extraction Pipelines

### A. Morpheme (Character + Pinyin) to POS Mapping
Extracts all free/syntactic single-character morpheme pronunciations along with their Chinese and Universal Dependencies (UPOS) parts of speech (bound morphemes without POS are filtered out):

```bash
# Generate filtered JSON and TSV reference mappings in neo4j/output/
python neo4j/extract_pinyin_pos.py

# Or run with --dry-run to inspect polyphone stats without writing files:
python neo4j/extract_pinyin_pos.py --dry-run
```

* **`neo4j/output/morpheme_pinyin_pos.json`**: Hierarchical map of `character -> pinyin -> { bopomofo, zh_pos, upos }` across 11,161 characters.
* **`neo4j/output/morpheme_pinyin_pos.tsv`**: Flat table with columns `character`, `pinyin`, `bopomofo`, `zh_pos`, `upos`, `is_polyphonic` across 12,610 entries.

### B. Bound Morphemes to Compound Words Mapping
Identifies all bound morphemes (黏著語素 / 連綿詞) that cannot stand alone as words and instead redirect to their host compound word (e.g. `㑩` $\rightarrow$ `儸儸`, `蝴` $\rightarrow$ `蝴蝶`, `葡` $\rightarrow$ `葡萄`):

```bash
# Generate bound morphemes TSV and JSON datasets
python neo4j/extract_bound_morphemes.py
```

* **`neo4j/output/bound_morphemes.tsv`**: 1,605 bound morpheme references with columns:
  `character_simp`, `character_trad`, `pinyin`, `bopomofo`, `associated_word_simp`, `associated_word_trad`, `associated_word_pinyin`, `associated_word_zh_pos`, `associated_word_upos`, `reference_text`
* **`neo4j/output/bound_morphemes.json`**: Structured JSON dataset of bound morpheme references.

### C. Word Ambiguity Review Datasets
Generated by `neo4j/split_ambiguous_words.py` and `neo4j/split_pos_ambiguous_words.py` for manual verification and linguistic audit:
* **`neo4j/output/split_ambiguous_words_review.tsv`**: All 1,631 polyphonic words split into 3,381 pronunciation-specific child rows with resolved POS and resolution method.
* **`neo4j/output/tone_only_words_review.tsv`**: All 2,975 multi-pinyin words whose readings differ only in tone (e.g. `ma4` vs `ma5`, `kan1` vs `kan4`) and remain preserved as single un-split words.
* **`neo4j/output/split_pos_words_review.tsv`**: All 16,411 monophonic multi-POS words split into 35,696 child POS nodes with their respective POS weights.

### D. Unified Bound Morphemes, Cranberry Pairs, & Abbreviations
Consolidates MOEDICT references, Viki's 3-character manual annotations, and CC-CEDICT glosses into graph-ready datasets:

```bash
# Unify all sources into final TSV/JSON catalogs
python neo4j/unify_bound_morphemes.py

# Ingest into Neo4j
python neo4j/connect_bound_morphemes.py
```

* **`neo4j/output/unified_bound_morphemes.tsv` & `.json`**: 2,482 cataloged bound morphemes (2,460 strictly bound, 22 contextual `bf`, 568 cranberry morphemes).
* **`neo4j/output/cranberry_pairs.tsv` & `.json`**: 299 validated disyllabic cranberry pairs (连绵词).
* **`neo4j/output/abbreviation_pairs.tsv` & `.json`**: 39 curated abbreviation-to-expansion pairs with component word segmentations.

### E. Word-to-Word Derivations & Compounds (Signal 1 WFS)
Implements Signal 1 of Word Formation Structure parsing, resolving base words for 3-character and 4-character compounds using affix peeling, strictly bound morphemes, and cranberry protections:

```bash
# 1. Extract base derivation and compounding pairs
python neo4j/extract_word_derivation_pairs.py

# 2. Ingest into Neo4j
python neo4j/connect_word_derivations.py
```

* **`neo4j/output/word_base_derivations.tsv` & `.json`**: **17,943** extracted word-to-word relationships:
  - **3,374** `[:derived_from]` edges (affix-attached derivations)
  - **14,569** `[:compound_of]` edges (root / bound root / cranberry compounds)
  - **6,778** direct connections to umbrella parent nodes (`#AMBIGUOUS`)
  - **11,165** connections to specific reading nodes
* **`neo4j/output/held_off_ambiguous_compounds.tsv`**: **2,839** structurally tied compounds (where both `[AB]` and `[BC]` are words and neither is a bound affix), held off for Signal 2 (corpus PMI & syntactic head skew).
* **Evaluation Accuracy**: Validated on Viki's 5,999 gold-annotated compound tree structures, achieving **97.96% accuracy** (2,545 matches out of 2,598 testable trees, with only 53 mismatches).

### F. Word Ambiguous Construction Dataset
Identifies words that require morphological constituency resolution due to structural ambiguity or multi-character length:
- **1- and 2-character words**: Marked as `ambiguous_construction = false` (all covered / base monomorphemic or disyllabic compounds).
- **3-character words**:
  - `ambiguous_construction = true` for cases of structural ambiguity: both `AB` and `BC` exist as candidate subwords (2,839 tied compounds) or neither exists in the lexicon (6,436 unlisted base words). Total = 9,275 words (34.3%).
  - `ambiguous_construction = false` for resolved 3-character compounds (17,730 words, 65.7%).
- **4- and 5-character words**: Marked as `ambiguous_construction = true` (10,661 4-character words, 2,846 5-character words).

```bash
# Audit or batch-update Neo4j word nodes:
python neo4j/set_ambiguous_construction.py --dry-run
python neo4j/set_ambiguous_construction.py
```

* **`neo4j/output/word_ambiguous_construction.tsv`**: Full catalog of 123,407 words with columns `headword`, `char_length`, `ambiguous_construction`, and `reason`.

### G. Subgraph Quality Evaluation & Image Export
Extracts and freezes a representative sample of 50 subgraphs for quality assessment, manual error classification, and regression tracking:
- See **[`neo4j/subgraph_evaluation/README.md`](subgraph_evaluation/README.md)** for full documentation, visual conventions, and annotation protocols.
- Runs via `python neo4j/subgraph_evaluation/export_sample_subgraphs.py`.
- Generates frozen JSON data, 100 PNG/SVG diagrams, Graphviz `.dot` files, an interactive gallery (`index.html`), and annotation sheets (`.tsv`, `.csv`).

