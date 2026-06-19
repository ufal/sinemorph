import os
import sys
import opencc

def process_sentence(text, text_trad, lines, rev_file, simp_file, s2t, t2s):
    lines_rev = []
    lines_simp = []
    
    # Pre-identify tokens to align
    tokens = []
    token_indices = []
    for i, line in enumerate(lines):
        if isinstance(line, list) and len(line) >= 10:
            if "-" not in line[0] and "." not in line[0]:
                tokens.append(line)
                token_indices.append(i)
                
    aligned_tokens = {} # index -> (reverted_parts, simplified_parts)
    
    if text and text_trad and len(text) == len(text_trad):
        idx = 0
        for token, original_idx in zip(tokens, token_indices):
            token_form = token[1]
            token_lemma = token[2]
            
            # Try to find token_form in text_trad (traditional text)
            pos = text_trad.find(token_form, idx)
            if pos == -1:
                # Try to find in text (simplified text)
                pos = text.find(token_form, idx)
                if pos == -1:
                    # Global search in text_trad
                    pos = text_trad.find(token_form, 0)
                    if pos == -1:
                        # Global search in text
                        pos = text.find(token_form, 0)
            
            if pos == -1:
                # Fallback to OpenCC
                trad_form = s2t.convert(token_form)
                simp_form = t2s.convert(token_form)
                trad_lemma = s2t.convert(token_lemma)
                
                token_rev = list(token)
                token_rev[1] = trad_form
                token_rev[2] = trad_lemma
                
                token_simp = list(token)
                token_simp[1] = simp_form
                token_simp[2] = trad_lemma
                
                aligned_tokens[original_idx] = (token_rev, token_simp)
                continue
            
            # Found alignment!
            trad_form = text_trad[pos : pos + len(token_form)]
            simp_form = text[pos : pos + len(token_form)]
            
            if token_lemma == token_form:
                trad_lemma = trad_form
            else:
                trad_lemma = s2t.convert(token_lemma)
                
            token_rev = list(token)
            token_rev[1] = trad_form
            token_rev[2] = trad_lemma
            
            token_simp = list(token)
            token_simp[1] = simp_form
            token_simp[2] = trad_lemma
            
            aligned_tokens[original_idx] = (token_rev, token_simp)
            idx = pos + len(token_form)
    else:
        # Fallback to OpenCC
        for token, original_idx in zip(tokens, token_indices):
            token_form = token[1]
            token_lemma = token[2]
            
            trad_form = s2t.convert(token_form)
            simp_form = t2s.convert(token_form)
            trad_lemma = s2t.convert(token_lemma)
            
            token_rev = list(token)
            token_rev[1] = trad_form
            token_rev[2] = trad_lemma
            
            token_simp = list(token)
            token_simp[1] = simp_form
            token_simp[2] = trad_lemma
            
            aligned_tokens[original_idx] = (token_rev, token_simp)
            
    # Write lines
    for i, line in enumerate(lines):
        if isinstance(line, list):
            if i in aligned_tokens:
                token_rev, token_simp = aligned_tokens[i]
                rev_file.write("\t".join(token_rev) + "\n")
                simp_file.write("\t".join(token_simp) + "\n")
            else:
                # Range token
                trad_form = s2t.convert(line[1])
                simp_form = t2s.convert(line[1])
                trad_lemma = s2t.convert(line[2])
                
                line_rev = list(line)
                line_rev[1] = trad_form
                line_rev[2] = trad_lemma
                
                line_simp = list(line)
                line_simp[1] = simp_form
                line_simp[2] = trad_lemma
                
                rev_file.write("\t".join(line_rev) + "\n")
                simp_file.write("\t".join(line_simp) + "\n")
        else:
            rev_file.write(line + "\n")
            simp_file.write(line + "\n")

def revert_and_simplify(input_path, reverted_path, simplified_path, s2t, t2s):
    print(f"Processing: {input_path}")
    print(f"  -> Reverted Temp: {reverted_path}")
    print(f"  -> Simplified Temp: {simplified_path}")
    
    total_size = os.path.getsize(input_path)
    processed_bytes = 0
    last_reported_pct = -1
    
    with open(input_path, 'r', encoding='utf-8') as infile, \
         open(reverted_path, 'w', encoding='utf-8') as rev_file, \
         open(simplified_path, 'w', encoding='utf-8') as simp_file:
         
        current_text = None
        current_text_trad = None
        sentence_lines = []
        
        for line in infile:
            processed_bytes += len(line.encode('utf-8'))
            pct = int((processed_bytes / total_size) * 100)
            if pct % 5 == 0 and pct != last_reported_pct:
                print(f"Progress: {pct}%...", flush=True)
                last_reported_pct = pct
                
            line_stripped = line.strip()
            if not line_stripped:
                if sentence_lines:
                    process_sentence(current_text, current_text_trad, sentence_lines, rev_file, simp_file, s2t, t2s)
                    rev_file.write("\n")
                    simp_file.write("\n")
                current_text = None
                current_text_trad = None
                sentence_lines = []
                continue
                
            if line_stripped.startswith("#"):
                sentence_lines.append(line_stripped)
                if line_stripped.startswith("# text ="):
                    current_text = line_stripped[len("# text ="):].strip()
                elif line_stripped.startswith("# text_traditional ="):
                    current_text_trad = line_stripped[len("# text_traditional ="):].strip()
            else:
                parts = line_stripped.split("\t")
                sentence_lines.append(parts)
                
        if sentence_lines:
            process_sentence(current_text, current_text_trad, sentence_lines, rev_file, simp_file, s2t, t2s)
            
    print(f"Finished processing {input_path}!")

def main():
    s2t = opencc.OpenCC('s2t')
    t2s = opencc.OpenCC('t2s')
    
    targets = [
        # (input_path, reverted_dest, simplified_dest)
        (
            r"data/processed/intercorp/intercorp_combined.conllu",
            r"data/processed/intercorp/intercorp_combined_reverted.conllu",
            r"data/processed/intercorp/intercorp_combined_simplified.conllu"
        ),
        (
            r"data/processed/intercorp/_SYNDICATE_2017.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2017_reverted.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2017_simplified.zh-00.conllu"
        ),
        (
            r"data/processed/intercorp/_SYNDICATE_2018.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2018_reverted.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2018_simplified.zh-00.conllu"
        ),
        (
            r"data/processed/intercorp/_SYNDICATE_2019.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2019_reverted.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2019_simplified.zh-00.conllu"
        ),
        (
            r"data/processed/intercorp/_SYNDICATE_2020.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2020_reverted.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2020_simplified.zh-00.conllu"
        ),
        (
            r"data/processed/intercorp/_SYNDICATE_2021.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2021_reverted.zh-00.conllu",
            r"data/processed/intercorp/_SYNDICATE_2021_simplified.zh-00.conllu"
        ),
        (
            r"data/processed/intercorp/jen-ctyri_knihy.zh-00.conllu",
            r"data/processed/intercorp/jen-ctyri_knihy_reverted.zh-00.conllu",
            r"data/processed/intercorp/jen-ctyri_knihy_simplified.zh-00.conllu"
        ),
        (
            r"data/processed/intercorp/ju-dva_liangy_ryzoveho.zh-00.conllu",
            r"data/processed/intercorp/ju-dva_liangy_ryzoveho_reverted.zh-00.conllu",
            r"data/processed/intercorp/ju-dva_liangy_ryzoveho_simplified.zh-00.conllu"
        ),
        (
            r"data/processed/intercorp/su-manzelky_a_konkubin.zh-00.conllu",
            r"data/processed/intercorp/su-manzelky_a_konkubin_reverted.zh-00.conllu",
            r"data/processed/intercorp/su-manzelky_a_konkubin_simplified.zh-00.conllu"
        ),
        (
            r"data/processed/leipzig/leipzig_tagged_trankit.conllu",
            r"data/processed/leipzig/leipzig_tagged_trankit_reverted.conllu",
            r"data/processed/leipzig/leipzig_tagged_trankit_simplified.conllu"
        )
    ]
    
    for input_path, reverted_dest, simplified_dest in targets:
        if not os.path.exists(input_path):
            print(f"Skipping non-existent target: {input_path}")
            continue
            
        temp_rev = input_path + ".rev_tmp"
        temp_simp = input_path + ".simp_tmp"
        
        try:
            revert_and_simplify(input_path, temp_rev, temp_simp, s2t, t2s)
            
            # Now replace / move files
            if os.path.exists(reverted_dest):
                os.remove(reverted_dest)
            os.rename(temp_rev, reverted_dest)
            
            if os.path.exists(simplified_dest):
                os.remove(simplified_dest)
            os.rename(temp_simp, simplified_dest)
            print(f"Successfully updated files for {input_path}")
            
        except Exception as e:
            print(f"Error processing {input_path}: {e}")
            if os.path.exists(temp_rev): os.remove(temp_rev)
            if os.path.exists(temp_simp): os.remove(temp_simp)

if __name__ == "__main__":
    main()
