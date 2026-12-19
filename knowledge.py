"""Pre-computed knowledge the bot can use before searching: an opening book and endgame tablebases.

- Opening book: a Polyglot .bin file (default data/book.bin, or $CHESS_BOT_BOOK).
- Endgame tablebases: a folder of Syzygy .rtbw/.rtbz files (default data/syzygy, or $CHESS_BOT_SYZYGY).

Missing files just switch that part off. See data/README.md for where to download them.
Uses the python-chess library (pip install chess) for reading both formats.
"""
import os
import random
from pathlib import Path

import chess
import chess.polyglot
import chess.syzygy

from pieces import Bishop, Knight, Queen, Rook

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_BOOK = REPO_ROOT / "data" / "book.bin"
DEFAULT_SYZYGY = REPO_ROOT / "data" / "syzygy"
PROMOTION_CLASSES = {chess.QUEEN: Queen, chess.ROOK: Rook, chess.BISHOP: Bishop, chess.KNIGHT: Knight}


def to_board(game):
    """Convert our Chess game to a python-chess Board."""
    return chess.Board(game.to_fen())


def to_our_move(move):
    """python-chess Move -> ((old_x, old_y, new_x, new_y), promote_to class or None)."""
    our_move = (
        chess.square_file(move.from_square),
        chess.square_rank(move.from_square),
        chess.square_file(move.to_square),
        chess.square_rank(move.to_square),
    )
    return our_move, PROMOTION_CLASSES.get(move.promotion)


class Knowledge:
    def __init__(self, book_path=None, syzygy_path=None, rng=None):
        self.rng = rng or random.Random()
        self.book = None
        self.tablebase = None
        self.max_pieces = 0

        book_path = Path(book_path or os.environ.get("CHESS_BOT_BOOK", DEFAULT_BOOK))
        if book_path.is_file():
            self.book = chess.polyglot.open_reader(book_path)

        self.open_tablebase(syzygy_path or os.environ.get("CHESS_BOT_SYZYGY", DEFAULT_SYZYGY))

    def open_tablebase(self, syzygy_path):
        """Use the Syzygy tables in syzygy_path; an empty or missing folder switches them off."""
        if self.tablebase is not None:
            self.tablebase.close()
        self.tablebase = None
        self.max_pieces = 0
        if not syzygy_path:
            return
        syzygy_path = Path(syzygy_path)
        if syzygy_path.is_dir():
            # File names list the pieces, e.g. KQvK.rtbw is a 3-piece table.
            sizes = [len(path.stem) - 1 for path in syzygy_path.glob("*.rtbw")]
            if sizes:
                self.tablebase = chess.syzygy.open_tablebase(str(syzygy_path))
                self.max_pieces = max(sizes)

    def close(self):
        if self.book is not None:
            self.book.close()
        if self.tablebase is not None:
            self.tablebase.close()

    def lookup(self, game, use_book=True):
        """Return (move, promote_to, source) from the book or tablebase, or None to search normally.
        use_book=False skips the opening book (e.g. in test matches that use an opening suite)."""
        board = to_board(game)
        move = self.book_move(board) if use_book else None
        source = "book"
        if move is None:
            move = self.tablebase_move(board)
            source = "tablebase"
        if move is None:
            return None
        our_move, promote_to = to_our_move(move)
        return our_move, promote_to, source

    def book_move(self, board):
        if self.book is None:
            return None
        try:
            # Picks among the book's moves in proportion to their weights, so games vary.
            return self.book.weighted_choice(board, random=self.rng).move
        except IndexError:
            return None

    def tablebase_move(self, board):
        if self.tablebase is None or chess.popcount(board.occupied) > self.max_pieces:
            return None
        best_move, best_key = None, None
        try:
            for move in board.legal_moves:
                board.push(move)
                if board.is_checkmate():
                    board.pop()
                    return move
                # Scores are from the opponent's point of view after our move.
                wdl = -self.tablebase.probe_wdl(board)
                dtz = self.tablebase.probe_dtz(board)
                board.pop()
                # Prefer the best result; when winning, the fastest route to a capture or pawn move
                # (smallest |dtz|); when losing, the slowest.
                key = (wdl, -abs(dtz) if wdl > 0 else abs(dtz))
                if best_key is None or key > best_key:
                    best_move, best_key = move, key
        except (KeyError, chess.syzygy.MissingTableError):
            return None
        return best_move
