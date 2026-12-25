"""Generate the extra concept-map evaluation papers: ORIGINAL texts written for Fahemni.

Each paper states its prerequisites explicitly ("X is the square root of Y"), so a
hand-labelled answer key can justify every link with a quote. They are free of
third-party copyright and can be committed. The first evaluation paper,
sample_concept_paper.pdf, has its own generator (make_sample_concept_paper.py).

Run from services/api:
    python tests/fixtures/make_concept_eval_papers.py
"""

from pathlib import Path

import pymupdf

PAPERS = {
    "sample_statistics_paper.pdf": (
        "Describing Data: From the Mean to Confidence Intervals",
        [
            """Describing Data: From the Mean to Confidence Intervals

Abstract. This short paper introduces the basic numbers used to describe data
and to judge how precise an estimate is. It is written for students who are new
to statistics.

1. Centre of the Data
A dataset is a collection of measured values. The mean is the sum of the values
divided by how many values there are. The median is the middle value when the
values are sorted, and it is less affected by extreme values than the mean.""",
            """2. Spread
The variance measures how far the values lie from the mean: it is the average of
the squared differences between each value and the mean. The standard deviation
is the square root of the variance, so it is expressed in the same units as the
data.

3. The Normal Distribution
Many measurements follow a normal distribution, a symmetric bell-shaped curve
that is fully described by its mean and its standard deviation. A z-score tells
how many standard deviations a value lies above or below the mean.""",
            """4. Samples
A sample is a subset of a larger population. The mean of a sample changes from
one sample to the next. The standard error is the standard deviation of the
sample mean, and it equals the standard deviation divided by the square root of
the sample size.

5. Confidence Intervals
A 95% confidence interval is the sample mean plus or minus about 1.96 standard
errors. The value 1.96 comes from the normal distribution.

6. Conclusion
The mean and the standard deviation summarise data, and the standard error tells
how much the sample mean can be trusted.""",
        ],
    ),
    "sample_biology_paper.pdf": (
        "From DNA to Protein: How Cells Read Genes",
        [
            """From DNA to Protein: How Cells Read Genes

Abstract. This short paper explains how the information stored in DNA becomes
the proteins that do the work of a cell. It is written for students who are new
to molecular biology.

1. DNA
Every living cell stores its instructions in DNA, a long molecule built from
four kinds of building blocks called nucleotides. The order of the nucleotides
is the DNA sequence. DNA has two strands held together by base pairing: the
nucleotide A pairs with T, and C pairs with G.""",
            """2. Genes
A gene is a stretch of DNA that holds the instructions for one product, usually
a protein.

3. Transcription
In transcription, the cell copies a gene into messenger RNA. Base pairing is
used to build an RNA strand that matches the gene, so the messenger RNA carries
the gene's sequence out of the nucleus.""",
            """4. Translation
In translation, a ribosome reads the messenger RNA three nucleotides at a time.
Each group of three nucleotides is called a codon, and each codon selects one
amino acid.

5. Proteins
A protein is a chain of amino acids that folds into a particular shape, and the
shape determines what the protein does.

6. Mutations
A mutation is a change in the DNA sequence. A mutation inside a gene can change
a codon, and therefore an amino acid in the protein.""",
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
