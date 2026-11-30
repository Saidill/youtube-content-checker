# Offline evaluation

Produced by [`backend/scripts/evaluate.py`](../../backend/scripts/evaluate.py); raw numbers in
[`results.json`](results.json).

The script rebuilds the notebooks' split (70/15/15, stratified, `random_state=42`) and scores the
**test set (n = 6,007; 2,446 inappropriate)** through `app.ml.predictor.predict_proba` — the same
function the API serves. Hardware for latency: Apple Silicon laptop, CPU only.

## Results (threshold 0.5)

| Model | Accuracy | Macro F1 | Macro Precision | Macro Recall | Recall (inappropriate) | ROC-AUC | Latency p50 / p95 |
|---|---|---|---|---|---|---|---|
| biLSTM | **0.8856** | **0.8821** | **0.8806** | **0.8839** | 0.8745 | 0.9373 | 11.0 / 17.1 ms |
| CNN-biLSTM | 0.8783 | 0.8749 | 0.8727 | 0.8778 | 0.8753 | 0.9378 | **6.1 / 8.9 ms** |
| biLSTM-Attention | 0.8756 | 0.8728 | 0.8699 | 0.8783 | **0.8925** | 0.9393 | 17.5 / 19.5 ms |
| CNN-biLSTM-Attention *(default)* | 0.8795 | 0.8761 | 0.8738 | 0.8793 | 0.8786 | 0.9409 | 6.2 / 8.1 ms |
| Ensemble (mean of 4) | 0.8845 | 0.8813 | 0.8789 | 0.8845 | 0.8847 | **0.9447** | ≈ sum of the four |

## Findings

1. **No training–serving skew.** All four models reproduce the notebook test metrics to four
   decimal places through the serving code path (including the NumPy re-implementation of
   head+tail truncation). This is the check to re-run after any preprocessing change.
2. **The architectures are within ~1 accuracy point of each other.** The extra CNN/attention
   components do not buy accuracy on this dataset; their gains are in ROC-AUC (ranking quality)
   and, for CNN variants, ~2× lower latency because pooling halves the sequence the LSTM sees.
3. **Why CNN-biLSTM-Attention is the default:** best single-model ROC-AUC and the lowest latency (tied with
   CNN-biLSTM), at −0.6 pt accuracy versus the biLSTM baseline.
4. **The ensemble has the best ROC-AUC (0.9447)** but does not beat the best single model on
   accuracy/F1 at threshold 0.5, and costs 4× the inference. Not worth it for this UI; a
   reasonable option for an offline batch-moderation job.
5. **Threshold tuning does not help.** The F1-optimal threshold chosen on the *validation* set
   lies between 0.43 and 0.50 for every model, and applying it to test changes macro F1 by
   −0.003 to 0.000 — never an improvement. The default 0.5 is kept.

## Reproduce

```bash
cd backend
pip install -r requirements-eval.txt
python -m scripts.evaluate --data /path/to/output_final_dataset.xlsx   # ~2 min on CPU
```
