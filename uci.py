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
MOVE_OVERHEAD = 0.05  # seconds kept back per move for process and GUI lag (UCI option "Move Overhead")
DEFAULT_MOVES_TO_GO = 30  # moves left to plan for when the GUI doesn't say ('movestogo')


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


def time_budget(go_args, white_to_move, overhead=MOVE_OVERHEAD):
    """(soft, hard) seconds to think, from the 'go' arguments.

    hard is never exceeded (the search aborts at it) and is always at most MAX_MOVE_TIME,
    under the 60 s goal. soft is the usual time to spend: the search starts no new iteration
    after it, scaled by how stable the best move is (search.time_scale()).

    With a clock, a move gets about remaining / movestogo (30 when not given) plus 3/4 of the
    increment as its soft limit, and up to 4 times that as its hard limit, but never more than
    a third of the clock (or 3/4 of it on the last move before the next time control).
    """
    values = {}
    tokens = list(go_args)
    for name, value in zip(tokens, tokens[1:]):
        if value.lstrip("-").isdigit():
            values[name] = int(value)
    clock = "wtime" if white_to_move else "btime"
    if "movetime" in values:
        hard = values["movetime"] / 1000 - overhead
        soft = hard * 0.5
    elif "infinite" in tokens or (clock not in values and ("depth" in values or "nodes" in values)):
        soft = hard = MAX_MOVE_TIME
    elif clock in values:
        remaining = max(values[clock] / 1000 - overhead, 0)
        increment = values.get("winc" if white_to_move else "binc", 0) / 1000
        moves_to_go = max(values.get("movestogo", DEFAULT_MOVES_TO_GO), 1)
        base = remaining / moves_to_go + increment * 0.75
        cap = remaining * (0.75 if moves_to_go == 1 else 1 / 3)
        hard = min(base * 4, cap)
        soft = min(base, hard)
    else:
        hard = DEFAULT_MOVE_TIME
        soft = hard * 0.5
    hard = max(0.01, min(hard, MAX_MOVE_TIME))
    soft = max(0.005, min(soft, hard))
    return soft, hard


def parse_setoption(args):
    """'setoption name Move Overhead value 100' args -> ('move overhead', '100')."""
    text = " ".join(args)
    if not text.startswith("name "):
        return None, None
    text = text[len("name "):]
    name, _, value = text.partition(" value ")
    return name.strip().lower(), value.strip()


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
        self.own_book = True
        self.move_overhead = MOVE_OVERHEAD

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
            # OwnBook=false and an empty SyzygyPath make the engine search every move, which
            # test matches with an opening suite want (scripts/README.md).
            self.send("option name OwnBook type check default true")
            self.send("option name SyzygyPath type string default <default>")
            self.send(f"option name Move Overhead type spin default {int(MOVE_OVERHEAD * 1000)} min 0 max 5000")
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
        elif command == "setoption":
            self.wait_for_search()
            self.set_option(*parse_setoption(args))
        elif command == "stop":
            self.stop_search()
        elif command == "quit":
            self.stop_search()
            return False
        # 'debug', 'ponderhit' etc. are accepted and ignored.
        return True

    def set_option(self, name, value):
        if name == "ownbook":
            self.own_book = value.lower() != "false"
        elif name == "syzygypath":
            if value == "<default>":
                return
            self.knowledge.open_tablebase("" if value in ("", "<empty>") else value)
        elif name == "move overhead" and value.isdigit():
            self.move_overhead = int(value) / 1000
        # Unknown options (e.g. Hash, Threads from a GUI) are ignored.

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
        known = self.knowledge.lookup(self.game, use_book=self.own_book)
        if known is not None:
            move, promote_to, source = known
            self.send(f"info string {source} move")
            letter = {Queen: "q", Rook: "r", Bishop: "b", Knight: "n"}.get(promote_to, "q")
            return move_to_uci(self.game, move, letter)
        soft, hard = time_budget(go_args, self.game.turn == "white", self.move_overhead)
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
                move = self.bot.choose_move(self.game, hard, soft_limit=soft,
                                            info=lambda data: self.send(format_info(data)))
            finally:
                self.bot.max_depth = saved_depth
        else:
            move = self.bot.choose_move(self.game, hard)
        return position_move_to_uci(move)


def main():
    engine = UCIEngine(threaded=True)
    for line in sys.stdin:
        if not engine.handle(line.strip()):
            break


if __name__ == "__main__":
    main()
