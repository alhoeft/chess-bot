"""UCI front end so the bot can be run by fastchess/cutechess, lichess-bot, or any chess GUI.

This is an Adapter: chess programs speak the UCI text protocol, player.Player has a Python
interface, and UCIEngine translates between the two. Choosing moves belongs in player.py and
time management in timeman.py, not here.

Run it as an engine with:  python uci.py
Protocol reference: https://backscattering.de/chess/uci/
"""
import sys
import threading

from game import Chess
from pieces import Bishop, Knight, Queen, Rook
from player import Player
from position import move_to_uci
from search import format_info
from timeman import MOVE_OVERHEAD, SearchLimits

ENGINE_NAME = "chess-bot"
ENGINE_AUTHOR = "alhoeft"
PROMOTION_LETTERS = {"q": Queen, "r": Rook, "b": Bishop, "n": Knight}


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


def parse_go(args, white_to_move):
    """'go' arguments (milliseconds, both clocks) -> SearchLimits for the side to move (seconds)."""
    values = {}
    for name, value in zip(args, args[1:]):
        if value.lstrip("-").isdigit():
            values[name] = int(value)

    def seconds(name):
        return values[name] / 1000 if name in values else None

    return SearchLimits(
        move_time=seconds("movetime"),
        remaining=seconds("wtime" if white_to_move else "btime"),
        increment=seconds("winc" if white_to_move else "binc") or 0.0,
        moves_to_go=values.get("movestogo"),
        depth=values.get("depth"),
        nodes=values.get("nodes"),
        infinite="infinite" in args,
    )


def parse_setoption(args):
    """'setoption name Move Overhead value 100' args -> ('move overhead', '100')."""
    text = " ".join(args)
    if not text.startswith("name "):
        return None, None
    text = text[len("name "):]
    name, _, value = text.partition(" value ")
    return name.strip().lower(), value.strip()


class UCIEngine:
    """Adapter from UCI commands (handle()) to a Player.

    threaded=True (used by main) searches in a background thread so 'stop' and 'isready'
    are answered while thinking; the default runs 'go' to completion, which tests rely on."""

    def __init__(self, player=None, out=sys.stdout, threaded=False):
        self.player = player or Player()
        self.out = out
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
            self.player.new_game()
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
            self.player.use_book = value.lower() != "false"
        elif name == "syzygypath":
            if value == "<default>":
                return
            self.player.open_tablebase("" if value in ("", "<empty>") else value)
        elif name == "move overhead" and value.isdigit():
            self.player.move_overhead = int(value) / 1000
        # Unknown options (e.g. Hash, Threads from a GUI) are ignored.

    def go(self, go_args):
        limits = parse_go(go_args, self.game.turn == "white")
        move, source = self.player.choose_move(
            self.game, limits, info=lambda data: self.send(format_info(data)))
        if source in ("book", "tablebase"):
            self.send(f"info string {source} move")
        self.send(f"bestmove {move_to_uci(move) if move is not None else '0000'}")

    def stop_search(self):
        if self.search_thread is not None:
            self.player.stop()
        self.wait_for_search()

    def wait_for_search(self):
        if self.search_thread is not None:
            self.search_thread.join()
            self.search_thread = None


def main():
    engine = UCIEngine(threaded=True)
    for line in sys.stdin:
        if not engine.handle(line.strip()):
            break


if __name__ == "__main__":
    main()
