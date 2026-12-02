"""Generate sample_experiment_paper.pdf: a short ORIGINAL text written for Fahemni tests.

It reports several experiments (model + dataset + accuracy), so batch extraction
can show linked experiment fields. Free of third-party copyright. Run from services/api:
    python tests/fixtures/make_sample_experiment_paper.py
"""

from pathlib import Path

import pymupdf

PAGES = [
    """Small Models for Text Classification: A Comparison

Abstract. We compare two small text classifiers on two public-style benchmarks
and report accuracy. Our goal is to show students how much a compact pretrained
model gains over a simple linear baseline.

1. Task
The task is binary sentiment classification of short product reviews, and topic
classification of news headlines into four classes.""",
    """2. Setup
We train a logistic regression baseline on bag-of-words features and fine-tune
TinyBERT, a compact pretrained transformer. Both models use the Adam optimizer
with a learning rate of 0.001 and a batch size of 32.

3. Results
Logistic regression reaches 84.1% accuracy on the Review Sentiment dataset.
TinyBERT reaches 90.3% accuracy on the Review Sentiment dataset.
On the News Topics dataset, TinyBERT reaches 88.7% accuracy.""",
    """4. Conclusion
A small pretrained model clearly outperforms the linear baseline on both
datasets. Training TinyBERT takes about four times longer, which matters on
machines without a GPU.""",
]


def main(path: Path = Path(__file__).with_name("sample_experiment_paper.pdf")) -> None:
    document = pymupdf.open()
    for text in PAGES:
        page = document.new_page()
        page.insert_textbox(pymupdf.Rect(56, 56, 540, 790), text, fontsize=11, fontname="helv")
    document.set_metadata({"title": "Small Models for Text Classification",
                           "author": "Fahemni test fixture"})
    document.save(path)
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
