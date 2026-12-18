"""Move generation must match published perft counts.

Depths are kept small so the suite runs in a few seconds; run perft.py for deeper checks.
Reference: https://www.chessprogramming.org/Perft_Results
"""
import unittest

from game import Chess
from position import START_FEN, Position, perft

KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
POSITION_3 = "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"
POSITION_4 = "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1"
POSITION_4_MIRRORED = "r2q1rk1/pP1p2pp/Q4n2/bbp1p3/Np6/1B3NBn/pPPP1PPP/R3K2R b KQ - 0 1"
POSITION_5 = "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8"
POSITION_6 = "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10"


class PerftTest(unittest.TestCase):
    def check(self, fen, expected_by_depth):
        position = Position(fen)
        for depth, expected in expected_by_depth.items():
            with self.subTest(depth=depth):
                self.assertEqual(perft(position, depth), expected)
        # make/unmake must leave the position exactly as it was.
        self.assertEqual(position.fen(), Position(fen).fen())
        self.assertEqual(position.history, [])

    def test_start_position(self):
        self.check(START_FEN, {1: 20, 2: 400, 3: 8902, 4: 197281})

    def test_kiwipete_castling_en_passant_promotion(self):
        self.check(KIWIPETE, {1: 48, 2: 2039, 3: 97862})

    def test_position_3_endgame_pins_and_en_passant(self):
        self.check(POSITION_3, {1: 14, 2: 191, 3: 2812, 4: 43238})

    def test_position_4_promotions_and_checks(self):
        self.check(POSITION_4, {1: 6, 2: 264, 3: 9467})
        self.check(POSITION_4_MIRRORED, {1: 6, 2: 264, 3: 9467})

    def test_position_5(self):
        self.check(POSITION_5, {1: 44, 2: 1486, 3: 62379})

    def test_position_6(self):
        self.check(POSITION_6, {1: 46, 2: 2079, 3: 89890})


class ChessWrapperTest(unittest.TestCase):
    """The (x, y) interface used by the GUI, the text game and uci.py."""

    def test_start_moves(self):
        game = Chess()
        self.assertEqual(len(game.all_legal_moves()), 20)
        self.assertEqual(sorted(game.legal_moves(6, 0)), [(5, 2), (7, 2)])

    def test_promotion_listed_once_and_underpromotion(self):
        game = Chess.from_fen("7k/P7/8/8/8/8/8/K7 w - - 0 1")
        self.assertEqual(game.legal_moves(0, 6), [(0, 7)])
        from pieces import Knight
        game.push(0, 6, 0, 7, Knight)
        self.assertEqual(type(game.board[7, 0]).__name__, "Knight")

    def test_en_passant_and_castling(self):
        game = Chess.from_fen("r3k2r/8/8/3pP3/8/8/8/R3K2R w KQkq d6 0 1")
        self.assertIn((3, 5), game.legal_moves(4, 4))
        game.push(4, 4, 3, 5)  # exd6 e.p.
        self.assertIsNone(game.board[4, 3])
        game.push(4, 7, 2, 7)  # black castles queenside
        self.assertEqual(type(game.board[7, 3]).__name__, "Rook")
        self.assertIn(" w KQ - ", game.to_fen())

    def test_illegal_move_rejected(self):
        with self.assertRaises(ValueError):
            Chess().push(4, 1, 4, 4)

    def test_checkmate_and_stalemate(self):
        self.assertEqual(Chess.from_fen("R5k1/5ppp/8/8/8/8/8/6K1 b - - 0 1").winning_eval(),
                         "white wins by checkmate")
        self.assertEqual(Chess.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1").winning_eval(),
                         "draw by stalemate")


if __name__ == "__main__":
    unittest.main()
