"""Typed transport predicates; presentation labels are deliberately not normalized."""
import math


def gfx_integer(value, lower, upper, field):
    """Read a finite integral ActionScript Number without coercing bad data."""
    if (type(value) not in (int, float) or not lower <= value <= upper
            or not math.isfinite(value) or int(value) != value):
        raise ValueError('Invalid finite integral GFx field: ' + field)
    return int(value)


def mcm_ready(value):
    """SkyUI6.11 ConfigPanel enum: READY0, waits1..7, DIALOG8; not flags.

    The installed/pinned configpanel.swf adds WAIT_FOR_INPUT_DATA5 compared with
    the older retained primary source. A known busy state must keep polling;
    only READY permits the next UI action. No type coercion or wider wait.
    """
    return gfx_integer(value, 0, 8, 'MCM _state') == 0


def enum_is(actual, expected):
    """Compare a Papyrus enum while keeping its original spelling in evidence."""
    return isinstance(actual, str) and actual.casefold() == expected.casefold()


def queued_result(value):
    """Only typed False proves no queue admission and permits a bounded retry."""
    if type(value) is not bool:
        raise ValueError("Queue request lacks a typed admission result; no retry")
    return value
