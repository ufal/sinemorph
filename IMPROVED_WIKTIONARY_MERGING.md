# Improved Wiktionary Merging - Fix Impact Analysis

## Overview
Modified the codebase to ignore Wiktionary pronunciations when merging with CEDICT and Moedict entries. Wiktionary now merges by **simplified character only**, preventing duplicate entries caused by pronunciation differences.

## Changes Made
1. **`scripts/merge_sources.py`**: Changed Wiktonary `has_pinyin=False` (line 52) - merges by simplified only
2. **`filtering/append_resource_signature.py`**: Removed `wiktionary_pinyin` and `wiktionary_bopomofo` from Wiktionary signature fields (lines 24-30) - detects Wiktionary via meaning/pos/tags instead

---

## 1. Signature Changes - Only Wiktionary-Involving Entries Affected

### OLD (Before Fix) - Final Filtered Data
| Category | Count | Percentage |
|----------|-------|------------|
| Wiktionary only (no CEDICT, no Moedict) | 224,198 | 78.5% |
| Wiktionary + CEDICT only | 17,209 | 6.0% |
| Wiktionary + Moedict only | 14,809 | 5.2% |
| Wiktionary + both CEDICT & Moedict | 29,372 | 10.3% |
| **Total with Wiktonary** | **285,588** | **100%** |
| CEDICT present but Wiktonary absent | 59,364 | — |

### NEW (After Fix) - Unified Simplified-Only Data
| Category | Count | Percentage |
|----------|-------|------------|
| Wiktionary only (no CEDICT) | 117,473 | 59.8% |
| Wiktionary + CEDICT (merged) | 78,820 | 40.2% |
| **Total with Wiktionary** | **196,293** | **100%** |
| **Total unique simplified forms** | **238,478** | — |

---

## 2. Merging Improvement

| Metric | OLD | NEW | Improvement |
|--------|-----|-----|-------------|
| Unique merge keys | 354,483 (simp + pinyin) | 238,478 (simp only) | **-116,005 fewer rows** |
| Wiktionary + CEDICT merged | 61,390 | 78,820 | **+17,430 more merged** |
| Wiktionary pronunciation variants split | 73,905 | 0 | **All now merged** |
| Wiktionary-only isolated entries | 224,198 | 117,473 | **-106,725 fewer isolated** |

### Root Cause Analysis
- **78,820** simplified forms exist in both CEDICT and Wiktionary
- **53,393** (67.7%) had matching pronunciations → merged in OLD
- **25,427** (32.3%) had different pronunciations → **split in OLD, now merged in NEW**
- **73,905** Wiktonary pronunciation variants were separate rows in OLD, now consolidated

---

## 3. Coverage Against Intercorp Corpus

| Metric | Count | Percentage |
|--------|-------|------------|
| Intercorp unique Hanzi types | 52,139 | 100% |
| Covered by ≥1 dictionary (CEDICT or Wiktionary) | 26,388 | **50.6%** |
| Covered by both CEDICT and Wiktionary | 22,213 | **42.6%** |
| Covered by CEDICT | 23,572 | 45.2% |
| Covered by Wiktonary | 25,029 | 48.0% |

---

## Key Finding
The fix successfully merged **73,905 Wiktionary pronunciation variants** that were previously split into separate rows due to different pinyin from CEDICT/Moedict. This reduced duplicate entries by ~116k rows and increased Wiktionary+CEDICT merged entries by **17,430** (28% increase in merged coverage).

The dictionary coverage of Intercorp types remains at **50.6%** (at least one dictionary) and **42.6%** (both dictionaries), but the internal data quality is significantly improved with fewer fragmented entries.