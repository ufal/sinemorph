# Phase 1: Corpus Processing (Intercorp & Leipzig)

This phase represents the heaviest computational workload. It handles gigabytes of raw text, runs deep learning POS tagging, and maps everything back into a dual-script dependency format.

### 1. Handling Large Corpora: Chunking & XML Streaming
Parsing millions of sentences through Deep Learning NLP pipelines (like Trankit's XLM-R backbone) is notoriously slow and memory-intensive. A single continuous parse of a 500,000-sentence corpus could take weeks on a single GPU and is prone to Out-of-Memory (OOM) crashes.
*   **`split_subtitles.py`**: Intercorp datasets arrive in massive singular XML files. This script safely partitions the XML into ~500,000 sentence chunks. Critically, it splits **strictly at `<text>` tag boundaries** (which usually represent individual movies or documents). This guarantees that document-level metadata (like authors, genres, or release years) is never severed from its constituent sentences.
*   **XML Iterparse:** Across all our parsing scripts, we avoid loading entire XML trees into memory. We use `xml.etree.ElementTree.iterparse` combined with proactive `elem.clear()` calls to keep the memory footprint essentially flat.

### 2. Dependency Management & HPC Execution
Because processing is parallelized across Slurm GPU clusters, the environment must be completely hermetic.
*   **`run_trankit_array.sh`**: The master Slurm job array script. It maps each chunked XML file to a separate GPU task dynamically. It configures the CUDA environment, restricts threads, and enables HuggingFace offline modes to prevent network bottlenecks when booting 8+ simultaneous jobs.
*   **`patch_cluster_trankit.py`**: Trankit natively hardcodes legacy HuggingFace S3 bucket URLs (which are now defunct/redirected). When initializing the pipeline on a fresh HPC virtual environment, this script hot-patches Trankit's internal `file_utils.py` to point to the modern HuggingFace hub endpoints.

### 3. The Core Parsing Logic (`run_trankit_intercorp.py`)
This is the workhorse of the pipeline. It reads the raw XML chunks and outputs Universal Dependencies (CoNLL-U).
1.  **Space De-tokenization (`clean_spaces()`):** Chinese corpora often suffer from artificial space tokenization. We scrub these out to prevent Trankit from treating them as literal words, but we explicitly *preserve* spaces between ASCII alphanumeric characters to maintain structural integrity.
2.  **On-the-Fly OpenCC Conversion:** As justified in the `trankit_eval` benchmarks, Trankit's `traditional-chinese` parser is vastly superior. Thus, the script intercepts the Simplified Chinese text, uses OpenCC (`s2t`) to convert it to Traditional, and feeds the Traditional text to the parser.
3.  **Metadata Injection:** The script manually rebuilds the CoNLL-U blocks, injecting `# text_traditional =`, `# text =` (the original Simplified string), and all `<text>`-level XML attributes directly into the CoNLL-U comments. *(Note: `run_trankit.py` is the generic equivalent for non-XML text line files, such as Leipzig).*

### 4. Dual-Format Script Mapping (`revert_and_simplify_all.py`)
While parsing must happen in Traditional Chinese, the ultimate end-users often require Simplified Chinese (or both). 
*   **The Implementation:** `revert_and_simplify_all.py` sweeps through the generated Traditional CoNLL-U files. It maps the Trankit-generated tokens *character-by-character* back to the original Simplified text (stored in the `# text = ` comment). 
*   **The Difference Between `_simplified` and `_reverted`:** The script outputs two distinct parallel formats, guaranteeing identical token boundaries, dependency trees (HEAD/DEPREL), and POS tags across both. **Note:** In both formats, the `LEMMA` column is universally anchored to **Traditional** characters to serve as a stable cross-dictionary root. The formats differ entirely in how they handle the `FORM` (surface text) column:
    *   **`_simplified.conllu`**: The `FORM` column is strictly forced into **Simplified** characters using OpenCC (`t2s`). Even if the raw source text contained hardcoded Traditional characters, they are mathematically simplified here. This strict normalization is essential to cleanly map token frequencies against Simplified dictionary keys.
    *   **`_reverted.conllu`**: The `FORM` column is mapped directly back to the exact original text string from the corpus (regardless of whether it was Simplified, Traditional, or mixed). This ensures that string concatenation perfectly "reverts" and reconstructs the raw source sentence without any OpenCC conversion artifacts altering the author's original writing.

### 5. Re-unifying and Mining the Corpora
Once parsing and formatting are complete, the fragmented data must be re-unified and mined for statistical features.
*   **`combine_conllu.py` & `combine_chunks.py`**: Safely concatenates the chunked outputs back into unified `.conllu` files. It employs streaming I/O (64KB blocks) to merge gigabyte-scale datasets in seconds.
*   **`extract_pos_frequencies.py`**: Sweeps the massive unified CoNLL-U files line-by-line to tabulate the exact frequency of every `(word, POS)` pair encountered by Trankit. This POS-frequency mapping is the numerical backbone required for downstream morphological filtering.
*   **`extract_treebank_pos.py` & `extract_morphemes.py`**: Extract baseline grammatical rules from standard reference treebanks (like CTB and GSD) to act as a "truth set" against noisy parser outputs.
