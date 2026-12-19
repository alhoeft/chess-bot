"""UCI front end so the bot can be run by fastchess/cutechess, lichess-bot, or any chess GUI.

Run it as an engine with:  python uci.py
Protocol reference: https://backscattering.de/chess/uci/
"""
import sys
import threading

from bots import DEFAULT_MOVE_TIME, MAX_MOVE_TIME, SearchBot
from game import Chess
from knowledge import Knowledge
from pieces import Bishop, Knight, Queen, Rook
from position import move_to_uci as position_move_to_uci
from search import format_info

ENGINE_NAME = "chess-bot"
ENGINE_AUTHOR = "alhoeft"
FILES = "abcdefgh"
PROMOTION_LETTERS = {"q": Queen, "r": Rook, "b": Bishop, "n": Knight}
MOVE_OVERHEAD = 0.05  # seconds kept back per move for process and GUI lag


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


def time_budget(go_args, white_to_move):
    """Seconds to think, from the 'go' arguments. Always under MAX_MOVE_TIME (the 60 s goal)."""
    values = {}
    tokens = list(go_args)
    for name, value in zip(tokens, tokens[1:]):
        if value.lstrip("-").isdigit():
            values[name] = int(value)
    if "movetime" in values:
        budget = values["movetime"] / 1000 - MOVE_OVERHEAD
    elif "infinite" in tokens:
        budget = MAX_MOVE_TIME
    elif ("wtime" if white_to_move else "btime") in values:
        remaining = values["wtime" if white_to_move else "btime"] / 1000
        increment = values.get("winc" if white_to_move else "binc", 0) / 1000
        moves_to_go = values.get("movestogo", 30)
        budget = remaining / max(moves_to_go, 1) + increment * 0.75
        # Never spend more than a third of the clock on one move, and keep the overhead back.
        budget = min(budget, remaining / 3) - MOVE_OVERHEAD
    elif "depth" in values or "nodes" in values:
        budget = MAX_MOVE_TIME
    else:
        budget = DEFAULT_MOVE_TIME
    return max(0.01, min(budget, MAX_MOVE_TIME))


class UCIEngine:
    """threaded=True (used by main) searches in a background thread so 'stop' and 'isready'
    are answered while thinking; the default runs 'go' to completion, which tests rely on."""

    def __init__(self, bot=None, out=sys.stdout, knowledge=None, threaded=False):
        self.bot = bot or SearchBot()
        self.out = out
        self.knowledge = knowledge or Knowledge()
        self.game = Chess()
        self.threaded = threaded
        self.search_thread = None
        self.output_lock = threading.Lock()

    def send(self, line):
        with self.output_lock:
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
            self.wait_for_search()
            self.game = Chess()
            if hasattr(self.bot, "new_game"):
                self.bot.new_game()
        elif command == "position":
            self.wait_for_search()
            self.game = parse_position(args)
        elif command == "go":
            self.wait_for_search()
            if self.threaded:
                self.search_thread = threading.Thread(target=self.go, args=(args,), daemon=True)
                self.search_thread.start()
            else:
                self.go(args)
        elif command == "stop":
            self.stop_search()
        elif command == "quit":
            self.stop_search()
            return False
        # 'setoption', 'debug', 'ponderhit' etc. are accepted and ignored.
        return True

    def go(self, go_args):
        self.send(f"bestmove {self.choose_move(go_args)}")

    def stop_search(self):
        if self.search_thread is not None and hasattr(self.bot, "stop"):
            self.bot.stop()
        self.wait_for_search()

    def wait_for_search(self):
        if self.search_thread is not None:
            self.search_thread.join()
            self.search_thread = None

    def choose_move(self, go_args):
        legal_moves = self.game.all_legal_moves()
        if not legal_moves:
            return "0000"
        known = self.knowledge.lookup(self.game)
        if known is not None:
            move, promote_to, source = known
            self.send(f"info string {source} move")
            letter = {Queen: "q", Rook: "r", Bishop: "b", Knight: "n"}.get(promote_to, "q")
            return move_to_uci(self.game, move, letter)
        budget = time_budget(go_args, self.game.turn == "white")
        if isinstance(self.bot, SearchBot):
            depth = None
            if "depth" in go_args:
                index = go_args.index("depth") + 1
                if index < len(go_args) and go_args[index].isdigit():
                    depth = int(go_args[index])
            saved_depth = self.bot.max_depth
            if depth:
                self.bot.max_depth = depth
            try:
                move = self.bot.choose_move(self.game, budget,
                                            info=lambda data: self.send(format_info(data)))
            finally:
                self.bot.max_depth = saved_depth
        else:
            move = self.bot.choose_move(self.game, budget)
        return position_move_to_uci(move)


def main():
    engine = UCIEngine(threaded=True)
    for line in sys.stdin:
        if not engine.handle(line.strip()):
            break


if __name__ == "__main__":
    main()
