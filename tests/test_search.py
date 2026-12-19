"""Search, evaluation, hashing and the SearchBot/UCI wiring."""
import io
import random
import time
import unittest

from bots import SearchBot
from evaluation import evaluate, full_scores
from game import Chess
from knowledge import Knowledge
from position import START_FEN, Position, move_to_uci
from search import MATE_BOUND, Searcher, format_score
from uci import UCIEngine, time_budget


def engine_without_knowledge(out, **kwargs):
    """A UCIEngine that always searches: a local data/book.bin or tablebase would otherwise
    answer the start position before the search runs."""
    knowledge = Knowledge(book_path="/nonexistent", syzygy_path="/nonexistent")
    return UCIEngine(out=out, knowledge=knowledge, **kwargs)


def best_move(fen, seconds=1.0):
    move, score, _depth = Searcher().search(Position(fen), seconds)
    return move_to_uci(move), score


class IncrementalStateTest(unittest.TestCase):
    def test_hash_and_eval_match_full_recompute_over_random_games(self):
        rng = random.Random(7)
        for _ in range(30):
            position = Position()
            for _ in range(120):
                moves = position.legal_moves()
                if not moves:
                    break
                position.make(rng.choice(moves))
                self.assertEqual(position.hash, position.compute_hash())
                self.assertEqual((position.mg, position.eg, position.phase), full_scores(position.board))
            while position.history:
                position.unmake()
            self.assertEqual(position.fen(), START_FEN)
            self.assertEqual(position.hash, Position().hash)

    def test_null_move_restores_position(self):
        position = Position("rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq e6 0 2")
        before = (position.fen(), position.hash)
        position.make_null()
        self.assertEqual(position.side, -1)
        self.assertEqual(position.hash, position.compute_hash())
        position.unmake_null()
        self.assertEqual((position.fen(), position.hash), before)

    def test_start_position_is_balanced(self):
        self.assertEqual(Position().mg, 0)
        self.assertEqual(Position().eg, 0)
        # Mirrored positions get the same score for the side to move.
        white = Position("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")
        black = Position("rnbqkb1r/pppp1ppp/5n2/4p3/4P3/2N5/PPPP1PPP/R1BQKBNR b KQkq - 2 3")
        self.assertEqual(evaluate(white), evaluate(black))

    def test_repetition(self):
        position = Position()
        for move in ["g1f3", "g8f6", "f3g1", "f6g8"] * 2:
            position.make(next(m for m in position.legal_moves() if move_to_uci(m) == move))
        self.assertTrue(position.is_repetition(1))
        self.assertTrue(position.is_repetition(2))
        self.assertFalse(position.is_repetition(3))


class SearchTest(unittest.TestCase):
    def test_mate_in_one(self):
        move, score = best_move("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
        self.assertEqual(move, "d1d8")
        self.assertEqual(format_score(score), "mate 1")

    def test_mate_in_two(self):
        # 1. Rd8+ Rxd8 2. Rxd8# (doubled rooks on the d-file)
        move, score = best_move("r5k1/5ppp/8/8/8/8/3R1PPP/3R2K1 w - - 0 1", 2.0)
        self.assertIn(move, ("d1d8", "d2d8"))
        self.assertGreater(score, MATE_BOUND)
        self.assertEqual(format_score(score), "mate 2")

    def test_takes_hanging_queen(self):
        move, _ = best_move("rnb1kbnr/pppp1ppp/8/4p1q1/3P4/2N5/PPP1PPPP/R1BQKBNR w KQkq - 0 1")
        self.assertEqual(move, "c1g5")

    def test_sees_stalemate_as_draw(self):
        # Black is stalemated after Qb6 (or Qc7); white must not throw away the win.
        move, score = best_move("k7/8/1K6/8/8/8/8/2Q5 w - - 0 1")
        self.assertNotIn(move, ("c1c7",))
        self.assertGreater(score, 0)

    def test_no_legal_moves(self):
        move, score, depth = Searcher().search(Position("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"), 0.5)
        self.assertIsNone(move)

    def test_respects_time_budget(self):
        position = Position("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
        start = time.perf_counter()
        Searcher().search(position, 0.5)
        self.assertLess(time.perf_counter() - start, 0.7)
        self.assertEqual(position.history, [])  # search leaves the position as it found it


class BotAndUCITest(unittest.TestCase):
    def test_search_bot_plays_legal_move(self):
        game = Chess()
        move = SearchBot(move_time=0.2).choose_move(game)
        self.assertIn(move, game.position.legal_moves())
        self.assertEqual(game.position.history, [])

    def test_time_budget(self):
        self.assertAlmostEqual(time_budget(["movetime", "1000"], True), 0.95)
        self.assertAlmostEqual(time_budget(["wtime", "60000", "btime", "1000"], True), 60 / 30 - 0.05)
        self.assertLess(time_budget(["wtime", "60000", "btime", "1000"], False), 0.4)
        self.assertLessEqual(time_budget(["wtime", "36000000", "btime", "36000000"], True), 50)
        self.assertLessEqual(time_budget(["infinite"], True), 50)

    def test_info_lines_and_depth_limit(self):
        out = io.StringIO()
        engine = engine_without_knowledge(out)
        engine.handle("position startpos")
        engine.handle("go depth 3")
        lines = out.getvalue().splitlines()
        self.assertTrue(lines[-2].startswith("info depth 3 "))
        self.assertTrue(lines[-1].startswith("bestmove "))

    def test_threaded_stop(self):
        out = io.StringIO()
        engine = engine_without_knowledge(out, threaded=True)
        engine.handle("position startpos")
        start = time.perf_counter()
        engine.handle("go infinite")
        time.sleep(0.3)
        engine.handle("isready")
        engine.handle("stop")
        self.assertLess(time.perf_counter() - start, 2)
        lines = out.getvalue().splitlines()
        self.assertIn("readyok", lines)
        self.assertTrue(lines[-1].startswith("bestmove "))


class DrawRulesTest(unittest.TestCase):
    def test_insufficient_material(self):
        self.assertEqual(Chess.from_fen("8/8/4k3/8/8/2KB4/8/8 w - - 0 1").winning_eval(),
                         "draw by insufficient material")
        self.assertIsNone(Chess.from_fen("8/8/4k3/8/8/2KR4/8/8 w - - 0 1").winning_eval())

    def test_fifty_move_rule(self):
        self.assertEqual(Chess.from_fen("8/8/4k3/8/8/2KR4/8/8 w - - 100 80").winning_eval(),
                         "draw by the 50-move rule")


if __name__ == "__main__":
    unittest.main()
