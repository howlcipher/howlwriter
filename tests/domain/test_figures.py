"""Which figures a sentence has, and which two spellings are the same figure."""

from decimal import Decimal

import pytest

from howlwriter.domain.figures import read_figures


def keys(sentence):
    return [figure.key for figure in read_figures(sentence)]


@pytest.mark.parametrize("one, other", [
    ("12 sites", "twelve sites"),
    ("342 sites", "three hundred and forty-two sites"),
    ("45,000 people", "45000 people"),
    ("2.5 million people", "two and a half million people"),
    ("36 eggs", "three dozen eggs"),
    ("0.75 litres", "zero point seven five litres"),
    ("1,000 ms", "one second"),
    ("90 minutes", "an hour and a half"),
    ("30 minutes", "half an hour"),
    ("14 days", "two weeks"),
    ("a fortnight later", "two weeks later"),
    ("2 years", "24 months"),
    ("a 45-minute test", "a test of 45 minutes"),
    ("two more weeks", "another two weeks"),
    ("1.5 km", "1,500 metres"),
    ("10½ feet", "10.5 ft"),
    ("5 mg", "0.005 grams"),
    ("30 GB", "30,000 MB"),
    ("100 Mbps", "100 megabits"),
    ("$5m", "5 million dollars"),
    ("$45,000", "forty-five thousand dollars"),
    ("20 °C", "20 degrees Celsius"),
    ("12%", "twelve per cent"),
    ("half of it", "50 percent of it"),
    ("two-thirds of it", "two thirds of it"),
    ("a quarter of it", "25% of it"),
    ("it doubled", "twice as many"),
    ("the 3rd test", "the third test"),
    ("at 3 p.m.", "at 15:00"),
    ("at noon", "at 12:00"),
    ("in 2016-17", "in 2016\u201317"),
    ("10 to 20 percent", "10 percent to 20 percent"),
    ("a pair of pumps", "two pumps"),
    ("1/2 of it", "half of it"),
    ("a score of 7/10", "70 percent"),
])
def test_two_spellings_of_one_figure(one, other):
    assert keys(one) == keys(other) != []


@pytest.mark.parametrize("sentence, expected", [
    ("Two-thirds of it is water.", "66.7 percent"),
    ("Three quarters agreed, one third of them loudly.", "75 percent, 33.3 percent"),
    ("Sales fell by a third.", "33.3 percent"),
    ("A third of them left.", "33.3 percent"),
    ("A third party helped.", "3 ordinal"),
    ("The first quarter was good.", "1 ordinal"),
    ("It takes a quarter of the time.", "25 percent"),
    ("It takes half a day.", "43200 time"),
    ("Half of the 800 letters came back.", "50 percent, 800"),
    ("They sold half an apple.", "50 percent"),
    ("It took an hour and a half.", "5400 time"),
    ("Wait two and a half hours.", "9000 time"),
    ("Wait two and a quarter hours.", "8100 time"),
    ("Sixty seconds are enough.", "60 time"),
    ("Every second day it rained.", ""),
    ("A second reason is the price.", "2 ordinal"),
    ("One hundred and five came.", "105"),
    ("Two hundred thousand and fifty came.", "200050"),
    ("A hundred and more came.", "100"),
    ("A dozen eggs and five hens.", "12, 5"),
    ("Forty-five of ninety.", "45, 90"),
    ("It scored twenty twenty.", "20, 20"),
    ("It costs three point one four euros.", "3.14 eur"),
    ("At this point five people left.", "5"),
    ("Dozens of birds and thousands of ants.", "12 rough, 1000 rough"),
    ("In the 1990s, before 1998.", "1990 decade, 1998 year"),
    ("A shaft of 1990 m.", "1990 metre"),
    ("10-20 km or 3 to 4 miles", "10000 metre, 20000 metre, 15840 foot, 21120 foot"),
    ("Between 2019 and 2021", "2019 year, 2021 year"),
    ("2 and 3", "2, 3"),
    ("From 5 to 1990", "5, 1990 year"),
    ("The 21st century, the 2nd place", "21 ordinal, 2 ordinal"),
    ("Ten times and three-fold", "10 times, 3 times"),
    ("5 basis points, 5 percentage points, 5 percent points", "5 basis, 5 points, 5 points"),
    ("5 square metres, 5 cubic feet, 5 square", "5 square metre, 5 cubic foot, 5"),
    ("5m people and 5 m of rope", "5000000, 5 metre"),
    ("$5 million, US$5, 5 USD and 5 dollars", "5000000 usd, 5 usd, 5 usd, 5 usd"),
    ("7 straight hours, 5 consecutive wins, 3 other", "25200 time, 5, 3"),
    ("A 12-page report and a 45-minute talk", "12, 2700 time"),
    ("Zero errors", "0"),
    ("-5 is not a-5.", "-5, 5"),
    ("9:30, 9.30 pm, 12 am, 12 pm, 3 p.m. and midnight", "570 clock, 1290 clock, 0 clock, 720 clock, 900 clock, 0 clock"),
    ("On 2024-05-06, in 2016/17", "20240506 date, 2016 year, 2017 year"),
    ("5½ or 2¼ or 1¾ cups", "5.5, 2.25, 1.75"),
    ("Another month, a week later, and within a year", "1 month, 604800 time, 12 month"),
    ("Once a month", ""),
    ("It is within a mile of the sea.", ""),
    ("A week is over", ""),
    ("Several hundred came.", ""),
    ("They cost $3 per dozen.", "3 usd, 12"),
    ("At ten past five they left.", "10, 5"),
    ("In two hundred days five men came.", "17280000 time, 5"),
    ("They left, and a half of it was gone.", "50 percent"),
    ("From 2016-2019 it rose.", "2016 year, 2019 year"),
    ("2000 more people came.", "2000"),
    ("It waits 5 s in the 80s.", "5 time, 80 decade"),
    ("Half the minutes were lost.", "50 percent"),
    ("He got a five.", "5"),
    ("She came second.", "2 ordinal"),
    ("No two are alike.", "2"),
    ("5 to 6 million people, 2 or 3 km", "5000000, 6000000, 2000 metre, 3000 metre"),
    ("One to two hundred metres", "100 metre, 200 metre"),
    ("In 5 and 2019", "5, 2019 year"),
    ("The pair left.", "2"),
    ("It doubled, then halved.", "2 times, 0.5 times"),
    ("3/4 of it, 1/3 of it and 99/100", "75 percent, 33.3 percent, 99 percent"),
    ("The ports 80/443, a vote of 5/4, 0/10 and 5.4/10", "80, 443, 5, 4, 0 percent, 5.4, 10"),
    ("Open 24/7 on 07/01/2018 and and/or", ""),
])
def test_what_a_figure_measures(sentence, expected):
    assert ", ".join(f"{value:f} {unit}".strip() for unit, value in keys(sentence)) == expected


@pytest.mark.parametrize("one, other", [
    ("5 mg", "5 g"),
    ("5 Mb", "5 MB"),
    ("5 GB", "5 TB"),
    ("$5", "\u20ac5"),
    ("2 percent", "2 percentage points"),
    ("20 basis points", "20 percent"),
    ("the second test", "two tests"),
    ("three times", "three percent"),
    ("3 m", "3 square metres"),
    ("6 months", "6 weeks"),
    ("20 \u00b0C", "20 \u00b0F"),
    ("9 a.m.", "9 p.m."),
    ("2021-03-04", "2021-04-03"),
    ("-4 degrees", "4 degrees"),
])
def test_two_figures(one, other):
    assert len(keys(one)) == len(keys(other)) == 1
    assert keys(one) != keys(other)


@pytest.mark.parametrize("sentence", [
    # Names and identifiers.
    "The patch closes CVE-2021-44228.", "Upgrade to 2.15.0.", "Use SHA-256 and base64.", "Regulation 2016/679 applies.",
    "It was shut on 07/01/2018.",
    # Words that only sometimes are figures.
    "No one came.", "Everyone agreed, and anyone can join.", "Wait a second.", "It runs once a week.",
    "Hundreds came.", "It is a quarterly report.",
])
def test_what_is_no_figure(sentence):
    assert keys(sentence) == []


@pytest.mark.parametrize("sentence, weak", [
    ("One of the reasons is the price.", True),
    ("The two texts differ.", True),
    ("It ends within a week.", True),
    ("It has 2 parts.", False),
    ("The twelve texts differ.", False),
    ("It took two weeks.", False),
    ("It is two point five", False),
    ("It fell by two percent.", False),
    ("It fell by a quarter of it.", False),
    ("The third test failed.", True),
    ("The fourth test failed.", False),
    ("Three tests failed.", True),
    ("Zero tests failed.", True),
    ("Four tests failed.", False),
    ("An hour and a half went by.", False),
    ("It fell by a quarter.", True),
])
def test_a_word_that_often_is_no_figure_is_marked(sentence, weak):
    assert [figure.weak for figure in read_figures(sentence)] == [weak]


@pytest.mark.parametrize("sentence, texts", [
    ("A ten-page report", ["ten"]), ("A 12-page report", ["12"]), ("Five and six", ["Five", "six"]),
    ("One hundred and more", ["One hundred"]), ("A ten point lead", ["ten"]), ("5 consecutive wins", ["5"]),
    ("5 in all", ["5"]), ("5 \u20ac", ["5 \u20ac"]), ("It is good - five came", ["five"]), ("Only two -", ["two"]),
    ("It took an hour and a half", ["an hour and a half"]), ("Two-thirds of it", ["Two-thirds"]),
    ("7 straight hours", ["7 straight hours"]), ("Half a day", ["Half a day"]), ("The 21st time", ["21st"]),
])
def test_the_text_of_a_figure(sentence, texts):
    assert [figure.text for figure in read_figures(sentence)] == texts


def test_the_place_of_a_figure():
    sentence = "By 2019, about 12 percent of the 3.5 million homes had one."
    figures = read_figures(sentence)
    assert [sentence[figure.start:figure.end] for figure in figures] == [figure.text for figure in figures]
    assert [(figure.text, *figure.key) for figure in figures] == [
        ("2019", "year", 2019), ("12 percent", "percent", 12), ("3.5 million", "", Decimal("3500000")), ("one", "", 1)]
