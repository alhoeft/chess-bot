"""Perft: count leaf nodes of the legal move tree to check move generation.

Compare against known counts: https://www.chessprogramming.org/Perft_Results

    python perft.py 3
    python perft.py 2 "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
"""
import copy
import sys
import time

from chess import Chess
from pieces import Bishop, Knight, Queen, Rook

PROMOTION_PIECES = (Queen, Rook, Bishop, Knight)


def expand_promotions(game, moves):
    """Turn each promoting move into one move per promotion piece."""
    for move in moves:
        if game.is_promotion(*move):
            for piece_type in PROMOTION_PIECES:
                yield move, piece_type
        else:
            yield move, None


def perft(game, depth):
    if depth == 0:
        return 1
    moves = list(expand_promotions(game, game.all_legal_moves()))
    if depth == 1:
        return len(moves)
    total = 0
    for move, promote_to in moves:
        child = copy.deepcopy(game)
        child.push(*move, promote_to)
        total += perft(child, depth - 1)
    return total


def main():
    depth = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    game = Chess.from_fen(sys.argv[2]) if len(sys.argv) > 2 else Chess()
    start = time.perf_counter()
    nodes = perft(game, depth)
    elapsed = time.perf_counter() - start
    print(f"perft({depth}) = {nodes}  [{elapsed:.2f}s, {nodes / max(elapsed, 1e-9):.0f} nodes/s]")


if __name__ == "__main__":
    main()
