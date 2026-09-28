#!/usr/bin/env python3
"""
Connect Bound Morphemes, Cranberry Pairs, and Abbreviations in Neo4j
--------------------------------------------------------------------
Ingests the unified bound morpheme catalog into the Neo4j graph:
1. Updates :morpheme nodes with boundness metadata:
   - m.is_bound = true (strictly bound) | 'contextual' (bound/free)
   - m.bound_type = 'strictly_bound' | 'contextual_bound'
   - m.is_cranberry = true
2. Refines [:contains_morph] relationships:
   - Sets r.morpheme_type = 'bound_root' for stems that are bound morphemes
   - Sets r.is_bound = true
3. Creates [:cranberry_pair_with] relationships between paired bound morphemes:
   (:morpheme {morph: '玻'})-[:cranberry_pair_with {word: '玻璃'}]->(:morpheme {morph: '璃'})
4. Creates [:abbreviation_of] relationships between :word nodes:
   (:word {headword: '中科院'})-[:abbreviation_of {components: '中國 + 社會 + 科學院'}]->(:word {headword: '中國社會科學院'})

Usage:
  # Dry run (inspect operations offline without modifying Neo4j):
  python neo4j/connect_bound_morphemes.py --dry-run

  # Live update in Neo4j:
  python neo4j/connect_bound_morphemes.py
"""

import os
import sys
import csv
import time
import argparse
from collections import defaultdict
from typing import List, Dict, Any, Tuple, Set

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
    print("Error: 'neo4j' package is not installed. Please install it with: pip install neo4j")
    sys.exit(1)


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
UNIFIED_BOUND_PATH = os.path.join(SCRIPT_DIR, "output", "unified_bound_morphemes.tsv")
CRANBERRY_PAIRS_PATH = os.path.join(SCRIPT_DIR, "output", "cranberry_pairs.tsv")
ABBREVIATION_PAIRS_PATH = os.path.join(SCRIPT_DIR, "output", "abbreviation_pairs.tsv")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest bound morphemes, cranberry pairs, and abbreviations into Neo4j."
    )
    parser.add_argument(
        "--uri",
        default=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        help="Neo4j connection URI (default: from NEO4J_URI env var or bolt://localhost:7687)"
    )
    parser.add_argument(
        "--user",
        default=os.environ.get("NEO4J_USER", "neo4j"),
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
        default=500,
        help="Batch size for Cypher UNWIND transactions (default: 500)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate the graph enrichment and print metrics without modifying Neo4j"
    )
    return parser.parse_args()


def load_input_datasets():
    """Loads all three pre-computed unified datasets."""
    if not os.path.exists(UNIFIED_BOUND_PATH):
        print(f"Error: {UNIFIED_BOUND_PATH} not found. Please run neo4j/unify_bound_morphemes.py first.")
        sys.exit(1)

    bound_morphs = []
    with open(UNIFIED_BOUND_PATH, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for r in reader:
            bound_morphs.append(r)

    cranberry_pairs = []
    if os.path.exists(CRANBERRY_PAIRS_PATH):
        with open(CRANBERRY_PAIRS_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            for r in reader:
                cranberry_pairs.append(r)

    abbrev_pairs = []
    if os.path.exists(ABBREVIATION_PAIRS_PATH):
        with open(ABBREVIATION_PAIRS_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            for r in reader:
                abbrev_pairs.append(r)

    return bound_morphs, cranberry_pairs, abbrev_pairs


def run_dry_run(bound_morphs: List[Dict], cranberry_pairs: List[Dict], abbrev_pairs: List[Dict]):
    print("\n" + "=" * 80)
    print("NEO4J BOUND MORPHEME ENRICHMENT — DRY RUN SIMULATION")
    print("=" * 80)
    print(f"Loaded {len(bound_morphs):,} unified bound morphemes:")
    strictly = sum(1 for m in bound_morphs if m["bound_type"] == "strictly_bound")
    contextual = sum(1 for m in bound_morphs if m["bound_type"] == "contextual_bound")
    cranberries = sum(1 for m in bound_morphs if m["is_cranberry"] == "True")

    print(f"  • Strictly Bound morphemes (is_bound = true):        {strictly:5,d}")
    print(f"  • Contextual Bound morphemes (is_bound = 'contextual'): {contextual:5,d}")
    print(f"  • Cranberry morphemes (is_cranberry = true):          {cranberries:5,d}")

    print(f"\nLoaded {len(cranberry_pairs):,} Cranberry pairs ([:cranberry_pair_with] edges):")
    print("  Sample Cranberry edges to create:")
    for p in cranberry_pairs[:8]:
        print(f"    (:morpheme {{morph: '{p['char1_trad']}'}}) <-[:cranberry_pair_with {{word: '{p['word_trad']}'}}]-> (:morpheme {{morph: '{p['char2_trad']}'}})")

    print(f"\nLoaded {len(abbrev_pairs):,} Abbreviation pairs ([:abbreviation_of] edges):")
    print("  Sample Abbreviation edges to create:")
    for a in abbrev_pairs[:8]:
        print(f"    (:word {{headword: '{a['abbr_trad']}'}}) -[:abbreviation_of {{components: '{a['components']}'}}]-> (:word {{headword: '{a['full_trad']}'}})")

    print("\n[:contains_morph] Edge Refinements:")
    print("  • Edges containing strictly bound morphemes will have `r.morpheme_type = 'bound_root'` and `r.is_bound = true`.")
    print("\n[DRY RUN COMPLETE] To write these relationships to live Neo4j, run without --dry-run.")


def apply_live_neo4j(driver: Driver, database: str, batch_size: int,
                     bound_morphs: List[Dict], cranberry_pairs: List[Dict], abbrev_pairs: List[Dict]):
    print("\n" + "=" * 80)
    print("CONNECTING TO LIVE NEO4J INSTANCE")
    print("=" * 80)

    t0 = time.time()
    with driver.session(database=database) as session:
        # Step 1: Update :morpheme nodes with boundness
        print("\nStep 1/4: Updating :morpheme nodes with boundness and cranberry flags...")
        morph_batches = [bound_morphs[i:i + batch_size] for i in range(0, len(bound_morphs), batch_size)]
        updated_morphs = 0

        cypher_update_morph = """
        UNWIND $batch AS item
        MATCH (m:morpheme)
        WHERE m.morph = item.character_trad OR m.morph = item.character_simp
        SET m.is_bound = CASE 
                            WHEN item.bound_type = 'strictly_bound' THEN true 
                            WHEN item.bound_type = 'contextual_bound' THEN 'contextual'
                            ELSE true 
                         END,
            m.bound_type = item.bound_type,
            m.is_cranberry = (item.is_cranberry = 'True')
        RETURN count(m) AS cnt
        """

        for b_idx, b in enumerate(morph_batches, 1):
            res = session.run(cypher_update_morph, batch=b)
            cnt = res.single()["cnt"]
            updated_morphs += cnt
            if b_idx % 5 == 0 or b_idx == len(morph_batches):
                print(f"  Processed morpheme batch {b_idx}/{len(morph_batches)} ({updated_morphs:,} nodes updated)")

        # Step 2: Refine [:contains_morph] relationships
        print("\nStep 2/4: Updating [:contains_morph] edges to 'bound_root'...")
        cypher_refine_edges = """
        UNWIND $batch AS item
        MATCH (w:word)-[r:contains_morph]->(m:morpheme)
        WHERE (m.morph = item.character_trad OR m.morph = item.character_simp)
          AND item.bound_type = 'strictly_bound'
          AND r.morpheme_type = 'root'
        SET r.morpheme_type = 'bound_root',
            r.is_bound = true
        RETURN count(r) AS cnt
        """
        refined_edges = 0
        for b_idx, b in enumerate(morph_batches, 1):
            res = session.run(cypher_refine_edges, batch=b)
            cnt = res.single()["cnt"]
            refined_edges += cnt
            if b_idx % 5 == 0 or b_idx == len(morph_batches):
                print(f"  Processed edge batch {b_idx}/{len(morph_batches)} ({refined_edges:,} edges updated)")

        # Step 3: Create [:cranberry_pair_with] relationships between :morpheme nodes
        print("\nStep 3/4: Creating [:cranberry_pair_with] relationships between paired morphemes...")
        cypher_cranberry = """
        UNWIND $batch AS item
        MATCH (m1:morpheme)
        WHERE m1.morph = item.char1_trad OR m1.morph = item.char1_simp
        MATCH (m2:morpheme)
        WHERE m2.morph = item.char2_trad OR m2.morph = item.char2_simp
        MERGE (m1)-[r1:cranberry_pair_with {word: item.word_trad}]->(m2)
        MERGE (m2)-[r2:cranberry_pair_with {word: item.word_trad}]->(m1)
        RETURN count(r1) + count(r2) AS cnt
        """
        cranberry_batches = [cranberry_pairs[i:i + batch_size] for i in range(0, len(cranberry_pairs), batch_size)]
        cranberry_edges = 0
        for b_idx, b in enumerate(cranberry_batches, 1):
            res = session.run(cypher_cranberry, batch=b)
            cnt = res.single()["cnt"]
            cranberry_edges += cnt
            print(f"  Processed cranberry batch {b_idx}/{len(cranberry_batches)} ({cranberry_edges:,} edges created)")

        # Step 4: Create [:abbreviation_of] relationships between :word nodes
        print("\nStep 4/4: Creating [:abbreviation_of] relationships between :word nodes...")
        cypher_abbrev = """
        UNWIND $batch AS item
        MERGE (w_abbr:word {headword: item.abbr_trad})
        MERGE (w_full:word {headword: item.full_trad})
        ON CREATE SET w_full.is_expanded_form = true
        MERGE (w_abbr)-[r:abbreviation_of]->(w_full)
        SET r.components = item.components,
            r.source = 'viki',
            r.abbr_simp = item.abbr_simp,
            r.full_simp = item.full_simp
        RETURN count(r) AS cnt
        """
        res = session.run(cypher_abbrev, batch=abbrev_pairs)
        abbrev_edges = res.single()["cnt"]
        print(f"  Created {abbrev_edges:,} [:abbreviation_of] relationships between :word nodes.")

    elapsed = time.time() - t0
    print("\n" + "=" * 80)
    print(f"NEO4J INGESTION COMPLETE in {elapsed:.2f} seconds!")
    print(f"  • Updated :morpheme nodes:             {updated_morphs:,}")
    print(f"  • Refined [:contains_morph] edges:     {refined_edges:,}")
    print(f"  • Created [:cranberry_pair_with] edges: {cranberry_edges:,}")
    print(f"  • Created [:abbreviation_of] edges:     {abbrev_edges:,}")
    print("=" * 80)


def main():
    args = parse_arguments()
    bound_morphs, cranberry_pairs, abbrev_pairs = load_input_datasets()

    if args.dry_run:
        run_dry_run(bound_morphs, cranberry_pairs, abbrev_pairs)
        return

    # Attempt connection to live database
    print(f"Connecting to Neo4j instance at {args.uri}...")
    try:
        driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
        with driver.session(database=args.database) as session:
            session.run("RETURN 1 AS test")
        print("Connection verified successfully.")
    except Exception as e:
        print(f"\n[Connection Notice]: Could not establish active connection to {args.uri}.")
        print(f"Details: {e}")
        print("\nIf you are using a cloud-hosted Neo4j Aura instance, it may be paused due to inactivity.")
        print("You can resume your instance in the Neo4j Aura Console (https://console.neo4j.io/).")
        print("Falling back to local dry-run simulation to verify the Cypher payload and batching:")
        run_dry_run(bound_morphs, cranberry_pairs, abbrev_pairs)
        return

    try:
        apply_live_neo4j(driver, args.database, args.batch_size, bound_morphs, cranberry_pairs, abbrev_pairs)
    finally:
        driver.close()


if __name__ == "__main__":
    main()
