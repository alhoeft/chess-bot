"""UCI front end so the bot can be run by fastchess/cutechess, lichess-bot, or any chess GUI.

Run it as an engine with:  python uci.py
Protocol reference: https://backscattering.de/chess/uci/
"""
import sys

from bots import RandomBot
from game import Chess
from knowledge import Knowledge
from pieces import Bishop, Knight, Queen, Rook

ENGINE_NAME = "chess-bot"
ENGINE_AUTHOR = "alhoeft"
FILES = "abcdefgh"
PROMOTION_LETTERS = {"q": Queen, "r": Rook, "b": Bishop, "n": Knight}


def square_name(x, y):
    return f"{FILES[x]}{y + 1}"


def move_to_uci(game, move, promote_letter="q"):
    old_x, old_y, new_x, new_y = move
    text = square_name(old_x, old_y) + square_name(new_x, new_y)
    if game.is_promotion(*move):
        text += promote_letter
    return text


def apply_uci_move(game, text):
    old_x, old_y = game.parse_square(text[0:2])
    new_x, new_y = game.parse_square(text[2:4])
    promote_to = PROMOTION_LETTERS.get(text[4:5].lower()) if len(text) > 4 else None
    game.push(old_x, old_y, new_x, new_y, promote_to)


def parse_position(tokens):
    """tokens: everything after 'position', e.g. ['startpos', 'moves', 'e2e4']."""
    if "moves" in tokens:
        split = tokens.index("moves")
        setup, moves = tokens[:split], tokens[split + 1:]
    else:
        setup, moves = tokens, []

    if setup and setup[0] == "fen":
        game = Chess.from_fen(" ".join(setup[1:]))
    else:
        game = Chess()

    for text in moves:
        apply_uci_move(game, text)
    return game


class UCIEngine:
    def __init__(self, bot=None, out=sys.stdout, knowledge=None):
        self.bot = bot or RandomBot()
        self.out = out
        self.knowledge = knowledge or Knowledge()
        self.game = Chess()

    def send(self, line):
        print(line, file=self.out, flush=True)

    def handle(self, line):
        """Process one command. Returns False when the engine should exit."""
        tokens = line.split()
        if not tokens:
            return True
        command, args = tokens[0], tokens[1:]

        if command == "uci":
            self.send(f"id name {ENGINE_NAME}")
            self.send(f"id author {ENGINE_AUTHOR}")
            self.send("uciok")
        elif command == "isready":
            self.send("readyok")
        elif command == "ucinewgame":
            self.game = Chess()
        elif command == "position":
            self.game = parse_position(args)
        elif command == "go":
            self.send(f"bestmove {self.choose_move(args)}")
        elif command == "quit":
            return False
        # 'stop', 'setoption', 'debug' etc. are accepted and ignored for now:
        # the bot answers 'go' immediately, so there is nothing to stop.
        return True

    def choose_move(self, go_args):
        # go_args holds the clock (wtime, btime, winc, binc, movetime, ...).
        # A searching bot should use it to budget think time (and stay under 60 s per move).
        legal_moves = self.game.all_legal_moves()
        if not legal_moves:
            return "0000"
        known = self.knowledge.lookup(self.game)
        if known is not None:
            move, promote_to, source = known
            self.send(f"info string {source} move")
            letter = {Queen: "q", Rook: "r", Bishop: "b", Knight: "n"}.get(promote_to, "q")
            return move_to_uci(self.game, move, letter)
        move = self.bot.choose_move(legal_moves)
        return move_to_uci(self.game, move)


def main():
    engine = UCIEngine()
    for line in sys.stdin:
        if not engine.handle(line.strip()):
            break


if __name__ == "__main__":
    main()
