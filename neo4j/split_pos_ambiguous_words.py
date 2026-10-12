#!/usr/bin/env python3
"""
Module: Split Multi-POS Word Nodes in Neo4j into Ambiguous Parents and POS Children
----------------------------------------------------------------------------------
Transforms :word nodes that have multiple parts of speech in their pos_distrib
into an umbrella parent :word node (main_pos='#AMBIGUOUS', is_ambiguous=true)
connected via [:pos_ambiguity] to specific child :word nodes for each POS category.

Key Schema Rules:
1. Skips polyphonically split words: Words that were already split by pronunciation
   in Step 5 (recorded in split_ambiguous_words_review.tsv) are excluded.
2. Parent Umbrella Node:
   - word_id: '{headword}_#AMBIGUOUS'
   - is_ambiguous: true
   - main_pos: '#AMBIGUOUS'
   - pinyin: preserved original pinyin
   - pos_distrib: preserved original distribution string
   - All existing incoming compound/derivation relationships automatically remain
     attached to this umbrella node.
3. Child Nodes:
   - word_id: '{headword}_{pinyin}_{POS}'
   - headword: '{headword}'
   - pinyin: '{pinyin}'
   - main_pos: '{POS}'
   - pos_weight: float (percentage weight from pos_distrib)
   - freq_ppm: round(freq_ppm * pos_weight, 2)
   - pos_distrib: null (as each child node represents a specific singular POS)
   - is_ambiguous: false
4. Relationship:
   - (:word {is_ambiguous: true})-[:pos_ambiguity {pos: str, weight: float}]->(:word {is_ambiguous: false})

Usage:
  # Dry-run (generate review file and simulate batching without modifying Neo4j):
  python neo4j/split_pos_ambiguous_words.py --dry-run

  # Execute live migration on Neo4j Aura:
  python neo4j/split_pos_ambiguous_words.py
"""

import os
import sys
import csv
import time
import argparse
from typing import Dict, Any, List, Set, Tuple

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


DEFAULT_TSV = "sinemorph-0.6.tsv"
SPLIT_REVIEW_PATH = os.path.join("neo4j", "output", "split_ambiguous_words_review.tsv")
OUTPUT_REVIEW_TSV = os.path.join("neo4j", "output", "split_pos_words_review.tsv")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Split multi-POS :word nodes in Neo4j into ambiguous parents and POS children."
    )
    parser.add_argument(
        "--tsv",
        default=DEFAULT_TSV,
        help=f"Path to sinemorph-0.6.tsv (default: {DEFAULT_TSV})"
    )
    parser.add_argument(
        "--uri",
        default=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        help="Neo4j connection URI"
    )
    parser.add_argument(
        "--user",
        default=os.environ.get("NEO4J_USER", os.environ.get("NEO4J_USERNAME", "neo4j")),
        help="Neo4j username"
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("NEO4J_PASSWORD", ""),
        help="Neo4j password"
    )
    parser.add_argument(
        "--database",
        default=os.environ.get("NEO4J_DATABASE", "neo4j"),
        help="Neo4j database name (default: 'neo4j')"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Transaction batch size (default: 1000)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and generate review TSV without modifying Neo4j"
    )
    return parser.parse_args()


def load_polyphonic_split_headwords() -> Set[str]:
    """Loads headwords that were already split by pronunciation in Step 5."""
    split_hws = set()
    if os.path.exists(SPLIT_REVIEW_PATH):
        with open(SPLIT_REVIEW_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter="\t")
            for r in reader:
                split_hws.add(r["headword"].strip())
    print(f"Loaded {len(split_hws):,} headwords already split as polyphonic words.")
    return split_hws


def extract_multi_pos_words(
    tsv_path: str,
    polyphonic_hws: Set[str]
) -> List[Dict[str, Any]]:
    """Identifies all monophonic words with multiple POS in pos_distrib."""
    if not os.path.exists(tsv_path):
        raise FileNotFoundError(f"Input dataset not found at: {tsv_path}")

    words_to_split = []

    with open(tsv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            hw = row["headword"].strip()
            if not hw or hw in polyphonic_hws:
                continue

            pron = row.get("pronunc", "").strip()
            pos_dist = row.get("pos_distrib", "").strip()
            if not pos_dist:
                continue

            # Parse POS items: e.g. "ADV:0.7|PRON:0.28"
            items = [item.strip() for item in pos_dist.split("|") if item.strip()]
            if len(items) <= 1:
                continue

            try:
                freq_ppm = float(row.get("freq_ppm", 0.0))
            except ValueError:
                freq_ppm = 0.0

            children = []
            for it in items:
                parts = it.split(":")
                pos = parts[0].strip()
                weight = float(parts[1]) if len(parts) > 1 and parts[1].strip() else 1.0 / len(items)
                child_freq = round(freq_ppm * weight, 2)
                child_word_id = f"{hw}_{pron}_{pos}"
                children.append({
                    "word_id": child_word_id,
                    "pos": pos,
                    "weight": weight,
                    "freq_ppm": child_freq
                })

            words_to_split.append({
                "headword": hw,
                "parent_word_id": f"{hw}_#AMBIGUOUS",
                "pinyin": pron,
                "freq_ppm": freq_ppm,
                "pos_distrib": pos_dist,
                "num_children": len(children),
                "children": children
            })

    print(f"Identified {len(words_to_split):,} monophonic multi-POS words to split.")
    return words_to_split


def write_review_tsv(words_to_split: List[Dict[str, Any]], output_path: str):
    """Writes review TSV detailing parent and child POS mappings."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    fieldnames = [
        "headword", "parent_word_id", "pinyin", "pos_distrib",
        "num_children", "child_word_ids", "child_pos_list"
    ]
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        for w in words_to_split:
            writer.writerow({
                "headword": w["headword"],
                "parent_word_id": w["parent_word_id"],
                "pinyin": w["pinyin"],
                "pos_distrib": w["pos_distrib"],
                "num_children": w["num_children"],
                "child_word_ids": " | ".join(c["word_id"] for c in w["children"]),
                "child_pos_list": " | ".join(f"{c['pos']}:{c['weight']}" for c in w["children"])
            })
    print(f"Saved review dataset to: {output_path}")


def run_dry_run(words_to_split: List[Dict[str, Any]]):
    """Simulates the migration and prints statistical breakdowns."""
    print("\n" + "=" * 80)
    print("MULTI-POS WORD SPLITTING — DRY RUN SIMULATION")
    print("=" * 80)
    total_parents = len(words_to_split)
    total_children = sum(w["num_children"] for w in words_to_split)

    print(f"Total parent umbrella nodes (:word {{is_ambiguous: true, main_pos: '#AMBIGUOUS'}}): {total_parents:,}")
    print(f"Total child POS nodes to create (:word {{pos_distrib: null}}):                      {total_children:,}")
    print(f"Total [:pos_ambiguity] edges to create:                                            {total_children:,}")

    print("\nSample Word Splits:")
    for w in words_to_split[:8]:
        print(f"  • {w['headword']} (py='{w['pinyin']}', pos_distrib='{w['pos_distrib']}'):")
        print(f"      Umbrella Parent: (:word {{word_id: '{w['parent_word_id']}', main_pos: '#AMBIGUOUS', is_ambiguous: true}})")
        for c in w["children"]:
            print(f"        └─[:pos_ambiguity {{weight: {c['weight']}}}]──> (:word {{word_id: '{c['word_id']}', main_pos: '{c['pos']}', pos_distrib: null}})")

    print("\n[DRY RUN COMPLETE] To apply this live to Neo4j Aura, run without --dry-run.")


def apply_live_neo4j(driver: Driver, database: str, batch_size: int, words_to_split: List[Dict[str, Any]]):
    """Executes live transformation of multi-POS words in Neo4j."""
    print("\n" + "=" * 80)
    print("CONNECTING TO LIVE NEO4J INSTANCE")
    print("=" * 80)

    total = len(words_to_split)
    batches = [words_to_split[i:i + batch_size] for i in range(0, total, batch_size)]
    num_batches = len(batches)
    print(f"Starting ingestion of {total:,} multi-POS words across {num_batches} batches...")

    cypher_split = """
    UNWIND $batch AS item
    CALL (item) {
        OPTIONAL MATCH (p_ambig:word {word_id: item.parent_word_id})
        WITH item, p_ambig
        OPTIONAL MATCH (p_orig:word)
        WHERE p_ambig IS NULL
          AND p_orig.headword = item.headword
          AND (p_orig.is_ambiguous IS NULL OR p_orig.is_ambiguous = false)
          AND p_orig.pos_weight IS NULL
        WITH item, coalesce(p_ambig, p_orig) AS p_cand
        CALL (item, p_cand) {
            WITH item, p_cand
            WHERE p_cand IS NOT NULL
            RETURN p_cand AS p
            UNION
            WITH item, p_cand
            WHERE p_cand IS NULL
            MERGE (p_new:word {word_id: item.parent_word_id})
            RETURN p_new AS p
        }
        RETURN p
    }

    SET p.word_id = item.parent_word_id,
        p.headword = item.headword,
        p.is_ambiguous = true,
        p.main_pos = '#AMBIGUOUS',
        p.pinyin = item.pinyin,
        p.freq_ppm = item.freq_ppm,
        p.pos_distrib = item.pos_distrib

    WITH p, item
    OPTIONAL MATCH (p)-[old_r:pos_ambiguity]->(old_child:word)
    WHERE NOT old_r.pos IN [ch IN item.children | ch.pos]
    DELETE old_r

    WITH p, item
    UNWIND item.children AS ch
    MERGE (child:word {word_id: ch.word_id})
    SET child.headword = item.headword,
        child.pinyin = item.pinyin,
        child.main_pos = ch.pos,
        child.pos_weight = ch.weight,
        child.freq_ppm = ch.freq_ppm,
        child.pos_distrib = null,
        child.is_ambiguous = false,
        child.ambiguous_construction = p.ambiguous_construction,
        child.`ambiguous construction` = p.`ambiguous construction`

    MERGE (p)-[r:pos_ambiguity]->(child)
    SET r.pos = ch.pos,
        r.weight = ch.weight

    RETURN count(DISTINCT p) AS cnt
    """

    t0 = time.time()
    total_parents_updated = 0

    with driver.session(database=database) as session:
        for b_idx, b in enumerate(batches, 1):
            t_batch_start = time.time()
            res = session.run(cypher_split, batch=b)
            cnt = res.single()["cnt"]
            total_parents_updated += cnt
            elapsed_b = time.time() - t_batch_start
            if b_idx % 2 == 0 or b_idx == num_batches:
                print(f"  Processed batch {b_idx}/{num_batches} ({total_parents_updated:,} parents updated) [{elapsed_b:.2f}s]")

        # Database Verification
        print("\nVerifying live database state...")
        r_ambig = session.run("MATCH (w:word {is_ambiguous: true}) RETURN count(w) AS cnt").single()["cnt"]
        r_edges = session.run("MATCH ()-[r:pos_ambiguity]->() RETURN count(r) AS cnt").single()["cnt"]
        r_children = session.run("MATCH (w:word) WHERE w.pos_weight IS NOT NULL RETURN count(w) AS cnt").single()["cnt"]

    elapsed = time.time() - t0
    print("\n" + "=" * 80)
    print(f"POS AMBIGUITY MIGRATION COMPLETE in {elapsed:.2f} seconds!")
    print(f"  • Updated umbrella parent nodes:        {total_parents_updated:,}")
    print(f"  • Total ambiguous parents in database:  {r_ambig:,}")
    print(f"  • Created child POS nodes:             {r_children:,}")
    print(f"  • Created [:pos_ambiguity] edges:       {r_edges:,}")
    print("=" * 80)


def main():
    args = parse_arguments()
    polyphonic_hws = load_polyphonic_split_headwords()
    words_to_split = extract_multi_pos_words(args.tsv, polyphonic_hws)
    write_review_tsv(words_to_split, OUTPUT_REVIEW_TSV)

    if args.dry_run:
        run_dry_run(words_to_split)
        return

    print(f"Connecting to Neo4j instance at {args.uri}...")
    try:
        driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
        with driver.session(database=args.database) as session:
            session.run("RETURN 1 AS test")
        print("Connection verified successfully.")
    except Exception as e:
        print(f"\n[Connection Notice]: Could not establish active connection to {args.uri}.")
        print(f"Details: {e}")
        run_dry_run(words_to_split)
        return

    try:
        apply_live_neo4j(driver, args.database, args.batch_size, words_to_split)
    finally:
        driver.close()


if __name__ == "__main__":
    main()
