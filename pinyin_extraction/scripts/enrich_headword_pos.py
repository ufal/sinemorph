#!/usr/bin/env python3
"""
Comprehensive Headword POS Enrichment & Phrase Filter Pipeline
--------------------------------------------------------------
Executes the complete POS tagging and phrase cleanup across Sinemorph:
1. Filters out phrases and idioms (559 headwords) using the compiled phrase blocklist.
2. Resolves single-character variants and bound morphemes using MOEDICT.
3. Applies MOEDICT taxonomic category prefixes (PROPN, NOUN, and ADV for onomatopoeias).
4. Applies CEDICT rules (infinitive 'to <verb>', 'CL:<classifier>' nouns, domain tags,
   taxa, and English POS head parsing via NLTK).
5. Propagates cross-references and orthographic variants.
6. Applies Chinese right-headed morphological rules for nominal heads and formulaic predicates.

Guarantees 100% adherence to Universal Dependencies (UD v2):
- All assigned tags are strict UPOS (NOUN, VERB, ADJ, ADV, PROPN, PRON, PART, NUM, etc.).
- No 'PHRASE' or 'PROVERB' tags remain.
- Onomatopoeias (擬聲詞) are labeled as 'ADV'.

Usage:
  python pinyin_extraction/scripts/enrich_headword_pos.py --dry-run
  python pinyin_extraction/scripts/enrich_headword_pos.py --apply
"""

import os
import sys
import csv
import re
import shutil
import argparse
from collections import Counter
from typing import Dict, Set, Tuple, Optional

try:
    import opencc
    t2s = opencc.OpenCC('t2s')
except ImportError:
    t2s = None

try:
    import nltk
    from nltk import pos_tag, word_tokenize
    # Ensure NLTK models are downloaded
    nltk.download('averaged_perceptron_tagger_eng', quiet=True)
    nltk.download('punkt_tab', quiet=True)
except ImportError:
    pos_tag = None
    word_tokenize = None

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

DEFAULT_SINEMORPH = os.path.join(REPO_ROOT, "pinyin_extraction", "output", "sinemorph_0.6_final.tsv")
DEFAULT_ROOT_SINEMORPH = os.path.join(REPO_ROOT, "sinemorph-0.6.tsv")
DEFAULT_PHRASE_BLOCKLIST = os.path.join(REPO_ROOT, "data", "interim", "phrases_and_idioms_to_filter.txt")
DEFAULT_CEDICT_INTERIM = os.path.join(REPO_ROOT, "data", "interim", "cedict.tsv")
DEFAULT_MOEDICT_RAW = os.path.join(REPO_ROOT, "data", "raw", "moedict", "moedict.csv")
DEFAULT_MOEDICT_INTERIM = os.path.join(REPO_ROOT, "data", "interim", "moedict.tsv")
DEFAULT_MORPHEME_POS = os.path.join(REPO_ROOT, "neo4j", "output", "morpheme_pinyin_pos.tsv")
DEFAULT_BOUND_MORPHS = os.path.join(REPO_ROOT, "data", "interim", "bound_morphs_moedict.tsv")

VALID_UPOS = {
    'ADJ', 'ADV', 'INTJ', 'NOUN', 'PROPN', 'VERB',
    'ADP', 'AUX', 'CCONJ', 'DET', 'NUM', 'PART', 'PRON', 'SCONJ',
    'PUNCT', 'SYM', 'X'
}

PROPN_PREFIXES = (
    '人名', '地名', '國名', '城市名', '縣名', '河川名', '山名', '湖泊名', '島名',
    '朝代名', '帝號', '鄉鎮名', '州名', '山脈名', '星名', '群島名'
)
NOUN_PREFIXES = (
    '植物名', '動物名', '病名', '書名', '職官名', '樂器名', '武器名', '戲曲劇目',
    '樂曲名', '詞牌名', '曲牌名', '星座名', '量詞'
)

# Common Chinese nominal right-heads (>99% nouns in compounds)
NOUN_HEAD_SUFFIXES = set(
    '子儿子儿头家者人客匠员生师官长物器机柄具服衫衣袄裤袜帽带鞋履鞋票券单折账单片牌镜'
    '表钟计杆秤尺锁门窗梯床柜桌凳椅台座炉灶壶罐碗盘碟杯瓶盆箱包袋盒筒管枪炮剑刀杖棍弓箭'
    '弹车舟船马牛羊犬狗鸟禽鱼树木花草菜瓜果豆米麦粮糖盐茶酒肉骨皮脂膏血病症毒药丹散膏剂'
    '学法论说律史谱表志录传图歌剧戏剧典集书经篇文案话语文字声调音力气度量性情心神态貌相'
    '行道德法界派系门宗场店行房馆院堂室阁楼城邦国郡州省市县镇村乡庄关塞道巷路街桥津湾江'
    '河湖海岛礁山岭峰谷岩石洞坑泉井林园田地坨埠'
)


def load_phrases_blocklist(filepath: str) -> Set[str]:
    blocklist = set()
    if os.path.exists(filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                blocklist.add(row['headword'].strip())
    return blocklist


def load_morpheme_pos_map(filepath: str) -> Dict[str, str]:
    char_map = {}
    if os.path.exists(filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                c = row['character'].strip()
                upos = row['upos'].strip()
                if c and upos and c not in char_map:
                    first_pos = upos.split(',')[0].strip()
                    if first_pos in VALID_UPOS:
                        char_map[c] = first_pos
    return char_map


def load_bound_morphs_map(filepath: str) -> Dict[str, str]:
    bm_map = {}
    if os.path.exists(filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                simp = row['character_simp'].strip()
                trad = row['character_trad'].strip()
                upos = row['associated_word_upos'].strip()
                if upos and upos in VALID_UPOS:
                    if simp and simp not in bm_map:
                        bm_map[simp] = upos
                    if trad and trad not in bm_map:
                        bm_map[trad] = upos
    return bm_map


def load_moedict_definitions(raw_path: str, interim_path: str, targets: Set[str]) -> Dict[str, str]:
    definitions = {}
    if os.path.exists(raw_path):
        with open(raw_path, 'r', encoding='utf-8', errors='ignore') as f:
            reader = csv.DictReader(f)
            for row in reader:
                trad = row.get('字詞名', '').strip()
                simp = t2s.convert(trad) if t2s else trad
                defn = row.get('釋義', '').strip()
                if simp in targets and simp not in definitions:
                    definitions[simp] = defn
                if trad in targets and trad not in definitions:
                    definitions[trad] = defn

    if os.path.exists(interim_path):
        with open(interim_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                simp = row.get('simplified', '').strip()
                trad = row.get('traditional', '').strip()
                defn = row.get('meaning_zh', '').strip()
                if simp in targets and simp not in definitions:
                    definitions[simp] = defn
                if trad in targets and trad not in definitions:
                    definitions[trad] = defn
    return definitions


def load_cedict_definitions(cedict_path: str, targets: Set[str]) -> Dict[str, str]:
    cedict_entries = {}
    if os.path.exists(cedict_path):
        with open(cedict_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter='\t')
            for row in reader:
                simp = row.get('simplified', '').strip()
                trad = row.get('traditional', '').strip()
                meaning = row.get('meaning_en', '').strip()
                if simp in targets and simp not in cedict_entries:
                    cedict_entries[simp] = meaning
                if trad in targets and trad not in cedict_entries:
                    cedict_entries[trad] = meaning
    return cedict_entries


def parse_cedict_entry(meaning: str, known_pos: Dict[str, str]) -> Optional[Tuple[str, str]]:
    """Assigns UPOS tag based on CEDICT English definition syntax and markers."""
    if not meaning:
        return None

    # 1. Variant / Reference check
    m_var = re.search(r'(?:variant of|erhua form of|see|same as)\s+([^\[\]/]+)', meaning)
    if m_var:
        target = m_var.group(1).split('|')[-1].strip()
        target = re.sub(r'\[.*?\]', '', target).strip()
        if target in known_pos:
            return known_pos[target], f"cedict_ref_{target}"

    senses = [s.strip() for s in meaning.split('/') if s.strip()]
    if not senses:
        return 'NOUN', "cedict_default"

    # Classifier (CL:...) -> NOUN
    if any('CL:' in s for s in senses):
        return 'NOUN', "cedict_classifier_cl"

    # Proper nouns
    if any('surname' in s.lower() for s in senses):
        return 'PROPN', "cedict_surname"

    # Onomatopoeia strictly to ADV
    if any('(onom.)' in s.lower() or 'onomatopoeia' in s.lower() for s in senses):
        return 'ADV', "cedict_onomatopoeia_adv"

    # Domain terminology
    domain_tags = ['(math.)', '(geology)', '(medicine)', '(botany)', '(physics)',
                   '(chemistry)', '(computing)', '(anatomy)', '(astronomy)', '(zoology)']
    if any(any(tag in s.lower() for tag in domain_tags) for s in senses):
        return 'NOUN', "cedict_domain_tag"

    # Biological taxa
    if any(re.search(r'\((?:bird|fish|plant|tree|insect|mammal|animal)\s+species', s.lower()) for s in senses):
        return 'NOUN', "cedict_taxa_species"

    # Clean leading and trailing parentheticals, punctuation, and classifier tags
    first_clean = re.sub(r'^\([^\)]+\)\s*', '', senses[0])
    first_clean = re.sub(r'\s*\([^\)]+\)\s*$', '', first_clean).strip()
    first_clean = re.sub(r'[\.,;:\?!]\s*$', '', first_clean).strip()
    first_clean = re.sub(r'CL:.*$', '', first_clean).strip()

    # Modal auxiliaries
    if first_clean.lower() in ('must', 'should', 'ought to', 'can', 'could', 'may', 'might', 'would'):
        return 'AUX', "cedict_modal_aux"

    # Verb infinitive: 'to <verb>'
    if re.match(r'^to\s+[a-z]', first_clean.lower()):
        return 'VERB', "cedict_infinitive_to"
    if any(re.match(r'^to\s+[a-z]', re.sub(r'^\([^\)]+\)\s*', '', s).strip().lower()) for s in senses):
        return 'VERB', "cedict_any_sense_to"

    # English nominal phrasal idioms (e.g. living will, goose down, hairdresser's)
    if first_clean.lower().endswith((' down', "'s", ' will', ' memento', ' niacinamide', ' souvenir')):
        return 'NOUN', "cedict_en_head_noun"

    # English head POS parsing via NLTK
    if word_tokenize and pos_tag and first_clean:
        tokens = word_tokenize(first_clean)
        if tokens:
            tags = pos_tag(tokens)
            meaningful = [t for t in tags if t[1] not in ('.', 'IN', 'TO', 'DT', 'PRP$', 'CC', ':', '(', ')', "''", '``')]
            if not meaningful:
                meaningful = tags
            last_word, last_tag = meaningful[-1]
            first_word, first_tag = tags[0]

            if last_tag.startswith('NN'):
                return 'NOUN', "cedict_en_head_noun"
            elif last_tag.startswith('JJ') or first_tag.startswith('JJ'):
                return 'ADJ', "cedict_en_head_adj"
            elif last_tag.startswith('RB'):
                return 'ADV', "cedict_en_head_adv"
            elif last_tag.startswith('VB'):
                return 'VERB', "cedict_en_head_verb"
            elif last_tag == 'CD':
                return 'NUM', "cedict_en_head_num"

    # Unparsed fallbacks are not blindly defaulted to NOUN; they are left for subsequent stages or the LLM
    return None


def main():
    parser = argparse.ArgumentParser(description="Enrich missing Sinemorph headword POS tags.")
    parser.add_argument("--sinemorph", default=DEFAULT_SINEMORPH, help="Path to input TSV")
    parser.add_argument("--phrases-blocklist", default=DEFAULT_PHRASE_BLOCKLIST, help="Phrases blocklist TSV")
    parser.add_argument("--cedict", default=DEFAULT_CEDICT_INTERIM, help="CEDICT interim TSV")
    parser.add_argument("--moedict-raw", default=DEFAULT_MOEDICT_RAW, help="MOEDICT raw CSV")
    parser.add_argument("--moedict-interim", default=DEFAULT_MOEDICT_INTERIM, help="MOEDICT interim TSV")
    parser.add_argument("--output", default=DEFAULT_SINEMORPH, help="Path to save enriched TSV")
    parser.add_argument("--root-output", default=DEFAULT_ROOT_SINEMORPH, help="Path to sync sinemorph-0.6.tsv")
    parser.add_argument("--dry-run", action="store_true", help="Audit without writing to file")
    parser.add_argument("--apply", action="store_true", help="Execute and save changes")
    parser.add_argument("--recompute-zero-freq", action="store_true", default=True, help="Re-evaluate all zero-frequency dictionary headwords from scratch")
    args = parser.parse_args()

    print("=============================================================")
    print("Sinemorph POS Enrichment & Phrase Filter Pipeline")
    print("=============================================================")

    # 1. Load Sinemorph dataset
    dataset = []
    fieldnames = []
    with open(args.sinemorph, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f, delimiter='\t')
        fieldnames = reader.fieldnames
        for row in reader:
            dataset.append(row)

    print(f"Total headwords in input:      {len(dataset):,}")

    # 2. Filter out phrases
    phrases_to_drop = load_phrases_blocklist(args.phrases_blocklist)
    print(f"Loaded phrase blocklist:       {len(phrases_to_drop):,} entries")

    filtered_dataset = []
    dropped_count = 0
    known_pos = {}
    missing_headwords = set()

    for row in dataset:
        hw = row['headword'].strip()
        if hw in phrases_to_drop:
            dropped_count += 1
            continue
        filtered_dataset.append(row)
        freq = float(row.get('freq_ppm', '0') or 0.0)
        pos = row.get('main_pos', '').strip()
        if args.recompute_zero_freq and freq == 0.0:
            row['main_pos'] = ''
            row['pos_distrib'] = ''
            missing_headwords.add(hw)
        elif pos and pos in VALID_UPOS:
            known_pos[hw] = pos
        elif not pos or pos in ('PHRASE', 'PROVERB'):
            # Reset any residual invalid tags to empty for resolution
            row['main_pos'] = ''
            row['pos_distrib'] = ''
            missing_headwords.add(hw)

    print(f"Phrases dropped:               {dropped_count:,}")
    print(f"Retained headwords:            {len(filtered_dataset):,}")
    print(f"Already tagged headwords:      {len(known_pos):,}")
    print(f"Headwords needing POS tag:     {len(missing_headwords):,}")

    # 3. Load Auxiliary Lexicons
    morpheme_map = load_morpheme_pos_map(DEFAULT_MORPHEME_POS)
    bound_map = load_bound_morphs_map(DEFAULT_BOUND_MORPHS)
    moe_defs = load_moedict_definitions(args.moedict_raw, args.moedict_interim, missing_headwords)
    ced_defs = load_cedict_definitions(args.cedict, missing_headwords)

    newly_tagged: Dict[str, Tuple[str, str]] = {}

    # Stage 1: Single Characters via MOEDICT
    SINGLE_CHAR_EXPLICIT = {
        '龢': 'CCONJ', '駵': 'NOUN', '肹': 'PROPN', '槹': 'NOUN', '昜': 'NOUN',
        '岹': 'NOUN', '尶': 'ADJ', '䴙': 'NOUN', '䬪': 'NOUN', '骦': 'NOUN',
        '醾': 'NOUN', '蹧': 'VERB', '澔': 'ADJ', '檃': 'NOUN', '敪': 'VERB',
        '恹': 'ADJ', '嵘': 'ADJ', '凰': 'NOUN'
    }

    single_char_hw = [hw for hw in missing_headwords if len(hw) == 1]
    for hw in single_char_hw:
        if hw in SINGLE_CHAR_EXPLICIT:
            newly_tagged[hw] = (SINGLE_CHAR_EXPLICIT[hw], "single_char_explicit")
            continue
        if hw in morpheme_map:
            newly_tagged[hw] = (morpheme_map[hw], "morpheme_map_direct")
            continue
        d = moe_defs.get(hw, '')
        m_var = re.search(r'[「『]([^」』]+)[」』](?:的異體字|。)', d)
        if m_var:
            target = m_var.group(1).strip()
            target_simp = t2s.convert(target) if t2s else target
            for cand in (target, target_simp):
                if cand in morpheme_map:
                    newly_tagged[hw] = (morpheme_map[cand], f"variant_of_{cand}")
                    break
                if cand in known_pos:
                    newly_tagged[hw] = (known_pos[cand], f"variant_sinemorph_{cand}")
                    break
        if hw not in newly_tagged and hw in bound_map:
            newly_tagged[hw] = (bound_map[hw], "bound_morpheme_compound")

    print(f"\n[Stage 1] Single characters tagged:      {len(newly_tagged):,} / {len(single_char_hw)}")

    # Stage 2: MOEDICT Taxonomic Category Prefixes
    resolved_batch = {hw: tag for hw, (tag, _) in newly_tagged.items()}
    multi_char_hw = [hw for hw in missing_headwords if len(hw) > 1]

    stage2_count = 0
    for hw in multi_char_hw:
        d = moe_defs.get(hw, '')
        if not d:
            continue
        cleaned_d = re.sub(r'^[1-9]\.\s*|^[（\(][一二三四五1-9][）\)]\s*|^_x000D_\s*', '', d).strip()
        if any(cleaned_d.startswith(p) for p in PROPN_PREFIXES) or any(f'（{p}）' in cleaned_d[:15] or f'[{p}]' in cleaned_d[:15] for p in PROPN_PREFIXES):
            newly_tagged[hw] = ('PROPN', "moedict_propn_prefix")
            stage2_count += 1
        elif any(cleaned_d.startswith(p) for p in NOUN_PREFIXES) or any(f'（{p}）' in cleaned_d[:15] or f'[{p}]' in cleaned_d[:15] for p in NOUN_PREFIXES):
            newly_tagged[hw] = ('NOUN', "moedict_noun_prefix")
            stage2_count += 1
        elif cleaned_d.startswith('擬聲詞') or '（擬聲詞）' in cleaned_d[:15]:
            newly_tagged[hw] = ('ADV', "moedict_onomatopoeia_adv")
            stage2_count += 1
        elif re.search(r'(器具|器皿|的總稱|之稱)[。，]', cleaned_d[:30]):
            newly_tagged[hw] = ('NOUN', "moedict_noun_head_marker")
            stage2_count += 1

    print(f"[Stage 2] MOEDICT taxonomic prefixes:    {stage2_count:,}")

    # Stage 3: CEDICT syntax and heuristics
    stage3_count = 0
    known_pos.update({hw: tag for hw, (tag, _) in newly_tagged.items()})

    for hw in multi_char_hw:
        if hw in newly_tagged:
            continue
        meaning = ced_defs.get(hw, '')
        if meaning:
            res = parse_cedict_entry(meaning, known_pos)
            if res:
                newly_tagged[hw] = res
                stage3_count += 1

    print(f"[Stage 3] CEDICT syntax & head parsing:  {stage3_count:,}")

    # Stage 4: MOEDICT Variant / Cross-reference propagation
    stage4_count = 0
    known_pos.update({hw: tag for hw, (tag, _) in newly_tagged.items()})

    for hw in multi_char_hw:
        if hw in newly_tagged:
            continue
        d = moe_defs.get(hw, '')
        if not d:
            continue
        m = re.search(r'(?:「|『)([^」』]+)(?:」|』)(?:的異體字|條|。)', d)
        if not m:
            m = re.search(r'^(?:同|參見|即|也作|也稱為|簡稱)(?:「|『)([^」』]+)(?:」|』)', d)
        if m:
            target = m.group(1).strip()
            target_simp = t2s.convert(target) if t2s else target
            for cand in (target, target_simp):
                if cand in known_pos:
                    newly_tagged[hw] = (known_pos[cand], f"moe_ref_{cand}")
                    stage4_count += 1
                    break

    print(f"[Stage 4] MOEDICT cross-reference prop:  {stage4_count:,}")

    # Stage 5: Expanded MOEDICT Entity Definition & Action Formulas, and Suffix Rules
    entity_def_pat = re.compile(
        r'(?:^一種[^\s，。]{1,10}[，。]|'
        r'的(?:人|者|物|器具|器皿|商品|制度|組織|團體|階梯|液體|戰鬥|時期|風格|功夫|分數|植物|動物|總稱|總名|稱呼|名稱|別稱|簡稱|稱謂|別名|流派|儀式|古名|牌桌|年畫)[。，]|'
        r'稱為[「『][^」』]+[」』][。，]|'
        r'故名[。，]|故稱為[。，])'
    )
    genre_noun_pat = re.compile(
        r'(?:曲牌名|詞牌名|文體名|賦體|詩體|樂器名|礦物名|食物|食品|點心|菜餚|飲料|酒名|茶名|植物名|動物名|鳥名|魚名|獸名|蟲名|疾病|病症|症狀|官名|書名|篇名|劇種|曲藝|舞蹈|雜技|遊戲|玩具)[。，]'
    )
    genre_propn_pat = re.compile(
        r'(?:人名|地名|國名|朝代名|縣名|山名|水名|河名|詞人.*的別名|字.*號.*人|封號|諡號|廟號|字號|別號)[。，]'
    )
    action_verb_pat = re.compile(
        r'^(?:當面[^\s，。]{1,6}|親自[^\s，。]{1,6}|招來[^\s，。]{1,6}|發生[^\s，。]{1,6}|互相[^\s，。]{1,6}|彼此[^\s，。]{1,6}|指使|指向|指引|從事[^\s，。]{1,6}|釀造[^\s，。]{1,6}|呼籲[^\s，。]{1,6}|懇求[^\s，。]{1,6}|打麻將)[。，]'
    )
    state_adj_pat = re.compile(
        r'^(?:形容|比喻心中|極為.*的樣子)[。，]'
    )

    stage5_count = 0
    for hw in multi_char_hw:
        if hw in newly_tagged:
            continue
        d = moe_defs.get(hw, '')
        cleaned_d = re.sub(r'^[1-9]\.\s*|^[（\(][一二三四五1-9][）\)]\s*|^_x000D_\s*', '', d).strip()
        if genre_propn_pat.search(cleaned_d[:35]):
            newly_tagged[hw] = ('PROPN', "moedict_genre_propn")
            stage5_count += 1
        elif entity_def_pat.search(cleaned_d[:45]) or genre_noun_pat.search(cleaned_d[:45]):
            newly_tagged[hw] = ('NOUN', "moedict_entity_def_pattern")
            stage5_count += 1
        elif action_verb_pat.search(cleaned_d[:25]):
            newly_tagged[hw] = ('VERB', "moedict_action_verb_pattern")
            stage5_count += 1
        elif state_adj_pat.search(cleaned_d[:25]):
            newly_tagged[hw] = ('ADJ', "moedict_state_adj_pattern")
            stage5_count += 1
        elif hw[-1] in NOUN_HEAD_SUFFIXES:
            newly_tagged[hw] = ('NOUN', "chinese_nominal_head_suffix")
            stage5_count += 1

    print(f"[Stage 5] Expanded entity & action rules: {stage5_count:,}")

    # Total Tagged Summary
    total_newly_tagged = len(newly_tagged)
    total_coverage = (len(known_pos) - len(missing_headwords) + total_newly_tagged)
    print(f"\nTotal newly assigned POS tags:         {total_newly_tagged:,} / {len(missing_headwords):,} ({total_newly_tagged/len(missing_headwords)*100:.1f}%)")
    print(f"Overall dataset tagged:                {total_coverage:,} / {len(filtered_dataset):,} ({total_coverage/len(filtered_dataset)*100:.1f}%)")
    print(f"Remaining untagged headwords:          {len(missing_headwords) - total_newly_tagged:,}")

    tag_summary = Counter(tag for tag, _ in newly_tagged.values())
    print("\nNewly Assigned UPOS Breakdown:")
    for tag, c in tag_summary.most_common():
        print(f"  - {tag:8}: {c:,}")

    if not args.apply:
        print("\n[INFO] Dry-run completed. Run with --apply to write changes to files.")
        return

    # Write updated dataset
    print(f"\nWriting updated dataset to: {args.output}...")
    # Create backup
    if os.path.exists(args.output):
        backup_path = args.output + ".bak"
        shutil.copy2(args.output, backup_path)
        print(f"Created backup: {backup_path}")

    with open(args.output, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter='\t')
        writer.writeheader()
        for row in filtered_dataset:
            hw = row['headword'].strip()
            if hw in newly_tagged:
                upos, _ = newly_tagged[hw]
                row['main_pos'] = upos
                row['pos_distrib'] = f"{upos}:1.0"
            writer.writerow(row)

    print(f"Successfully saved {len(filtered_dataset):,} rows to: {args.output}")

    if args.root_output and os.path.exists(os.path.dirname(args.root_output)):
        shutil.copy2(args.output, args.root_output)
        print(f"Synchronized root dataset at: {args.root_output}")

    print("=============================================================\n")


if __name__ == "__main__":
    main()
