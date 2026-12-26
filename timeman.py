"""Time management: how long to think about a move.

SearchLimits describes what the caller allows for one move, in seconds and in the bot's own
terms, so nothing here depends on UCI. time_budget() turns it into the soft and hard limits
that search.Searcher.search() takes.
"""
from dataclasses import dataclass

from bots import DEFAULT_MOVE_TIME, MAX_MOVE_TIME

MOVE_OVERHEAD = 0.05  # seconds kept back per move for process and GUI lag
DEFAULT_MOVES_TO_GO = 30  # moves left to plan for when the caller doesn't say


@dataclass
class SearchLimits:
    """Limits for one move, for the side to move. None means "not given"."""
    move_time: float | None = None  # think this many seconds
    remaining: float | None = None  # seconds left on our clock
    increment: float = 0.0  # seconds added to our clock per move
    moves_to_go: int | None = None  # moves until the next time control
    depth: int | None = None  # stop after this many plies
    nodes: int | None = None  # only means "no time limit was asked for"; nodes are not counted
    infinite: bool = False  # think until stopped (still capped at MAX_MOVE_TIME)


def time_budget(limits, overhead=MOVE_OVERHEAD):
    """(soft, hard) seconds to think within limits.

    hard is never exceeded (the search aborts at it) and is always at most MAX_MOVE_TIME,
    under the 60 s goal. soft is the usual time to spend: the search starts no new iteration
    after it, scaled by how stable the best move is (search.time_scale()).

    With a clock, a move gets about remaining / moves_to_go (30 when not given) plus 3/4 of the
    increment as its soft limit, and up to 4 times that as its hard limit, but never more than
    a third of the clock (or 3/4 of it on the last move before the next time control).
    """
    no_time_asked = limits.remaining is None and (limits.depth is not None or limits.nodes is not None)
    if limits.move_time is not None:
        hard = limits.move_time - overhead
        soft = hard * 0.5
    elif limits.infinite or no_time_asked:
        soft = hard = MAX_MOVE_TIME
    elif limits.remaining is not None:
        remaining = max(limits.remaining - overhead, 0)
        moves_to_go = DEFAULT_MOVES_TO_GO if limits.moves_to_go is None else max(limits.moves_to_go, 1)
        base = remaining / moves_to_go + limits.increment * 0.75
        cap = remaining * (0.75 if moves_to_go == 1 else 1 / 3)
        hard = min(base * 4, cap)
        soft = min(base, hard)
    else:
        hard = DEFAULT_MOVE_TIME
        soft = hard * 0.5
    hard = max(0.01, min(hard, MAX_MOVE_TIME))
    soft = max(0.005, min(soft, hard))
    return soft, hard
