from bmidub.text import count_letters, letter_budget, normalize_ja, similarity


def test_normalize_ignores_punctuation_width_and_spaces():
    assert normalize_ja("ＡＢＣ、 すごい！") == "abcすごい"


def test_similarity():
    assert similarity("すごいドリフトだ", "すごい、ドリフトだ！") == 1.0
    assert similarity("", "") == 1.0
    assert similarity("すごい", "") == 0.0
    assert similarity("すごいドリフトだ", "まったく違う") < 0.3


def test_count_letters_skips_spaces_and_punctuation():
    assert count_letters("Вот это дрифт!") == 11


def test_letter_budget():
    assert letter_budget(2.0, 12) == 24
    assert letter_budget(0.01, 12) == 1
