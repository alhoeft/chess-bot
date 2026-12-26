"""The complete player: opening book and tablebases first, then the bot's search.

Player knows nothing about UCI. uci.UCIEngine adapts it to that protocol.
"""
from bots import SearchBot
from knowledge import Knowledge
from timeman import MOVE_OVERHEAD, SearchLimits, time_budget


class Player:
    def __init__(self, bot=None, knowledge=None):
        self.bot = bot or SearchBot()
        self.knowledge = knowledge or Knowledge()
        self.use_book = True
        self.move_overhead = MOVE_OVERHEAD  # seconds kept back per move for lag

    def choose_move(self, game, limits=None, info=None):
        """Return (move, source): a position.py move int and "book", "tablebase" or "search".
        move is None if there are no legal moves. info is called with a dict after each
        finished search iteration (see Searcher.search())."""
        if not game.position.legal_moves():
            return None, None
        known = self.knowledge.lookup(game, use_book=self.use_book)
        if known is not None:
            squares, promote_to, source = known
            return game.find_move(*squares, promote_to), source
        return self.search(game, limits or SearchLimits(), info), "search"

    def search(self, game, limits, info=None):
        soft, hard = time_budget(limits, self.move_overhead)
        if isinstance(self.bot, SearchBot):
            return self.bot.choose_move(game, hard, info=info, soft_limit=soft, max_depth=limits.depth)
        return self.bot.choose_move(game, hard)

    def open_tablebase(self, path):
        """Use the Syzygy tables in path; an empty path switches them off."""
        self.knowledge.open_tablebase(path)

    def new_game(self):
        if hasattr(self.bot, "new_game"):
            self.bot.new_game()

    def stop(self):
        """Ask a running search to finish now with its best move so far."""
        if hasattr(self.bot, "stop"):
            self.bot.stop()
