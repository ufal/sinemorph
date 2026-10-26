#!/usr/bin/env python3
"""
Neo4j Complete Pipeline Orchestrator & Database Reset Utility
============================================================
Provides a unified interface to:
  1. Test Neo4j connectivity and credentials.
  2. Reset / wipe the Neo4j database cleanly in batched transactions (--clear).
  3. Execute the full ingestion pipeline in the canonical sequence (Steps 1 through 8).
  4. Verify final graph metrics and schema integrity.

Usage:
  # Validate credentials and simulate all steps offline:
  python neo4j/run_pipeline.py --dry-run

  # Wipe the database and rerun the entire pipeline from scratch:
  python neo4j/run_pipeline.py --clear

  # Run the ingestion pipeline without wiping first (updates in-place):
  python neo4j/run_pipeline.py

  # Wipe the database only, without running ingestion:
  python neo4j/run_pipeline.py --wipe-only
"""

import os
import sys
import time
import argparse
import subprocess
from typing import Dict, Any, List

# Load environment variables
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
    print("Error: 'neo4j' package is not installed. Run: pip install neo4j")
    sys.exit(1)


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

PIPELINE_STEPS = [
    {
        "step": "1",
        "name": "Import Words",
        "script": "import_words.py",
        "desc": "Import 123,407 :word nodes with ambiguous_construction attribute"
    },
    {
        "step": "2",
        "name": "Import Morphemes",
        "script": "import_morphemes.py",
        "desc": "Import 10,732 tone-merged :morpheme nodes"
    },
    {
        "step": "3",
        "name": "Connect Words to Morphemes",
        "script": "connect_words_to_morphemes.py",
        "desc": "Create ~298k [:contains_morph] edges with position & affix type"
    },
    {
        "step": "4",
        "name": "Connect Ambiguous Morphemes",
        "script": "connect_ambiguous_morphemes.py",
        "desc": "Create umbrella parents & [:morph_ambiguity] for polyphonic characters"
    },
    {
        "step": "5",
        "name": "Split Ambiguous Words (Pinyin)",
        "script": "split_ambiguous_words.py",
        "desc": "Split letter-differing pronunciations into parent + child :word nodes"
    },
    {
        "step": "5b",
        "name": "Split POS Ambiguous Words",
        "script": "split_pos_ambiguous_words.py",
        "desc": "Split multi-POS words into umbrella parents and child POS nodes"
    },
    {
        "step": "6",
        "name": "Connect Bound Morphemes & Multi-Char Roots",
        "script": "connect_bound_morphemes.py",
        "desc": "Merge 2-char roots, connect constituents via [:combines_into] and [:abbreviation_of]"
    },
    {
        "step": "7",
        "name": "Connect Word Derivations & Compounds",
        "script": "connect_word_derivations.py",
        "desc": "Create [:derived_from] and [:compound_of] edges (Signal 1 WFS)"
    },
    {
        "step": "8",
        "name": "Set Ambiguous Construction",
        "script": "set_ambiguous_construction.py",
        "desc": "Backfill ambiguous construction attribute on live graph"
    }
]


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Unified Neo4j Database Reset & Pipeline Orchestrator."
    )
    parser.add_argument(
        "--uri",
        default=os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        help="Neo4j URI (default: from NEO4J_URI or bolt://localhost:7687)"
    )
    parser.add_argument(
        "--user",
        default=os.environ.get("NEO4J_USER", os.environ.get("NEO4J_USERNAME", "neo4j")),
        help="Neo4j username (default: from NEO4J_USER or 'neo4j')"
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("NEO4J_PASSWORD", ""),
        help="Neo4j password (default: from NEO4J_PASSWORD)"
    )
    parser.add_argument(
        "--database",
        default=os.environ.get("NEO4J_DATABASE", "neo4j"),
        help="Neo4j database name (default: from NEO4J_DATABASE or 'neo4j')"
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Wipe all nodes and relationships before running the ingestion pipeline"
    )
    parser.add_argument(
        "--wipe-only",
        action="store_true",
        help="Wipe all nodes and relationships from the database and exit (do not run ingestion)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all pipeline steps with --dry-run (offline data validation without modifying Neo4j)"
    )
    parser.add_argument(
        "--start-at",
        default="1",
        help="Start execution at a specific step ('1', '2', '3', '4', '5', '5b', '6', '7', '8')"
    )
    return parser.parse_args()


def wipe_database(driver: Driver, database: str):
    """Deletes all nodes and relationships in batched transactions."""
    print("\n" + "=" * 80)
    print("WIPING NEO4J DATABASE (BATCHED DETACH DELETE)")
    print("=" * 80)

    cypher_count = "MATCH (n) RETURN count(n) AS cnt"
    cypher_batch_delete = """
    MATCH (n)
    WITH n LIMIT 10000
    DETACH DELETE n
    RETURN count(n) AS deleted
    """

    with driver.session(database=database) as session:
        initial_count = session.run(cypher_count).single()["cnt"]
        print(f"Current node count before wipe: {initial_count:,}")

        if initial_count == 0:
            print("Database is already completely empty.")
            return

        total_deleted = 0
        batch_num = 1
        t0 = time.time()
        while True:
            res = session.run(cypher_batch_delete)
            cnt = res.single()["deleted"]
            total_deleted += cnt
            print(f"  Batch {batch_num:3d}: deleted {cnt:,} nodes (total: {total_deleted:,} / {initial_count:,})")
            if cnt == 0:
                break
            batch_num += 1

        elapsed = time.time() - t0
        final_count = session.run(cypher_count).single()["cnt"]
        print(f"Database wipe completed in {elapsed:.1f}s. Remaining nodes: {final_count}")


def run_verification(uri: str, user: str, password: str, database: str):
    """Checks final counts and verifies schema integrity."""
    print("\n" + "=" * 80)
    print("FINAL GRAPH INTEGRITY & SCHEMA VERIFICATION")
    print("=" * 80)

    with GraphDatabase.driver(uri, auth=(user, password)) as driver:
        with driver.session(database=database) as session:
            w_cnt = session.run("MATCH (w:word) RETURN count(w) AS c").single()["c"]
            m_cnt = session.run("MATCH (m:morpheme) RETURN count(m) AS c").single()["c"]
            r_contains = session.run("MATCH ()-[r:contains_morph]->() RETURN count(r) AS c").single()["c"]
            r_combines = session.run("MATCH ()-[r:combines_into]->() RETURN count(r) AS c").single()["c"]
            r_derived = session.run("MATCH ()-[r:derived_from]->() RETURN count(r) AS c").single()["c"]
            r_compound = session.run("MATCH ()-[r:compound_of]->() RETURN count(r) AS c").single()["c"]
            r_abbrev = session.run("MATCH ()-[r:abbreviation_of]->() RETURN count(r) AS c").single()["c"]
            r_pos_amb = session.run("MATCH ()-[r:pos_ambiguity]->() RETURN count(r) AS c").single()["c"]
            cran_flag_cnt = session.run("MATCH (n) WHERE n.is_cranberry IS NOT NULL RETURN count(n) AS c").single()["c"]

            print(f"  • :word nodes:                       {w_cnt:10,d}")
            print(f"  • :morpheme nodes:                   {m_cnt:10,d}")
            print(f"  • [:contains_morph] edges:          {r_contains:10,d}")
            print(f"  • [:combines_into] edges:           {r_combines:10,d}")
            print(f"  • [:derived_from] edges:            {r_derived:10,d}")
            print(f"  • [:compound_of] edges:             {r_compound:10,d}")
            print(f"  • [:abbreviation_of] edges:         {r_abbrev:10,d}")
            print(f"  • [:pos_ambiguity] edges:           {r_pos_amb:10,d}")
            print(f"  • Legacy is_cranberry properties:    {cran_flag_cnt:10,d} (must be 0)")

            assert cran_flag_cnt == 0, "Error: Legacy is_cranberry properties still detected on nodes!"
            print("\nAll verification assertions PASSED successfully!")


def main():
    args = parse_arguments()

    print("=" * 80)
    print("SINEMORPH NEO4J PIPELINE ORCHESTRATOR")
    print("=" * 80)
    print(f"URI:      {args.uri}")
    print(f"User:     {args.user}")
    print(f"Database: {args.database}")
    print(f"Mode:     {'DRY RUN (Offline validation)' if args.dry_run else ('WIPE ONLY' if args.wipe_only else ('RESET + INGEST' if args.clear else 'INGEST'))}")

    # Step 0: Test connection if modifying Neo4j
    driver = None
    if not args.dry_run:
        try:
            driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
            driver.verify_connectivity()
            print("Connectivity check: SUCCESS\n")
        except Exception as e:
            print(f"\n[ERROR] Could not connect to Neo4j instance at {args.uri}:")
            print(f"  {e}")
            print("\nPlease check your credentials in .env or neo4j/.env.")
            sys.exit(1)

    # Step A: Wipe if requested
    if args.clear or args.wipe_only:
        if args.dry_run:
            print("\n[DRY RUN] Would execute batched DETACH DELETE to wipe all nodes.")
        else:
            wipe_database(driver, args.database)

        if args.wipe_only:
            print("\nDatabase wiped. Exiting as requested by --wipe-only.")
            if driver:
                driver.close()
            return

    # Step B: Run pipeline steps
    start_found = False
    total_start = time.time()

    for p in PIPELINE_STEPS:
        if p["step"] == args.start_at:
            start_found = True

        if not start_found:
            continue

        step_script = os.path.join(SCRIPT_DIR, p["script"])
        cmd = [sys.executable, step_script]

        if args.dry_run:
            cmd.append("--dry-run")
        else:
            cmd.extend([
                "--uri", args.uri,
                "--user", args.user,
                "--password", args.password,
                "--database", args.database
            ])

        print("\n" + "=" * 80)
        print(f"STAGE {p['step']}: {p['name'].upper()}")
        print(f"Description: {p['desc']}")
        print(f"Executing:   {' '.join(cmd)}")
        print("=" * 80)

        t0 = time.time()
        ret = subprocess.run(cmd)
        elapsed = time.time() - t0

        if ret.returncode != 0:
            print(f"\n[FAILURE] Stage {p['step']} ({p['name']}) exited with error code {ret.returncode}.")
            if driver:
                driver.close()
            sys.exit(ret.returncode)

        print(f"Stage {p['step']} finished successfully in {elapsed:.1f}s.")

    total_elapsed = time.time() - total_start
    print("\n" + "=" * 80)
    print(f"ALL PIPELINE STAGES COMPLETED IN {total_elapsed:.1f}s")
    print("=" * 80)

    # Step C: Verification query
    if not args.dry_run:
        if driver:
            driver.close()
        run_verification(args.uri, args.user, args.password, args.database)


if __name__ == "__main__":
    main()
