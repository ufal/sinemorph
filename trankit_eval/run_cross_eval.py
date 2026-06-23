import os
import time
import torch
import opencc
from trankit import Pipeline
from trankit.utils.base_utils import trankit2conllu
import conll18_ud_eval

def get_sentences_from_conllu(filepath):
    sentences = []
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            if line.startswith('# text = '):
                sentences.append(line[len('# text = '):].strip())
    return sentences

def align_conllu_to_gold(conllu_str, original_text, lemma_converter=None):
    """
    Forces the FORM column in the predicted CoNLL-U to exactly match the original text characters.
    This prevents conll18_ud_eval from crashing due to OpenCC punctuation/variant mismatches.
    """
    lines = conllu_str.strip().split('\n')
    char_idx = 0
    out_lines = []
    for line in lines:
        if line.startswith('#'):
            if line.startswith('# text = '):
                out_lines.append(f'# text = {original_text}')
            else:
                out_lines.append(line)
        elif '\t' in line:
            parts = line.split('\t')
            if '-' in parts[0] or '.' in parts[0]:
                out_lines.append(line)
                continue
            
            form = parts[1]
            lemma = parts[2]
            
            # Align form characters (ignoring spaces)
            non_space_form = form.replace(' ', '')
            form_len = len(non_space_form)
            aligned_form = ""
            for _ in range(form_len):
                while char_idx < len(original_text) and original_text[char_idx].isspace():
                    char_idx += 1
                if char_idx < len(original_text):
                    aligned_form += original_text[char_idx]
                    char_idx += 1
                else:
                    aligned_form += non_space_form[len(aligned_form)] # fallback
            
            # If the original form had spaces, we just use the non-spaced aligned_form
            # because conll18_ud_eval ignores spaces when evaluating characters anyway.
            parts[1] = aligned_form
            
            if lemma == form:
                parts[2] = aligned_form
            elif lemma_converter:
                parts[2] = lemma_converter.convert(lemma)
                
            out_lines.append('\t'.join(parts))
        else:
            out_lines.append(line)
    return '\n'.join(out_lines) + '\n\n'

def run_eval_phase(pipeline, sentences, original_gold_sentences, gold_path, pred_path, input_converter=None, lemma_converter=None):
    print(f"Parsing {len(sentences)} sentences...")
    start_time = time.time()
    
    with open(pred_path, 'w', encoding='utf-8') as f:
        for i, (orig_sent, target_gold_text) in enumerate(zip(sentences, original_gold_sentences)):
            # Convert input if needed (e.g., simp -> trad before feeding to trad model)
            model_input_text = input_converter.convert(orig_sent) if input_converter else orig_sent
            
            doc = pipeline(model_input_text, is_sent=True)
            conllu_str = trankit2conllu(doc)
            
            # Align output back to the target gold text
            aligned_conllu = align_conllu_to_gold(conllu_str, target_gold_text, lemma_converter)
            f.write(aligned_conllu)
            
            if (i+1) % 100 == 0:
                print(f"Processed {i+1}/{len(sentences)}...", end='\r')
                
    print(f"\nParsing complete in {time.time() - start_time:.2f} seconds.")
    
    # Evaluate
    print("Evaluating...")
    gold_ud = conll18_ud_eval.load_conllu_file(gold_path)
    system_ud = conll18_ud_eval.load_conllu_file(pred_path)
    evaluation = conll18_ud_eval.evaluate(gold_ud, system_ud)
    
    las = 100 * evaluation["LAS"].f1
    mlas = 100 * evaluation["MLAS"].f1
    blex = 100 * evaluation["BLEX"].f1
    
    print(f"Results: LAS: {las:.2f} | MLAS: {mlas:.2f} | BLEX: {blex:.2f}")
    return las, mlas, blex

def main():
    data_dir = os.path.join(os.path.dirname(__file__), 'data')
    output_dir = os.path.dirname(__file__)
    
    trad_gold = os.path.join(data_dir, 'zh_gsd-ud-test.conllu')
    simp_gold = os.path.join(data_dir, 'zh_gsdsimp-ud-test.conllu')
    
    trad_sentences = get_sentences_from_conllu(trad_gold)
    simp_sentences = get_sentences_from_conllu(simp_gold)
    
    s2t = opencc.OpenCC('s2t')
    t2s = opencc.OpenCC('t2s')
    
    use_gpu = torch.cuda.is_available()
    results = {}
    
    print("\nLoading Traditional Pipeline...")
    p_trad = Pipeline('traditional-chinese', gpu=use_gpu)
    
    print("\n--- Phase 1: Traditional Model on Traditional Text ---")
    results['Phase 1'] = run_eval_phase(p_trad, trad_sentences, trad_sentences, trad_gold, os.path.join(output_dir, 'test_p1.conllu'))
    
    print("\n--- Phase 2: Traditional Model on Simplified Text (using run_trankit_intercorp.py pipeline) ---")
    # Pipeline: Take Simp text -> s2t -> Trad Model -> Map back to Simp characters
    results['Phase 2'] = run_eval_phase(p_trad, simp_sentences, simp_sentences, simp_gold, os.path.join(output_dir, 'test_p2.conllu'), input_converter=s2t, lemma_converter=t2s)
    
    del p_trad
    torch.cuda.empty_cache()
    
    print("\nLoading Simplified Pipeline...")
    p_simp = Pipeline('chinese', gpu=use_gpu)
    
    print("\n--- Phase 3: Simplified Model on Simplified Text ---")
    results['Phase 3'] = run_eval_phase(p_simp, simp_sentences, simp_sentences, simp_gold, os.path.join(output_dir, 'test_p3.conllu'))
    
    print("\n--- Phase 4: Simplified Model on Traditional Text (Reverse Pipeline) ---")
    # Pipeline: Take Trad text -> t2s -> Simp Model -> Map back to Trad characters
    results['Phase 4'] = run_eval_phase(p_simp, trad_sentences, trad_sentences, trad_gold, os.path.join(output_dir, 'test_p4.conllu'), input_converter=t2s, lemma_converter=s2t)
    
    print("\n================ EVALUATION SUMMARY ================")
    print(f"{'Test Phase':<60} | {'LAS':<5} | {'MLAS':<5} | {'BLEX':<5}")
    print("-" * 85)
    phases = [
        ("Phase 1: Baseline Trad (Trad Model on Trad Text)", 'Phase 1'),
        ("Phase 2: The Intercorp Pipeline (Trad Model on Simp Text)", 'Phase 2'),
        ("Phase 3: Baseline Simp (Simp Model on Simp Text)", 'Phase 3'),
        ("Phase 4: Reverse Pipeline (Simp Model on Trad Text)", 'Phase 4')
    ]
    for desc, key in phases:
        las, mlas, blex = results[key]
        print(f"{desc:<60} | {las:>5.2f} | {mlas:>5.2f} | {blex:>5.2f}")

if __name__ == "__main__":
    main()
