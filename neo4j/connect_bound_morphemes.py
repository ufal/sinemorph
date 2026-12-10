#!/usr/bin/env python3
"""
Connect Bound Morphemes, Cranberry Pairs, and Abbreviations in Neo4j
--------------------------------------------------------------------
Ingests the unified bound morpheme catalog into the Neo4j graph:
1. Updates :morpheme nodes with boundness metadata:
   - m.is_bound = true (strictly bound) | 'contextual' (bound/free)
   - m.bound_type = 'strictly_bound' | 'contextual_bound'
2. Refines [:contains_morph] relationships:
   - Sets r.morpheme_type = 'bound_root' for stems that are bound morphemes
   - Sets r.is_bound = true
3. Combines bound constituent morphemes into a 2-character :morpheme node:
   (:morpheme {morph: '玻', pinyin: 'bo1', is_bound: true})-[:combines_into {position: 0}]->(:morpheme {morph: '玻璃', pinyin: 'bo1 li5', char_length: 2})
   (:morpheme {morph: '璃', pinyin: 'li5', is_bound: true})-[:combines_into {position: 1}]->(:morpheme {morph: '玻璃', pinyin: 'bo1 li5', char_length: 2})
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
    parser.add_argument(
        "--abbreviations-only",
        action="store_true",
        help="Only refresh [:abbreviation_of] edges in Neo4j (skip Steps 1-3)"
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
    multi_char_comps = sum(1 for m in bound_morphs if m.get("bound_partner"))

    print(f"  • Strictly Bound morphemes (is_bound = true):        {strictly:5,d}")
    print(f"  • Contextual Bound morphemes (is_bound = 'contextual'): {contextual:5,d}")
    print(f"  • Multi-char bound components (bound together):      {multi_char_comps:5,d}")

    print(f"\nLoaded {len(cranberry_pairs):,} multi-character bound pairs (combined into 2-character :morpheme nodes):")
    print("  Sample combinations to create:")
    for p in cranberry_pairs[:8]:
        py = p.get('word_pinyin', '')
        py1 = p.get('pinyin1', '')
        py2 = p.get('pinyin2', '')
        print(f"    (:morpheme {{morph: '{p['char1_trad']}', pinyin: '{py1}'}}) --[:combines_into {{pos: 0}}]-> (:morpheme {{morph: '{p['word_trad']}', pinyin: '{py}'}}) <-[:combines_into {{pos: 1}}]-- (:morpheme {{morph: '{p['char2_trad']}', pinyin: '{py2}'}})")

    print(f"\nLoaded {len(abbrev_pairs):,} Abbreviation pairs ([:abbreviation_of] edges):")
    print("  Sample Abbreviation edges to create:")
    for a in abbrev_pairs[:8]:
        print(f"    (:word {{headword: '{a['abbr_simp']}'}}) -[:abbreviation_of {{components: '{a['components']}'}}]-> (:word {{headword: '{a['full_simp']}'}})")

    print("\n[:contains_morph] Edge Refinements:")
    print("  • Edges containing strictly bound morphemes will have `r.morpheme_type = 'bound_root'` and `r.is_bound = true`.")
    print("\n[DRY RUN COMPLETE] To write these relationships to live Neo4j, run without --dry-run.")


def apply_abbreviations_only(driver: Driver, database: str, abbrev_pairs: List[Dict]):
    print("\n" + "=" * 80)
    print("UPDATING SIMPLIFIED [:abbreviation_of] EDGES IN NEO4J")
    print("=" * 80)
    with driver.session(database=database) as session:
        del_res = session.run("""
            MATCH (a:word)-[r:abbreviation_of]->(f:word)
            DELETE r
            WITH collect(DISTINCT a) + collect(DISTINCT f) AS touched
            UNWIND touched AS w
            WITH DISTINCT w
            WHERE w.word_id IS NULL AND NOT (w)--()
            DELETE w
            RETURN count(w) AS deleted_orphans
        """).single()
        print(f"  Cleaned up {del_res['deleted_orphans']:,} orphan legacy abbreviation nodes.")

        cypher_abbrev = """
        UNWIND $batch AS item
        MERGE (w_abbr:word {headword: item.abbr_simp})
        ON CREATE SET w_abbr.ambiguous_construction = false
        MERGE (w_full:word {headword: item.full_simp})
        ON CREATE SET w_full.is_expanded_form = true,
                      w_full.ambiguous_construction = false
        MERGE (w_abbr)-[r:abbreviation_of]->(w_full)
        SET r.components = item.components,
            r.source = 'abbreviations_csv',
            r.abbr_trad = item.abbr_trad,
            r.full_trad = item.full_trad
        RETURN count(r) AS cnt
        """
        res = session.run(cypher_abbrev, batch=abbrev_pairs).single()
        print(f"  Created {res['cnt']:,} simplified [:abbreviation_of] relationships.")

        verify = session.run("""
            MATCH (a:word)-[r:abbreviation_of]->(f:word)
            RETURN count(r) AS total_edges,
                   count(DISTINCT a.headword) AS distinct_abbrs,
                   sum(CASE WHEN a.word_id IS NOT NULL THEN 1 ELSE 0 END) AS matched_existing_word_nodes,
                   sum(CASE WHEN a.word_id IS NULL THEN 1 ELSE 0 END) AS newly_created_abbr_nodes
        """).single()
        print(f"  Verification: {dict(verify)}")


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
            m.bound_type = item.bound_type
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

        # Step 3: Combine cranberry morphemes into 2-character :morpheme nodes
        print("\nStep 3/4: Combining cranberry morphemes into 2-character :morpheme nodes...")
        # Clear any obsolete cranberry_pair_with edges and legacy is_cranberry properties
        del_res = session.run("MATCH ()-[r:cranberry_pair_with]->() DELETE r")
        cnt_del = del_res.consume().counters.relationships_deleted
        if cnt_del > 0:
            print(f"  Cleared {cnt_del:,} obsolete [:cranberry_pair_with] cross-product edges.")
        session.run("MATCH (n) WHERE n.is_cranberry IS NOT NULL REMOVE n.is_cranberry")

        cypher_cranberry = """
        UNWIND $batch AS item
        MERGE (cran:morpheme {morpheme_id: item.cranberry_morpheme_id})
        SET cran.morph = item.word_trad,
            cran.morph_simp = item.word_simp,
            cran.pinyin = item.word_pinyin,
            cran.is_ambiguous = false,
            cran.char_length = 2,
            cran.is_bound = false
        REMOVE cran.bound_type

        WITH item, cran

        CALL (item, cran) {
            OPTIONAL MATCH (existing_m1:morpheme)
            WHERE (existing_m1.morph = item.char1_trad OR existing_m1.morph = item.char1_simp)
              AND (existing_m1.is_ambiguous IS NULL OR existing_m1.is_ambiguous = false)
              AND (item.pinyin1 IN split(existing_m1.pinyin, ' / ') OR ANY(part IN split(existing_m1.pinyin, ' / ') WHERE replace(replace(replace(replace(replace(part, '1', ''), '2', ''), '3', ''), '4', ''), '5', '') = item.base1))
            WITH item, cran, existing_m1
            ORDER BY (CASE WHEN existing_m1 IS NOT NULL AND item.pinyin1 IN split(existing_m1.pinyin, ' / ') THEN 1 ELSE 2 END)
            LIMIT 1
            CALL (item, cran, existing_m1) {
                WITH item, cran, existing_m1
                WHERE existing_m1 IS NOT NULL
                SET existing_m1.is_bound = true,
                    existing_m1.bound_type = 'bound_form'
                MERGE (existing_m1)-[:combines_into {position: 0, word: item.word_trad}]->(cran)
                RETURN count(*) AS c1_e
            }
            CALL (item, cran, existing_m1) {
                WITH item, cran, existing_m1
                WHERE existing_m1 IS NULL
                MERGE (new_m1:morpheme {morpheme_id: item.char1_trad + '_' + item.pinyin1})
                ON CREATE SET new_m1.morph = item.char1_trad, new_m1.pinyin = item.pinyin1, new_m1.is_ambiguous = false, new_m1.is_bound = true, new_m1.bound_type = 'bound_form'
                MERGE (new_m1)-[:combines_into {position: 0, word: item.word_trad}]->(cran)
                RETURN count(*) AS c1_n
            }
            RETURN count(*) AS res1
        }

        CALL (item, cran) {
            OPTIONAL MATCH (existing_m2:morpheme)
            WHERE (existing_m2.morph = item.char2_trad OR existing_m2.morph = item.char2_simp)
              AND (existing_m2.is_ambiguous IS NULL OR existing_m2.is_ambiguous = false)
              AND (item.pinyin2 IN split(existing_m2.pinyin, ' / ') OR ANY(part IN split(existing_m2.pinyin, ' / ') WHERE replace(replace(replace(replace(replace(part, '1', ''), '2', ''), '3', ''), '4', ''), '5', '') = item.base2))
            WITH item, cran, existing_m2
            ORDER BY (CASE WHEN existing_m2 IS NOT NULL AND item.pinyin2 IN split(existing_m2.pinyin, ' / ') THEN 1 ELSE 2 END)
            LIMIT 1
            CALL (item, cran, existing_m2) {
                WITH item, cran, existing_m2
                WHERE existing_m2 IS NOT NULL
                SET existing_m2.is_bound = true,
                    existing_m2.bound_type = 'bound_form'
                MERGE (existing_m2)-[:combines_into {position: 1, word: item.word_trad}]->(cran)
                RETURN count(*) AS c2_e
            }
            CALL (item, cran, existing_m2) {
                WITH item, cran, existing_m2
                WHERE existing_m2 IS NULL
                MERGE (new_m2:morpheme {morpheme_id: item.char2_trad + '_' + item.pinyin2})
                ON CREATE SET new_m2.morph = item.char2_trad, new_m2.pinyin = item.pinyin2, new_m2.is_ambiguous = false, new_m2.is_bound = true, new_m2.bound_type = 'bound_form'
                MERGE (new_m2)-[:combines_into {position: 1, word: item.word_trad}]->(cran)
                RETURN count(*) AS c2_n
            }
            RETURN count(*) AS res2
        }

        RETURN count(cran) AS cnt
        """
        cranberry_batches = [cranberry_pairs[i:i + batch_size] for i in range(0, len(cranberry_pairs), batch_size)]
        cranberry_nodes = 0
        for b_idx, b in enumerate(cranberry_batches, 1):
            res = session.run(cypher_cranberry, batch=b)
            cnt = res.single()["cnt"]
            cranberry_nodes += cnt
            print(f"  Processed cranberry batch {b_idx}/{len(cranberry_batches)} ({cranberry_nodes:,} 2-char morphemes merged)")

        # Count total combines_into relationships
        res_edges = session.run("MATCH ()-[r:combines_into]->() RETURN count(r) AS cnt")
        combines_edges = res_edges.single()["cnt"]

        # Step 3b: Ensure :word nodes exist for cranberry morphemes and connect them
        print("\nStep 3b/4: Connecting :word nodes to 2-character cranberry morphemes (3-tier hierarchy)...")
        cypher_word_cran = """
        UNWIND $batch AS item
        MATCH (cran:morpheme {morpheme_id: item.cranberry_morpheme_id})

        // 1. Clean up stale 1-char contains_morph edges on all matching word nodes
        OPTIONAL MATCH (w_all:word)
        WHERE (w_all.headword = item.word_trad OR w_all.headword = item.word_simp)
        OPTIONAL MATCH (w_all)-[r_old:contains_morph]->(old_m:morpheme)
        WHERE old_m.char_length IS NULL OR old_m.char_length = 1
        DELETE r_old

        // 2. Connect all non-ambiguous word nodes to the 2-character cranberry morpheme
        WITH item, cran
        MATCH (w:word)
        WHERE (w.headword = item.word_trad OR w.headword = item.word_simp)
          AND (w.is_ambiguous IS NULL OR w.is_ambiguous = false)

        MERGE (w)-[r:contains_morph {position: 0}]->(cran)
        SET r.morpheme_type = 'root'
        REMOVE r.is_bound

        RETURN count(DISTINCT w) AS cnt
        """
        res_wc = session.run(cypher_word_cran, batch=cranberry_pairs)
        word_cran_cnt = res_wc.single()["cnt"]
        print(f"  Connected {word_cran_cnt:,} :word nodes to their 2-character cranberry morphemes.")

        # Step 3c: Update compound/derived words containing 2-character cranberry morphemes
        print("\nStep 3c/4: Connecting compound words to 2-character cranberry morphemes...")
        cypher_compound_cran_query = """
        UNWIND $batch AS item
        MATCH (w:word)
        WHERE (w.headword CONTAINS item.word_trad OR w.headword CONTAINS item.word_simp)
          AND size(w.headword) > size(item.word_trad)
        MATCH (w)-[r1:contains_morph]->(m1:morpheme)
        WHERE (m1.morph = item.char1_trad OR m1.morph = item.char1_simp)
        MATCH (w)-[r2:contains_morph]->(m2:morpheme)
        WHERE (m2.morph = item.char2_trad OR m2.morph = item.char2_simp)
          AND r2.position = r1.position + 1
        RETURN DISTINCT w.word_id AS word_id, item.cranberry_morpheme_id AS cran_mid,
               r1.position AS pos1, r2.position AS pos2
        """
        matches = list(session.run(cypher_compound_cran_query, batch=cranberry_pairs))
        if matches:
            words_to_update = {m["word_id"]: m for m in matches}
            all_wids = list(words_to_update.keys())
            res_morphs = session.run("""
                UNWIND $word_ids AS wid
                MATCH (w:word {word_id: wid})-[r:contains_morph]->(m:morpheme)
                RETURN w.word_id AS word_id, r.position AS position,
                       r.morpheme_type AS morpheme_type, m.morpheme_id AS morpheme_id
                ORDER BY w.word_id, r.position
            """, word_ids=all_wids)
            word_morphs = defaultdict(list)
            for r in res_morphs:
                word_morphs[r["word_id"]].append({
                    "position": r["position"],
                    "morpheme_type": r["morpheme_type"],
                    "morpheme_id": r["morpheme_id"]
                })
            updates = []
            for wid, match_info in words_to_update.items():
                morphs = word_morphs.get(wid, [])
                pos1, pos2 = match_info["pos1"], match_info["pos2"]
                cran_mid = match_info["cran_mid"]
                new_morphs = []
                for m in morphs:
                    if m["position"] == pos1:
                        new_morphs.append({"morpheme_id": cran_mid, "morpheme_type": "root"})
                    elif m["position"] == pos2:
                        continue
                    else:
                        new_morphs.append(m)
                for idx, nm in enumerate(new_morphs):
                    nm["new_position"] = idx
                updates.append({"word_id": wid, "new_morphs": new_morphs})

            b_size = 200
            compound_updated_cnt = 0
            for i in range(0, len(updates), b_size):
                b = updates[i:i + b_size]
                r = session.run("""
                    UNWIND $batch AS item
                    MATCH (w:word {word_id: item.word_id})
                    WITH w, item
                    MATCH (w)-[r:contains_morph]->()
                    DELETE r
                    WITH w, item
                    UNWIND item.new_morphs AS nm
                    MATCH (m:morpheme {morpheme_id: nm.morpheme_id})
                    MERGE (w)-[new_r:contains_morph {position: nm.new_position}]->(m)
                    SET new_r.morpheme_type = nm.morpheme_type
                    REMOVE new_r.is_bound
                    RETURN count(DISTINCT w) AS cnt
                """, batch=b)
                compound_updated_cnt += r.single()["cnt"]
            print(f"  Connected {compound_updated_cnt:,} compound/derived words to their 2-character cranberry morphemes.")
        else:
            print("  No compound/derived words needed cranberry morpheme collapse.")

        # Step 4: Create [:abbreviation_of] relationships between Simplified :word nodes
        print("\nStep 4/4: Replacing [:abbreviation_of] relationships with Simplified Chinese :word nodes...")
        # Remove legacy [:abbreviation_of] edges and any orphan Traditional/expanded-only nodes they created
        session.run("""
            MATCH (a:word)-[r:abbreviation_of]->(f:word)
            DELETE r
            WITH collect(DISTINCT a) + collect(DISTINCT f) AS touched
            UNWIND touched AS w
            WITH DISTINCT w
            WHERE w.word_id IS NULL AND NOT (w)--()
            DELETE w
        """)
        cypher_abbrev = """
        UNWIND $batch AS item
        MERGE (w_abbr:word {headword: item.abbr_simp})
        ON CREATE SET w_abbr.ambiguous_construction = false
        MERGE (w_full:word {headword: item.full_simp})
        ON CREATE SET w_full.is_expanded_form = true,
                      w_full.ambiguous_construction = false
        MERGE (w_abbr)-[r:abbreviation_of]->(w_full)
        SET r.components = item.components,
            r.source = 'abbreviations_csv',
            r.abbr_trad = item.abbr_trad,
            r.full_trad = item.full_trad
        RETURN count(r) AS cnt
        """
        res = session.run(cypher_abbrev, batch=abbrev_pairs)
        abbrev_edges = res.single()["cnt"]
        print(f"  Created {abbrev_edges:,} simplified [:abbreviation_of] relationships between :word nodes.")

    elapsed = time.time() - t0
    print("\n" + "=" * 80)
    print(f"NEO4J INGESTION COMPLETE in {elapsed:.2f} seconds!")
    print(f"  • Updated :morpheme nodes:                 {updated_morphs:,}")
    print(f"  • Refined [:contains_morph] edges:         {refined_edges:,}")
    print(f"  • Combined 2-character cranberry morphemes: {cranberry_nodes:,}")
    print(f"  • Total [:combines_into] edges:            {combines_edges:,}")
    print(f"  • Words linked to 2-char morphemes:        {word_cran_cnt:,}")
    print(f"  • Created [:abbreviation_of] edges:         {abbrev_edges:,}")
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
        if args.abbreviations_only:
            apply_abbreviations_only(driver, args.database, abbrev_pairs)
        else:
            apply_live_neo4j(driver, args.database, args.batch_size, bound_morphs, cranberry_pairs, abbrev_pairs)
    finally:
        driver.close()


if __name__ == "__main__":
    main()
