#!/usr/bin/env python3
"""
Build a DuckDB version of Sinemorph from the same flat-file inputs used by the
Neo4j ingestion pipeline (neo4j/*.py), WITHOUT touching a live Neo4j instance.

Full-parity build (see duckdb/README.md, "Design: built from the Neo4j
pipeline's own logic"). Reuses the existing pure-Python extraction/
classification functions from neo4j/*.py by loading those files as standalone
modules (not installed packages) and calling their functions directly,
rather than re-deriving the affix-peeling / 3-4 char compound resolution /
ambiguity-splitting logic by hand.

Deliberate deviations from the current neo4j/ scripts, documented in
duckdb/README.md:

  1. Affix inventories: ufal/sinemorph#38 (two independently-drifted affix
     inventories) is resolved upstream by neo4j/affix_config.py, which every
     loaded module imports; this script only asserts they agree and no longer
     overrides anything.
  2. Uses its own in-memory word_ambiguity / pos_ambiguity splits (steps 3-4)
     as the phonetic_splits / pos_parents inputs of
     extract_word_derivation_pairs.process_word(), instead of the on-disk
     split_*_review.tsv files, so derivation targets cannot drift from the
     word table assembled in step 6.

Pipeline order (mirrors neo4j/README.md's step numbering 3 -> 4 -> 5 -> 5b ->
7, with morph_ambiguity computed directly rather than via step "4"'s Cypher,
since that step's logic is only expressed as live MATCH/MERGE statements --
see inline comment at morph_ambiguity below):

  1. contains_morph (per-headword, flattened word_id) -- connect_words_to_morphemes
  2. morpheme + morph_ambiguity                        -- import_morphemes + fresh grouping
  3. word_ambiguity split (pinyin)                      -- split_ambiguous_words
  4. pos_ambiguity split (POS, excludes step 3's headwords) -- split_pos_ambiguous_words
  5. derived_from / compound_of, WITH the real umbrella_parents set
     from steps 3+4                                     -- extract_word_derivation_pairs
  6. Final word table assembly (flattened / parent+children of each kind)
  7. Final contains_morph assembly (untouched / renamed / repartitioned)
  8. combines_into, abbreviation_of                      -- connect_bound_morphemes

Usage:
    python duckdb/build_db.py
"""

import os
import re
import sys
import csv
import json
import time
import importlib.util
from collections import defaultdict, Counter

import duckdb
import pandas as pd

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
NEO4J_DIR = os.path.join(REPO_ROOT, "neo4j")
OUTPUT_DIR = os.path.join(SCRIPT_DIR, "output")
DB_PATH = os.path.join(OUTPUT_DIR, "sinemorph.duckdb")
SINEMORPH_TSV = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
MORPHEME_POS_TSV = os.path.join(NEO4J_DIR, "output", "morpheme_pinyin_pos.tsv")

# Canonical affix inventory references (centralized in neo4j/affix_config.py, configurable via .env)
# All loaded modules below import directly from affix_config.py.


def load_module(name, path):
    """Load a neo4j/*.py file as a standalone module by explicit path.

    Deliberately does NOT add neo4j/ or repo_root to sys.path: the directory
    is named `neo4j`, same as the installed `neo4j` PyPI driver package that
    these scripts themselves `from neo4j import GraphDatabase` -- adding it to
    sys.path would shadow the real package. spec_from_file_location sidesteps
    that entirely.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def log(msg):
    print(f"[build_db] {msg}", flush=True)


def main():
    t_start = time.time()
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    log("Loading neo4j/*.py as standalone modules (pure-logic reuse, no Neo4j connection)...")
    import_morphemes_mod = load_module("sm_import_morphemes", os.path.join(NEO4J_DIR, "import_morphemes.py"))
    connect_words_mod = load_module("sm_connect_words_to_morphemes", os.path.join(NEO4J_DIR, "connect_words_to_morphemes.py"))
    wfs_mod = load_module("sm_extract_word_derivation_pairs", os.path.join(NEO4J_DIR, "extract_word_derivation_pairs.py"))
    connect_bound_mod = load_module("sm_connect_bound_morphemes", os.path.join(NEO4J_DIR, "connect_bound_morphemes.py"))
    split_words_mod = load_module("sm_split_ambiguous_words", os.path.join(NEO4J_DIR, "split_ambiguous_words.py"))
    split_pos_mod = load_module("sm_split_pos_ambiguous_words", os.path.join(NEO4J_DIR, "split_pos_ambiguous_words.py"))

    # Sanity: ensure all loaded modules share the canonical affix inventories from affix_config
    log(f"Affix inventories verified from affix_config (.env): "
        f"PREFIXES={sorted(connect_words_mod.PREFIXES)}, "
        f"DERIVATIONAL_SUFFIXES={sorted(connect_words_mod.DERIVATIONAL_SUFFIXES)}, "
        f"GRAMMATICAL_SUFFIXES={sorted(connect_words_mod.GRAMMATICAL_SUFFIXES)}, "
        f"INFIXES={sorted(connect_words_mod.INFIXES)}")
    assert connect_words_mod.ALL_SUFFIXES == wfs_mod.ALL_AFFIX_SUFFIXES == split_words_mod.ALL_SUFFIXES, \
        "Affix inventories disagree across modules -- aborting."
    assert connect_words_mod.PREFIXES == wfs_mod.PREFIXES == split_words_mod.PREFIXES, \
        "Prefix inventories disagree across modules -- aborting."
    assert connect_words_mod.INFIXES == split_words_mod.INFIXES, \
        "Infix inventories disagree across modules -- aborting."

    # =====================================================================
    # 1. CONTAINS_MORPH source records, per headword, flattened word_id
    #    (connect_words_to_morphemes.py's own classification, independent of
    #    whether a headword later turns out to be ambiguous)
    # =====================================================================
    log("Extracting per-headword morpheme positions (connect_words_to_morphemes.extract_relationships)...")
    cm_records = connect_words_mod.extract_relationships(SINEMORPH_TSV)
    cm_by_headword = defaultdict(list)
    for r in cm_records:
        cm_by_headword[r["headword"]].append(r)
    log(f"  -> {len(cm_records):,} raw (headword, position) morpheme records "
        f"across {len(cm_by_headword):,} headwords")

    # =====================================================================
    # 2. MORPHEME table (single-char + 2-char cranberry) + morph_ambiguity
    # =====================================================================
    log("Building morpheme table (single-character morphemes)...")
    morph_records = import_morphemes_mod.extract_morphemes(SINEMORPH_TSV)

    bound_lookup = {}
    unified_bound_path = os.path.join(NEO4J_DIR, "output", "unified_bound_morphemes.tsv")
    if os.path.exists(unified_bound_path):
        with open(unified_bound_path, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                bt = r.get("bound_type", "")
                val = "contextual" if bt == "contextual_bound" else (True if bt == "strictly_bound" else None)
                if r.get("character_simp"):
                    bound_lookup[r["character_simp"]] = val
                if r.get("character_trad"):
                    bound_lookup.setdefault(r["character_trad"], val)

    morpheme_rows = []
    for r in morph_records:
        morpheme_rows.append({
            "morpheme_id": r["morpheme_id"],
            "morph": r["morph"],
            "pinyin": r["pinyin"],
            "is_ambiguous": False,
            "is_bound": bound_lookup.get(r["morph"]),
            "char_length": 1,
        })
    log(f"  -> {len(morpheme_rows):,} single-char morpheme rows (expected ~10,732 before cranberry additions)")

    log("Loading cranberry/abbreviation datasets (connect_bound_morphemes.load_input_datasets)...")
    _bound_morphs_unused, cranberry_pairs, abbrev_pairs = connect_bound_mod.load_input_datasets()
    for p in cranberry_pairs:
        morpheme_rows.append({
            "morpheme_id": p["cranberry_morpheme_id"],
            "morph": p["word_simp"],
            "pinyin": p["word_pinyin"],
            "is_ambiguous": False,
            "is_bound": False,
            "char_length": 2,
        })
    log(f"  -> +{len(cranberry_pairs):,} cranberry morpheme rows")

    # morph_ambiguity: any `morph` string shared by >1 concrete morpheme row is
    # genuine polyphony (different base-letter readings weren't tone-merged
    # into one row by extract_morphemes). This directly replicates
    # connect_ambiguous_morphemes.py's own Cypher query semantics
    #   MATCH (m:morpheme) WHERE m.pinyin <> '#AMBIGUOUS'
    #   WITH m.morph AS morph, collect(m) AS ..., count(m) AS reading_count
    #   WHERE reading_count > 1
    # -- that script's logic only exists as a live Cypher query against an
    # already-populated graph (no pure function to call), so this is a direct
    # re-expression of the same grouping rule in Python, not a re-derivation
    # of new logic.
    by_morph = defaultdict(list)
    for row in morpheme_rows:
        by_morph[row["morph"]].append(row["morpheme_id"])

    morph_ambiguity_rows = []
    umbrella_morpheme_rows = []
    for morph, ids in by_morph.items():
        if len(ids) > 1:
            parent_id = f"{morph}_#AMBIGUOUS"
            umbrella_morpheme_rows.append({
                "morpheme_id": parent_id,
                "morph": morph,
                "pinyin": "#AMBIGUOUS",
                "is_ambiguous": True,
                "is_bound": None,
                "char_length": len(morph),
            })
            for cid in ids:
                morph_ambiguity_rows.append({"parent_morpheme_id": parent_id, "child_morpheme_id": cid})
    morpheme_rows.extend(umbrella_morpheme_rows)
    log(f"  -> morph_ambiguity: {len(umbrella_morpheme_rows):,} umbrella parents, "
        f"{len(morph_ambiguity_rows):,} edges (README documents 1,050 / 2,229 -- "
        f"small residual diff not chased down, see README)")

    # =====================================================================
    # 3. WORD_AMBIGUITY split (pinyin letter-differences) -- split_ambiguous_words.py
    # =====================================================================
    log("Running word_ambiguity split (split_ambiguous_words.analyze_and_group_words)...")
    morpheme_pos_lookup = split_words_mod.load_morpheme_pos_lookup(MORPHEME_POS_TSV)
    single_reading_words, tone_only_words, split_words = split_words_mod.analyze_and_group_words(
        SINEMORPH_TSV, morpheme_pos_lookup
    )
    word_ambiguity_headwords = {w["headword"] for w in split_words}
    log(f"  -> single-reading={len(single_reading_words):,}, tone-only={len(tone_only_words):,}, "
        f"letter-diff split (word_ambiguity)={len(split_words):,} headwords "
        f"-> {sum(len(w['children']) for w in split_words):,} children "
        f"(README documents 1,631 / 3,381)")

    # =====================================================================
    # 4. POS_AMBIGUITY split (monophonic, multi-POS) -- split_pos_ambiguous_words.py
    #    Mutually exclusive with word_ambiguity by construction (that script's
    #    own extract_multi_pos_words() skips any headword already pinyin-split).
    # =====================================================================
    log("Running pos_ambiguity split (split_pos_ambiguous_words.extract_multi_pos_words)...")
    pos_split_words = split_pos_mod.extract_multi_pos_words(SINEMORPH_TSV, word_ambiguity_headwords)
    pos_ambiguity_headwords = {w["headword"] for w in pos_split_words}
    assert word_ambiguity_headwords.isdisjoint(pos_ambiguity_headwords), \
        "word_ambiguity and pos_ambiguity headword sets must be disjoint by construction"
    n_pos_children = sum(w["num_children"] for w in pos_split_words)
    log(f"  -> pos_ambiguity split: {len(pos_split_words):,} headwords -> {n_pos_children:,} children "
        f"(ground-truthed via --dry-run just now: 34,657 / 79,556 -- resolves the README's internal "
        f"§1 vs §4/§6.C inconsistency; neither documented number for children/edges was exactly right, "
        f"see README)")

    umbrella_parents = word_ambiguity_headwords | pos_ambiguity_headwords
    log(f"  -> {len(umbrella_parents):,} total umbrella parent headwords "
        f"({len(word_ambiguity_headwords):,} pinyin + {len(pos_ambiguity_headwords):,} POS)")

    # =====================================================================
    # 5. Word-to-word derivation/compound extraction (Signal 1 WFS), WITH the
    #    real umbrella_parents set so compound_word_id / match_base_node()
    #    correctly target '{hw}_#AMBIGUOUS' wherever appropriate.
    # =====================================================================
    log("Loading Signal-1 WFS lexicon + reference data (cranberry/bound morphemes)...")
    lexicon = wfs_mod.load_lexicon()
    # Upstream now returns (phonetic_splits, pos_parents, strictly_bound, cranberry_words)
    # and process_word() takes phonetic_splits + pos_parents instead of one umbrella set.
    # Take the first two from this build's own in-memory splits (steps 3-4) rather than
    # from the on-disk review TSVs, so the derivation targets can't drift from the
    # word table assembled below.
    _splits_disk, _pos_parents_disk, strictly_bound, cranberry_words = wfs_mod.load_reference_data()
    phonetic_splits = {
        w["headword"]: [{"child_word_id": ch["word_id"], "child_pinyin": ch["child_pinyin"]}
                        for ch in w["children"]]
        for w in split_words
    }
    pos_parents = set(pos_ambiguity_headwords)
    log(f"  (in-memory vs on-disk: {len(phonetic_splits):,} vs {len(_splits_disk):,} phonetic splits, "
        f"{len(pos_parents):,} vs {len(_pos_parents_disk):,} POS parents)")

    log(f"Extracting derivation/compound pairs over {len(lexicon):,} lexicon entries "
        f"with the SMALLER affix inventory and the real umbrella_parents set...")
    all_pairs = []
    held_off = []
    for hw, entry in lexicon.items():
        pairs, tie = wfs_mod.process_word(
            hw, entry, lexicon, phonetic_splits, pos_parents, strictly_bound, cranberry_words)
        if pairs:
            all_pairs.extend(pairs)
        if tie:
            held_off.append(tie)

    rel_counts = Counter(p["relationship"] for p in all_pairs)
    log(f"  -> {len(all_pairs):,} word-to-word relationships: "
        f"derived_from={rel_counts.get('derived_from', 0):,}, "
        f"compound_of={rel_counts.get('compound_of', 0):,}; "
        f"held-off ambiguous ties={len(held_off):,}")

    resolved_3char = {p["compound_headword"] for p in all_pairs if len(p["compound_headword"]) == 3}
    ambiguous_construction = {}
    for hw in lexicon.keys():
        L = len(hw)
        if L in (1, 2):
            ambiguous_construction[hw] = False
        elif L == 3:
            ambiguous_construction[hw] = hw not in resolved_3char
        else:
            ambiguous_construction[hw] = True
    n_ambig = sum(1 for v in ambiguous_construction.values() if v)
    log(f"  -> ambiguous_construction: {n_ambig:,} true / {len(ambiguous_construction) - n_ambig:,} false")

    # =====================================================================
    # 6. Final WORD table assembly
    # =====================================================================
    log("Assembling final word table (flattened / #AMBIGUOUS parent+children)...")
    word_rows = []
    headword_to_final_wordid = {}

    def ac(hw):
        return ambiguous_construction.get(hw, True)

    # NB: analyze_and_group_words() only partitions by PINYIN-reading count --
    # single_reading_words/tone_only_words both include headwords that ALSO
    # need a pos_ambiguity split (that's a separate, POS-based criterion).
    # extract_multi_pos_words() only excludes word_ambiguity's headwords, not
    # tone-only ones. So a headword can legitimately appear in tone_only_words
    # AND in pos_split_words -- exclude pos_ambiguity_headwords here, or we'd
    # keep a stray flattened row alongside its own #AMBIGUOUS parent+children.
    for r in single_reading_words + tone_only_words:
        if r["headword"] in pos_ambiguity_headwords:
            continue
        word_rows.append({
            "word_id": r["word_id"], "headword": r["headword"], "pinyin": r["pinyin"],
            "is_ambiguous": False, "freq_ppm": r["freq_ppm"], "main_pos": r["main_pos"],
            "pos_distrib": r["pos_distrib"], "ambiguous_construction": ac(r["headword"]),
            "pos_weight": None,
        })
        headword_to_final_wordid[r["headword"]] = r["word_id"]

    for w in split_words:
        word_rows.append({
            "word_id": w["parent_word_id"], "headword": w["headword"], "pinyin": "#AMBIGUOUS",
            "is_ambiguous": True, "freq_ppm": w["freq_ppm"], "main_pos": w["main_pos"],
            "pos_distrib": w["pos_distrib"], "ambiguous_construction": ac(w["headword"]),
            "pos_weight": None,
        })
        headword_to_final_wordid[w["headword"]] = w["parent_word_id"]
        for ch in w["children"]:
            word_rows.append({
                "word_id": ch["word_id"], "headword": w["headword"], "pinyin": ch["child_pinyin"],
                "is_ambiguous": False, "freq_ppm": w["freq_ppm"], "main_pos": ch["resolved_pos"],
                "pos_distrib": None, "ambiguous_construction": ac(w["headword"]),
                "pos_weight": None,
            })

    for w in pos_split_words:
        word_rows.append({
            "word_id": w["parent_word_id"], "headword": w["headword"], "pinyin": w["pinyin"],
            "is_ambiguous": True, "freq_ppm": w["freq_ppm"], "main_pos": "#AMBIGUOUS",
            "pos_distrib": w["pos_distrib"], "ambiguous_construction": ac(w["headword"]),
            "pos_weight": None,
        })
        headword_to_final_wordid[w["headword"]] = w["parent_word_id"]
        for ch in w["children"]:
            word_rows.append({
                "word_id": ch["word_id"], "headword": w["headword"], "pinyin": w["pinyin"],
                "is_ambiguous": False, "freq_ppm": ch["freq_ppm"], "main_pos": ch["pos"],
                "pos_distrib": None, "ambiguous_construction": ac(w["headword"]),
                "pos_weight": ch["weight"],
            })

    word_id_set = {r["word_id"] for r in word_rows}
    log(f"  -> {len(word_rows):,} total word rows "
        f"({sum(1 for r in word_rows if r['is_ambiguous']):,} umbrella parents, expected ~123,407 + "
        f"{len(word_ambiguity_headwords) + len(pos_ambiguity_headwords):,} new parent rows)")

    # =====================================================================
    # 7. Final CONTAINS_MORPH assembly
    #    - untouched headwords: original edges, flattened word_id (unchanged)
    #    - pos_ambiguity headwords: SAME edges, word_id renamed to the parent
    #      (the live pipeline relabels the existing node in place -- relationships
    #      survive a property rename in a property graph; in a relational model
    #      that requires explicitly rewriting the FK column, done here)
    #    - word_ambiguity headwords: fully repartitioned into common (-> parent)
    #      vs. differentiating (-> child) edges, replicating
    #      connect_ambiguous_and_child_words_to_morphemes()'s own partitioning
    #      logic via its own classify_morpheme_positions()/build_morpheme_lookup()
    # =====================================================================
    log("Assembling final contains_morph table...")
    contains_morph_rows = []
    touched = word_ambiguity_headwords | pos_ambiguity_headwords

    dropped_cm = 0
    for hw, records in cm_by_headword.items():
        if hw in touched:
            continue
        wid = headword_to_final_wordid.get(hw)
        if wid is None:
            dropped_cm += len(records)
            continue
        for r in records:
            contains_morph_rows.append({"word_id": wid, "morpheme_id": r["morpheme_id"],
                                         "position": r["position"], "morpheme_type": r["morpheme_type"]})
    n_untouched = len(contains_morph_rows)
    log(f"  -> {n_untouched:,} contains_morph rows for untouched headwords ({dropped_cm} dropped, expected 0)")

    for hw in pos_ambiguity_headwords:
        wid = headword_to_final_wordid[hw]
        for r in cm_by_headword.get(hw, []):
            contains_morph_rows.append({"word_id": wid, "morpheme_id": r["morpheme_id"],
                                         "position": r["position"], "morpheme_type": r["morpheme_type"]})
    n_pos_renamed = len(contains_morph_rows) - n_untouched
    log(f"  -> +{n_pos_renamed:,} contains_morph rows renamed onto pos_ambiguity parents (edges unchanged)")

    log("  Repartitioning contains_morph for word_ambiguity headwords "
        "(split_ambiguous_words.classify_morpheme_positions / build_morpheme_lookup)...")
    morpheme_lookup = split_words_mod.build_morpheme_lookup(SINEMORPH_TSV)
    parent_edges = set()
    child_edges = set()
    for w in split_words:
        hw = w["headword"]
        pid = w["parent_word_id"]
        L = len(hw)
        types = split_words_mod.classify_morpheme_positions(hw)
        all_readings = []
        for ch in w["children"]:
            all_readings.extend(ch["grouped_readings"])
        for pos in range(L):
            char = hw[pos]
            syls_at_pos = set()
            for rd in all_readings:
                syls = rd.strip().split()
                if len(syls) == L:
                    syls_at_pos.add(syls[pos])
                elif L == 1:
                    syls_at_pos.add(rd.strip())
            m_ids_at_pos = {morpheme_lookup.get((char, s), f"{char}_{s}") for s in syls_at_pos}
            if len(m_ids_at_pos) == 1:
                common_mid = next(iter(m_ids_at_pos))
                parent_edges.add((pid, common_mid, pos, types[pos]))
            else:
                for ch in w["children"]:
                    cid = ch["word_id"]
                    for rd in ch["grouped_readings"]:
                        syls = rd.strip().split()
                        if len(syls) == L:
                            s = syls[pos]
                            mid = morpheme_lookup.get((char, s), f"{char}_{s}")
                            child_edges.add((cid, mid, pos, types[pos]))
                        elif L == 1:
                            s = rd.strip()
                            mid = morpheme_lookup.get((hw, s), f"{hw}_{s}")
                            child_edges.add((cid, mid, 0, "root"))

    for (wid, mid, pos, mtype) in parent_edges:
        contains_morph_rows.append({"word_id": wid, "morpheme_id": mid, "position": pos, "morpheme_type": mtype})
    for (wid, mid, pos, mtype) in child_edges:
        contains_morph_rows.append({"word_id": wid, "morpheme_id": mid, "position": pos, "morpheme_type": mtype})
    log(f"  -> +{len(parent_edges):,} common-morpheme edges (to word_ambiguity parents), "
        f"+{len(child_edges):,} differentiating edges (to children)")
    log(f"  -> {len(contains_morph_rows):,} raw contains_morph rows before cranberry collapse")

    # Step 3b parity (connect_bound_morphemes.py): Replace word -> 1-char morpheme edges with word -> 2-char cranberry morpheme
    # For cranberry/transliteration words, the word is monomorphemic and connects directly to the 2-char morpheme (position 0, bound_root)
    # For compound/derived words containing cranberry morphemes (e.g. 即溶咖啡), collapse the 1-char morphemes into the 2-char morpheme
    log("Applying 3-tier cranberry morpheme connections to contains_morph (Step 3b/3c parity)...")
    cran_by_hw = defaultdict(list)
    cran_pair_lookup = []
    for p in cranberry_pairs:
        cran_by_hw[p["word_simp"]].append(p)
        if p.get("word_trad") and p["word_trad"] != p["word_simp"]:
            cran_by_hw[p["word_trad"]].append(p)
        c1_t, c1_s = p.get("char1_trad"), p.get("char1_simp")
        c2_t, c2_s = p.get("char2_trad"), p.get("char2_simp")
        cran_pair_lookup.append((p["word_trad"], p["word_simp"], p["cranberry_morpheme_id"], {c1_t, c1_s}, {c2_t, c2_s}))

    wid_to_word = {w["word_id"]: w for w in word_rows}
    cran_wids_to_mid = {}
    for wid, w in wid_to_word.items():
        hw = w["headword"]
        if hw in cran_by_hw:
            cand = cran_by_hw[hw]
            best = next((c for c in cand if c.get("word_pinyin") == w.get("pinyin")), cand[0])
            cran_wids_to_mid[wid] = best["cranberry_morpheme_id"]

    cm_by_wid = defaultdict(list)
    for r in contains_morph_rows:
        cm_by_wid[r["word_id"]].append(r)

    filtered_cm = []
    collapsed_count = 0
    for wid, r_list in cm_by_wid.items():
        w = wid_to_word.get(wid)
        hw = w["headword"] if w else ""
        if wid in cran_wids_to_mid:
            filtered_cm.append({
                "word_id": wid,
                "morpheme_id": cran_wids_to_mid[wid],
                "position": 0,
                "morpheme_type": "root",
            })
            collapsed_count += 1
            continue

        r_list_sorted = sorted(r_list, key=lambda x: x["position"])
        modified = False
        i = 0
        new_list = []
        while i < len(r_list_sorted):
            if i + 1 < len(r_list_sorted):
                r1 = r_list_sorted[i]
                r2 = r_list_sorted[i + 1]
                m1_char = r1["morpheme_id"].split("_")[0]
                m2_char = r2["morpheme_id"].split("_")[0]
                matched_cran = None
                for (w_trad, w_simp, c_mid, chars1, chars2) in cran_pair_lookup:
                    if (w_trad in hw or w_simp in hw) and m1_char in chars1 and m2_char in chars2:
                        matched_cran = c_mid
                        break
                if matched_cran:
                    new_list.append({
                        "word_id": wid,
                        "morpheme_id": matched_cran,
                        "morpheme_type": "root",
                    })
                    modified = True
                    i += 2
                    continue
            new_list.append(r_list_sorted[i])
            i += 1

        if modified:
            collapsed_count += 1
            for idx, item in enumerate(new_list):
                filtered_cm.append({
                    "word_id": item["word_id"],
                    "morpheme_id": item["morpheme_id"],
                    "position": idx,
                    "morpheme_type": item["morpheme_type"],
                })
        else:
            filtered_cm.extend(r_list)

    contains_morph_rows = filtered_cm
    log(f"  -> Connected/collapsed {collapsed_count:,} cranberry/transliteration words and compounds ({len(contains_morph_rows):,} final contains_morph rows)")

    # =====================================================================
    # 8. derived_from / compound_of rows (from step 5's all_pairs, now with
    #    correct umbrella-parent targeting already baked in)
    # =====================================================================
    missing_fk = 0
    derived_from_rows = []
    compound_of_rows = []
    for p in all_pairs:
        cwid = p["compound_word_id"]
        bwid = p["target_base_word_id"]
        if cwid not in word_id_set or bwid not in word_id_set:
            missing_fk += 1
            continue
        if p["relationship"] == "derived_from":
            derived_from_rows.append({
                "compound_word_id": cwid, "base_word_id": bwid,
                "affix": p["attached_morpheme"], "affix_type": p["morpheme_type"], "branching": p["branching"],
            })
        else:
            compound_of_rows.append({
                "compound_word_id": cwid, "base_word_id": bwid,
                "attached_morpheme": p["attached_morpheme"], "branching": p["branching"], "rule_reason": p["rule_reason"],
            })
    log(f"  -> derived_from={len(derived_from_rows):,} rows, compound_of={len(compound_of_rows):,} rows "
        f"({missing_fk} pairs dropped for unmatched word_id FK, expected 0)")

    # =====================================================================
    # 9. COMBINES_INTO edges (cranberry component chars -> 2-char cranberry morpheme)
    # =====================================================================
    log("Building combines_into edges...")
    df_full = pd.read_csv(SINEMORPH_TSV, sep="\t", dtype=str, keep_default_na=False)
    pinyin_col = "pinyin" if "pinyin" in df_full.columns else "pronunc"
    char_lookup = connect_words_mod.build_morpheme_lookup(df_full, pinyin_col)

    combines_into_rows = []
    missing_component = 0
    for p in cranberry_pairs:
        cran_id = p["cranberry_morpheme_id"]
        c1_id = char_lookup.get((p["char1_simp"], p["pinyin1"])) or char_lookup.get((p["char1_trad"], p["pinyin1"]))
        c2_id = char_lookup.get((p["char2_simp"], p["pinyin2"])) or char_lookup.get((p["char2_trad"], p["pinyin2"]))
        if c1_id:
            combines_into_rows.append({"component_morpheme_id": c1_id, "cranberry_morpheme_id": cran_id,
                                        "position": 0, "word": p["word_simp"]})
        else:
            missing_component += 1
        if c2_id:
            combines_into_rows.append({"component_morpheme_id": c2_id, "cranberry_morpheme_id": cran_id,
                                        "position": 1, "word": p["word_simp"]})
        else:
            missing_component += 1
    log(f"  -> {len(combines_into_rows):,} combines_into rows ({missing_component} components not found "
        f"standalone in the lexicon, skipped; README documents 598)")

    # =====================================================================
    # 10. ABBREVIATION_OF edges (headword FK resolved via the FINAL word_id map,
    #     so abbreviations involving a now-umbrella-split headword still resolve)
    # =====================================================================
    log("Building abbreviation_of edges...")
    abbreviation_of_rows = []
    missing_abbr = 0
    for a in abbrev_pairs:
        abbr_wid = headword_to_final_wordid.get(a["abbr_simp"])
        full_wid = headword_to_final_wordid.get(a["full_simp"])
        if abbr_wid and full_wid:
            abbreviation_of_rows.append({
                "abbr_word_id": abbr_wid, "full_word_id": full_wid, "components": a["components"],
            })
        else:
            missing_abbr += 1
    log(f"  -> {len(abbreviation_of_rows):,} abbreviation_of rows ({missing_abbr} unmatched headwords, "
        f"skipped; README documents 39)")

    # =====================================================================
    # 11. WORD_AMBIGUITY / POS_AMBIGUITY edge tables
    # =====================================================================
    word_ambiguity_rows = [
        {"parent_word_id": w["parent_word_id"], "child_word_id": ch["word_id"]}
        for w in split_words for ch in w["children"]
    ]
    pos_ambiguity_rows = [
        {"parent_word_id": w["parent_word_id"], "child_word_id": ch["word_id"],
         "pos": ch["pos"], "weight": ch["weight"]}
        for w in pos_split_words for ch in w["children"]
    ]
    log(f"  -> word_ambiguity={len(word_ambiguity_rows):,} edges, pos_ambiguity={len(pos_ambiguity_rows):,} edges")

    # =====================================================================
    # Write everything to DuckDB
    # =====================================================================
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    log(f"Writing to {DB_PATH} ...")
    con = duckdb.connect(DB_PATH)

    def write_table(name, rows, columns):
        df = pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)
        con.register("tmp_df", df)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM tmp_df")
        con.unregister("tmp_df")

    write_table("word", word_rows,
                ["word_id", "headword", "pinyin", "is_ambiguous", "freq_ppm", "main_pos", "pos_distrib",
                 "ambiguous_construction", "pos_weight"])
    write_table("morpheme", morpheme_rows,
                ["morpheme_id", "morph", "pinyin", "is_ambiguous", "is_bound", "char_length"])
    write_table("contains_morph", contains_morph_rows,
                ["word_id", "morpheme_id", "position", "morpheme_type"])
    write_table("derived_from", derived_from_rows,
                ["compound_word_id", "base_word_id", "affix", "affix_type", "branching"])
    write_table("compound_of", compound_of_rows,
                ["compound_word_id", "base_word_id", "attached_morpheme", "branching", "rule_reason"])
    write_table("combines_into", combines_into_rows,
                ["component_morpheme_id", "cranberry_morpheme_id", "position", "word"])
    write_table("abbreviation_of", abbreviation_of_rows,
                ["abbr_word_id", "full_word_id", "components"])
    write_table("morph_ambiguity", morph_ambiguity_rows,
                ["parent_morpheme_id", "child_morpheme_id"])
    write_table("word_ambiguity", word_ambiguity_rows,
                ["parent_word_id", "child_word_id"])
    write_table("pos_ambiguity", pos_ambiguity_rows,
                ["parent_word_id", "child_word_id", "pos", "weight"])

    con.execute("CREATE INDEX idx_word_headword ON word(headword)")
    con.execute("CREATE INDEX idx_morpheme_morph ON morpheme(morph)")
    con.execute("CREATE INDEX idx_cm_word ON contains_morph(word_id)")
    con.execute("CREATE INDEX idx_cm_morph ON contains_morph(morpheme_id)")
    con.execute("CREATE INDEX idx_df_compound ON derived_from(compound_word_id)")
    con.execute("CREATE INDEX idx_df_base ON derived_from(base_word_id)")
    con.execute("CREATE INDEX idx_co_compound ON compound_of(compound_word_id)")
    con.execute("CREATE INDEX idx_co_base ON compound_of(base_word_id)")
    con.execute("CREATE INDEX idx_wa_parent ON word_ambiguity(parent_word_id)")
    con.execute("CREATE INDEX idx_pa_parent ON pos_ambiguity(parent_word_id)")
    con.execute("CREATE INDEX idx_ma_parent ON morph_ambiguity(parent_morpheme_id)")

    log("\n=== Final row counts ===")
    for t in ["word", "morpheme", "contains_morph", "derived_from", "compound_of",
              "combines_into", "abbreviation_of", "morph_ambiguity", "word_ambiguity", "pos_ambiguity"]:
        n = con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        log(f"  {t:<16s} {n:>10,d}")

    con.close()
    dt = time.time() - t_start
    log(f"\nDone in {dt:.1f}s -> {DB_PATH}")


if __name__ == "__main__":
    main()
