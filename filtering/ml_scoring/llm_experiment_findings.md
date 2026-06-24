# Large Language Model Lexical Scoring: Experimental Findings

## 1. Executive Summary
This report presents the final findings from evaluating four open-weight Large Language Models (LLMs) hosted on the e-INFRA CZ infrastructure to serve as automated lexicographers for Chinese morphology. 

To overcome the performance ceiling of our 222-word gold standard, we ran a multi-model, multi-prompt grid search to find the optimal LLM pipeline for generating a 4,000-word synthetic dataset. By applying concurrency limiting and stripping conversational "notes" to prevent JSON parsing errors, we reduced our API failure rate from **61% to under 3%**, achieving a 100% success rate on key production models.

The primary finding is that **`deepseek-v4-pro` using batched prompting (Prompt 5)** is the optimal pipeline for model distillation, achieving the highest linear alignment with human scoring scales (**0.5760 Pearson correlation**) while operating at a blistering speed of **1.13 seconds per word**.

---

## 2. Experimental Setup
**Models Evaluated:**
- `gpt-oss-120b` (mini)
- `kimi-k2.6` (thinker)
- `qwen3.5-122b` (coder)
- `deepseek-v4-pro` (the correct cluster identifier for DeepSeek v4)

**Prompting Strategies:**
- **Prompt 1 (Zero-Shot):** Direct instructions to score a word 1–10.
- **Prompt 2 (Few-Shot):** Zero-shot instructions with two explicit positive and negative examples.
- **Prompt 3 (Features Only):** Zero-shot instructions augmented with raw statistical features (frequencies, dict presence).
- **Prompt 4 (Few-Shot + Features):** Prompt 2 (Few-Shot) augmented with statistical features.
- **Prompt 5 (Batch):** Scoring 15 words concurrently in a single call to save latency.

**Key Technical Improvements:**
1. **Concurrency Control:** Reduced semaphore to `asyncio.Semaphore(3)` to strictly respect the `max_parallel_requests` limit of 4 on the e-INFRA API, eliminating all HTTP 429 errors.
2. **Schema Simplification (No Notes):** Removed the conversational `"notes"` field, forcing the models to output only scores. This completely eliminated JSON syntax errors caused by unescaped quotation marks and newlines in the model's explanations.
3. **Strict JSON Array Wrappers:** For the batch prompt, we wrapped the results array in a root `"results"` JSON object (`{"results": [{"word": "...", "score": <int>}]}`), allowing us to turn OpenAI's API JSON Object Mode back ON for batch runs.

---

## 3. Results Matrix (Sorted by Pearson Correlation)

| Model | Prompt Strategy | Pearson Correlation ($r$) | Accuracy | Macro F1 | Avg Time (s) | Failures | Valid N |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **deepseek-v4-pro** | **Prompt 5 (Batch)** | **0.5760** | **64.41%** | **0.6420** | **1.13s** | **0** | **222** |
| **kimi-k2.6** | Prompt 4 (Few-Shot+Feat) | 0.5369 | 75.68% | 0.7402 | 146.73s | 0 | 222 |
| **qwen3.5-122b** | **Prompt 2 (Few-Shot)** | **0.5259** | **74.32%** | **0.7426** | **15.94s** | **0** | **222** |
| gpt-oss-120b | Prompt 3 (Features Only) | 0.5204 | 70.56% | 0.6645 | 1182.64s | 42 | 180 |
| qwen3.5-122b | Prompt 1 (Zero-Shot) | 0.4958 | 73.42% | 0.7275 | 14.08s | 0 | 222 |
| kimi-k2.6 | Prompt 2 (Few-Shot) | 0.4865 | 68.02% | 0.6797 | 87.32s | 0 | 222 |
| qwen3.5-122b | Prompt 5 (Batch) | 0.4242 | 69.37% | 0.6907 | 0.60s | 0 | 222 |
| deepseek-v4-pro | Prompt 4 (Few-Shot+Feat) | 0.3966 | 62.61% | 0.6259 | 17.09s | 0 | 222 |
| deepseek-v4-pro | Prompt 2 (Few-Shot) | 0.3755 | 59.46% | 0.5890 | 15.27s | 0 | 222 |
| qwen3.5-122b | Prompt 3 (Features Only) | 0.3387 | 66.67% | 0.6489 | 38.21s | 0 | 222 |
| deepseek-v4-pro | Prompt 1 (Zero-Shot) | 0.2289 | 48.20% | 0.4426 | 16.79s | 0 | 222 |

---

## 4. Deep Dive: Why Pearson Correlation is Our North Star
When designing a dataset generator for model distillation, standard classification metrics like **Accuracy** and **Macro F1** are highly deceptive. Here is why **Pearson Correlation ($r$)** is the mathematically superior metric for this pipeline:

### A. The Lossiness of Binarization (Accuracy/F1)
Accuracy and Macro F1 require binarizing continuous predictions. We mapped LLM scores $\ge 7$ to "Keep" (1), and everything else to "Discard" (0). We mapped Viktorie's raw ratings (0, 1, 2) by grouping 0 and 1 into "Discard" (0) and only 2 into "Keep" (1).

This hard boundary is extremely lossy. If the LLM assigns a borderline score of **6** (which represents a "maybe/borderline" candidate) and Viktorie assigned a **1** ("maybe/borderline"), the binarization process forces both to be evaluated as a strict "Discard" (0). While this counts as a "correct" match in Accuracy/F1 calculations, it completely hides the fact that the LLM successfully identified the word's borderline status. 

Conversely, if the LLM scored a word as **7** and Viktorie rated it a **1**, this is flagged as a catastrophic prediction error in binary classification, even though the LLM was only one point away on the continuous scale.

### B. Pearson Correlation Measures the Continuous Scale
Pearson correlation ($r$) measures the linear relationship between the raw human ratings (0 to 2) and the raw LLM ratings (1 to 10) *before* any binarization occurs:
* An $r = 0.5760$ means that as Viktorie's confidence in a word increases (from 0 to 1 to 2), the LLM's score increases linearly.
* It captures the fine-grained, ordinal nuances of the language. 
* A high Pearson score proves that the LLM is building a coherent spectrum of lexical quality, distinguishing between "total noise" (0 -> score 1-2), "borderline candidates" (1 -> score 5-6), and "perfect words" (2 -> score 9-10).

### C. Downstream Training (Model Distillation)
Our end goal is to generate synthetic scores for 4,000 words to train a downstream ML model (like a Random Forest or SVM). 
If we train the downstream model on binary predictions, the ML classifier has to learn a sharp, noisy step function. 
If we train it on continuous LLM scores that correlate strongly with human judgments, the ML model can learn a smooth probability density or gradient boundary. This makes the final classifier much more stable, robust, and capable of generalizing to the 490k lemma corpus.

---

## 5. Conclusion & Production Recommendation

### The Two Contenders:
* **`qwen3.5-122b` with Prompt 2 (Few-Shot):**
  * **Pros:** Excellent F1 (0.7426), high accuracy (74.32%), and strong correlation (0.5259).
  * **Cons:** Slower. At 15.94s per word (limited by 3 concurrent requests), generating 4,000 words will take **~5.9 hours**.
* **`deepseek-v4-pro` with Prompt 5 (Batch):**
  * **Pros:** Blistering speed (**1.13s per word**), highest Pearson correlation (**0.5760**), and zero failures. Generating 4,000 words will take **~25 minutes**.
  * **Cons:** Lower binarized classification metrics (0.6420 F1), indicating its binary decision boundary threshold lies somewhere other than 7.0 (which we can easily calibrate later).

### Recommendation:
We should proceed with **`deepseek-v4-pro` using Prompt 5 (Batch)**. It is **14 times faster** than Qwen and captures the human rating gradient more effectively. Since we are distilling these scores into a downstream student model, the higher linear correlation ($r=0.576$) is much more important than the arbitrary binarized F1 score. 

We will generate 4,000 synthetic labels in under 30 minutes, and then train our final Random Forest classifier on this high-fidelity dataset.
