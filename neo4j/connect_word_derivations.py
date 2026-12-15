#!/usr/bin/env python3
"""
Connect Word Derivations and Compounds in Neo4j (Signal 1)
----------------------------------------------------------
Ingests word-to-word base derivation and compounding relationships between :word nodes:
1. [:derived_from]:
   (:word {headword: '人性化'})-[:derived_from {affix: '化', affix_type: 'suffix', branching: 'left'}]->(:word {headword: '人性'})
   (:word {headword: '反革命'})-[:derived_from {affix: '反', affix_type: 'prefix', branching: 'right'}]->(:word {headword: '革命'})

2. [:compound_of]:
   (:word {headword: '碎玻璃'})-[:compound_of {attached_morpheme: '碎', branching: 'right', rule_reason: 'cranberry_protection'}]->(:word {headword: '玻璃'})
   (:word {headword: '太阳能'})-[:compound_of {attached_morpheme: '能', branching: 'left'}]->(:word {headword: '太阳'})

3. Umbrella parent targeting:
   When base word has multiple base-letter readings or multiple POS (#AMBIGUOUS),
   the edge connects directly to the umbrella parent node ({base}_#AMBIGUOUS).

Usage:
  # Dry run (inspect statistics and test connectivity without writing to Neo4j):
  python neo4j/connect_word_derivations.py --dry-run

  # Ingest relationships into Neo4j:
  python neo4j/connect_word_derivations.py

  # Clear existing derivation/compound relationships before re-ingesting:
  python neo4j/connect_word_derivations.py --clear
"""

import os
import re
import sys
import csv
import time
import argparse
from typing import List, Dict, Any, Tuple
from collections import Counter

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
DEFAULT_INPUT_TSV = os.path.join(SCRIPT_DIR, "output", "word_base_derivations.tsv")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest Word Derivation and Compounding relationships into Neo4j (Signal 1)."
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
        "--input-tsv",
        default=DEFAULT_INPUT_TSV,
        help=f"Path to word_base_derivations.tsv (default: {DEFAULT_INPUT_TSV})"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Batch size for Cypher UNWIND transactions (default: 1000)"
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Delete existing [:derived_from] and [:compound_of] relationships before ingesting"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate the graph enrichment and print metrics without modifying Neo4j"
    )
    return parser.parse_args()


def load_pairs(input_tsv: str) -> List[Dict[str, Any]]:
    if not os.path.exists(input_tsv):
        print(f"Error: input file {input_tsv} does not exist.")
        print("Please run `python neo4j/extract_word_derivation_pairs.py` first.")
        sys.exit(1)

    pairs = []
    with open(input_tsv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for r in reader:
            pairs.append(r)

    print(f"Loaded {len(pairs):,} word derivation/compounding pairs from {input_tsv}.")
    return pairs


def run_dry_run(pairs: List[Dict[str, Any]]):
    print("\n" + "=" * 80)
    print("NEO4J WORD DERIVATIONS & COMPOUNDS — DRY RUN SIMULATION")
    print("=" * 80)

    rel_counts = Counter(p["relationship"] for p in pairs)
    branch_counts = Counter(p["branching"] for p in pairs)
    affix_counts = Counter(p["morpheme_type"] for p in pairs)
    umbrella_count = sum(1 for p in pairs if p.get("is_parent_umbrella") == "True")

    print(f"Total relationships to create: {len(pairs):,}")
    print(f"  • [:derived_from]: {rel_counts['derived_from']:,}")
    print(f"  • [:compound_of]:  {rel_counts['compound_of']:,}")
    print(f"\nBranching directions:")
    print(f"  • Left-branching  ([AB] + C): {branch_counts['left']:,}")
    print(f"  • Right-branching (A + [BC]): {branch_counts['right']:,}")
    print(f"\nAttached morpheme types:")
    for mtype, count in affix_counts.most_common():
        print(f"  • {mtype:12s}: {count:,}")
    print(f"\nBase node targeting:")
    print(f"  • Umbrella parents (#AMBIGUOUS): {umbrella_count:,}")
    print(f"  • Specific reading nodes:        {len(pairs) - umbrella_count:,}")

    print("\nSample [:derived_from] edges:")
    derivs = [p for p in pairs if p["relationship"] == "derived_from"]
    for p in derivs[:5]:
        print(f"  (:word {{word_id: '{p['compound_word_id']}'}})-[:derived_from {{"
              f"affix: '{p['attached_morpheme']}', affix_type: '{p['morpheme_type']}', branching: '{p['branching']}'"
              f"}}]->(:word {{word_id: '{p['target_base_word_id']}'}})")

    print("\nSample [:compound_of] edges:")
    comps = [p for p in pairs if p["relationship"] == "compound_of"]
    for p in comps[:5]:
        print(f"  (:word {{word_id: '{p['compound_word_id']}'}})-[:compound_of {{"
              f"attached_morpheme: '{p['attached_morpheme']}', branching: '{p['branching']}'"
              f"}}]->(:word {{word_id: '{p['target_base_word_id']}'}})")

    print("\n[DRY RUN COMPLETE] To write these relationships to live Neo4j, run without --dry-run.")


def clear_existing_relationships(driver: Driver, database: str):
    print("\nClearing existing [:derived_from] and [:compound_of] relationships...")
    with driver.session(database=database) as session:
        r1 = session.run("MATCH ()-[r:derived_from]->() DELETE r")
        s1 = r1.consume()
        deleted_d = s1.counters.relationships_deleted

        r2 = session.run("MATCH ()-[r:compound_of]->() DELETE r")
        s2 = r2.consume()
        deleted_c = s2.counters.relationships_deleted

    print(f"Deleted {deleted_d:,} existing [:derived_from] and {deleted_c:,} [:compound_of] relationships.")


def ingest_relationships(driver: Driver, database: str, pairs: List[Dict[str, Any]], batch_size: int):
    derivations = [p for p in pairs if p["relationship"] == "derived_from"]
    word_derivations = [p for p in derivations if p.get("target_base_label", "word") != "morpheme"]
    bound_derivations = []
    for p in derivations:
        if p.get("target_base_label") == "morpheme":
            item = dict(p)
            item["target_base_letters"] = re.sub(r"[1-5]", "", p.get("target_pinyin", "")).strip().lower()
            bound_derivations.append(item)
    compounds = [p for p in pairs if p["relationship"] == "compound_of"]

    print("\n" + "=" * 80)
    print("INGESTING WORD-TO-WORD & BOUND-BASE RELATIONSHIPS INTO NEO4J")
    print("=" * 80)

    # 1. Ingest [:derived_from] relationships
    cypher_derived = """
    UNWIND $batch AS item
    MATCH (c:word {word_id: item.compound_word_id})
    MATCH (b:word {word_id: item.target_base_word_id})
    MERGE (c)-[r:derived_from]->(b)
    SET r.compound = item.compound_headword,
        r.base = item.base_headword,
        r.affix = item.attached_morpheme,
        r.affix_type = item.morpheme_type,
        r.branching = item.branching,
        r.rule_reason = item.rule_reason,
        r.is_base_umbrella = (item.is_parent_umbrella = 'True')
    RETURN count(r) AS cnt
    """

    cypher_derived_bound = """
    UNWIND $batch AS item
    MATCH (c:word {word_id: item.compound_word_id})
    MATCH (b:morpheme {morph: item.base_headword})
    WHERE b.pinyin <> '#AMBIGUOUS'
      AND ANY(p IN split(b.pinyin, ' / ')
              WHERE toLower(replace(replace(replace(replace(replace(trim(p),'1',''),'2',''),'3',''),'4',''),'5',''))
                    = item.target_base_letters)
    MERGE (c)-[r:derived_from]->(b)
    SET r.compound = item.compound_headword,
        r.base = item.base_headword,
        r.affix = item.attached_morpheme,
        r.affix_type = item.morpheme_type,
        r.branching = item.branching,
        r.rule_reason = item.rule_reason,
        r.is_base_umbrella = false,
        r.is_bound_base = true
    RETURN count(r) AS cnt
    """

    print(f"\nStep 1/2: Ingesting {len(derivations):,} [:derived_from] relationships ({len(word_derivations):,} word-base, {len(bound_derivations):,} bound-morpheme-base)...")
    d_batches = [word_derivations[i:i + batch_size] for i in range(0, len(word_derivations), batch_size)]
    b_batches = [bound_derivations[i:i + batch_size] for i in range(0, len(bound_derivations), batch_size)]
    d_created = 0
    t0 = time.time()

    with driver.session(database=database) as session:
        for idx, b in enumerate(d_batches, 1):
            res = session.run(cypher_derived, batch=b)
            cnt = res.single()["cnt"]
            d_created += cnt
            pct = (d_created / len(derivations)) * 100
            print(f"  Derived batch {idx:2d}/{len(d_batches):2d} | {d_created:5,d}/{len(derivations):,d} ({pct:5.1f}%)", end="\r", flush=True)
        for b in b_batches:
            res = session.run(cypher_derived_bound, batch=b)
            cnt = res.single()["cnt"]
            d_created += cnt

    dt_d = time.time() - t0
    print(f"\n  Finished [:derived_from]: {d_created:,} edges created in {dt_d:.2f}s.")

    # 2. Ingest [:compound_of] relationships
    cypher_compound = """
    UNWIND $batch AS item
    MATCH (c:word {word_id: item.compound_word_id})
    MATCH (b:word {word_id: item.target_base_word_id})
    MERGE (c)-[r:compound_of]->(b)
    SET r.compound = item.compound_headword,
        r.base = item.base_headword,
        r.attached_morpheme = item.attached_morpheme,
        r.morpheme_type = item.morpheme_type,
        r.branching = item.branching,
        r.rule_reason = item.rule_reason,
        r.is_base_umbrella = (item.is_parent_umbrella = 'True')
    RETURN count(r) AS cnt
    """

    print(f"\nStep 2/2: Ingesting {len(compounds):,} [:compound_of] relationships...")
    c_batches = [compounds[i:i + batch_size] for i in range(0, len(compounds), batch_size)]
    c_created = 0
    t1 = time.time()

    with driver.session(database=database) as session:
        for idx, b in enumerate(c_batches, 1):
            res = session.run(cypher_compound, batch=b)
            cnt = res.single()["cnt"]
            c_created += cnt
            pct = (c_created / len(compounds)) * 100
            print(f"  Compound batch {idx:2d}/{len(c_batches):2d} | {c_created:5,d}/{len(compounds):,d} ({pct:5.1f}%)", end="\r", flush=True)

    dt_c = time.time() - t1
    print(f"\n  Finished [:compound_of]: {c_created:,} edges created in {dt_c:.2f}s.")

    print("\n" + "=" * 80)
    print("INGESTION SUMMARY")
    print("=" * 80)
    print(f"Total relationships created: {d_created + c_created:,} in {dt_d + dt_c:.2f}s")
    print(f"  • [:derived_from]: {d_created:,}")
    print(f"  • [:compound_of]:  {c_created:,}")


def verify_relationships(driver: Driver, database: str):
    print("\n" + "=" * 80)
    print("NEO4J AUDIT & VERIFICATION")
    print("=" * 80)

    with driver.session(database=database) as session:
        r_d = session.run("MATCH ()-[r:derived_from]->() RETURN count(r) AS cnt").single()["cnt"]
        r_c = session.run("MATCH ()-[r:compound_of]->() RETURN count(r) AS cnt").single()["cnt"]
        print(f"Total [:derived_from] in graph: {r_d:,}")
        print(f"Total [:compound_of]  in graph: {r_c:,}")

        print("\nSample [:derived_from] edge from graph:")
        res = session.run("""
            MATCH (c:word)-[r:derived_from]->(b:word)
            RETURN c.headword AS compound, r.affix AS affix, r.affix_type AS type, r.branching AS branching, b.headword AS base, b.word_id AS base_id
            LIMIT 5
        """)
        for r in res:
            print(f"  {r['compound']} -[:derived_from (affix={r['affix']}, type={r['type']}, branch={r['branching']})]-> {r['base']} ({r['base_id']})")

        print("\nSample [:compound_of] edge from graph:")
        res = session.run("""
            MATCH (c:word)-[r:compound_of]->(b:word)
            RETURN c.headword AS compound, r.attached_morpheme AS morph, r.branching AS branching, b.headword AS base, b.word_id AS base_id
            LIMIT 5
        """)
        for r in res:
            print(f"  {r['compound']} -[:compound_of (morph={r['morph']}, branch={r['branching']})]-> {r['base']} ({r['base_id']})")

        print("\nSample connection to Umbrella Parent (#AMBIGUOUS):")
        res = session.run("""
            MATCH (c:word)-[r]->(b:word)
            WHERE type(r) IN ['derived_from', 'compound_of'] AND b.is_ambiguous = true
            RETURN c.headword AS compound, type(r) AS rel, b.headword AS base, b.word_id AS base_id
            LIMIT 5
        """)
        for r in res:
            print(f"  {r['compound']} -[:{r['rel']}]-> {r['base']} ({r['base_id']}) [UMBRELLA PARENT]")


def main():
    args = parse_arguments()
    pairs = load_pairs(args.input_tsv)

    if args.dry_run:
        run_dry_run(pairs)
        return

    if not args.password:
        print("Error: Neo4j password is required. Set NEO4J_PASSWORD or pass --password.")
        sys.exit(1)

    print(f"Connecting to Neo4j instance at {args.uri}...")
    try:
        driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
        with driver.session(database=args.database) as session:
            session.run("RETURN 1").single()
        print("Connection verified successfully.")
    except Exception as e:
        print(f"Connection failed: {e}")
        sys.exit(1)

    try:
        if args.clear:
            clear_existing_relationships(driver, args.database)

        ingest_relationships(driver, args.database, pairs, args.batch_size)
        verify_relationships(driver, args.database)
    finally:
        driver.close()


if __name__ == "__main__":
    main()
