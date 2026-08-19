"""
Extract Sentence Context for Sinemorph Pinyin Extraction (Phase 5 LLM Context)
-------------------------------------------------------------------------------
Extracts authentic example sentences matching specific (headword, UPOS) pairs
from Intercorp CoNLL-U corpus files.
"""

import re
import os
import glob
from typing import Optional, Pattern

def create_token_matcher(headword: str, upos: str) -> Pattern:
    """
    Creates a compiled regex pattern to match a CoNLL-U token line 
    where column 2 (FORM) matches the headword and column 4 matches UPOS.
    """
    pattern_str = rf"^\d+\t{re.escape(headword)}\t[^\t]+\t{re.escape(upos)}(\t|$)"
    return re.compile(pattern_str)

def find_matches_in_conllu(conllu_filepath: str, headword: str, upos: str, max_results: int = 3) -> list[str]:
    """
    Searches a single CoNLL-U file for sentences containing a specific (headword, UPOS) token.
    """
    matcher = create_token_matcher(headword, upos)
    matching_sentences = []
    current_sentence_text = ""
    current_tokens = []
    found_match = False
    
    with open(conllu_filepath, 'r', encoding='utf-8') as f:
        for line in f:
            line_str = line.strip()
            if line_str.startswith("# text = "):
                current_sentence_text = line_str[9:].strip()
            elif line_str and not line_str.startswith("#"):
                parts = line_str.split("\t")
                if len(parts) >= 2:
                    current_tokens.append(parts[1])
                if matcher.search(line_str):
                    found_match = True
            elif not line_str:
                if found_match:
                    final_text = current_sentence_text if current_sentence_text else "".join(current_tokens)
                    if final_text:
                        matching_sentences.append(final_text)
                    if len(matching_sentences) >= max_results:
                        break
                # Reset for next sentence
                current_sentence_text = ""
                current_tokens = []
                found_match = False

        if found_match:
            final_text = current_sentence_text if current_sentence_text else "".join(current_tokens)
            if final_text:
                matching_sentences.append(final_text)

    return matching_sentences


def batch_extract_sentences_from_conllu_files(
    conllu_files: list[str], 
    targets: dict[tuple[str, str], int] = None, 
    max_per_target: int = 2
) -> dict[tuple[str, str], list[str]]:
    """
    Single-pass batch scanner over multiple CoNLL-U files for target (headword, UPOS) pairs.
    Uses sentence-level pre-filtering for maximum performance.
    
    Args:
        conllu_files: List of file paths to .conllu files.
        targets: Dictionary mapping (headword, UPOS) -> required sentence count.
        max_per_target: Default max sentences per target (default 2).
        
    Returns:
        Dictionary mapping (headword, UPOS) -> list of context sentence strings.
    """
    results = {target: [] for target in targets}
    remaining_targets = set(targets.keys())
    
    # Pre-index targets by headword and first char for instant filtering
    target_by_headword = {}
    by_first_char = {}
    for hw, upos in remaining_targets:
        if hw not in target_by_headword:
            target_by_headword[hw] = []
            fc = hw[0]
            if fc not in by_first_char:
                by_first_char[fc] = []
            by_first_char[fc].append(hw)
        target_by_headword[hw].append((hw, upos))

    for conllu_path in conllu_files:
        if not remaining_targets:
            break
            
        print(f"Scanning corpus file: {os.path.basename(conllu_path)} (Remaining targets: {len(remaining_targets)})", flush=True)
        
        current_sentence_text = ""
        current_block_lines = []
        
        with open(conllu_path, 'r', encoding='utf-8') as f:
            for line in f:
                line_str = line.strip()
                
                if line_str.startswith("# text = "):
                    current_sentence_text = line_str[9:].strip()
                elif line_str and not line_str.startswith("#"):
                    current_block_lines.append(line_str)
                elif not line_str:
                    if current_block_lines:
                        # Construct sentence text if header wasn't present
                        final_text = current_sentence_text
                        if not final_text:
                            tokens = [l.split('\t')[1] for l in current_block_lines if len(l.split('\t')) >= 2]
                            final_text = "".join(tokens)
                        
                        if final_text:
                            # Pre-filter candidate headwords instantly using first char set intersection
                            text_chars = set(final_text)
                            candidate_hws = []
                            for fc in text_chars:
                                if fc in by_first_char:
                                    for hw in by_first_char[fc]:
                                        if hw in final_text:
                                            candidate_hws.append(hw)
                            
                            if candidate_hws:
                                # Detailed POS check for candidate tokens
                                candidate_pairs = set()
                                for hw in candidate_hws:
                                    if hw in target_by_headword:
                                        for pair in target_by_headword[hw]:
                                            if pair in remaining_targets:
                                                candidate_pairs.add(pair)
                                
                                if candidate_pairs:
                                    sentence_matched_pairs = set()
                                    for tok_line in current_block_lines:
                                        parts = tok_line.split('\t')
                                        if len(parts) >= 4:
                                            pair = (parts[1], parts[3])
                                            if pair in candidate_pairs:
                                                sentence_matched_pairs.add(pair)
                                    
                                    for pair in sentence_matched_pairs:
                                        results[pair].append(final_text)
                                        if len(results[pair]) >= max_per_target:
                                            remaining_targets.remove(pair)
                                            hw, _ = pair
                                            target_by_headword[hw].remove(pair)
                                            if not target_by_headword[hw]:
                                                del target_by_headword[hw]
                                                fc = hw[0]
                                                if fc in by_first_char and hw in by_first_char[fc]:
                                                    by_first_char[fc].remove(hw)

                    # Reset block state
                    current_sentence_text = ""
                    current_block_lines = []

    return results
    
if __name__ == "__main__":
    # Quick test of the regex matcher function
    test_headword = "你"
    test_upos = "PRON"
    matcher = create_token_matcher(test_headword, test_upos)
    
    sample_line_match = "1\t你\t你\tPRON\tPRP\tPerson=2\t5\tnsubj\t_\t_"
    sample_line_no_match = "1\t你\t你\tNOUN\tNN\t_\t_\t_\t_\t_"
    
    print(f"Testing matcher for ('{test_headword}', '{test_upos}'):")
    print(f"  Line 1 match result: {bool(matcher.search(sample_line_match))}")
    print(f"  Line 2 match result: {bool(matcher.search(sample_line_no_match))}")


        