"""Generate sample_concept_paper.pdf: a short ORIGINAL text written for Fahemni tests.

It is free of third-party copyright, so it can be committed and used for
real-model (Ollama/Qwen) verification. Run from services/api:
    python tests/fixtures/make_sample_concept_paper.py
"""

from pathlib import Path

import pymupdf

PAGES = [
    """Training Neural Networks with Gradient Descent: A Short Primer

Abstract. This short paper explains how a neural network learns from data. We
describe the loss function, derivatives, gradient descent and backpropagation,
and show why the learning rate matters. It is written for students who are new
to machine learning.

1. Introduction
A neural network is a function with many adjustable numbers called weights.
Learning means finding weights that make the network's predictions match the
training data. To measure how wrong the predictions are, we use a loss function.
A common loss function for regression is the mean squared error, which averages
the squared differences between predictions and true values.""",
    """2. Derivatives and the Gradient
A derivative describes how much a function's output changes when its input
changes slightly. For a function of many weights, the gradient is the vector of
all partial derivatives. The gradient points in the direction in which the loss
increases fastest, so moving the weights in the opposite direction reduces the loss.

3. Gradient Descent
Gradient descent repeatedly updates every weight by subtracting the gradient
multiplied by a small number called the learning rate. If the learning rate is
too large, the loss can jump around and never settle. If it is too small,
training becomes very slow. Stochastic gradient descent computes the gradient on
a small random batch of examples instead of the whole dataset, which makes each
step much cheaper.""",
    """4. Backpropagation
Backpropagation is the algorithm that computes the gradient efficiently. It
applies the chain rule of calculus layer by layer, starting from the loss and
moving backwards through the network. Without backpropagation, computing the
gradient of a large network would be far too slow.

5. Overfitting
A network that fits the training data too closely may perform poorly on new
data. This problem is called overfitting. Holding out a validation set and
stopping training when the validation loss starts to rise is a simple way to
reduce overfitting.

6. Conclusion
Gradient descent, guided by derivatives computed through backpropagation, is
the core of how neural networks learn. Choosing a sensible learning rate and
watching the validation loss are the first practical skills a student needs.""",
]


def main(path: Path = Path(__file__).with_name("sample_concept_paper.pdf")) -> None:
    document = pymupdf.open()
    for text in PAGES:
        page = document.new_page()
        page.insert_textbox(pymupdf.Rect(56, 56, 540, 790), text, fontsize=11, fontname="helv")
    document.set_metadata({"title": "Training Neural Networks with Gradient Descent",
                           "author": "Fahemni test fixture"})
    document.save(path)
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
