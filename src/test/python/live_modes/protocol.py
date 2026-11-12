"""Typed transport predicates; presentation labels are deliberately not normalized."""
import math


def gfx_integer(value, lower, upper, field):
    """Read a finite integral ActionScript Number without coercing bad data."""
    if (type(value) not in (int, float) or not lower <= value <= upper
            or not math.isfinite(value) or int(value) != value):
        raise ValueError('Invalid finite integral GFx field: ' + field)
    return int(value)

def enum_is(actual, expected):
    """Compare a Papyrus enum while keeping its original spelling in evidence."""
    return isinstance(actual, str) and actual.casefold() == expected.casefold()


def queued_result(value):
    """Only typed False proves no queue admission and permits a bounded retry."""
    if type(value) is not bool:
        raise ValueError("Queue request lacks a typed admission result; no retry")
    return value
