"""Three original synthetic development PDFs for the v2 catalog, not held out.

All examples and values were authored for Fahemni; no third-party source text.
The PDF bytes committed with the catalog are the canonical fixture versions.
"""
from pathlib import Path

import pymupdf

PAPERS = {
    "dev-cache.pdf": [
        "Synthetic development example: Cache policies",
        "A small cache holds at most four entries.",
        "On a miss, the request loads the value from the backing store.",
        "The least recently used policy evicts the oldest accessed entry.",
        "In this invented example, the cache reduces repeated reads.",
    ],
    "dev-calibration.pdf": [
        "Synthetic development example: Classifier calibration",
        "A toy classifier produces predicted class probabilities.",
        "The validation set contains 80 examples.",
        "Calibration compares predicted confidence with observed frequency.",
        "This example uses a separate validation set, not a test set.",
    ],
    "dev-queue.pdf": [
        "Synthetic development example: Job recovery",
        "A toy service places each job in a persistent queue.",
        "Each worker claims a job using a lease of 30 seconds.",
        "An expired lease allows a second worker to resume processing.",
        "The service records a completion receipt to prevent duplicate results.",
    ],
}


def main():
    for name, lines in PAPERS.items():
        target = Path(__file__).parent / name
        if target.exists():
            raise FileExistsError(target)
        with pymupdf.open() as document:
            page = document.new_page()
            for index, line in enumerate(lines):
                page.insert_text((50, 60 + index * 24), line, fontsize=11)
            document.save(target, no_new_id=True)


if __name__ == "__main__":
    main()
