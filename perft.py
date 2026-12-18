"""Perft: count leaf nodes of the legal move tree to check move generation.

Compare against known counts: https://www.chessprogramming.org/Perft_Results

    python perft.py 4
    python perft.py 3 "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
    python perft.py 3 --divide        # node count under each first move, for finding bugs
"""
import sys
import time

from position import START_FEN, Position, move_to_uci, perft


def divide(position, depth):
    total = 0
    for move in position.legal_moves():
        position.make(move)
        nodes = perft(position, depth - 1)
        position.unmake()
        print(f"{move_to_uci(move)}: {nodes}")
        total += nodes
    return total


def main():
    args = [arg for arg in sys.argv[1:] if arg != "--divide"]
    depth = int(args[0]) if args else 3
    position = Position(args[1] if len(args) > 1 else START_FEN)
    start = time.perf_counter()
    nodes = divide(position, depth) if "--divide" in sys.argv else perft(position, depth)
    elapsed = time.perf_counter() - start
    print(f"perft({depth}) = {nodes}  [{elapsed:.2f}s, {nodes / max(elapsed, 1e-9):.0f} nodes/s]")


if __name__ == "__main__":
    main()
