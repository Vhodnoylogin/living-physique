"""Typed transport predicates; presentation labels are deliberately not normalized."""

def enum_is(actual, expected):
    """Compare a Papyrus enum while keeping its original spelling in evidence."""
    return isinstance(actual, str) and actual.casefold() == expected.casefold()
