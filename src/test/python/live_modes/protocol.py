"""Typed transport predicates; presentation labels are deliberately not normalized."""

def enum_is(actual, expected):
    """Compare a Papyrus enum while keeping its original spelling in evidence."""
    return isinstance(actual, str) and actual.casefold() == expected.casefold()


def queued_result(value):
    """Only typed False proves no queue admission and permits a bounded retry."""
    if type(value) is not bool:
        raise ValueError("Queue request lacks a typed admission result; no retry")
    return value
