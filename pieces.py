"""Piece objects for display (GUI images, text board) and for naming promotion choices.

Move generation does not use these: the rules live in position.py, which stores pieces as ints.
Chess.board[y, x] is a grid of these objects rebuilt after every move.
"""


class Piece:
    def __init__(self, color, x_pos, y_pos):
        self.color = color
        self.x_pos = x_pos
        self.y_pos = y_pos

    def display_name(self, end="\n"):
        print(f"{self.color} {type(self).__name__}", end=end)


class Rook(Piece):
    pass


class Bishop(Piece):
    pass


class Queen(Piece):
    pass


class Knight(Piece):
    pass


class King(Piece):
    pass


class Pawn(Piece):
    pass
