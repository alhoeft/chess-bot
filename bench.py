"""Search speed benchmark: depth reached and nodes per second on a fixed set of positions.

    python bench.py            # 1 s per position
    python bench.py 5 15       # 5 s and 15 s per position
    python bench.py --depth 9  # time and nodes needed to finish depth 9

Fixed depth is the best check of a pure speed-up: the node counts must stay the same.
Use it to compare speed before and after a change (same machine, nothing else running).
"""
import sys
import time

from position import Position, move_to_uci
from search import Searcher

POSITIONS = {
    "start": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "italian": "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
    "kiwipete": "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "middlegame": "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
    "rook endgame": "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "rook ending 2": "6k1/5p1p/4p1p1/3pP3/1r1P1P2/4KP2/1R4PP/8 w - - 0 30",
}


def fixed_depth(depth):
    total_nodes, total_time = 0, 0.0
    for name, fen in POSITIONS.items():
        searcher = Searcher()
        start = time.perf_counter()
        move, score, _ = searcher.search(Position(fen), 600, max_depth=depth)
        elapsed = time.perf_counter() - start
        total_nodes += searcher.nodes
        total_time += elapsed
        print(f"{name:13} {searcher.nodes:9} nodes  {elapsed:6.2f} s  {move_to_uci(move)} {score}")
    print(f"total {total_nodes} nodes, {total_time:.2f} s, {total_nodes / total_time:.0f} nodes/s")


def main():
    if sys.argv[1:2] == ["--depth"]:
        fixed_depth(int(sys.argv[2]))
        return
    budgets = [float(arg) for arg in sys.argv[1:]] or [1.0]
    for budget in budgets:
        print(f"--- {budget:g} s per position ---")
        depths, total_nodes, total_time = [], 0, 0.0
        for name, fen in POSITIONS.items():
            searcher = Searcher()
            start = time.perf_counter()
            _move, _score, depth = searcher.search(Position(fen), budget)
            elapsed = time.perf_counter() - start
            depths.append(depth)
            total_nodes += searcher.nodes
            total_time += elapsed
            print(f"{name:13} depth {depth:2}  {searcher.nodes / elapsed:8.0f} nodes/s  {elapsed:5.2f} s")
        print(f"average depth {sum(depths) / len(depths):.1f}, {total_nodes / total_time:.0f} nodes/s\n")


if __name__ == "__main__":
    main()
