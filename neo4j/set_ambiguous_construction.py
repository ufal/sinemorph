#!/usr/bin/env python3
"""
Set ambiguous_construction Attribute on :word Nodes in Neo4j
--------------------------------------------------------------
Implements constituency construction ambiguity classification on words:
1. Length 1 and 2:
   - ambiguous_construction = false (covered: single morpheme root or disyllabic compound/morpheme).
2. Length 3:
   - ambiguous_construction = true for ambiguous cases (both AB and BC exist in lexicon as tied candidates,
     or neither AB nor BC exists in the lexicon).
   - ambiguous_construction = false for resolved compounds (unambiguously derived via rules in word_base_derivations.tsv).
3. Length 4 and 5:
   - ambiguous_construction = true (multi-character compound constructions pending higher-order constituency disambiguation).

Sets:
  - w.ambiguous_construction (standard snake_case property)

Outputs:
  - neo4j/output/word_ambiguous_construction.tsv

Usage:
  # Dry-run (audit statistics and generate output TSV without Neo4j connection):
  python neo4j/set_ambiguous_construction.py --dry-run

  # Live update on Neo4j:
  python neo4j/set_ambiguous_construction.py
"""

import os
import sys
import csv
import time
import argparse
from collections import Counter
from typing import Dict, List, Set, Any, Tuple

# Attempt to load .env from neo4j/ directory or repo root
try:
    from dotenv import load_dotenv
    current_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(current_dir)
    for env_path in [
        os.path.join(current_dir, ".env"),
        os.path.join(repo_root, ".env")
    ]:
        if os.path.exists(env_path):
            load_dotenv(env_path)
            break
except ImportError:
    pass

try:
    from neo4j import GraphDatabase, Driver
except ImportError:
    pass

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
DEFAULT_SINEMORPH_PATH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
DEFAULT_DERIVATIONS_PATH = os.path.join(SCRIPT_DIR, "output", "word_base_derivations.tsv")
DEFAULT_CRANBERRY_PATH = os.path.join(SCRIPT_DIR, "output", "cranberry_pairs.tsv")
DEFAULT_TRANSLIT_PATH = os.path.join(SCRIPT_DIR, "output", "transliteration_pairs.tsv")
DEFAULT_OUTPUT_TSV = os.path.join(SCRIPT_DIR, "output", "word_ambiguous_construction.tsv")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Set ambiguous_construction attribute on :word nodes in Neo4j."
    )
    parser.add_argument(
        "--sinemorph-tsv",
        default=DEFAULT_SINEMORPH_PATH,
        help=f"Path to sinemorph-0.6.tsv (default: {DEFAULT_SINEMORPH_PATH})"
    )
    parser.add_argument(
        "--derivations-tsv",
        default=DEFAULT_DERIVATIONS_PATH,
        help=f"Path to word_base_derivations.tsv (default: {DEFAULT_DERIVATIONS_PATH})"
    )
    parser.add_argument(
        "--output-tsv",
        default=DEFAULT_OUTPUT_TSV,
        help=f"Path to output review TSV (default: {DEFAULT_OUTPUT_TSV})"
    )
    parser.add_argument(
        "--uri",
        default=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        help="Neo4j connection URI (default: from NEO4J_URI env var or bolt://localhost:7687)"
    )
    parser.add_argument(
        "--user",
        default=os.environ.get("NEO4J_USER", os.environ.get("NEO4J_USERNAME", "neo4j")),
        help="Neo4j username (default: from NEO4J_USER env var or neo4j)"
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("NEO4J_PASSWORD", ""),
        help="Neo4j password (default: from NEO4J_PASSWORD env var)"
    )
    parser.add_argument(
        "--database",
        default=os.environ.get("NEO4J_DATABASE", "neo4j"),
        help="Neo4j database name (default: from NEO4J_DATABASE env var or neo4j)"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=2000,
        help="Batch size for Cypher UNWIND transactions (default: 2000)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute classification and generate TSV without writing to Neo4j"
    )
    return parser.parse_args()


def load_two_char_morphemes(cranberry_path: str, translit_path: str) -> Set[str]:
    """Loads 2-character monomorphemic units (cranberry & transliteration pairs)."""
    units: Set[str] = set()
    for path in (cranberry_path, translit_path):
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    w = r.get("word_simp", "").strip()
                    if len(w) == 2:
                        units.add(w)
    return units


def load_derivations(derivations_path: str) -> Tuple[Set[str], Dict[str, Set[str]]]:
    """
    Loads:
    - resolved_3char: 3-char compounds with a resolved base derivation/compound
    - four_char_derived_bases: mapping from 4-char derived headword -> set of base_headwords via derived_from
    """
    resolved_3char: Set[str] = set()
    four_char_derived_bases: Dict[str, Set[str]] = {}
    if os.path.exists(derivations_path):
        with open(derivations_path, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                hw = r.get("compound_headword", "").strip()
                base = r.get("base_headword", "").strip()
                rel = r.get("relationship", "").strip()
                if len(hw) == 3:
                    resolved_3char.add(hw)
                elif len(hw) == 4 and rel == "derived_from" and base:
                    four_char_derived_bases.setdefault(hw, set()).add(base)
    return resolved_3char, four_char_derived_bases


def classify_words(
    sinemorph_path: str,
    resolved_3char: Set[str],
    two_char_morphemes: Set[str],
    four_char_derived_bases: Dict[str, Set[str]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Classifies all words in Sinemorph according to constituency construction ambiguity:
    - Length 1: False (single-character root)
    - Length 2: False (two-character compound or morpheme)
    - Length 3: False if resolved in word_base_derivations or contains a 2-char morpheme unit; True otherwise
    - Length 4: False if derived_from an unambiguously resolved 3-char base word; True otherwise
    - Length 5+: True (ambiguous multi-character compound construction)
    """
    if not os.path.exists(sinemorph_path):
        raise FileNotFoundError(f"Sinemorph lexicon not found at: {sinemorph_path}")

    # Build lexicon vocabulary for detailed 3-char reason reporting
    lexicon_words = set()
    rows = []
    with open(sinemorph_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for r in reader:
            hw = r["headword"].strip()
            if hw:
                lexicon_words.add(hw)
                rows.append(hw)

    # Effective resolved 3-char set includes 3-char words containing a 2-char morpheme unit
    effective_resolved_3char = set(resolved_3char)
    for hw in rows:
        if len(hw) == 3 and (hw[:2] in two_char_morphemes or hw[1:] in two_char_morphemes):
            effective_resolved_3char.add(hw)

    records = []
    stats_by_len = Counter()
    ambig_by_len = Counter()

    for hw in rows:
        L = len(hw)
        stats_by_len[L] += 1

        if L in (1, 2):
            is_ambig = False
            reason = "single_character_root" if L == 1 else "two_character_word"
        elif L == 3:
            if hw in resolved_3char:
                is_ambig = False
                reason = "resolved_base_derivation"
            elif hw[:2] in two_char_morphemes or hw[1:] in two_char_morphemes:
                is_ambig = False
                reason = "two_char_morpheme_unit"
            else:
                is_ambig = True
                ab, bc = hw[:2], hw[1:]
                in_ab = ab in lexicon_words
                in_bc = bc in lexicon_words
                if in_ab and in_bc:
                    reason = "tied_candidates_both_exist"
                elif not in_ab and not in_bc:
                    reason = "unlisted_base_neither_exists"
                else:
                    reason = "unresolved_three_char"
        elif L == 4:
            bases = four_char_derived_bases.get(hw, set())
            if bases and any(len(b) == 3 and b in effective_resolved_3char for b in bases):
                is_ambig = False
                reason = "resolved_four_char_derivation"
            else:
                is_ambig = True
                reason = "four_character_compound"
        elif L == 5:
            is_ambig = True
            reason = "five_character_compound"
        else:
            is_ambig = True
            reason = f"{L}_character_compound"

        if is_ambig:
            ambig_by_len[L] += 1

        records.append({
            "headword": hw,
            "char_length": L,
            "ambiguous_construction": is_ambig,
            "reason": reason
        })

    summary = {
        "stats_by_len": stats_by_len,
        "ambig_by_len": ambig_by_len,
        "total_words": len(records),
        "total_ambiguous": sum(ambig_by_len.values()),
        "total_non_ambiguous": len(records) - sum(ambig_by_len.values())
    }
    return records, summary


def print_summary(summary: Dict[str, Any]):
    stats_by_len = summary["stats_by_len"]
    ambig_by_len = summary["ambig_by_len"]
    total = summary["total_words"]
    tot_amb = summary["total_ambiguous"]
    tot_non_amb = summary["total_non_ambiguous"]

    print("\n" + "=" * 90)
    print(f"{'WORD LENGTH':<13} | {'TOTAL WORDS':<13} | {'AMBIGUOUS (TRUE)':<20} | {'NON-AMBIGUOUS (FALSE)':<22} | COVERAGE")
    print("-" * 90)

    for L in sorted(stats_by_len.keys()):
        cnt = stats_by_len[L]
        amb = ambig_by_len[L]
        non_amb = cnt - amb
        pct_amb = (amb / cnt) * 100 if cnt > 0 else 0.0
        pct_non = (non_amb / cnt) * 100 if cnt > 0 else 0.0
        print(f"Length {L:<6} | {cnt:>11,d}   | {amb:>10,d} ({pct_amb:5.1f}%) | {non_amb:>12,d} ({pct_non:5.1f}%) | {'Covered' if amb == 0 else 'Ambiguous'}")

    print("=" * 90)
    print(f"GRAND TOTAL: {total:,} words")
    print(f"  • ambiguous_construction = true  : {tot_amb:>7,d} ({tot_amb / total * 100:5.1f}%)")
    print(f"  • ambiguous_construction = false : {tot_non_amb:>7,d} ({tot_non_amb / total * 100:5.1f}%)")
    print("=" * 90 + "\n")


def export_review_tsv(records: List[Dict[str, Any]], output_path: str):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    fieldnames = ["headword", "char_length", "ambiguous_construction", "reason"]
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(records)
    print(f"Saved review dataset to: {output_path}")


def update_neo4j(
    driver: Driver,
    database: str,
    records: List[Dict[str, Any]],
    batch_size: int
):
    """Sets ambiguous_construction property on :word nodes."""
    cypher_update = """
    UNWIND $batch AS item
    MATCH (w:word {headword: item.headword})
    SET w.ambiguous_construction = item.ambiguous_construction
    """

    total = len(records)
    num_batches = (total + batch_size - 1) // batch_size
    print(f"Updating {total:,} :word nodes in Neo4j across {num_batches} batches...")

    start_time = time.time()
    updated = 0

    with driver.session(database=database) as session:
        for i in range(0, total, batch_size):
            batch = records[i:i + batch_size]
            session.run(cypher_update, batch=batch)
            updated += len(batch)
            pct = (updated / total) * 100
            print(f"  Batch {i//batch_size + 1:3d}/{num_batches:3d} | {updated:7,d}/{total:,} nodes ({pct:5.1f}%)", end="\r", flush=True)

    dt = time.time() - start_time
    print(f"\nCompleted Neo4j property update in {dt:.2f} seconds.")

    # Backfill any :word nodes created outside sinemorph-0.6.tsv (e.g., cranberry/abbreviation nodes)
    with driver.session(database=database) as session:
        res_false = session.run("""
            MATCH (w:word)
            WHERE w.ambiguous_construction IS NULL
              AND (size(w.headword) <= 2 OR EXISTS { (w)-[:abbreviation_of]->(:word) })
            SET w.ambiguous_construction = false
            RETURN count(w) AS cnt
        """).single()["cnt"]
        res_true = session.run("""
            MATCH (w:word)
            WHERE w.ambiguous_construction IS NULL
            SET w.ambiguous_construction = true
            RETURN count(w) AS cnt
        """).single()["cnt"]
        if res_false or res_true:
            print(f"Backfilled {res_false + res_true:,} non-lexicon :word nodes ({res_false:,} false, {res_true:,} true).")


def verify_neo4j_nodes(driver: Driver, database: str):
    print("\n--- Neo4j Audit & Verification ---")
    with driver.session(database=database) as session:
        res = session.run("""
            MATCH (w:word)
            RETURN w.ambiguous_construction AS ambig, count(w) AS cnt
            ORDER BY ambig DESC
        """)
        print("Attribute: w.ambiguous_construction")
        for r in res:
            print(f"  ambiguous_construction = {str(r['ambig']):<5}: {r['cnt']:,} nodes")


def main():
    args = parse_arguments()
    print("=" * 80)
    print("SETTING 'AMBIGUOUS CONSTRUCTION' ATTRIBUTE ON WORDS")
    print("=" * 80)

    resolved_3char, four_char_derived_bases = load_derivations(args.derivations_tsv)
    print(f"Loaded {len(resolved_3char):,} resolved 3-character derivations and {len(four_char_derived_bases):,} 4-character derived words from: {args.derivations_tsv}")

    two_char_morphemes = load_two_char_morphemes(DEFAULT_CRANBERRY_PATH, DEFAULT_TRANSLIT_PATH)
    print(f"Loaded {len(two_char_morphemes):,} 2-character monomorphemic units.")

    records, summary = classify_words(
        args.sinemorph_tsv,
        resolved_3char,
        two_char_morphemes,
        four_char_derived_bases,
    )
    print_summary(summary)
    export_review_tsv(records, args.output_tsv)

    if args.dry_run:
        print("\n[Dry Run] Skipping Neo4j property update (--dry-run).")
        return

    # Check neo4j package
    if "GraphDatabase" not in globals():
        print("Error: 'neo4j' package is not installed. Run 'pip install neo4j' to write to Neo4j.")
        sys.exit(1)

    print(f"Connecting to Neo4j at {args.uri} (database: {args.database})...")
    try:
        driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
        with driver.session(database=args.database) as session:
            test_cnt = session.run("MATCH (w:word) RETURN count(w) AS total").single()["total"]
            print(f"Connected successfully! Current :word nodes in graph: {test_cnt:,}")

        update_neo4j(driver, args.database, records, args.batch_size)
        verify_neo4j_nodes(driver, args.database)
        driver.close()
    except Exception as e:
        print(f"\nNeo4j update failed or database unreachable: {e}")
        print("Review TSV was generated successfully and can be applied once Neo4j is available.")


if __name__ == "__main__":
    main()
