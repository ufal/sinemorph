import os
import time
import torch
import opencc
from trankit import Pipeline
from trankit.utils.base_utils import trankit2conllu
import conll18_ud_eval

def get_sentences(filepaths):
    sentences = []
    for filepath in filepaths:
        with open(filepath, 'r', encoding='utf-8') as f:
            for line in f:
                if line.startswith('# text = '):
                    sentences.append(line[len('# text = '):].strip())
    return sentences

def combine_gold_files(filepaths, out_path):
    with open(out_path, 'w', encoding='utf-8') as gold_out:
        for filepath in filepaths:
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read()
                gold_out.write(content)
                if not content.endswith('\n'):
                    gold_out.write('\n')

def run_trankit_eval(pipeline, sentences, gold_path, pred_path):
    print(f"Parsing {len(sentences)} sentences...")
    start_time = time.time()
    
    batch_size = 64
    processed = 0
    with open(pred_path, 'w', encoding='utf-8') as f:
        for i in range(0, len(sentences), batch_size):
            batch = sentences[i:i+batch_size]
            doc = pipeline('\n'.join(batch))
            conllu_str = trankit2conllu(doc)
            if conllu_str:
                f.write(conllu_str)
            processed += len(batch)
            print(f"Processed {processed}/{len(sentences)}...", end='\r')
            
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
    
    trad_files = [os.path.join(data_dir, f) for f in os.listdir(data_dir) if f.startswith('zh_gsd-ud')]
    simp_files = [os.path.join(data_dir, f) for f in os.listdir(data_dir) if f.startswith('zh_gsdsimp-ud')]
    
    trad_gold = os.path.join(output_dir, 'gold_trad.conllu')
    simp_gold = os.path.join(output_dir, 'gold_simp.conllu')
    
    print("Preparing gold files...")
    combine_gold_files(trad_files, trad_gold)
    combine_gold_files(simp_files, simp_gold)
    
    trad_sentences = get_sentences(trad_files)
    simp_sentences = get_sentences(simp_files) # We will actually use OpenCC conversion instead of these per user request
    
    s2t = opencc.OpenCC('s2t')
    t2s = opencc.OpenCC('t2s')
    
    use_gpu = torch.cuda.is_available()
    
    results = {}
    
    # Phase 1: Traditional Model on Traditional Text
    print("\n--- Phase 1: Traditional Model on Traditional Text ---")
    p_trad = Pipeline('traditional-chinese', gpu=use_gpu)
    pred_path_1 = os.path.join(output_dir, 'pred_phase1.conllu')
    results['Phase 1'] = run_trankit_eval(p_trad, trad_sentences, trad_gold, pred_path_1)
    
    # Phase 2: Traditional Model on Simplified Text (via OpenCC)
    print("\n--- Phase 2: Traditional Model on Simplified Text (OpenCC t2s) ---")
    converted_simp_sentences = [t2s.convert(s) for s in trad_sentences]
    pred_path_2 = os.path.join(output_dir, 'pred_phase2.conllu')
    results['Phase 2'] = run_trankit_eval(p_trad, converted_simp_sentences, simp_gold, pred_path_2)
    
    # Unload traditional model to free GPU memory
    del p_trad
    torch.cuda.empty_cache()
    
    # Phase 3: Simplified Model on Simplified Text
    print("\n--- Phase 3: Simplified Model on Simplified Text ---")
    p_simp = Pipeline('chinese', gpu=use_gpu)
    pred_path_3 = os.path.join(output_dir, 'pred_phase3.conllu')
    # Use converted simplified sentences just like phase 2? Or the simp_sentences from the file?
    # Usually you'd use the native simp_sentences for the baseline to be exact. Let's use native.
    results['Phase 3'] = run_trankit_eval(p_simp, simp_sentences, simp_gold, pred_path_3)
    
    # Phase 4: Simplified Model on Traditional Text (via OpenCC)
    print("\n--- Phase 4: Simplified Model on Traditional Text (OpenCC s2t) ---")
    converted_trad_sentences = [s2t.convert(s) for s in simp_sentences]
    pred_path_4 = os.path.join(output_dir, 'pred_phase4.conllu')
    results['Phase 4'] = run_trankit_eval(p_simp, converted_trad_sentences, trad_gold, pred_path_4)
    
    print("\n================ SUMMARY ================")
    print("Test | LAS | MLAS | BLEX")
    for phase, (las, mlas, blex) in results.items():
        print(f"{phase} | {las:.2f} | {mlas:.2f} | {blex:.2f}")

if __name__ == "__main__":
    main()
