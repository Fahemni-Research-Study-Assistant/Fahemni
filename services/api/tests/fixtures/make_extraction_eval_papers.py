"""Generate the extra extraction-evaluation papers: ORIGINAL texts written for Fahemni.

Models, datasets and numbers are invented. Each paper contains a typical trap, and
its answer key (tests/fixtures/extraction_eval/) says what a careful reader would
extract. Free of third-party copyright. sample_experiment_paper.pdf and
sample_concept_paper.pdf have their own generators.

Run from services/api:
    python tests/fixtures/make_extraction_eval_papers.py
"""

from pathlib import Path

import pymupdf

PAPERS = {
    # Trap: a result of another paper is quoted next to the paper's own results.
    "sample_vision_paper.pdf": (
        "Compact Networks for Recognising Leaf Diseases",
        [
            """Compact Networks for Recognising Leaf Diseases

Abstract. We compare three image classifiers that are small enough to run on a
phone and ask how much accuracy is lost by making the network smaller.

1. Task
The task is leaf disease classification: given one photo of a leaf, the network
names the disease or answers that the leaf is healthy.

2. Related Work
An earlier study by another group reported 95.0% accuracy with a much larger
network called GiantNet on its own private photos. We could not repeat that
result, so we do not compare with it.""",
            """3. Setup
All networks are trained and tested on the LeafPhotos dataset, which has 12,000
photos of ten diseases. We train every network for 40 epochs with the SGD
optimizer and a batch size of 64.

4. Results
PocketNet reaches 81.4% accuracy on LeafPhotos.
MidiNet reaches 86.9% accuracy on LeafPhotos.
WideNet reaches 89.2% accuracy on LeafPhotos.""",
            """5. Discussion
WideNet is the most accurate network, but it needs three times more memory than
PocketNet. For old phones, MidiNet is a reasonable choice.

6. Conclusion
Making the network smaller costs between two and eight points of accuracy.""",
        ],
    ),
    # Trap: the optimizer is never named; other percentages are not accuracies.
    "sample_speech_paper.pdf": (
        "Recognising Spoken Commands on a Small Device",
        [
            """Recognising Spoken Commands on a Small Device

Abstract. We test whether one small network can recognise short spoken commands
both in a quiet room and in a noisy kitchen.

1. Task
We study spoken command recognition: the device hears one second of sound and
must decide which of twenty commands was spoken.

2. Model
Our network, EchoLite, has four layers and uses 35% less memory than the
network that is currently installed on the device.""",
            """3. Data
We use two datasets. QuietRoom contains recordings made in an office, and
KitchenNoise contains the same commands recorded next to running water.

4. Results
EchoLite reaches 93.5% accuracy on QuietRoom.
On KitchenNoise, the accuracy of EchoLite falls to 78.2%.""",
            """5. Conclusion
Noise is still the main problem. Half of the mistakes on KitchenNoise come from
only three commands that sound alike.""",
        ],
    ),
    # Trap: models and datasets are mentioned, but nothing is evaluated.
    "sample_survey_paper.pdf": (
        "How Recommender Systems Choose What You See: A Survey",
        [
            """How Recommender Systems Choose What You See: A Survey

Abstract. This survey explains, without experiments of our own, how recommender
systems work and which open questions remain.

1. Scope
We review recommender systems for films, music and news. We describe ideas and
do not train or evaluate any system ourselves.""",
            """2. Two Families
Neighbour methods recommend what similar people liked. Factor methods describe
every person and every item with a short list of numbers and compare the lists.

3. Data in the Literature
Many published studies use film ratings, because they are easy to obtain. Others
use listening histories. The studies measure success in different ways, so their
numbers cannot be put into one table.""",
            """4. Open Questions
New users have no history, which is called the cold start problem. A second
question is how to avoid showing people only more of the same.

5. Conclusion
The field needs shared ways to measure success before methods can be compared.""",
        ],
    ),
}


def make(path: Path, title: str, pages: list[str]) -> None:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_textbox(pymupdf.Rect(56, 56, 540, 790), text, fontsize=11, fontname="helv")
    document.set_metadata({"title": title, "author": "Fahemni test fixture"})
    document.save(path)
    print(f"Wrote {path}")


def main(folder: Path = Path(__file__).parent) -> None:
    for name, (title, pages) in PAPERS.items():
        make(folder / name, title, pages)


if __name__ == "__main__":
    main()
