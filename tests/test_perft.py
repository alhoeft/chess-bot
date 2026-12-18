"""Move generation must match published perft counts.

Depths are kept small so the suite runs in a few seconds; run perft.py for deeper checks.
Reference: https://www.chessprogramming.org/Perft_Results
"""
import unittest

from chess import Chess
from perft import perft

KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
POSITION_3 = "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"
POSITION_4 = "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1"
POSITION_5 = "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8"


class PerftTest(unittest.TestCase):
    def check(self, game, expected_by_depth):
        for depth, expected in expected_by_depth.items():
            with self.subTest(depth=depth):
                self.assertEqual(perft(game, depth), expected)

    def test_start_position(self):
        self.check(Chess(), {1: 20, 2: 400})

    def test_kiwipete_castling_en_passant_promotion(self):
        self.check(Chess.from_fen(KIWIPETE), {1: 48, 2: 2039})

    def test_position_3_endgame_pins_and_en_passant(self):
        self.check(Chess.from_fen(POSITION_3), {1: 14, 2: 191, 3: 2812})

    def test_position_4_promotions_and_checks(self):
        self.check(Chess.from_fen(POSITION_4), {1: 6, 2: 264})

    def test_position_5(self):
        self.check(Chess.from_fen(POSITION_5), {1: 44, 2: 1486})

    def test_fen_start_matches_default_board(self):
        start = Chess.from_fen("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
        self.assertEqual(perft(start, 2), 400)


if __name__ == "__main__":
    unittest.main()
