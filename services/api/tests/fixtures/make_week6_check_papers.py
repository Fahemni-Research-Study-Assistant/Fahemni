"""Generate the Week 6 check papers and their answer keys (#28).

ORIGINAL texts written for Fahemni; models, datasets and numbers are invented.
These papers were written BEFORE the Week 6 prompt and code fixes. They are only used
to check that a fix also helps on papers it was not tuned on: do not tune on them.

The keys are written next to the texts so that both are easy to compare.
Run from services/api:
    python tests/fixtures/make_week6_check_papers.py
"""

import json
from pathlib import Path

import pymupdf

LABEL = {"schema_version": "1.0", "labelled_by": "draft, not yet checked by a person",
         "labelled_on": "2026-12-26"}


def answer(value, page, evidence, aliases=(), match="equal"):
    return {"value": value, "aliases": list(aliases), "match": match, "page": page,
            "evidence": evidence}


def result(page, model, dataset, accuracy, evidence, dataset_evidence=None):
    return {"model": answer(model, page, evidence),
            "dataset": answer(dataset, page, dataset_evidence or evidence),
            "accuracy": answer(accuracy, page, evidence)}


ROADS = "On RoadSigns, TinyConv scores 91.7%, while DeepConv scores 94.3%."
NIGHT = "On NightSigns, TinyConv scores 72.5%, while DeepConv scores 80.1%."

EXTRACTION = {
    # Two results in each sentence; the optimizer is given together with its settings.
    "check_signs_paper": (
        "Reading Road Signs by Day and by Night",
        ["""Reading Road Signs by Day and by Night

Abstract. We ask whether a small convolutional network can read road signs as
well as a large one, and what happens when it is dark.

1. Task
We address traffic sign recognition: given a photo of a sign, the network must
say which of 43 signs it shows.""",
         """2. Training
We compare TinyConv, which has 4 layers, with DeepConv, which has 30 layers.
Both networks were optimised with RMSprop, using a learning rate of 0.0005 and
a batch size of 128, for 25 epochs.

3. Data
RoadSigns has 20,000 photos taken by day. NightSigns has 5,000 photos taken
after sunset.""",
         f"""4. Results
{ROADS}
{NIGHT}

5. Conclusion
Darkness hurts the small network more than the large one."""],
        {"paper_answers": {
            "task": answer("traffic sign recognition", 1, "We address traffic sign recognition",
                           ["sign recognition"], "contains"),
            "optimizer": answer("RMSprop", 2, "Both networks were optimised with RMSprop")},
         "experiments": [result(3, "TinyConv", "RoadSigns", "91.7%", ROADS),
                         result(3, "DeepConv", "RoadSigns", "94.3%", ROADS),
                         result(3, "TinyConv", "NightSigns", "72.5%", NIGHT),
                         result(3, "DeepConv", "NightSigns", "80.1%", NIGHT)]},
    ),
    # The dataset is named once, away from the results; the optimizer is not named.
    "check_spam_paper": (
        "Simple Filters for Unwanted Messages",
        ["""Simple Filters for Unwanted Messages

Abstract. We test how well three simple methods recognise unwanted messages.

1. Task
The task is spam detection: the filter reads a message and decides whether the
person wanted to receive it.""",
         """2. Data
Every method is trained and tested on the MailBox-9 collection, which contains
9,000 messages in English. 41% of the messages are spam.""",
         """3. Results
A naive Bayes filter classifies 88.0% of the test messages correctly.
A decision tree reaches an accuracy of 85.4%.
The best accuracy, 92.6%, is obtained by a random forest.

4. Conclusion
A random forest is a good first choice for small collections."""],
        {"paper_answers": {
            "task": answer("spam detection", 1, "The task is spam detection", (), "contains"),
            "dataset": answer("MailBox-9", 2, "tested on the MailBox-9 collection",
                              ["MailBox-9 collection"])},
         "experiments": [
             {"model": answer("naive Bayes", 3, "A naive Bayes filter classifies 88.0%",
                              ["naive Bayes filter"]),
              "accuracy": answer("88.0%", 3, "A naive Bayes filter classifies 88.0%", ["88%"])},
             {"model": answer("decision tree", 3, "A decision tree reaches an accuracy of 85.4%."),
              "accuracy": answer("85.4%", 3, "A decision tree reaches an accuracy of 85.4%.")},
             {"model": answer("random forest", 3, "is obtained by a random forest"),
              "accuracy": answer("92.6%", 3, "The best accuracy, 92.6%")}],
         "absent": {"optimizer": "The paper never names an optimizer."}},
    ),
}


def concept(cid, page, evidence, aliases=(), required=True):
    return {"id": cid, "label": cid.replace("-", " "), "aliases": list(aliases),
            "required": required, "page": page, "evidence": evidence}


def link(prerequisite, dependent, why, evidence=None):
    item = {"prerequisite": prerequisite, "dependent": dependent, "why": why}
    return {**item, "evidence": evidence} if evidence else item


CONCEPTS = {
    "check_electricity_paper": (
        "From Charge to Power: Electricity Step by Step",
        ["""From Charge to Power: Electricity Step by Step

1. Charge and Current
Electric charge is a property of particles such as electrons. Electric current
is the flow of electric charge through a wire, measured in amperes.

2. Voltage
Voltage is the energy given to each unit of electric charge. It is what pushes
charge around a circuit.""",
         """3. Resistance and Ohm's Law
Resistance describes how strongly a material opposes the electric current.
Ohm's law states that the voltage equals the current multiplied by the resistance.

4. Power
Electric power is the voltage multiplied by the current. It tells how much
energy a device uses every second, and it is measured in watts.""",
         """5. Fuses
A fuse is a thin wire that melts when the current becomes too large. To choose a
fuse, divide the electric power of the device by the voltage."""],
        {"concepts": [
            concept("electric-charge", 1, "Electric charge is a property of particles", ["charge"]),
            concept("electric-current", 1, "is the flow of electric charge through a wire",
                    ["current"]),
            concept("voltage", 1, "Voltage is the energy given to each unit of electric charge"),
            concept("resistance", 2, "Resistance describes how strongly a material opposes",
                    ["electrical resistance", "electric resistance"]),
            concept("ohms-law", 2, "Ohm's law states that the voltage equals the current",
                    ["Ohm's law"]),
            concept("electric-power", 2, "Electric power is the voltage multiplied by the current",
                    ["power"]),
            concept("fuse", 3, "A fuse is a thin wire that melts", ["fuses"]),
            concept("circuit", 1, "pushes\ncharge around a circuit", ["electric circuit"], False)],
         "links": [
            link("electric-charge", "electric-current", "Current is moving charge.",
                 "is the flow of electric charge through a wire"),
            link("electric-charge", "voltage", "Voltage is energy per unit of charge.",
                 "Voltage is the energy given to each unit of electric charge"),
            link("electric-current", "resistance", "Resistance opposes the current.",
                 "how strongly a material opposes the electric current"),
            link("voltage", "ohms-law", "The law is about voltage.",
                 "the voltage equals the current multiplied by the resistance"),
            link("electric-current", "ohms-law", "The law is about current.",
                 "the voltage equals the current multiplied by the resistance"),
            link("resistance", "ohms-law", "The law is about resistance.",
                 "the voltage equals the current multiplied by the resistance"),
            link("voltage", "electric-power", "Power is voltage times current.",
                 "Electric power is the voltage multiplied by the current"),
            link("electric-current", "electric-power", "Power is voltage times current.",
                 "Electric power is the voltage multiplied by the current"),
            link("electric-current", "fuse", "A fuse reacts to the current.",
                 "melts when the current becomes too large"),
            link("electric-power", "fuse", "The power decides which fuse is needed.",
                 "divide the electric power of the device by the voltage")],
         "acceptable_links": [
            link("voltage", "fuse", "The voltage is used to choose a fuse."),
            link("voltage", "electric-current", "Voltage pushes the charge that flows."),
            link("voltage", "resistance", "Often taught together before Ohm's law."),
            link("electric-current", "circuit", "Current flows in a circuit."),
            link("voltage", "circuit", "Voltage pushes charge around a circuit.")]},
    ),
    "check_search_paper": (
        "Finding Things Quickly: From Lists to Search Trees",
        ["""Finding Things Quickly: From Lists to Search Trees

1. Arrays
An array stores items next to each other, so that each item can be reached
directly by its index.

2. Linear Search
Linear search checks the items of an array one by one until it finds the target.""",
         """3. Sorting
Sorting puts the items of an array in order, for example from small to large.

4. Binary Search
Binary search works only on a sorted array. It looks at the middle item and
throws away the half that cannot contain the target.

5. Time Complexity
Time complexity describes how the number of steps grows with the number of
items. Linear search needs n steps, but binary search needs only about log n.""",
         """6. Binary Search Trees
A tree connects items with links instead of storing them side by side. A binary
search tree is a tree that keeps smaller items on the left and larger items on
the right, so that it can use the idea of binary search while items are added.

7. Balanced Trees
If a binary search tree becomes a long chain, its time complexity is no better
than linear search. A balanced tree avoids this by keeping both sides equally high."""],
        {"concepts": [
            concept("array", 1, "An array stores items next to each other", ["arrays"]),
            concept("linear-search", 1, "Linear search checks the items of an array one by one"),
            concept("sorting", 2, "Sorting puts the items of an array in order",
                    ["sorted array", "sort"]),
            concept("binary-search", 2, "Binary search works only on a sorted array."),
            concept("time-complexity", 2, "Time complexity describes how the number of steps grows",
                    ["complexity"]),
            concept("binary-search-tree", 3, "tree that keeps smaller items on the left",
                    ["binary search trees"]),
            concept("balanced-tree", 3, "A balanced tree avoids this",
                    ["balanced trees", "balanced binary search tree"]),
            concept("tree", 3, "A tree connects items with links", ["trees"], False),
            concept("index", 1, "reached\ndirectly by its index", (), False)],
         "links": [
            link("array", "linear-search", "Linear search walks through an array.",
                 "Linear search checks the items of an array one by one"),
            link("array", "sorting", "Sorting reorders an array.",
                 "Sorting puts the items of an array in order"),
            link("sorting", "binary-search", "Binary search needs a sorted array.",
                 "Binary search works only on a sorted array."),
            link("binary-search", "binary-search-tree", "The tree uses the idea of binary search.",
                 "it can use the idea of binary search"),
            link("binary-search-tree", "balanced-tree", "Balancing repairs a search tree.",
                 "If a binary search tree becomes a long chain"),
            link("time-complexity", "balanced-tree", "Balancing keeps the complexity low.",
                 "its time complexity is no better")],
         "acceptable_links": [
            link("linear-search", "binary-search", "Usually taught first, for comparison."),
            link("linear-search", "time-complexity", "Its steps are the first example."),
            link("binary-search", "time-complexity", "Its steps are the second example."),
            link("time-complexity", "linear-search", "Complexity describes the search."),
            link("time-complexity", "binary-search", "Complexity explains why it is faster."),
            link("time-complexity", "binary-search-tree", "Complexity explains its purpose."),
            link("tree", "binary-search-tree", "A binary search tree is a tree."),
            link("tree", "balanced-tree", "A balanced tree is a tree."),
            link("index", "array", "Items are reached by index."),
            link("array", "index", "The index belongs to the array."),
            link("sorting", "binary-search-tree", "The tree keeps its items in order.")]},
    ),
}


def write(folder: Path, name: str, title: str, pages: list[str], key: dict) -> None:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_textbox(pymupdf.Rect(56, 56, 540, 790), text, fontsize=11, fontname="helv")
    document.set_metadata({"title": title, "author": "Fahemni test fixture"})
    pdf = folder.parent.parent / f"{name}.pdf"
    document.save(pdf)
    full = {**LABEL, "paper": pdf.name, "title": title, **key}
    (folder / f"{name}.gold.json").write_text(
        json.dumps(full, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(fixtures: Path = Path(__file__).parent) -> None:
    for folder, papers in (("extraction_eval", EXTRACTION), ("concept_eval", CONCEPTS)):
        for name, (title, pages, key) in papers.items():
            write(fixtures / folder / "check", name, title, pages, key)
            print(f"Wrote {name}")


if __name__ == "__main__":
    main()
