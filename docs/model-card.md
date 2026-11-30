# Model card — YouTube child-safety classifier

## Overview

| | |
|---|---|
| Task | Binary text classification: is a YouTube video **appropriate (0)** or **inappropriate (1)** for children? |
| Input | Concatenated text of one video: title, tags, top-20 comments, description, transcript |
| Output | `P(inappropriate)`; label = `P > 0.5` |
| Architectures | biLSTM, CNN-biLSTM, biLSTM-Attention, CNN-biLSTM-Attention (default) |
| Framework | TensorFlow / Keras 2.19, served with FastAPI |
| Size | ~47 MB per model (embedding 30,000 × 128 dominates) |

## Intended use

- A **screening aid** for parents/guardians and researchers: flag videos that deserve a human look.
- Not intended for automated takedowns, account sanctions, or as the sole basis of any decision
  about a creator.

## Training data

- 40,044 labelled YouTube videos (23,739 appropriate / 16,305 inappropriate, ratio 1.46 : 1),
  mostly Indonesian and English text.
- Split 70 / 15 / 15 (train / val / test), stratified, `random_state=42`.
- Class weights `{0: 0.84, 1: 1.23}` to compensate the imbalance.

## Preprocessing

1. Lower-case, URLs → `url`, non-alphanumerics → space, collapse whitespace.
2. Keras `Tokenizer(num_words=30000, oov_token="<OOV>")`, fit on train only.
3. **Head + tail truncation** to 512 tokens (first 256 + last 256). 59 % of videos exceed 512
   tokens (median 792); keeping both ends retains the title/tags/comments at the start and the
   end of the transcript, instead of cutting the transcript off entirely.

The serving code (`backend/app/ml/preprocessing.py`) is verified to be identical to the
notebooks: the evaluation script reproduces the notebook test metrics exactly.

## Architecture (shared parts)

```
Embedding(30000, 128) → SpatialDropout1D(0.2)
  → [Conv1D(128, kernel 5, ReLU) → MaxPool1D(2)]        CNN variants only
  → Bidirectional(LSTM(64, dropout 0.3))
  → [additive self-attention pooling over timesteps]    attention variants only
  → Dropout(0.3) → Dense(1, sigmoid)
```

Binary cross-entropy, Adam (lr 1e-4), batch 128, up to 20 epochs, early stopping on validation
loss (patience 5, best weights restored).

## Evaluation (test set, n = 6,007)

| Model | Accuracy | Macro F1 | ROC-AUC | Recall (inappropriate) |
|---|---|---|---|---|
| biLSTM | 0.8856 | 0.8821 | 0.9373 | 0.8745 |
| CNN-biLSTM | 0.8783 | 0.8749 | 0.9378 | 0.8753 |
| biLSTM-Attention | 0.8756 | 0.8728 | 0.9393 | 0.8925 |
| CNN-biLSTM-Attention | 0.8795 | 0.8761 | 0.9409 | 0.8786 |

Full table, latency and analysis: [evaluation/README.md](evaluation/README.md).

## Limitations and known failure modes

- **Roughly 1 in 8 test videos is misclassified.** For the default model there are 427 false
  positives and 297 false negatives out of 6,007.
- **Missing signals.** The model sees text only — no video frames or audio. Videos whose
  problematic content is purely visual, or whose transcript is unavailable, are judged on
  title/description/comments alone.
- **Observed false positive.** In manual testing, a well-known 1987 pop music video was scored
  0.74–0.90 *inappropriate* by all four models, while the LLM judged it safe for children.
  Meme-heavy English comment sections are a plausible cause; this has not been investigated
  further. This is why the UI shows the classifier and the LLM opinion side by side and labels
  low-margin predictions as "Tidak Yakin".
- **Possible input-format difference in comments.** At inference time comments come from the
  YouTube API's `textDisplay` (HTML), so entities such as `&amp;` and `<br>` become the tokens
  `amp` and `br`. If the dataset stored plain-text comments, live inputs differ slightly from
  training inputs. Changing this would change predictions, so it was left as is and documented.
- **Language and time drift.** Slang (especially Indonesian gambling and profanity terms) evolves
  quickly. The `/stats` endpoint tracks positive rate and probability distribution per model so
  a drift in either can be noticed.
- **Label subjectivity.** "Inappropriate for children" is a judgement call; the labelling
  guideline is part of the accompanying thesis.

## Ethical considerations

- False positives can unfairly stigmatise creators; false negatives can expose children to harm.
  The system therefore presents probabilities and confidence, not just a verdict, and is framed
  as an aid to — not a replacement for — human judgement.
- Comments and descriptions are user-generated and are sent to a third-party LLM (Gemini). The
  prompt treats them as data, but no PII filtering is applied.
