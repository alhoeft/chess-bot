"""Play games between two bots in-process and report the score (a quick strength check).

    python match.py search random --games 20 --time 0.2
    python match.py search search --games 20 --time 1 --time-b 0.25   # does more time help?

Bots: "search" (SearchBot, alpha-beta) or "random" (RandomBot). Each opening (a few random
plies from the start position) is played twice with colors swapped, so neither side gets the
luckier openings. Games end on mate, stalemate, threefold repetition, the 50-move rule,
insufficient material, or a draw at --max-plies. The opening book is not used.

To compare two versions properly, use the SPRT script instead (scripts\sprt.bat on Windows,
scripts/sprt.sh elsewhere; see scripts/README.md).
"""
import argparse
import math
import random
import time

from bots import RandomBot, SearchBot
from game import Chess


def make_bot(name, move_time, seed):
    if name == "random":
        return RandomBot(random.Random(seed))
    if name == "search":
        return SearchBot(move_time=move_time)
    raise SystemExit(f"Unknown bot {name!r}: use 'search' or 'random'")


def random_opening(rng, plies):
    game = Chess()
    for _ in range(plies):
        moves = game.position.legal_moves()
        game.push_move(rng.choice(moves))
    return game.to_fen()


def play_game(white, black, fen, move_times, max_plies, stats):
    game = Chess.from_fen(fen)
    bots = {"white": white, "black": black}
    for _ in range(max_plies):
        result = game.winning_eval()
        if result is not None:
            if "checkmate" in result:
                return 1.0 if result.startswith("white") else 0.0, result
            return 0.5, result
        bot = bots[game.turn]
        start = time.perf_counter()
        move = bot.choose_move(game, move_times[game.turn])
        stats["max_time"] = max(stats["max_time"], time.perf_counter() - start - move_times[game.turn])
        if isinstance(bot, SearchBot):
            stats["depths"].append(bot.last_depth)
        game.push_move(move)
    return 0.5, f"draw after {max_plies} plies"


def elo_difference(score, games):
    if games == 0 or score in (0, games):
        return math.inf if score else -math.inf
    p = score / games
    return -400 * math.log10(1 / p - 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bot_a")
    parser.add_argument("bot_b")
    parser.add_argument("--games", type=int, default=10, help="total games (rounded up to even)")
    parser.add_argument("--time", type=float, default=0.2, help="seconds per move")
    parser.add_argument("--time-b", type=float, help="seconds per move for bot_b (default: --time)")
    parser.add_argument("--opening-plies", type=int, default=4)
    parser.add_argument("--max-plies", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    a = make_bot(args.bot_a, args.time, args.seed)
    time_b = args.time if args.time_b is None else args.time_b
    b = make_bot(args.bot_b, time_b, args.seed + 1)
    stats = {"max_time": 0.0, "depths": []}
    score_a = wins = draws = losses = 0
    pairs = (args.games + 1) // 2
    for pair in range(pairs):
        fen = random_opening(rng, args.opening_plies)
        for a_is_white in (True, False):
            for bot in (a, b):
                if isinstance(bot, SearchBot):
                    bot.new_game()
            white, black = (a, b) if a_is_white else (b, a)
            times = {"white": args.time, "black": time_b}
            if not a_is_white:
                times = {"white": time_b, "black": args.time}
            result, reason = play_game(white, black, fen, times, args.max_plies, stats)
            points = result if a_is_white else 1 - result
            score_a += points
            wins += points == 1
            draws += points == 0.5
            losses += points == 0
            color = "white" if a_is_white else "black"
            print(f"game {2 * pair + (not a_is_white) + 1}: {args.bot_a} ({color}) "
                  f"scores {points} ({reason})", flush=True)

    games = 2 * pairs
    print(f"\n{args.bot_a} vs {args.bot_b}: +{wins} ={draws} -{losses}, "
          f"score {score_a}/{games}, Elo difference {elo_difference(score_a, games):+.0f}")
    if stats["depths"]:
        depths = stats["depths"]
        print(f"search depth per move: average {sum(depths) / len(depths):.1f}, "
              f"min {min(depths)}, max {max(depths)}")
    print(f"largest overshoot of a move's time budget: {stats['max_time'] * 1000:.0f} ms")


if __name__ == "__main__":
    main()
