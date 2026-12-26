"""Search, evaluation, hashing and the SearchBot/UCI wiring."""
import gc
import io
import random
import time
import unittest

from bots import SearchBot
from evaluation import evaluate, full_scores
from game import Chess
from knowledge import Knowledge
from player import Player
from position import (ATTACK_BIT, ATTACK_RELATION, EN_PASSANT, LINE, ON_LINE, QUEEN, START_FEN, Position,
                      move_to_uci)
from search import MATE_BOUND, Searcher, format_score, time_scale
from timeman import SearchLimits, time_budget
from uci import UCIEngine


def engine_without_knowledge(out, **kwargs):
    """A UCIEngine that always searches: a local data/book.bin or tablebase would otherwise
    answer the start position before the search runs."""
    knowledge = Knowledge(book_path="/nonexistent", syzygy_path="/nonexistent")
    return UCIEngine(player=Player(knowledge=knowledge), out=out, **kwargs)


def best_move(fen, seconds=1.0):
    move, score, _depth = Searcher().search(Position(fen), seconds)
    return move_to_uci(move), score


def mirror_fen(fen):
    """The same position with the board flipped and colors swapped."""
    placement, turn, castling, ep, *rest = fen.split()
    placement = "/".join(reversed(placement.split("/"))).swapcase()
    turn = "b" if turn == "w" else "w"
    castling = "".join(sorted(castling.swapcase(), key="KQkq".index)) if castling != "-" else "-"
    ep = ep[0] + str(9 - int(ep[1])) if ep != "-" else "-"
    return " ".join([placement, turn, castling, ep, *rest])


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
                self.assertEqual(position.pawn_hash, position.compute_pawn_hash())
                self.assertEqual(position.material, position.compute_material())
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

    def test_eval_is_color_symmetric_over_random_games(self):
        # Mirroring the board and swapping colors must give the same score for the side to move.
        rng = random.Random(11)
        for _ in range(20):
            position = Position()
            for _ in range(rng.randrange(10, 80)):
                moves = position.legal_moves()
                if not moves:
                    break
                position.make(rng.choice(moves))
            self.assertEqual(evaluate(position), evaluate(Position(mirror_fen(position.fen()))))

    def test_eval_terms(self):
        # Doubled, isolated pawns cost; a far-advanced passed pawn is worth a lot in the endgame.
        healthy = evaluate(Position("4k3/pppp4/8/8/8/8/PPPP4/4K3 w - - 0 1"))
        doubled = evaluate(Position("4k3/pppp4/8/8/8/2P5/P1PP4/4K3 w - - 0 1"))
        self.assertLess(doubled, healthy)
        passer = evaluate(Position("4k3/8/8/8/P7/8/8/4K3 w - - 0 1"))
        far = evaluate(Position("4k3/P7/8/8/8/8/8/4K3 w - - 0 1"))
        self.assertGreater(far - passer, 100)
        # Bishop pair beats bishop and knight.
        pair = evaluate(Position("4k3/8/8/8/8/8/8/2B1KB2 w - - 0 1"))
        mixed = evaluate(Position("4k3/8/8/8/8/8/8/2B1KN2 w - - 0 1"))
        self.assertGreater(pair - mixed, 20)
        # A rook on an open file beats one behind its own pawn.
        open_file = evaluate(Position("r2qk3/1p6/8/8/8/8/1P6/R2QK3 w - - 0 1"))
        closed = evaluate(Position("r2qk3/1p6/8/8/8/8/1P6/1R1QK3 w - - 0 1"))
        self.assertGreater(open_file - closed, 0)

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
        soft, hard = time_budget(SearchLimits(move_time=1))
        self.assertAlmostEqual(hard, 0.95)
        self.assertLess(soft, hard)
        # Sudden death 60 s: about 1/30 of the clock usually, up to 4x that when unclear.
        soft, hard = time_budget(SearchLimits(remaining=60))
        self.assertAlmostEqual(soft, (60 - 0.05) / 30)
        self.assertAlmostEqual(hard, 4 * (60 - 0.05) / 30)
        soft, hard = time_budget(SearchLimits(remaining=1))
        self.assertLess(hard, 0.4)  # never more than a third of a short clock
        # The increment is mostly spent; movestogo is respected.
        soft, _ = time_budget(SearchLimits(remaining=10, increment=1))
        self.assertGreater(soft, 1.0)
        soft, hard = time_budget(SearchLimits(remaining=40, moves_to_go=1))
        self.assertGreater(hard, 25)
        self.assertLess(hard, 40)
        # Never more than MAX_MOVE_TIME (under the 60 s goal), and soft <= hard always.
        for limits in (SearchLimits(remaining=36000), SearchLimits(infinite=True), SearchLimits(depth=5),
                       SearchLimits(remaining=36000, moves_to_go=1), SearchLimits(remaining=0)):
            soft, hard = time_budget(limits)
            self.assertLessEqual(hard, 50)
            self.assertLessEqual(soft, hard)
            self.assertGreater(soft, 0)

    def test_time_scale(self):
        self.assertEqual(time_scale(3, 0, 0, 0), 1.0)  # too shallow to judge
        self.assertLess(time_scale(10, 6, 30, 30), 1.0)  # best move stable for 6 iterations
        self.assertGreater(time_scale(10, 0, 30, 30), 1.0)  # best move just changed
        self.assertGreater(time_scale(10, 3, 30, -50), time_scale(10, 3, 30, 30))  # score fell

    def test_stable_position_stops_early(self):
        # One obvious move (win the queen) stays best at every depth, so the search should
        # stop before the soft limit instead of using all of it.
        position = Position("4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1")
        start = time.perf_counter()
        Searcher().search(position, 4.0, soft_limit=2.0)
        self.assertLess(time.perf_counter() - start, 2.0)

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


class ShortcutTest(unittest.TestCase):
    """The search's cheap king-safety shortcuts must agree with is_attacked()."""

    def test_line_and_relation_shortcuts(self):
        rng = random.Random(5)
        for _ in range(40):
            position = Position()
            for _ in range(80):
                side = position.side
                in_check = position.in_check()
                king, enemy_king = position.kings[side], position.kings[-side]
                moves = position.pseudo_legal_moves()
                for move in moves:
                    from_sq, to_sq, special = move & 127, move >> 7 & 127, move >> 14
                    position.make(move)
                    exposed = position.is_attacked(position.kings[side], -side)
                    if not (in_check or from_sq == king or special):
                        line = LINE[king][from_sq]
                        self.assertEqual(exposed, line is not None and position.line_attacked(line, -side))
                    if position.is_attacked(enemy_king, side) and not special:
                        relation = ATTACK_RELATION[enemy_king]
                        self.assertTrue(relation[to_sq] & ATTACK_BIT[position.board[to_sq]]
                                        or relation[from_sq] & ON_LINE)
                    position.unmake()
                captures = {move for move in moves
                            if position.board[move >> 7 & 127] or move >> 17 == EN_PASSANT
                            or move >> 14 & 7}
                captures = {move for move in captures if move >> 14 & 7 in (0, QUEEN)}
                self.assertEqual(set(position.pseudo_captures()), captures)
                legal = position.legal_moves()
                if not legal:
                    break
                position.make(rng.choice(legal))

    def test_garbage_collector_restored(self):
        Searcher().search(Position(), 0.05)
        self.assertTrue(gc.isenabled())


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
