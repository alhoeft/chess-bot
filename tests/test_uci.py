import io
import subprocess
import sys
import unittest
from pathlib import Path

from pieces import Knight
from player import Player
from uci import UCIEngine, parse_go, parse_position

REPO_ROOT = Path(__file__).resolve().parent.parent


class UCITest(unittest.TestCase):
    def run_commands(self, *lines):
        out = io.StringIO()
        engine = UCIEngine(out=out)
        for line in lines:
            engine.handle(line)
        return out.getvalue().splitlines()

    def test_handshake(self):
        output = self.run_commands("uci", "isready")
        self.assertIn("uciok", output)
        self.assertEqual(output[-1], "readyok")

    def test_bestmove_is_legal(self):
        output = self.run_commands("position startpos moves e2e4 e7e5", "go movetime 300")
        move = output[-1].split()[1]
        game = parse_position(["startpos", "moves", "e2e4", "e7e5", move])
        self.assertEqual(game.turn, "black")

    def test_position_with_promotion_move(self):
        game = parse_position(["fen", "8/P6k/8/8/8/8/8/K7", "w", "-", "-", "0", "1", "moves", "a7a8n"])
        self.assertEqual(type(game.board[7, 0]).__name__, "Knight")

    def test_promotion_move_has_suffix(self):
        output = self.run_commands("position fen 7k/P7/8/8/8/8/8/K7 w - - 0 1", "go movetime 300")
        move = output[-1].split()[1]
        if move.startswith("a7a8"):
            self.assertEqual(move, "a7a8q")

    def test_no_legal_moves(self):
        # White is checkmated (fool's mate), so there is no move to give.
        output = self.run_commands("position startpos moves f2f3 e7e5 g2g4 d8h4", "go")
        self.assertEqual(output[-1], "bestmove 0000")

    def test_parse_go(self):
        args = "wtime 60000 btime 30000 winc 1000 binc 500 movestogo 12".split()
        white, black = parse_go(args, True), parse_go(args, False)
        self.assertEqual((white.remaining, white.increment, white.moves_to_go), (60, 1, 12))
        self.assertEqual((black.remaining, black.increment, black.moves_to_go), (30, 0.5, 12))
        self.assertIsNone(white.move_time)
        self.assertEqual(parse_go(["movetime", "250"], True).move_time, 0.25)
        self.assertEqual(parse_go(["depth", "7"], True).depth, 7)
        self.assertTrue(parse_go(["infinite"], True).infinite)

    def test_engine_only_translates(self):
        class FakePlayer:
            def choose_move(self, game, limits, info=None):
                self.limits = limits
                return game.find_move(0, 6, 0, 7, Knight), "tablebase"

        out, player = io.StringIO(), FakePlayer()
        engine = UCIEngine(player=player, out=out)
        engine.handle("position fen 8/P6k/8/8/8/8/8/K7 w - - 0 1")
        engine.handle("go movetime 300")
        self.assertEqual(player.limits.move_time, 0.3)
        self.assertEqual(out.getvalue().splitlines(), ["info string tablebase move", "bestmove a7a8n"])

    def test_options(self):
        output = self.run_commands("uci")
        self.assertIn("option name OwnBook type check default true", output)
        engine = UCIEngine(out=io.StringIO())
        engine.handle("setoption name OwnBook value false")
        engine.handle("setoption name Move Overhead value 120")
        engine.handle("setoption name SyzygyPath value <empty>")
        engine.handle("setoption name Hash value 64")  # unknown options are ignored
        self.assertFalse(engine.player.use_book)
        self.assertAlmostEqual(engine.player.move_overhead, 0.12)
        self.assertIsNone(engine.player.knowledge.tablebase)

    def test_own_book_false_skips_book(self):
        class AlwaysBook:
            def lookup(self, game, use_book=True):
                return ((4, 1, 4, 3), None, "book") if use_book else None

        out = io.StringIO()
        engine = UCIEngine(out=out, player=Player(knowledge=AlwaysBook()))
        engine.handle("position startpos")
        engine.handle("go movetime 200")
        self.assertIn("info string book move", out.getvalue())
        engine.handle("setoption name OwnBook value false")
        engine.handle("go depth 2")
        self.assertNotIn("info string book move", out.getvalue().split("bestmove")[1])

    def test_runs_as_subprocess(self):
        result = subprocess.run(
            [sys.executable, "uci.py"],
            input="uci\nisready\nposition startpos\ngo wtime 1000 btime 1000\nquit\n",
            capture_output=True, text=True, cwd=REPO_ROOT, timeout=30,
        )
        self.assertIn("uciok", result.stdout)
        self.assertIn("bestmove ", result.stdout)


if __name__ == "__main__":
    unittest.main()
