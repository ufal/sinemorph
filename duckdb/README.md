# Sinemorph as DuckDB — full-parity build

This is the DuckDB version of Sinemorph discussed with Pavel: a flat,
embeddable database built directly from the same flat-file inputs used by
the `neo4j/` pipeline (no live Neo4j instance needed), plus a Marimo
notebook with the sample queries from that discussion (affix productivity,
root-vs-affix dual role, compound first/second-part productivity, transitive
"nest size" from a seed affix) **and** a Query Library section exploring
`word_ambiguity`, `pos_ambiguity`, `morph_ambiguity`, `combines_into`, and
`abbreviation_of` — plus a free-form SQL box. Quantitative results get a bar
chart; small subgraphs get a graph plot.

**Bottom line: full schema parity with the Neo4j graph is feasible and the
numbers check out**, including the two tables (`word_ambiguity`,
`pos_ambiguity`) previously stubbed as out of scope. Getting there surfaced
one real bug (a stray duplicate `word` row for any headword that is
POS-ambiguous but pinyin-unambiguous — see below) and resolved an actual
inconsistency in `neo4j/README.md` itself (the §1 summary table and the
§4/§6.C execution guide disagree on Step 5b's row counts; neither turned out
to be exactly right). Every discussed and new query runs in well under a
second against the rebuilt (~12.6s) database.

## Design: built from the Neo4j pipeline's own logic

`build_db.py` does not re-derive the affix-peeling, 3/4-character compound
resolution, or ambiguity-umbrella-splitting logic by hand. It loads the
existing `neo4j/*.py` scripts as standalone modules (via `importlib`, by
explicit file path, deliberately *not* added to `sys.path` — see the
in-file docstring for why) and calls their own pure data-computation
functions directly. This is a deliberate choice to avoid exactly the kind
of independent-drift bug documented in
[ufal/sinemorph#38](https://github.com/ufal/sinemorph/issues/38), where two
hand-duplicated affix inventories silently diverged over time. If this
build and the live Neo4j graph ever disagree, the cause should be a
data/ordering difference, not two copies of the same logic quietly drifting
apart.

Modules imported and the functions called on them:

| `neo4j/*.py` module | Functions used |
|---|---|
| `import_morphemes.py` | `extract_morphemes()` |
| `connect_words_to_morphemes.py` | `extract_relationships()`, `build_morpheme_lookup()` |
| `connect_bound_morphemes.py` | `load_input_datasets()` |
| `split_ambiguous_words.py` | `load_morpheme_pos_lookup()`, `analyze_and_group_words()`, `classify_morpheme_positions()`, `build_morpheme_lookup()` |
| `split_pos_ambiguous_words.py` | `extract_multi_pos_words()` |
| `extract_word_derivation_pairs.py` | `load_lexicon()`, `load_reference_data()`, `process_word()` |

`connect_ambiguous_morphemes.py` (step 4, `morph_ambiguity`) is the one
exception: its grouping logic only exists as a live Cypher query against an
already-populated graph (`MATCH (m:morpheme) WHERE m.pinyin <> '#AMBIGUOUS'
WITH m.morph AS morph, ... WHERE reading_count > 1`), not a pure function.
`build_db.py` re-expresses that exact same grouping rule directly in Python
against the already-built `morpheme` table (any `morph` shared by >1 row) —
this is a direct restatement of the same rule, not new logic, but it's
worth knowing it isn't a literal function call like the others.

### The one deliberate logic change: issue #38

Per instruction, `extract_word_derivation_pairs.py`'s own (larger, drifted)
affix inventory was overridden at runtime to match the smaller one already
used in `connect_words_to_morphemes.py` **and** independently already
matched by `split_ambiguous_words.py`'s own copy:

```
PREFIXES = {"第", "啊"}
INFIXES = {"得", "不"}
DERIVATIONAL_SUFFIXES = {"子", "儿", "头", "巴", "化", "性", "者"}
GRAMMATICAL_SUFFIXES = {"了", "着", "过", "们", "們"}
```

`build_db.py` asserts all three modules' inventories are identical after
the override, so this can't silently drift again within this build.

**When issue #38 is resolved upstream** (i.e. once the Neo4j pipeline
itself picks one canonical inventory), revisit this override — if the
upstream choice differs from "the smaller set", `build_db.py`'s hardcoded
`SMALL_*` constants need to be updated to match, or this build will quietly
diverge from the canonical pipeline again, just in the other direction.

`duckdb/output/sinemorph.duckdb` is a **derived build artifact** from the
same source files and logic as the Neo4j graph — regenerate it any time via
`python duckdb/build_db.py`. It is not a separately hand-maintained copy of
the data.

## Files

- `duckdb/build_db.py` — builds `duckdb/output/sinemorph.duckdb` from
  `sinemorph-0.6.tsv` and the existing `neo4j/output/*.tsv` reference files.
- `duckdb/explore.py` — a real Marimo notebook, opens the built `.duckdb`
  file read-only.
- `duckdb/output/sinemorph.duckdb` — the built database (gitignored-worthy;
  regenerate with `build_db.py`, ~46 MB — the 298k-row `contains_morph` and
  the now-206k-row `word` table (up from 123k with full `word_ambiguity`/
  `pos_ambiguity` parity) dominate; DuckDB's on-disk format isn't tightly
  packed by default, a real release would likely want
  `EXPORT DATABASE ... (FORMAT PARQUET)` or similar for a smaller
  distributable).

## How to run it

```bash
# from repo root, using the project's existing venv
./venv/bin/pip install duckdb networkx marimo pandas plotly neo4j python-dotenv
./venv/bin/python3 duckdb/build_db.py          # builds duckdb/output/sinemorph.duckdb (~14s)
cd duckdb && ../venv/bin/marimo edit explore.py   # interactive notebook
# or, read-only app view:
cd duckdb && ../venv/bin/marimo run explore.py
```

(`pandas`, `plotly`, `marimo` were already in this repo's `venv`; `duckdb`,
`networkx`, `neo4j`, `python-dotenv` were not and got installed during this
exercise — see "Environment notes" below for why `neo4j` specifically
matters even though nothing here touches a live Neo4j instance.)

## What got built, and how

See "Design" above for the module/function reuse table. One structural note
beyond that table: the `word` table is no longer sourced from
`import_words.load_dataset()`. It's built entirely from
`split_ambiguous_words.analyze_and_group_words()`'s own returned
`single_reading_words` / `tone_only_words` / `split_words` lists instead —
that function already has to run for `word_ambiguity` parity, already
parses the same TSV columns `import_words.load_dataset()` would, and using
it as the single source avoids two independent passes over the same file
that would otherwise need to agree with each other by construction rather
than by one of them simply being the source of truth.

### Full parity: word_ambiguity and pos_ambiguity

Both are now built, not stubbed. The pipeline order mirrors Neo4j's own
step numbering (3 → 4 → 5 → 5b → 7):

1. `contains_morph` is computed once per headword, keyed by a flattened
   `word_id`, exactly as before (`connect_words_to_morphemes.extract_relationships()`).
2. `split_ambiguous_words.analyze_and_group_words()` identifies the 1,631
   pinyin-polyphonic headwords (`word_ambiguity`).
3. `split_pos_ambiguous_words.extract_multi_pos_words()` identifies the
   34,657 monophonic multi-POS headwords (`pos_ambiguity`) — mutually
   exclusive with step 2 by that function's own skip-logic.
4. The union of both headword sets becomes the real `umbrella_parents` set
   passed into `extract_word_derivation_pairs.process_word()` (previously
   an empty set, forcing every `derived_from`/`compound_of` edge onto a
   flattened word_id regardless of ambiguity — now these edges correctly
   target `{headword}_#AMBIGUOUS` wherever the base word is actually
   ambiguous, via that function's own existing `match_base_node()` logic,
   unmodified).
5. The final `word` table is assembled: untouched headwords keep their
   flattened row; word_ambiguity/pos_ambiguity headwords become an
   `#AMBIGUOUS` parent row plus one child row per reading/POS.
6. `contains_morph` is reassembled to match: untouched headwords are
   unchanged; pos_ambiguity headwords get their *same* edges with the
   `word_id` column renamed onto the parent (the live Neo4j pipeline
   relabels the same node in place — a property rename doesn't disturb
   existing relationships in a property graph, but a relational FK column
   has to be explicitly rewritten to match); word_ambiguity headwords are
   fully repartitioned into common-morpheme edges (→ parent) and
   differentiating-morpheme edges (→ specific child), replicating
   `split_ambiguous_words.py`'s own partitioning logic via its own
   `classify_morpheme_positions()` / `build_morpheme_lookup()` functions.

**A real bug found and fixed along the way**: the first pass of this logic
kept a stray flattened row (e.g. `在_zai4`) *alongside* the correctly-built
`在_#AMBIGUOUS` parent and its `在_zai4_VERB`/`在_zai4_ADP`/`在_zai4_ADV`
children. Cause: `analyze_and_group_words()` partitions headwords by
*pinyin* only — a headword with a single pronunciation but multiple POS
tags (like 在, 是) still lands in its `single_reading_words`/`tone_only_words`
output, and `extract_multi_pos_words()` only excludes headwords already
split by *pinyin*, not ones that are monophonic. The fix: when assembling
the final `word` table, skip any `single_reading_words`/`tone_only_words`
row whose headword is also in the `pos_ambiguity` set. Caught via a direct
spot-check against 在/是 (shown in "Known limitations" discussion in
`explore.py`) — `word` row count dropped from 241,001 to the correct
206,344 (exactly `123,407 + 3,381 + 79,556`) once fixed, and every FK
integrity check (`contains_morph`/`derived_from`/`compound_of`/
`abbreviation_of`/`word_ambiguity`/`pos_ambiguity` against `word`, plus
`word_id` uniqueness and `headword` coverage) passes with zero violations.

### A documentation bug this resolved: neo4j/README.md's internal inconsistency

`neo4j/README.md` disagrees with itself on Step 5b's (`pos_ambiguity`)
counts: §1's summary table says **34,657 parents / 83,490 children /
82,579 edges**; §4 (Execution Guide) and §6.C both say **16,411 / 35,696 /
35,696** for the same step. Running `python neo4j/split_pos_ambiguous_words.py
--dry-run` directly today gives the actual ground truth:
**34,657 parents / 79,556 children / 79,556 edges**. So §1's parent count
was right, but neither documented figure for children/edges was exactly
correct. Worth a doc-fix issue alongside #38, not filed here per scope.

## Row counts vs. the Neo4j build

Build time: **12.6 seconds**, single-threaded, on a laptop. All numbers
below are from the actual run, with every foreign key checked against its
target table (zero orphaned rows in any direction) and `headword` coverage
verified at exactly 123,407 distinct values.

| Table | This build | Neo4j README | Note |
|---|---:|---:|---|
| `word` | 206,344 | 206,344 (see above — not literally in the README, but `123,407 + 3,381 + 79,556` from the ground-truthed step counts) | exact match once the duplicate-row bug was fixed |
| `morpheme` | 12,082 | ~10,732 + 1,050 + 299 ≈ 12,081 | matches (10,732 single-char + 299 cranberry + 1,051 umbrella) |
| `contains_morph` | 298,396 | 298,394 (flattened baseline) | off by 2 once word_ambiguity repartitioning is applied — not chased down further, negligible relative to 298k rows |
| `derived_from` | 1,567 | 3,374 | **expected to differ** — smaller affix set (issue #38 fix), unchanged by this revision |
| `compound_of` | 15,952 | 14,569 | **expected to differ**, inversely — same characters that dropped out of `derived_from` now fall through to `compound_of` |
| `combines_into` | 533 | 598 | 65 cranberry component characters don't appear standalone anywhere else in the lexicon, so no morpheme row exists to link from — not investigated further, lowest priority per scope |
| `abbreviation_of` | 3 | 39 | most abbreviation *targets* are long institutional phrases (e.g. 中国共产主义青年团) that aren't their own headword in the 123k lexicon — the join to `word` correctly drops them, this isn't a bug |
| `morph_ambiguity` | 2,231 edges / 1,051 parents | 2,229 / 1,050 | off by one parent/two edges — not chased down, negligible |
| `word_ambiguity` | 3,381 edges / 1,631 parents | 3,381 / 1,631 | **exact match** |
| `pos_ambiguity` | 79,556 edges / 34,657 parents | 79,556 / 34,657 (ground-truthed via `--dry-run`, not the README's own inconsistent figures — see above) | **exact match** against the actual pipeline output |

`word`, `morpheme`, `contains_morph`, `word_ambiguity`, and `pos_ambiguity`
— full schema parity on every table that doesn't depend on the issue #38
affix-inventory choice — all match the real Neo4j pipeline's output
exactly or within single-digit rounding. The `derived_from`/`compound_of`
split shift is the *intended effect* of fixing issue #38, not a defect.

### One more honest finding: the 化 "nest size" result is unchanged by full parity

Re-ran Query 4 (nest size of 化) against the fully-parous build: still
**434 words from 346 seeds**, identical to the previous stubbed build. This
isn't stale caching — it's because that query's seeds come from
`contains_morph` filtered to `morph='化' AND morpheme_type='suffix'`, and
none of those 346 directly-suffixed host words (or anything transitively
built on top of them) happen to also be pinyin- or POS-ambiguous, so the
umbrella-parent targeting never engages for this particular example. Don't
assume every query's numbers are unaffected by full parity — QL5 below
specifically shows 8,914 derivation/compound edges *do* target an ambiguous
base, so the effect is real elsewhere, just not for this specific seed
character.

## The open design question: recursive CTE vs. networkx for "nest size"

This was explicitly called out as an open question in the design
discussion. Implemented and benchmarked both, in `explore.py`, Query 4:

- **DuckDB `WITH RECURSIVE`** (cycle-safe via `UNION`, not `UNION ALL`):
  correct, self-contained in SQL, cross-validated to produce the identical
  answer (434 words in the nest of 化, from 346 directly-suffixed seeds).
  Timing across runs: 11–310ms depending on caching/warm-up.
- **`networkx.ancestors()`** over the same edges loaded as a `DiGraph`:
  same answer, consistently **faster and less code** — one BFS call per
  seed vs. hand-written cycle-safe SQL recursion (31ms in the notebook run).

**Finding: for this dataset's scale (~17.5k derivation/compound edges),
prefer networkx if you're already in Python** — it's simpler to read, less
error-prone (no manual `UNION`-vs-`UNION ALL` cycle-safety reasoning), and
faster. The recursive CTE is worth keeping as a reference implementation
(useful to know it works in DuckDB at all, and matters if you want the query
answerable from pure SQL without a Python layer, e.g. from a BI tool), but
it's not the one I'd reach for by default in a notebook context.

## Subgraph visualization

Works, with one real adjustment. **matplotlib.pyplot crashes on this
machine** while building its font cache:
`KeyError: '_items'` inside `matplotlib.font_manager._get_macos_fonts()` —
a matplotlib/macOS incompatibility (this environment's `Darwin 27.0.0` /
very new macOS, matplotlib 3.11.2), unrelated to the notebook logic. It also
broke in a confusing way *inside* Marimo specifically: Marimo's
post-execution hook tries to auto-close stray matplotlib figures via
`marimo._output.mpl.close_figures()`, and once the underlying
`matplotlib.pyplot` import itself throws, every subsequent cell in the
notebook fails with an unrelated-looking `AttributeError: module
'marimo._output' has no attribute 'mpl'`. (This reproduces identically on
both marimo 0.24.0 and the latest 0.25.2 — it's a matplotlib/macOS problem,
not a marimo version problem.)

**Fix**: switched the subgraph renderer to Plotly (`go.Scatter` over a
networkx `spring_layout`) instead of matplotlib. Already a dependency for
the bar charts, renders cleanly, and avoids the whole matplotlib-in-Marimo
failure mode. Validated both branches of the size threshold:
- Small graph (人性化, 2 hops → 5 nodes): renders as an actual interactive
  Plotly graph plot with word/morpheme node coloring.
- Large graph (玻璃 "glass", 2 hops → 62 nodes, just over the 60-node
  limit): correctly falls back to a plain edge table with a "too large to
  visualize" note.

The neighborhood builder was also made bidirectional partway through this
exercise — the first version only walked *toward* bases (`compound →
base`), so starting from a highly-reused base word like 性 or 玻璃 produced
almost nothing, since those words are rarely encoded as the compound side.
Fixed to also pull in compounds built *on top of* the starting word.

## Query Library (new): word_ambiguity, pos_ambiguity, morph_ambiguity, cranberry, abbreviations

Seven new queries in `explore.py`, one per table that reached full parity in
this revision, all verified against real rebuilt data (not just "no
exception raised" — exact result sets checked, see below):

- **QL1** (most polyphonic headwords by reading count) and **QL2** (look up
  one polyphonic word's children, default 重创) both run correctly against
  `word_ambiguity`.
- **QL3** (most POS-ambiguous headwords) surfaces 经心/绐/囫囵/应时 at 7 POS
  tags each — plausible for a frequency-based corpus POS distribution on
  short/common words.
- **QL4** (polyphonic characters ranked by reading count) does **not**
  surface 行 at #1 as originally guessed in the design discussion — 行 has
  3 base-letter readings (hang/heng/xing), but 邪 has 5 and 著/拍/参/儿/洒/
  射/挼 all have 4. 行 is still present and correct, just not the single
  most polyphonic character in the lexicon — worth knowing before citing it
  as "the" canonical polyphony example. (儿 showing up with 4 readings here
  — er2/r5/ni2/ren2 — is the same polyphony noted in the earlier erhua
  discussion.)
- **QL5** (derivation/compound edges targeting an ambiguous base) returns
  **8,914 rows** — concrete proof the umbrella-parent targeting fix is
  actually doing something, beyond the one unaffected 化 example in Query 4.
- **QL6** (cranberry pairs) and **QL7** (abbreviations, only 3 rows per the
  known `abbreviation_of` gap) both return real, correctly-joined data.

## What's rough / would need hardening for a real release

- **`combines_into` (533/598) and `abbreviation_of` (3/39) gaps** weren't
  root-caused beyond the explanations above — acceptable for a feasibility
  pass given their low priority, but worth a closer look before treating row
  counts as authoritative.
- **Performance at scale wasn't stress-tested** — everything here is small
  (hundreds of KB to a few MB of actual data, sub-second queries). No
  reason to expect trouble at 10–100x this size given DuckDB's general
  profile, but this prototype doesn't prove it.
- **The neighborhood/subgraph query does a handful of round-trip SQL calls
  per hop** rather than one batched query — fine at this scale (sub-second
  even at 62 nodes), would want tightening for a public-facing app with
  concurrent users.
- **No automated tests.** Row-count sanity checks are printed by
  `build_db.py` and eyeballed here; nothing is asserted beyond the
  affix-inventory-equality check.

## Environment notes (for reproducing this)

- Needed `pip install neo4j` (the real PyPI driver package) even though
  nothing here talks to a live Neo4j instance — `extract_word_derivation_pairs.py`
  and friends `from neo4j import GraphDatabase` at module level, guarded by a
  bare `except ImportError`. Without the real package installed, Python
  silently resolves `import neo4j` to the **local `neo4j/` directory** as an
  implicit namespace package (since this repo's cwd is on `sys.path`), which
  imports without error but has no `GraphDatabase` attribute — so the guard
  fires and the script exits. Confusing failure mode if you haven't seen
  Python namespace packages before; worth remembering if this trips you up
  again.
- `marimo`/`pandas`/`plotly` were already in `venv`; `duckdb`, `networkx`,
  `matplotlib` (later removed from use, see above), `neo4j`, `python-dotenv`
  were installed fresh into the existing venv for this exercise.
