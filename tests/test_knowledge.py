import struct
import tempfile
import unittest
from pathlib import Path

import chess
import chess.polyglot

from game import Chess
from knowledge import Knowledge
from player import Player
from uci import UCIEngine

SYZYGY_DIR = Path(__file__).resolve().parent / "data" / "syzygy"  # KQvK and KRvK only


def write_polyglot_book(path, entries):
    """entries: list of (fen, uci_move, weight). Writes a minimal Polyglot book."""
    promotions = {None: 0, chess.KNIGHT: 1, chess.BISHOP: 2, chess.ROOK: 3, chess.QUEEN: 4}
    records = []
    for fen, uci_move, weight in entries:
        board = chess.Board(fen)
        move = chess.Move.from_uci(uci_move)
        encoded = (
            chess.square_file(move.to_square)
            | chess.square_rank(move.to_square) << 3
            | chess.square_file(move.from_square) << 6
            | chess.square_rank(move.from_square) << 9
            | promotions[move.promotion] << 12
        )
        records.append((chess.polyglot.zobrist_hash(board), encoded, weight))
    with open(path, "wb") as handle:
        for key, encoded, weight in sorted(records):
            handle.write(struct.pack(">QHHI", key, encoded, weight, 0))


class FenTest(unittest.TestCase):
    def test_round_trip(self):
        for fen in [
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
            "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
        ]:
            with self.subTest(fen=fen):
                self.assertEqual(Chess.from_fen(fen).to_fen(), fen)

    def test_tracks_moves(self):
        game = Chess()
        game.push(4, 1, 4, 3)  # e2e4
        self.assertEqual(game.to_fen(), "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1")
        game.push(4, 6, 4, 4)  # e7e5
        game.push(4, 0, 4, 1)  # Ke2 loses white's castling rights
        self.assertIn(" b kq - ", game.to_fen())


class BookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book_path = Path(self.tmp.name) / "book.bin"
        start = chess.STARTING_FEN
        after_e4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
        write_polyglot_book(self.book_path, [
            (start, "e2e4", 10),
            (after_e4, "c7c5", 10),
        ])
        self.knowledge = Knowledge(book_path=self.book_path, syzygy_path=Path(self.tmp.name) / "none")

    def tearDown(self):
        self.knowledge.close()
        self.tmp.cleanup()

    def test_plays_book_moves(self):
        game = Chess()
        self.assertEqual(self.knowledge.lookup(game), ((4, 1, 4, 3), None, "book"))
        game.push(4, 1, 4, 3)
        self.assertEqual(self.knowledge.lookup(game), ((2, 6, 2, 4), None, "book"))

    def test_out_of_book_returns_none(self):
        game = Chess()
        game.push(3, 1, 3, 3)  # d2d4 is not in this book
        self.assertIsNone(self.knowledge.lookup(game))

    def test_uci_engine_uses_book(self):
        import io
        out = io.StringIO()
        engine = UCIEngine(out=out, player=Player(knowledge=self.knowledge))
        engine.handle("position startpos")
        engine.handle("go movetime 100")
        self.assertEqual(out.getvalue().splitlines()[-1], "bestmove e2e4")


class TablebaseTest(unittest.TestCase):
    def setUp(self):
        self.knowledge = Knowledge(book_path="/nonexistent", syzygy_path=SYZYGY_DIR)

    def tearDown(self):
        self.knowledge.close()

    def test_finds_mate_in_one(self):
        game = Chess.from_fen("4k3/8/4K3/8/8/8/8/7R w - - 0 1")
        self.assertEqual(self.knowledge.lookup(game), ((7, 0, 7, 7), None, "tablebase"))

    def test_converts_a_won_ending(self):
        # Play KQ vs K from tablebase moves on both sides; white must mate well within 50 moves.
        game = Chess.from_fen("8/8/8/4k3/8/8/8/1Q2K3 w - - 0 1")
        for _ in range(100):
            if not game.all_legal_moves():
                break
            move, promote_to, source = self.knowledge.lookup(game)
            self.assertEqual(source, "tablebase")
            game.push(*move, promote_to)
        self.assertEqual(game.winning_eval(), "white wins by checkmate")

    def test_too_many_pieces_returns_none(self):
        self.assertIsNone(self.knowledge.lookup(Chess()))


if __name__ == "__main__":
    unittest.main()
