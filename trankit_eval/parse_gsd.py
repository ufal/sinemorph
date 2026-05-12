import os
import sys
import torch
import time
from trankit import Pipeline
from trankit.utils.base_utils import trankit2conllu

def get_sentences_from_conllu(filepath):
    sentences = []
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            if line.startswith('# text = '):
                sentences.append(line[len('# text = '):].strip())
    return sentences

def main():
    data_dir = os.path.join(os.path.dirname(__file__), 'data')
    output_dir = os.path.dirname(__file__)
    
    conllu_files = [f for f in os.listdir(data_dir) if f.endswith('.conllu')]
    print(f"Found {len(conllu_files)} files: {conllu_files}")

    all_sentences = []
    combined_gold_path = os.path.join(output_dir, 'combined_gold.conllu')
    pred_path = os.path.join(output_dir, 'combined_pred.conllu')

    # Combine gold files and collect sentences
    print("Combining gold files...")
    with open(combined_gold_path, 'w', encoding='utf-8') as gold_out:
        for filename in conllu_files:
            filepath = os.path.join(data_dir, filename)
            sentences = get_sentences_from_conllu(filepath)
            all_sentences.extend(sentences)
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read()
                gold_out.write(content)
                if not content.endswith('\n'):
                    gold_out.write('\n')
    
    print(f"Total sentences to process: {len(all_sentences)}")

    # Setup Trankit (same as in sinemorph project)
    use_gpu = torch.cuda.is_available()
    print(f"Initializing Trankit pipeline for 'traditional-chinese' (GPU: {use_gpu})...")
    p = Pipeline('traditional-chinese', gpu=use_gpu)

    print("Parsing sentences with Trankit...")
    start_time = time.time()
    
    batch_size = 64
    processed = 0
    with open(pred_path, 'w', encoding='utf-8') as f:
        for i in range(0, len(all_sentences), batch_size):
            batch = all_sentences[i:i+batch_size]
            doc = p('\n'.join(batch))
            conllu_str = trankit2conllu(doc)
            if conllu_str:
                f.write(conllu_str)
            processed += len(batch)
            print(f"Processed {processed}/{len(all_sentences)} sentences...", end='\r')
    
    print(f"\nParsing complete in {time.time() - start_time:.2f} seconds.")
    print(f"Saved predictions to {pred_path}")
    print(f"Saved combined gold to {combined_gold_path}")

if __name__ == "__main__":
    main()
