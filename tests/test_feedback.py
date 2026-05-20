import pytest

from votee_guesser.feedback import (
    FeedbackError,
    FeedbackItem,
    filter_candidates,
    is_solved,
    parse_feedback,
)


def test_parse_feedback_accepts_valid_api_payload():
    payload = [
        {'slot': 0, 'guess': 'c', 'result': 'correct'},
        {'slot': 1, 'guess': 'r', 'result': 'present'},
        {'slot': 2, 'guess': 'a', 'result': 'absent'},
    ]

    feedback = parse_feedback(payload)

    assert feedback == (
        FeedbackItem(slot=0, letter='c', result='correct'),
        FeedbackItem(slot=1, letter='r', result='present'),
        FeedbackItem(slot=2, letter='a', result='absent'),
    )


def test_parse_feedback_rejects_unexpected_schema():
    payload = [{'slot': 0, 'guess': 'c'}]

    with pytest.raises(FeedbackError, match='unexpected feedback item'):
        parse_feedback(payload)


def test_is_solved_requires_every_slot_to_be_correct():
    solved = parse_feedback([
        {'slot': 0, 'guess': 'c', 'result': 'correct'},
        {'slot': 1, 'guess': 'r', 'result': 'correct'},
    ])
    partial = parse_feedback([
        {'slot': 0, 'guess': 'c', 'result': 'correct'},
        {'slot': 1, 'guess': 'r', 'result': 'present'},
    ])

    assert is_solved(solved)
    assert not is_solved(partial)


def test_filter_candidates_applies_correct_present_and_absent_rules():
    feedback = parse_feedback([
        {'slot': 0, 'guess': 'c', 'result': 'correct'},
        {'slot': 1, 'guess': 'r', 'result': 'present'},
        {'slot': 2, 'guess': 'a', 'result': 'absent'},
        {'slot': 3, 'guess': 'n', 'result': 'absent'},
        {'slot': 4, 'guess': 'e', 'result': 'correct'},
    ])

    remaining = filter_candidates(['crane', 'cider', 'crepe', 'curee', 'croue'], feedback)

    assert remaining == ['curee']


def test_filter_candidates_respects_duplicate_letter_counts():
    feedback = parse_feedback([
        {'slot': 0, 'guess': 'a', 'result': 'correct'},
        {'slot': 1, 'guess': 'l', 'result': 'absent'},
        {'slot': 2, 'guess': 'l', 'result': 'present'},
        {'slot': 3, 'guess': 'e', 'result': 'absent'},
        {'slot': 4, 'guess': 'y', 'result': 'correct'},
    ])

    remaining = filter_candidates(['alloy', 'aptly', 'amply', 'apply', 'addle'], feedback)

    assert remaining == ['aptly', 'amply', 'apply']


def test_filter_candidates_returns_empty_list_when_no_valid_options_remain():
    feedback = parse_feedback([
        {'slot': 0, 'guess': 'z', 'result': 'correct'},
        {'slot': 1, 'guess': 'z', 'result': 'correct'},
    ])

    assert filter_candidates(['apple', 'other'], feedback) == []
