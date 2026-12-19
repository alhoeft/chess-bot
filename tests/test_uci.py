import io
import subprocess
import sys
import unittest
from pathlib import Path

from uci import UCIEngine, parse_position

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
