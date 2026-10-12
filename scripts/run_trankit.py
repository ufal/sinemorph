"""
Executes the Trankit pipeline (with GPU support) to perform POS tagging on text corpora.
"""

import argparse
import os
import sys
import time
import torch

try:
    from trankit import Pipeline
    from trankit.utils.base_utils import trankit2conllu
except ImportError:
    print("Error: Trankit is not installed. Please run 'pip install trankit'")
    exit(1)

def flush_batch(pipeline, batch, outfile, log_fh, processed, total, start_time):
    if not batch:
        return processed

    conllu_chunks = []
    for sent in batch:
        try:
            # Process each individual line as an independent sentence
            doc = pipeline(sent, is_sent=True)
            conllu_str = trankit2conllu(doc)
            if conllu_str:
                conllu_chunks.append(conllu_str.strip() + '\n\n')
        except Exception as e:
            if log_fh:
                log_fh.write(f"Warning: Failed to parse sentence '{sent[:30]}...': {e}\n")

    if conllu_chunks:
        outfile.write(''.join(conllu_chunks))
        outfile.flush()

    processed += len(batch)

    elapsed = time.time() - start_time
    rate = processed / elapsed if elapsed > 0 else 0
    remaining = (total - processed) / rate if rate > 0 else 0
    pct = (processed / total) * 100
    msg = (f"[{pct:.1f}%] {processed}/{total} sentences | "
           f"{rate:.1f} sent/s | ETA: {int(remaining // 60)}m {int(remaining % 60)}s")

    log_fh.write(msg + "\n")
    log_fh.flush()
    print(msg, flush=True)
    return processed

def main():
    parser = argparse.ArgumentParser(description="Run Trankit POS and Dep parsing")
    parser.add_argument("--input", required=True, help="Input filtered sentences file")
    parser.add_argument("--output", required=True, help="Output conllu file")
    parser.add_argument("--batch_size", type=int, default=64, help="Number of sentences per batch")
    parser.add_argument("--log", default=None, help="Optional log file for progress (tail -f this file)")
    parser.add_argument("--gpu", action="store_true", help="Enable GPU support")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"Error: Input file {args.input} not found.")
        return

    # Determine if we should use GPU
    use_gpu = args.gpu or torch.cuda.is_available()
    if use_gpu:
        print("GPU detected/requested. Using CUDA for tagging.", flush=True)
    else:
        print("Running on CPU. This will be slow for large datasets.", flush=True)

    # Count total sentences for progress reporting
    print("Counting sentences...", flush=True)
    with open(args.input, "r", encoding="utf-8") as f:
        total = sum(1 for line in f if line.strip())
    print(f"Total sentences to process: {total}", flush=True)

    log_path = args.log or args.output.replace(".conllu", ".progress.log")
    print(f"Progress will be written to: {log_path}", flush=True)
    print(f"  -> Run: tail -f {log_path}   to follow progress in another terminal", flush=True)

    with open(log_path, "w", encoding="utf-8") as log_fh:
        log_fh.write(f"Started at {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        log_fh.write(f"Total sentences: {total}\n")
        log_fh.write(f"Using GPU: {use_gpu}\n\n")
        log_fh.flush()

        print("Initializing Trankit pipeline for 'traditional-chinese'...", flush=True)
        log_fh.write("Initializing Trankit pipeline for 'traditional-chinese'...\n")
        log_fh.flush()
        
        try:
            # We use cache_dir=None to use default.
            p = Pipeline('traditional-chinese', gpu=use_gpu)
        except Exception as e:
            msg = f"Error during pipeline initialization: {e}"
            print(msg, flush=True)
            log_fh.write(msg + "\n")
            log_fh.flush()
            raise
            
        print("Pipeline ready. Starting tagging...", flush=True)
        log_fh.write("Pipeline ready. Starting tagging...\n")
        log_fh.flush()

        batch = []
        processed = 0
        start_time = time.time()

        with open(args.input, "r", encoding="utf-8") as infile, \
             open(args.output, "w", encoding="utf-8") as outfile:

            for line in infile:
                line = line.strip()
                if not line:
                    continue
                batch.append(line)

                if len(batch) >= args.batch_size:
                    processed = flush_batch(p, batch, outfile, log_fh, processed, total, start_time)
                    batch = []

            # Flush remaining
            if batch:
                processed = flush_batch(p, batch, outfile, log_fh, processed, total, start_time)

        total_elapsed = time.time() - start_time
        done_msg = f"\nDone! Processed {processed} sentences in {int(total_elapsed // 60)}m {int(total_elapsed % 60)}s"
        log_fh.write(done_msg + "\n")
        print(done_msg, flush=True)

    print(f"Output saved to {args.output}", flush=True)

if __name__ == "__main__":
    main()
