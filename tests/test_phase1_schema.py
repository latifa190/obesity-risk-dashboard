import pytest

import schema


def test_encoding_matches_hand_computed_vector(example_answers):
    # Expected by hand, in FEATURE_ORDER:
    # age gender famhist favc fcvc ncp caec smoke ch2o scc calc mtrans tue faf
    assert schema.encode_features(example_answers) == \
        [23.0, 0, 1, 1, 2, 3, 1, 0, 2, 0, 1, 3, 1, 1]


def test_order_is_independent_of_dict_order(example_answers):
    shuffled = dict(reversed(list(example_answers.items())))
    assert schema.encode_features(shuffled) == schema.encode_features(example_answers)


@pytest.mark.parametrize("field,bad", [("fcvc", 0), ("fcvc", 2.5), ("mtrans", 9),
                                       ("age", 5), ("age", "abc"), ("gender", None)])
def test_invalid_values_rejected(example_answers, field, bad):
    example_answers[field] = bad
    with pytest.raises(schema.SchemaError):
        schema.encode_features(example_answers)


def test_every_feature_has_options_and_labels():
    for f in schema.FEATURE_ORDER:
        assert f in schema.DISPLAY_NAMES and f in schema.QUESTIONS
        assert f == "age" or f in schema.OPTIONS
    assert schema.ABLATION_GROUPS["M5"] == schema.FEATURE_ORDER
