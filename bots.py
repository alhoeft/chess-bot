"""Bot strategies. A bot has choose_move(game, time_limit=None) -> move, where game is a
game.Chess and the move is a position.py move int (play it with game.push_move(move))."""
import random

from search import Searcher

DEFAULT_MOVE_TIME = 5.0  # seconds per move when the caller gives no budget
MAX_MOVE_TIME = 50.0  # hard cap: the goal is to stay under 60 s per move


class RandomBot:
    def __init__(self, rng=None):
        self.rng = rng or random.Random()

    def choose_move(self, game, time_limit=None):
        moves = game.position.legal_moves()
        if not moves:
            raise ValueError("Cannot choose a move: no legal moves")
        return self.rng.choice(moves)


class SearchBot:
    """Alpha-beta search (search.py) with iterative deepening inside a time budget."""

    def __init__(self, move_time=DEFAULT_MOVE_TIME, max_depth=64):
        self.move_time = move_time
        self.max_depth = max_depth
        self.searcher = Searcher()
        self.last_score = 0
        self.last_depth = 0

    def choose_move(self, game, time_limit=None, info=None, soft_limit=None, max_depth=None):
        """time_limit is the hard limit in seconds; soft_limit the usual time to spend
        (default: half of time_limit, shortened or extended by search.time_scale());
        max_depth overrides the bot's own depth limit for this move."""
        budget = min(time_limit if time_limit is not None else self.move_time, MAX_MOVE_TIME)
        # Search a copy so the caller's game can't change under the search (the GUI runs it in a thread).
        move, score, depth = self.searcher.search(
            game.position.copy(), budget, max_depth or self.max_depth, info, soft_limit)
        if move is None:
            raise ValueError("Cannot choose a move: no legal moves")
        self.last_score, self.last_depth = score, depth
        return move

    def stop(self):
        self.searcher.stop()

    def new_game(self):
        self.searcher.new_game()
