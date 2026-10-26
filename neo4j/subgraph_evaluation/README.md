# SineMorph Subgraph Quality Evaluation & Image Export Pipeline

This directory contains the automated pipeline for extracting, freezing, and visually exporting representative subgraphs from the **SineMorph 0.6** morphological graph for manual quality annotation and regression testing.

---

## 1. Background & Motivation

During graph development, inspecting individual connected components in database interfaces (such as Neo4j AuraDB) becomes inefficient for systematic quality control, as individual queries must be crafted manually and node positions are not standardized.

Following the quality evaluation methodology proposed by Zdeněk Žabokrtský, this pipeline:
1. **Delimits a fixed, representative sample of 50 subgraphs** from the graph.
2. **Freezes the sample** into a version-controlled JSON dataset for longitudinal tracking.
3. **Renders publication-ready diagram images** (high-resolution PNG, scalable vector SVG, and Graphviz DOT formats).
4. **Prepares an annotation framework** (spreadsheets and an interactive web gallery) to classify errors and quantify problem frequencies across graph releases.

---

## 2. Subgraph Delimitation Specification

Each subgraph is centered around a **seed word** and delimited according to the following rules:

```mermaid
flowchart TD
    subgraph Words ["Word Node Hierarchy"]
        B1["(:word '天文')<br>[Ancestor Base]"]
        S["(:word '天文学')<br>[SEED WORD]"]
        D1["(:word '天文学家')<br>[Descendant Child]"]
        
        S -->|":derived_from (suffix: 学)"| B1
        D1 -->|":derived_from (suffix: 家)"| S
    end

    subgraph Morphs ["Constituent Morphemes"]
        M1["(:morpheme '天')"]
        M2["(:morpheme '文')"]
        M3["(:morpheme '学')"]
        M4["(:morpheme '家')"]
    end

    S -.->|":contains_morph (pos 0)"| M1
    S -.->|":contains_morph (pos 1)"| M2
    S -.->|":contains_morph (pos 2)"| M3
    B1 -.->|":contains_morph"| M1
    B1 -.->|":contains_morph"| M2
    D1 -.->|":contains_morph"| M4
```

1. **Seed Word Selection**:
   - 50 word nodes drawn using reproducible stratified sampling across structural categories (multi-hop derivation chains, affixations, root compounds, cranberry words, and base roots).
2. **Transitive Ancestors**:
   - Follows outgoing `[:derived_from]` and `[:compound_of]` relationships transitively (`*0..`) upwards to all underlying base words.
3. **Descendant Words (Productivity Check)**:
   - Follows incoming derivations and compounds downwards, limited to 1 or 2 child words to prevent combinatorial explosion from high-productivity roots.
4. **Constituent Morphemes**:
   - Attaches all `(:morpheme)` nodes connected to any word in the resulting word set via `[:contains_morph]`.
   - For cranberry words (连绵词, e.g. `橄榄`, `玻璃`), preserves 2-character cranberry morphemes and their `[:combines_into]` connections from single-character units.

---

## 3. Directory Layout & Artifact Inventory

```
neo4j/subgraph_evaluation/
├── README.md                      # Documentation & annotation guidelines
├── export_sample_subgraphs.py     # Automated extraction & rendering CLI pipeline
└── samples/                       # Complete frozen evaluation output
    ├── evaluation_sample_50.json  # Frozen graph snapshot (nodes, edges, seed metadata)
    ├── annotation_sheet.tsv       # Tab-separated spreadsheet for manual annotation
    ├── annotation_sheet.csv       # CSV spreadsheet (Excel / Google Sheets compatible)
    ├── index.html                 # Standalone interactive review gallery & annotation tool
    ├── images/                    # 50 PNG and 50 SVG diagrams (100 image files total)
    │   ├── sample_01_核轰炸.png
    │   ├── sample_01_核轰炸.svg
    │   ├── ...
    │   ├── sample_50_杂音.png
    │   └── sample_50_杂音.svg
    └── dot/                       # 50 Graphviz .dot sources for native graphviz rendering
        ├── sample_01_核轰炸.dot
        └── ...
```

---

## 4. Visual Layout & Color Conventions

The diagrams use a hierarchical tier layout with CJK font support (`Microsoft YaHei`, `SimSun`):

| Element | Visual Style | Color | Text Content |
| :--- | :--- | :--- | :--- |
| **Seed Word** | Rounded box, bold border | `#FFF8E1` (Amber / Gold) | `[SEED WORD] {headword}`<br>`{pinyin} \| {pos} \| {freq_ppm} ppm` |
| **Ancestor Word** | Rounded box, solid border | `#E1F5FE` (Soft Blue) | `[BASE] {headword}`<br>`{pinyin} \| {pos}` |
| **Descendant Word**| Rounded box, solid border | `#F3E5F5` (Soft Purple) | `[DESC] {headword}`<br>`{pinyin} \| {pos}` |
| **Morpheme Node** | Rounded pill | `#F1F8E9` (Mint Green) | `{morph}`<br>`{pinyin}` |
| **Multi-Char Morpheme** | Rounded box | `#E8F5E9` (Emerald) | `[BOUND] {morph}`<br>`{pinyin}` |
| **`[:derived_from]`** | Solid blue arrow | `#1565C0` | `derived_from ({affix}, {affix_type})` |
| **`[:compound_of]`** | Solid teal arrow | `#00796B` | `compound_of ({attached_morph}, {type})` |
| **`[:contains_morph]`**| Dashed gray arrow | `#78909C` | `pos:{idx} [{morpheme_type}]` |
| **`[:combines_into]`** | Dash-dot purple arrow | `#6A1B9A` | `combines_into (pos 0|1)` |

---

## 5. How to Run the Pipeline

The pipeline supports both **live Neo4j database execution** and **offline local dataset fallback**.

### Basic Usage (Auto Mode)
Attempts to connect to Neo4j (via environment variables in `.env`); if the remote database is offline or unauthorized, it automatically falls back to local TSV data (`sinemorph-0.6.tsv` and `neo4j/output/`):

```bash
# Extract and export default 50 stratified subgraphs:
python neo4j/subgraph_evaluation/export_sample_subgraphs.py
```

### Command-Line Options

```bash
# Connect to a live Neo4j instance:
python neo4j/subgraph_evaluation/export_sample_subgraphs.py \
    --mode neo4j \
    --uri neo4j+s://<instance-id>.databases.neo4j.io \
    --user neo4j \
    --password <password>

# Force local TSV mode:
python neo4j/subgraph_evaluation/export_sample_subgraphs.py --mode local

# Custom sample size and random seed:
python neo4j/subgraph_evaluation/export_sample_subgraphs.py --sample-size 100 --seed 2026

# Export specific words for case study:
python neo4j/subgraph_evaluation/export_sample_subgraphs.py \
    --words 人性化 碎玻璃 宝贝儿 咖啡馆 针线活 橄榄

# Only produce JSON and annotation sheets without rendering images:
python neo4j/subgraph_evaluation/export_sample_subgraphs.py --skip-images
```

---

## 6. Annotation Protocol & Error Taxonomy

Annotators inspect each subgraph (either in [`samples/annotation_sheet.tsv`](file:///e:/sinemorph/neo4j/subgraph_evaluation/samples/annotation_sheet.tsv) or via the interactive gallery in [`samples/index.html`](file:///e:/sinemorph/neo4j/subgraph_evaluation/samples/index.html)) and fill in four evaluation columns:

1. **`is_correct`**: `CORRECT` (all relations valid), `INCORRECT` (contains a clear error), or `PARTIAL` (mostly valid, minor affix/boundary issue).
2. **`error_category`**: Standard error classification:
   - `wrong_derivation_direction`: The headword is formed from the base, but the edge direction or affix attribution is inverted.
   - `wrong_base_word`: The identified base word is linguistically incorrect or semantically unrelated.
   - `false_derivation`: A root compound was misclassified as an affix derivation.
   - `false_compound`: An affix derivation, idiom, or transliteration was misclassified as a compound.
   - `incorrect_affix_type`: The affix was misclassified (e.g., grammatical suffix treated as derivational suffix, or root morpheme treated as suffix).
   - `cranberry_error`: Cranberry morpheme (连绵词) not recognized as a unified unit, or a regular compound falsely flagged as cranberry.
   - `segmentation_error`: Word improperly segmented into morphemes.
   - `polyphone_or_pos_mismatch`: Polyphone pronunciation variant or POS tag does not match the compound context.
   - `missing_base`: Expected intermediate base word missing from the lexicon.
3. **`problematic_nodes_or_edges`**: The specific node ID or relationship label that exhibits the issue.
4. **`annotator_notes`**: Explanation and linguistic justification.

---

## 7. Longitudinal Tracking & Regression Testing

To evaluate whether identified problems have been fixed in subsequent versions (e.g., SineMorph 0.7):

1. **Baseline**: The 50 seed words and their extracted subgraphs are permanently frozen in [`evaluation_sample_50.json`](file:///e:/sinemorph/neo4j/subgraph_evaluation/samples/evaluation_sample_50.json).
2. **Re-running on Future Releases**:
   ```bash
   # Load frozen seed words from SineMorph 0.6 and extract from SineMorph 0.7:
   python neo4j/subgraph_evaluation/export_sample_subgraphs.py \
       --output-dir neo4j/subgraph_evaluation/samples_v0.7
   ```
3. **Comparison**:
   Side-by-side inspection of `sample_XX_*.png` between `samples/` and `samples_v0.7/` verifies if the problematic spots flagged during manual annotation have been resolved without introducing regressions.
