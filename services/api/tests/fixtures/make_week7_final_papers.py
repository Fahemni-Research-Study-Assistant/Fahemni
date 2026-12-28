"""Generate the Week 7 final papers and their answer keys (#33).

ORIGINAL texts written for Fahemni; models, datasets and numbers are invented. At the end are
the keys of five real papers (REAL), which are not in the repository.
These papers were written AFTER the last prompt and code change, and the keys were written
BEFORE any model read them. They are for the final measurement only: never change a prompt,
a rule or a key because of their scores.

After a person has checked or corrected the keys here, run from services/api:
    python tests/fixtures/make_week7_final_papers.py
    python -m scripts.final_evaluation lock
"""

import json
from pathlib import Path

try:
    from fixtures.make_week6_check_papers import answer, concept, link, result, write
except ModuleNotFoundError:  # run as a script
    from make_week6_check_papers import answer, concept, link, result, write

LABEL = {"labelled_by": "prepared as a draft, checked by Rama", "labelled_on": "2026-12-29"}

INK = ("The accuracy of InkNet is 97.1% on DeskNotes, 89.4% on Envelopes and 76.0% on "
       "OldLetters.")
CARDS_FOREST = "Gradient boosting labels 95.8% of the test payments correctly."
CARDS_LINEAR = "Logistic regression is right for 91.3% of them."
FOREST = "On ForestCalls, FeatherNet names the right species in 88.3% of the recordings."
CITY = "Its accuracy drops to 81.0% on CityCalls, where cars hide the quieter birds."
ESSAY = "MarkMate reaches an accuracy of 0.874 on EssayBank."

EXTRACTION = {
    # Results in a table; the dataset is only in the caption.
    "final_xray_paper": (
        "Small Networks for Reading Chest Images",
        ["""Small Networks for Reading Chest Images

Abstract. Hospitals without a specialist could use a computer to find urgent
chest images first. We compare two networks that run on an ordinary computer.

1. Task
The task is pneumonia detection: the network sees one chest image and answers
whether signs of pneumonia are visible.""",
         """2. Networks and Training
ChestLite has 1.2 million weights. ChestWide has 9 million weights and reads the
image at twice the resolution. We trained both networks for 30 epochs with the
Nadam optimizer and stopped early when the validation loss no longer improved.

3. Images
WardImages contains 14,000 images from three hospitals. We kept 2,000 images
for testing.""",
         """4. Results

Table 1. Accuracy on the WardImages test images.

Network        Accuracy      Seconds per image
ChestLite      84.7%         0.2
ChestWide      90.6%         1.1

5. Conclusion
The larger network is better but five times slower."""],
        {"paper_answers": {
            "task": answer("pneumonia detection", 1, "The task is pneumonia detection", (),
                           "contains"),
            "optimizer": answer("Nadam", 2, "with the Nadam optimizer")},
         "experiments": [
             result(3, "ChestLite", "WardImages", "84.7%", "ChestLite 84.7%",
                    "Accuracy on the WardImages test images."),
             result(3, "ChestWide", "WardImages", "90.6%", "ChestWide 90.6%",
                    "Accuracy on the WardImages test images.")]},
    ),
    # Three results in one sentence.
    "final_handwriting_paper": (
        "One Network, Three Kinds of Handwriting",
        ["""One Network, Three Kinds of Handwriting

Abstract. A network that reads tidy notes may fail on old letters. We measure
how far one network, trained once, can be carried to other kinds of paper.

1. Problem
This paper is about handwritten word recognition. Given a picture of one word,
the network has to write down the same word as text.""",
         """2. Method
InkNet reads a picture from left to right with a small recurrent network. We
optimise its weights with Adagrad and train it on 50,000 words from tidy notes.
It never sees envelopes or old letters during training.

3. Test Collections
DeskNotes holds tidy notes written at a desk. Envelopes holds addresses written
in a hurry. OldLetters holds letters that are more than one hundred years old.""",
         f"""4. Findings
{INK}
Most mistakes on old letters come from joined capital letters.

5. Outlook
A few hundred extra words from old letters may already help."""],
        {"paper_answers": {
            "task": answer("handwritten word recognition", 1,
                           "This paper is about handwritten word recognition.",
                           ["handwriting recognition"], "contains"),
            "optimizer": answer("Adagrad", 2, "optimise its weights with Adagrad")},
         "experiments": [result(3, "InkNet", "DeskNotes", "97.1%", INK),
                         result(3, "InkNet", "Envelopes", "89.4%", INK),
                         result(3, "InkNet", "OldLetters", "76.0%", INK)]},
    ),
    # Other percentages next to the accuracy; no optimizer is named.
    "final_fraud_paper": (
        "Finding Stolen Cards in a Stream of Payments",
        ["""Finding Stolen Cards in a Stream of Payments

Abstract. Banks must decide within a second whether a payment is suspicious. We
compare two classic methods that are fast enough for this.

1. Task
We study payment fraud detection. For every payment the method decides whether
the card owner really made it.""",
         """2. Data
All experiments use CardStream-3, a collection of 80,000 payments. Only 6% of
the payments are fraudulent, so we also report how many of those are found.

3. Methods
The first method is logistic regression with twelve hand-made features. The
second is gradient boosting with 200 small trees on the same features.""",
         f"""4. Results
{CARDS_FOREST}
{CARDS_LINEAR}
Gradient boosting finds 71% of the fraudulent payments, logistic regression 48%.

5. Conclusion
Trees help, but one stolen card in four is still missed."""],
        {"paper_answers": {
            "task": answer("payment fraud detection", 1, "We study payment fraud detection.",
                           ["fraud detection"], "contains"),
            "dataset": answer("CardStream-3", 2, "All experiments use CardStream-3")},
         "experiments": [
             {"model": answer("gradient boosting", 3, CARDS_FOREST),
              "accuracy": answer("95.8%", 3, CARDS_FOREST)},
             {"model": answer("logistic regression", 3, CARDS_LINEAR),
              "accuracy": answer("91.3%", 3, CARDS_LINEAR)}],
         "absent": {"optimizer": "The paper never names an optimizer."}},
    ),
    # No experiment at all.
    "final_chatbot_paper": (
        "What Should We Ask of a Teaching Chatbot?",
        ["""What Should We Ask of a Teaching Chatbot?

Abstract. This essay argues that a chatbot for students should be judged by what
students learn, not by how pleasant its answers sound. We report no experiments.

1. A Common Mistake
A fluent answer feels helpful. A student who only reads fluent answers may
still be unable to solve the next exercise alone.""",
         """2. Three Questions
First, does the chatbot say where its answer comes from? Second, does it admit
when it does not know? Third, does it ask the student to try first?

3. What Is Missing
Schools need shared exercises to compare chatbots fairly. Such a collection does
not exist yet, and we do not propose one here."""],
        {"absent": {"model": "The essay evaluates no model.",
                    "dataset": "The essay uses no dataset.",
                    "accuracy": "The essay reports no result.",
                    "optimizer": "The essay trains nothing."},
         "ignored": {"task": "An essay has a topic rather than a task."}},
    ),
    # The result is an error in degrees, so there is no accuracy to report.
    "final_weather_paper": (
        "Tomorrow's Temperature from Yesterday's Measurements",
        ["""Tomorrow's Temperature from Yesterday's Measurements

Abstract. We ask how well a small network can predict the temperature of the next
day from the measurements of one weather station.

1. Task
The task is temperature forecasting, one day ahead.""",
         """2. Data
NordicStations contains ten years of hourly measurements from 41 stations.

3. Model
SkyCast is a network with two layers. It was trained with AdamW and a weight
decay of 0.01 on the first eight years.""",
         """4. Results
On NordicStations, SkyCast has a mean absolute error of 1.8 degrees. Simply
repeating the temperature of the day before gives an error of 2.9 degrees.

5. Conclusion
The network is useful, but it misses sudden cold nights."""],
        {"paper_answers": {
            "task": answer("temperature forecasting", 1, "The task is temperature forecasting",
                           ["temperature prediction"], "contains"),
            "model": answer("SkyCast", 3, "SkyCast has a mean absolute error of 1.8 degrees"),
            "dataset": answer("NordicStations", 3, "On NordicStations, SkyCast has"),
            "optimizer": answer("AdamW", 2, "It was trained with AdamW")},
         "absent": {"accuracy": "The paper reports an error in degrees, not an accuracy."}},
    ),
    # A result of another group; the second result names its model only as "its".
    "final_birds_paper": (
        "Listening for Birds in Forests and Cities",
        ["""Listening for Birds in Forests and Cities

Abstract. Microphones can count birds day and night. We test whether a network
that learned in quiet forests still works between houses.

1. Task
We work on bird species recognition from ten seconds of sound.

2. Earlier Work
Another group reported an accuracy of 96.2% for SongGiant, but on a private
collection that nobody else can use.""",
         """3. Our Network
FeatherNet turns the sound into a picture and reads it with six layers. We train
it with stochastic gradient descent for 60 epochs.

4. Recordings
ForestCalls has 30,000 recordings of 90 species. CityCalls has 4,000 recordings
of the same species, made in parks and streets.""",
         f"""5. Results
{FOREST}
{CITY}

6. Conclusion
Training with city noise is the next step."""],
        {"paper_answers": {
            "task": answer("bird species recognition", 1, "We work on bird species recognition",
                           ["bird recognition"], "contains"),
            "optimizer": answer("stochastic gradient descent", 2,
                                "We train it with stochastic gradient descent", ["SGD"])},
         "experiments": [
             result(3, "FeatherNet", "ForestCalls", "88.3%", FOREST),
             {"model": answer("FeatherNet", 3, FOREST), "dataset": answer("CityCalls", 3, CITY),
              "accuracy": answer("81.0%", 3, CITY, ["81%"])}]},
    ),
    # Three models on two datasets: six results, one of them in the abstract as well.
    "final_languages_paper": (
        "Which Language Is This? Short Texts Are Hard",
        ["""Which Language Is This? Short Texts Are Hard

Abstract. Recognising the language of a long page is easy. We study short texts
and find that the best of three models still reaches only 83.9% on chat messages.

1. Task
The task is language identification for texts of at most ten words.""",
         """2. Models
LetterCount compares how often each letter occurs. PairNet looks at pairs of
letters. ByteFormer is a small transformer that reads single bytes.

3. Training
ByteFormer and PairNet are trained with the Lion optimizer. LetterCount only
counts letters and needs no training.""",
         """4. Data
HeadlineMix contains news headlines in 24 languages. ChatMix contains chat
messages in the same languages, with spelling mistakes and slang.""",
         """5. Results on Headlines
LetterCount reaches 78.5% accuracy on HeadlineMix.
PairNet reaches 92.0% accuracy on HeadlineMix.
ByteFormer reaches 96.4% accuracy on HeadlineMix.""",
         """6. Results on Chat Messages
LetterCount reaches 55.2% accuracy on ChatMix.
PairNet reaches 74.8% accuracy on ChatMix.
ByteFormer reaches 83.9% accuracy on ChatMix.

7. Conclusion
Slang and mistakes hurt every model."""],
        {"paper_answers": {
            "task": answer("language identification", 1, "The task is language identification", (),
                           "contains"),
            "optimizer": answer("Lion", 2, "are trained with the Lion optimizer")},
         "experiments": [
             result(page, model, dataset, value, f"{model} reaches {value} accuracy on {dataset}.")
             for page, dataset, rows in (
                 (4, "HeadlineMix", (("LetterCount", "78.5%"), ("PairNet", "92.0%"),
                                     ("ByteFormer", "96.4%"))),
                 (5, "ChatMix", (("LetterCount", "55.2%"), ("PairNet", "74.8%"),
                                 ("ByteFormer", "83.9%"))))
             for model, value in rows]},
    ),
    # The accuracy is a fraction; a percentage describes the teachers, not the model.
    "final_essays_paper": (
        "Can a Program Mark a Short Essay?",
        ["""Can a Program Mark a Short Essay?

Abstract. Marking takes teachers many evenings. We test whether a program gives
the same mark as an experienced teacher.

1. Task
The task is automatic essay scoring with four possible marks.

2. Essays
EssayBank contains 6,500 short essays from 60 schools. Two teachers marked every
essay and gave the same mark to 79% of them.""",
         f"""3. Program
MarkMate is a pretrained language model with one extra layer. We tune it with
Adam and a slowly rising learning rate.

4. Result
{ESSAY}
We count a mark as correct if it is the mark of the first teacher.

5. Warning
A program that imitates a teacher also imitates the teacher's mistakes."""],
        {"paper_answers": {
            "task": answer("automatic essay scoring", 1, "The task is automatic essay scoring",
                           ["essay scoring"], "contains"),
            "optimizer": answer("Adam", 2, "We tune it with Adam")},
         "experiments": [{
             "model": answer("MarkMate", 2, ESSAY), "dataset": answer("EssayBank", 2, ESSAY),
             "accuracy": answer("0.874", 2, ESSAY, ["87.4%", "87.4"])}]},
    ),
}

CONCEPTS = {
    "final_vaccines_paper": (
        "How a Vaccine Teaches the Body",
        ["""How a Vaccine Teaches the Body

1. Pathogens
A pathogen is a tiny organism or virus that can make a person ill.

2. Antigens
An antigen is a part of a pathogen that the body can recognise, often a protein
on its surface.""",
         """3. The Immune Response
The immune response is the reaction of the body to an antigen. During this
reaction special white blood cells are produced.

4. Antibodies
An antibody is a protein made during the immune response. It sticks to one
antigen and marks the pathogen for destruction.""",
         """5. Memory Cells
Some white blood cells stay in the body after the immune response. These memory
cells recognise the same antigen years later and react much faster.

6. Vaccines
A vaccine contains a harmless antigen. It causes an immune response and leaves
memory cells behind without making the person ill.

7. Herd Immunity
If most people have received a vaccine, a pathogen finds nobody to infect. This
protection of a whole group is called herd immunity."""],
        {"concepts": [
            concept("pathogen", 1, "A pathogen is a tiny organism or virus", ["pathogens"]),
            concept("antigen", 1, "An antigen is a part of a pathogen", ["antigens"]),
            concept("immune-response", 2, "The immune response is the reaction of the body"),
            concept("antibody", 2, "An antibody is a protein made during the immune response",
                    ["antibodies"]),
            concept("memory-cell", 3, "These memory cells recognise the same antigen",
                    ["memory cells"]),
            concept("vaccine", 3, "A vaccine contains a harmless antigen.",
                    ["vaccines", "vaccination"]),
            concept("herd-immunity", 3, "is called herd immunity"),
            concept("white-blood-cell", 2, "special white blood cells are produced",
                    ["white blood cells"], False),
            concept("protein", 1, "often a protein on its surface", ["proteins"], False)],
         "links": [
            link("pathogen", "antigen", "An antigen is a part of a pathogen.",
                 "An antigen is a part of a pathogen"),
            link("antigen", "immune-response", "The response is a reaction to an antigen.",
                 "the reaction of the body to an antigen"),
            link("immune-response", "antibody", "Antibodies are made in the response.",
                 "An antibody is a protein made during the immune response"),
            link("immune-response", "memory-cell", "Memory cells remain after the response.",
                 "stay in the body after the immune response"),
            link("antigen", "vaccine", "A vaccine contains an antigen.",
                 "A vaccine contains a harmless antigen."),
            link("memory-cell", "vaccine", "Memory cells are why a vaccine works.",
                 "leaves memory cells behind"),
            link("vaccine", "herd-immunity", "Herd immunity comes from many vaccinated people.",
                 "If most people have received a vaccine")],
         "acceptable_links": [
            link("antigen", "antibody", "An antibody sticks to one antigen."),
            link("antigen", "memory-cell", "Memory cells recognise the antigen."),
            link("pathogen", "antibody", "It marks the pathogen."),
            link("white-blood-cell", "memory-cell", "Memory cells are white blood cells."),
            link("white-blood-cell", "immune-response", "They act in the response."),
            link("immune-response", "white-blood-cell", "They are produced in the response."),
            link("protein", "antigen", "An antigen is often a protein."),
            link("protein", "antibody", "An antibody is a protein.")]},
    ),
    "final_prices_paper": (
        "Why Prices Move: From Demand to Inflation",
        ["""Why Prices Move: From Demand to Inflation

1. Demand
Demand is the amount of a product that people want to buy at a given price. When
the price rises, people usually buy less.

2. Supply
Supply is the amount of a product that companies offer at a given price. When the
price rises, companies usually offer more.""",
         """3. Market Equilibrium
Market equilibrium is the point where supply equals demand. At this point no
product is left over and nobody has to wait.

4. Shortage
A shortage happens when demand is greater than supply. Buyers then compete, and
the price moves back towards the market equilibrium.""",
         """5. The Price Index
A price index compares the cost of a fixed basket of products between two years.

6. Inflation
Inflation is the yearly growth of the price index. One product becoming expensive
is not inflation.

7. Purchasing Power
Purchasing power is the amount of products that one unit of money can buy. High
inflation lowers purchasing power, even if wages stay the same."""],
        {"concepts": [
            concept("demand", 1, "Demand is the amount of a product that people want to buy"),
            concept("supply", 1, "Supply is the amount of a product that companies offer"),
            concept("market-equilibrium", 2,
                    "Market equilibrium is the point where supply equals demand.", ["equilibrium"]),
            concept("shortage", 2, "A shortage happens when demand is greater than supply.",
                    ["shortages"]),
            concept("price-index", 3, "A price index compares the cost of a fixed basket",
                    ["the price index"]),
            concept("inflation", 3, "Inflation is the yearly growth of the price index."),
            concept("purchasing-power", 3, "Purchasing power is the amount of products"),
            concept("price", 1, "at a given price", ["prices"], False),
            concept("basket", 3, "a fixed basket of products",
                    ["basket of products", "fixed basket"], False)],
         "links": [
            link("supply", "market-equilibrium", "Equilibrium compares supply with demand.",
                 "the point where supply equals demand"),
            link("demand", "market-equilibrium", "Equilibrium compares supply with demand.",
                 "the point where supply equals demand"),
            link("demand", "shortage", "A shortage compares demand with supply.",
                 "when demand is greater than supply"),
            link("supply", "shortage", "A shortage compares demand with supply.",
                 "when demand is greater than supply"),
            link("price-index", "inflation", "Inflation is growth of the index.",
                 "Inflation is the yearly growth of the price index."),
            link("inflation", "purchasing-power", "Inflation lowers purchasing power.",
                 "High inflation lowers purchasing power")],
         "acceptable_links": [
            link("price", "demand", "Demand depends on the price."),
            link("price", "supply", "Supply depends on the price."),
            link("price", "market-equilibrium", "The price moves towards it."),
            link("price", "price-index", "The index follows prices."),
            link("price", "inflation", "Inflation is about prices."),
            link("price", "shortage", "A shortage moves the price."),
            link("basket", "price-index", "The index uses a basket."),
            link("market-equilibrium", "shortage", "A shortage is a lack of equilibrium."),
            link("demand", "supply", "Usually taught in this order.")]},
    ),
    "final_encryption_paper": (
        "Keeping a Message Secret",
        ["""Keeping a Message Secret

1. Plaintext and Ciphertext
The plaintext is the message that we want to protect. The ciphertext is the
unreadable form of the plaintext.

2. Keys
A key is a secret number that controls how a message is changed.""",
         """3. Encryption
Encryption uses a key to turn the plaintext into the ciphertext. Decryption is
the reverse of encryption.

4. Symmetric Encryption
Symmetric encryption is a kind of encryption where both people share the same
key. They must first find a safe way to exchange it.""",
         """5. Public-Key Encryption
Public-key encryption solves this problem with a pair of keys. Anyone may use the
public one to lock a message, but only its owner can open it.

6. Digital Signatures
A digital signature is built with public-key encryption used in the other
direction: the owner locks, and everybody can check.

7. Certificates
A certificate is a digital signature by a trusted office. It confirms that a
public key really belongs to a website."""],
        {"concepts": [
            concept("plaintext", 1, "The plaintext is the message that we want to protect."),
            concept("ciphertext", 1, "The ciphertext is the unreadable form of the plaintext."),
            concept("key", 1, "A key is a secret number", ["keys", "secret key"]),
            concept("encryption", 2, "Encryption uses a key to turn the plaintext"),
            concept("decryption", 2, "Decryption is the reverse of encryption."),
            concept("symmetric-encryption", 2, "Symmetric encryption is a kind of encryption"),
            concept("public-key-encryption", 3, "Public-key encryption solves this problem"),
            concept("digital-signature", 3, "A digital signature is built with public-key",
                    ["digital signatures", "signature"]),
            concept("certificate", 3, "A certificate is a digital signature by a trusted office.",
                    ["certificates", "digital certificate"]),
            concept("public-key", 3, "a public key really belongs", ["public keys"], False)],
         "links": [
            link("plaintext", "ciphertext", "Ciphertext is a form of the plaintext.",
                 "the unreadable form of the plaintext"),
            link("key", "encryption", "Encryption uses a key.", "Encryption uses a key"),
            link("plaintext", "encryption", "Encryption changes the plaintext.",
                 "turn the plaintext into the ciphertext"),
            link("encryption", "decryption", "Decryption reverses encryption.",
                 "Decryption is the reverse of encryption."),
            link("encryption", "symmetric-encryption", "It is a kind of encryption.",
                 "Symmetric encryption is a kind of encryption"),
            link("symmetric-encryption", "public-key-encryption",
                 "It solves the problem of sharing one key.",
                 "Public-key encryption solves this problem with a pair of keys."),
            link("public-key-encryption", "digital-signature", "A signature is built with it.",
                 "A digital signature is built with public-key encryption"),
            link("digital-signature", "certificate", "A certificate is a signature.",
                 "A certificate is a digital signature")],
         "acceptable_links": [
            link("ciphertext", "encryption", "Encryption produces the ciphertext."),
            link("encryption", "ciphertext", "The ciphertext comes from encryption."),
            link("ciphertext", "decryption", "Decryption starts from the ciphertext."),
            link("key", "ciphertext", "The key controls the result."),
            link("key", "public-key", "A public key is a key."),
            link("public-key", "public-key-encryption", "It uses a public key."),
            link("public-key-encryption", "public-key", "The public key belongs to it."),
            link("public-key", "digital-signature", "Everybody checks with the public key."),
            link("public-key", "certificate", "A certificate confirms a public key.")]},
    ),
    "final_plates_paper": (
        "Moving Ground: Why Earthquakes Happen",
        ["""Moving Ground: Why Earthquakes Happen

1. The Layers of the Earth
The mantle is the thick layer of hot rock below the surface. The crust is the thin
and cold layer that floats on the mantle.

2. Convection
Convection is the slow circulation of hot rock in the mantle. Warm rock rises,
cools and sinks again.""",
         """3. Tectonic Plates
A tectonic plate is a large piece of the crust. Convection moves the plates by a
few centimetres every year.

4. Faults
A fault is a crack where two tectonic plates or blocks of rock slide past each
other.""",
         """5. Earthquakes
An earthquake is a sudden slip along a fault. The rock was stuck, stress grew, and
then it broke free.

6. Magnitude
The magnitude is a number for the energy released by an earthquake.

7. Tsunamis
A tsunami is a series of long waves. It can be started by a strong earthquake
under the sea."""],
        {"concepts": [
            concept("mantle", 1, "The mantle is the thick layer of hot rock"),
            concept("crust", 1, "The crust is the thin and cold layer"),
            concept("convection", 1, "Convection is the slow circulation of hot rock"),
            concept("tectonic-plate", 2, "A tectonic plate is a large piece of the crust.",
                    ["tectonic plates", "plates", "plate"]),
            concept("fault", 2, "A fault is a crack", ["faults"]),
            concept("earthquake", 3, "An earthquake is a sudden slip along a fault.",
                    ["earthquakes"]),
            concept("magnitude", 3, "The magnitude is a number for the energy"),
            concept("tsunami", 3, "A tsunami is a series of long waves.", ["tsunamis"]),
            concept("stress", 3, "stress grew", (), False)],
         "links": [
            link("mantle", "crust", "The crust floats on the mantle.",
                 "layer that floats on the mantle"),
            link("mantle", "convection", "Convection happens in the mantle.",
                 "circulation of hot rock in the mantle"),
            link("crust", "tectonic-plate", "A plate is a piece of the crust.",
                 "A tectonic plate is a large piece of the crust."),
            link("convection", "tectonic-plate", "Convection moves the plates.",
                 "Convection moves the plates"),
            link("tectonic-plate", "fault", "Plates slide past each other at a fault.",
                 "where two tectonic plates or blocks of rock slide past each other"),
            link("fault", "earthquake", "An earthquake is a slip along a fault.",
                 "a sudden slip along a fault"),
            link("earthquake", "magnitude", "Magnitude describes an earthquake.",
                 "the energy released by an earthquake"),
            link("earthquake", "tsunami", "An earthquake can start a tsunami.",
                 "It can be started by a strong earthquake")],
         "acceptable_links": [
            link("stress", "earthquake", "Stress grows before the slip."),
            link("fault", "stress", "Stress grows where the rock is stuck."),
            link("magnitude", "tsunami", "Only strong earthquakes start one.")]},
    ),
    "final_music_paper": (
        "From Vibration to Harmony",
        ["""From Vibration to Harmony

1. Vibration
A vibration is a quick movement back and forth, for example of a guitar string.

2. Sound Waves
A sound wave is a vibration that travels through the air to the ear.""",
         """3. Frequency
Frequency is the number of vibrations in one second. It is measured in hertz.

4. Pitch
Pitch is how high or low a sound seems to a listener. A higher frequency gives a
higher pitch.

5. Loudness
The amplitude is the size of a vibration. A larger amplitude makes a sound
louder.""",
         """6. Intervals
An interval is the distance in pitch between two notes. In an octave the second
note has twice the frequency of the first.

7. Chords
A chord is made of three or more notes played together. Its character depends on
the intervals between the notes."""],
        {"concepts": [
            concept("vibration", 1, "A vibration is a quick movement back and forth",
                    ["vibrations"]),
            concept("sound-wave", 1, "A sound wave is a vibration", ["sound waves"]),
            concept("frequency", 2, "Frequency is the number of vibrations in one second."),
            concept("pitch", 2, "Pitch is how high or low a sound seems"),
            concept("amplitude", 2, "The amplitude is the size of a vibration."),
            concept("interval", 3, "An interval is the distance in pitch", ["intervals"]),
            concept("chord", 3, "A chord is made of three or more notes", ["chords"]),
            concept("loudness", 2, "makes a sound louder", (), False),
            concept("octave", 3, "In an octave the second note", (), False),
            concept("note", 3, "between two notes", ["notes"], False),
            concept("hertz", 2, "It is measured in hertz.", (), False)],
         "links": [
            link("vibration", "sound-wave", "A sound wave is a travelling vibration.",
                 "A sound wave is a vibration that travels"),
            link("vibration", "frequency", "Frequency counts vibrations.",
                 "Frequency is the number of vibrations"),
            link("frequency", "pitch", "Pitch follows the frequency.",
                 "A higher frequency gives a higher pitch."),
            link("vibration", "amplitude", "Amplitude is the size of a vibration.",
                 "The amplitude is the size of a vibration."),
            link("pitch", "interval", "An interval is a distance in pitch.",
                 "An interval is the distance in pitch"),
            link("interval", "chord", "Intervals give a chord its character.",
                 "Its character depends on the intervals")],
         "acceptable_links": [
            link("amplitude", "loudness", "A larger amplitude is louder."),
            link("vibration", "loudness", "Loudness comes from the vibration."),
            link("sound-wave", "loudness", "Loudness is a property of sound."),
            link("sound-wave", "frequency", "A sound wave has a frequency."),
            link("sound-wave", "pitch", "Pitch is heard in a sound."),
            link("sound-wave", "amplitude", "A sound wave has an amplitude."),
            link("interval", "octave", "An octave is an interval."),
            link("octave", "interval", "The octave is the example of an interval."),
            link("frequency", "octave", "An octave doubles the frequency."),
            link("note", "interval", "An interval lies between two notes."),
            link("note", "chord", "A chord is made of notes."),
            link("note", "octave", "An octave joins two notes."),
            link("pitch", "note", "A note has a pitch."),
            link("frequency", "hertz", "Hertz is the unit of frequency."),
            link("hertz", "frequency", "Frequency is measured in hertz.")]},
    ),
}


# Real papers (arXiv, CC BY 4.0). Their PDFs are not in the repository; the sources are in
# evaluation/week7-final/real-papers.json. Rules for these keys, fixed before any model ran:
# - only the paper's own models count, not results of other groups that it repeats;
# - the accuracy is the one the authors give as their result: on test data if they say so,
#   never a training or validation accuracy that stands next to it.
REAL = {
    "real_fake_news": (
        "2411.10713v1.pdf", "A Regularized LSTM Method for Detecting Fake News Articles",
        {"paper_answers": {
            "task": answer("fake news detection", 1, "reliable method for automated fake news detection",
                           ["detecting fake news", "detect fake news", "classify fake news"],
                           "contains"),
            "dataset": answer("fake-and-real-news-dataset", 2,
                              "We considered the fake-and-real-news-dataset", (), "contains"),
            "optimizer": answer("Adam", 4, "The Adam optimizer is employed")},
         "experiments": [
             {"model": answer("baseline LSTM", 4, "The baseline LSTM model achieved an accuracy", [
                 "LSTM", "LSTM network", "Long Short-Term Memory", "Long Short-Term Memory (LSTM)",
                 "Long Short-Term Memory (LSTM) network", "Model 1", "Model 1: LSTM network",
                 "reference model"]),
              "accuracy": answer("94%", 4, "The baseline LSTM model achieved an accuracy of 94%")},
             {"model": answer("Enhanced LSTM", 4, "Enhanced LSTM Model with Regularization", [
                 "Enhanced LSTM Model with Regularization", "Enhanced LSTM Model (Regularization)",
                 "Model 2", "Model 2: Enhanced LSTM with Regularization", "second model"]),
              "accuracy": answer("97%", 4, "accuracy to 97%")},
             {"model": answer("Optimized Deep Learning Model", 4, "Optimized Deep Learning Model:", [
                 "optimized model", "Model 3", "Model 3: Optimized Deep Learning Model",
                 "Optimized Deep Learning Model Architecture", "final model", "third model"]),
              "accuracy": answer("98%", 4, "achieved the highest accuracy of 98%")}]},
    ),
    "real_acoustic_scenes": (
        "2507.19557v1.pdf",
        "Joint Feature and Output Distillation for Low-complexity Acoustic Scene Classification",
        {"paper_answers": {
            "task": answer("acoustic scene classification", 1,
                           "Acoustic Scene Classification (ASC) aims to identify", ["ASC"], "contains"),
            "dataset": answer("TAU Urban Acoustic Scenes 2022 Mobile", 1,
                              "TAU Urban Acoustic Scenes 2022 Mobile dataset (development set)", (),
                              "contains")},
         # Both systems use the same small network, CP-Mobile, so that name is right as well.
         "experiments": [
             {"model": answer(name, 3, "S1 and S2 achieved 58.80% and 59.30% accuracy", [
                 "CP-Mobile", f"CP-Mobile ({name})", f"{name} (CP-Mobile)", f"Li NTU task1 {number}",
                 f"{name} (Li NTU task1 {number})", f"system {name}"]),
              "accuracy": answer(value, 3, "S1 and S2 achieved 58.80% and 59.30% accuracy", [short])}
             for name, number, value, short in (("S1", 1, "58.80%", "58.8%"),
                                                ("S2", 2, "59.30%", "59.3%"))],
         "absent": {"optimizer": "The report never names an optimizer."}},
    ),
    # The paper calls 90.45% and 88.78% its classification accuracies in the abstract, the
    # comparison and the conclusion, although its Table 1 lists them as training accuracies.
    "real_nepali_signs": (
        "2510.11243v1.pdf",
        ("Nepali Sign Language Characters Recognition: Dataset Development and "
         "Deep Learning Approaches"),
        {"paper_answers": {
            "task": answer("Nepali Sign Language Character Recognition", 2,
                           "custom dataset for Nepali Sign Language Character Recognition",
                           ["sign language recognition", "sign language classification",
                            "sign recognition", "NSL recognition", "NSL classification"], "contains"),
            "dataset": answer("Nepali Sign Language", 2, "a custom dataset for Nepali Sign Language",
                              ["NSL"], "contains"),
            "optimizer": answer("Adam", 4, "used the Adam optimizer")},
         "experiments": [
             {"model": answer("MobileNetV2", 5, "MobileNetV2 was more effective"),
              "accuracy": answer("90.45%", 5, "classification accuracy of 90.45%")},
             {"model": answer("ResNet50", 5, "compared to 88.78% for ResNet50"),
              "accuracy": answer("88.78%", 5, "compared to 88.78% for ResNet50")}]},
    ),
    # Table II also lists six results of other groups on the same dataset.
    "real_cat_breeds": (
        "2602.07534v1.pdf", "Fine-Grained Cat Breed Recognition with Global Context Vision Transformer",
        {"paper_answers": {
            "task": answer("cat breed classification", 1, "Cat breed classification is a challenging",
                           ["cat breed recognition", "cat breed identification",
                            "classifying cat breeds", "identification of cat breeds"], "contains"),
            "optimizer": answer("AdamW", 3, "the AdamW optimizer")},
         "experiments": [{
             "model": answer("GCViT-Tiny", 5, "Our GCViT-Tiny model achieved the highest test accuracy", [
                 "GCViT", "GCViT-Tiny (Transformer)", "Global Context Vision Transformer",
                 "Global Context Vision Transformer (GCViT)",
                 "Global Context Vision Transformer (GCViT) architecture-tiny"]),
             "dataset": answer("Oxford-IIIT Pet", 5, "on the Oxford-IIIT Pet dataset", (), "contains"),
             "accuracy": answer("92.00%", 5, "highest test accuracy of 92.00%", ["92%", "0.92"])}]},
    ),
    # The text only says about 90%; the exact values are fractions in Table 2.
    "real_galaxies": (
        "2606.08826v1.pdf",
        ("Classifying galaxies in the Galaxy10 DECals dataset using Inception and "
         "Residual CNNs"),
        {"paper_answers": {
            "task": answer("galaxy classification", 1, "galactic morphology, galaxy classification", [
                "classification of galaxies", "classifying galaxies", "classify galaxies",
                "classification of galaxy images", "galaxy image classification"], "contains"),
            "dataset": answer("Galaxy10 DECals", 1, "spatially-augmented Galaxy10 DECals dataset", (),
                              "contains"),
            "optimizer": answer("Adam", 2, "Adam optimizer")},
         "experiments": [
             {"model": answer("ResNet101", 3, "ResNet101 0.8944"),
              "accuracy": answer("0.8944", 3, "ResNet101 0.8944",
                                 ["89.44%", "89.4%", "89.5%", "90%"])},
             {"model": answer("InceptionV4", 3, "InceptionV4 0.8872"),
              "accuracy": answer("0.8872", 3, "InceptionV4 0.8872", ["88.72%", "88.7%", "90%"])}]},
    ),
}


def main(fixtures: Path = Path(__file__).parent) -> None:
    for kind, papers in (("extraction_eval", EXTRACTION), ("concept_eval", CONCEPTS)):
        folder = fixtures / kind / "final"
        folder.mkdir(parents=True, exist_ok=True)
        for name, (title, pages, key) in papers.items():
            write(folder, name, title, pages, {**LABEL, **key})
            print(f"Wrote {name}")
    folder = fixtures / "extraction_eval" / "real"
    folder.mkdir(parents=True, exist_ok=True)
    for name, (pdf, title, key) in REAL.items():
        full = {"schema_version": "1.0", **LABEL, "paper": pdf, "title": title, **key}
        (folder / f"{name}.gold.json").write_text(
            json.dumps(full, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote the key of {name}")


if __name__ == "__main__":
    main()
