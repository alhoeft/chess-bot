import numpy as np

from pieces import Bishop, King, Knight, Pawn, Queen, Rook
from position import (
    BISHOP, BLACK, KING, KNIGHT, PAWN, QUEEN, ROOK, START_FEN, WHITE,
    Position, coords, square,
)

PIECE_CLASSES = {PAWN: Pawn, KNIGHT: Knight, BISHOP: Bishop, ROOK: Rook, QUEEN: Queen, KING: King}
PROMOTION_CODES = {Queen: QUEEN, Rook: ROOK, Bishop: BISHOP, Knight: KNIGHT}
COLOR_NAMES = {WHITE: "white", BLACK: "black"}
SIDES = {"white": WHITE, "black": BLACK}


class Chess:
    """Game wrapper used by the GUI, the text game and uci.py.

    The rules live in position.Position (fast integer board with make/unmake). This class
    keeps the friendlier (x, y) interface and a `board[y, x]` grid of Piece objects for display.
    """

    BOARD_SIZE = 8
    FILES = "abcdefgh"

    def __init__(self, fen=START_FEN):
        self.position = Position(fen)
        self._refresh_board()

    @classmethod
    def from_fen(cls, fen):
        return cls(fen)

    def to_fen(self):
        return self.position.fen()

    @property
    def turn(self):
        return COLOR_NAMES[self.position.side]

    @property
    def en_passant_target(self):
        return coords(self.position.ep) if self.position.ep else None

    def _refresh_board(self):
        """Rebuild the board[y, x] grid of Piece objects from the fast position."""
        self.board = np.full((self.BOARD_SIZE, self.BOARD_SIZE), None, dtype=object)
        squares = self.position.board
        for y in range(self.BOARD_SIZE):
            for x in range(self.BOARD_SIZE):
                code = squares[square(x, y)]
                if code:
                    color = "white" if code > 0 else "black"
                    self.board[y, x] = PIECE_CLASSES[abs(code)](color, x, y)

    def all_legal_moves(self):
        """Every legal move for the side to move as (old_x, old_y, new_x, new_y).
        A promotion appears once; push() picks the piece."""
        moves = []
        for move in self.position.legal_moves():
            if move >> 14 & 7 in (0, QUEEN):
                moves.append(coords(move & 127) + coords(move >> 7 & 127))
        return moves

    def legal_moves(self, x, y):
        """Legal destination squares (new_x, new_y) for the piece on (x, y)."""
        from_sq = square(x, y)
        destinations = []
        for move in self.position.legal_moves():
            if move & 127 == from_sq and move >> 14 & 7 in (0, QUEEN):
                destinations.append(coords(move >> 7 & 127))
        return destinations

    def valid_move(self, old_x, old_y, new_x, new_y):
        return self.position.find_move(square(old_x, old_y), square(new_x, new_y)) is not None

    def is_promotion(self, old_x, old_y, new_x, new_y):
        piece = self.board[old_y, old_x]
        last_row = 7 if piece.color == "white" else 0
        return isinstance(piece, Pawn) and new_y == last_row

    def find_move(self, old_x, old_y, new_x, new_y, promote_to=None):
        """The legal position.py move int between two squares, or None. promote_to as in push()."""
        promotion = PROMOTION_CODES.get(promote_to, QUEEN)
        return self.position.find_move(square(old_x, old_y), square(new_x, new_y), promotion)

    def push(self, old_x, old_y, new_x, new_y, promote_to=None):
        """Make a legal move and hand the turn to the other side.
        promote_to is a piece class (Queen, Rook, Bishop, Knight); queen if None."""
        move = self.find_move(old_x, old_y, new_x, new_y, promote_to)
        if move is None:
            raise ValueError(f"Illegal move {(old_x, old_y, new_x, new_y)}")
        self.position.make(move)
        self._refresh_board()

    def push_move(self, move):
        """Make a legal move given as a position.py move int (what bots return)."""
        if move not in self.position.legal_moves():
            raise ValueError(f"Illegal move {move}")
        self.position.make(move)
        self._refresh_board()

    def is_square_attacked(self, x, y, by_color):
        return self.position.is_attacked(square(x, y), SIDES[by_color])

    def find_king(self, color):
        king_sq = self.position.kings[SIDES[color]]
        return coords(king_sq) if king_sq else None

    def parse_square(self, text):
        if len(text) != 2:
            return None
        file, rank = text[0].lower(), text[1]
        if file not in self.FILES or rank not in "12345678":
            return None
        return self.FILES.index(file), int(rank) - 1

    def display_board(self):
        for row in range(self.BOARD_SIZE):
            for col in range(self.BOARD_SIZE):
                piece = self.board[row, col]
                if piece is None:
                    print("empty", end=" ")
                else:
                    piece.display_name(end=" ")
            print()

    def winning_eval(self):
        """Text result if the game is over (checkmate, stalemate or a draw rule), else None."""
        if self.position.legal_moves():
            if self.position.is_repetition(2):
                return "draw by threefold repetition"
            if self.position.halfmove >= 100:
                return "draw by the 50-move rule"
            if self.insufficient_material():
                return "draw by insufficient material"
            return None
        enemy = "black" if self.turn == "white" else "white"
        if self.position.in_check():
            return f"{enemy} wins by checkmate"
        return "draw by stalemate"

    def insufficient_material(self):
        """True if neither side can mate: only kings, plus at most one knight or bishop in total."""
        pieces = [abs(code) for code in self.position.board if code and code != 7]
        minors = [piece for piece in pieces if piece != KING]
        return not minors or (len(minors) == 1 and minors[0] in (KNIGHT, BISHOP))

    def has_legal_moves(self, color=None):
        if color is not None and SIDES[color] != self.position.side:
            raise ValueError("has_legal_moves only works for the side to move")
        return bool(self.position.legal_moves())

    def play(self):
        promotion_choices = {"q": Queen, "r": Rook, "b": Bishop, "n": Knight}

        while True:
            self.display_board()
            print(f"{self.turn} to move")
            text = input("Enter move (e.g. e2 e4), or 'quit': ").strip()

            if text.lower() == "quit":
                break

            parts = text.split()
            if len(parts) != 2:
                print("Please enter two squares, like: e2 e4")
                continue

            start = self.parse_square(parts[0])
            end = self.parse_square(parts[1])
            if start is None or end is None:
                print("Squares must be a-h followed by 1-8, like: e2")
                continue

            old_x, old_y = start
            new_x, new_y = end

            if not self.valid_move(old_x, old_y, new_x, new_y):
                print("Illegal move, try again.")
                continue

            promote_to = None
            if self.is_promotion(old_x, old_y, new_x, new_y):
                choice = input("Promote to (q, r, b, n): ").strip().lower()
                promote_to = promotion_choices.get(choice, Queen)

            self.push(old_x, old_y, new_x, new_y, promote_to)

            result = self.winning_eval()
            if result is not None:
                self.display_board()
                print(result)
                break

            if self.position.in_check():
                print("Check!")


if __name__ == "__main__":
    game = Chess()
    game.play()
