"""Texel tuning of the evaluation terms added on top of the PeSTO tables.

Every term in evaluation.py outside the piece-square tables is linear in its value, so a
position can be turned into a row of feature counts (white minus black) once, and the values
fitted by logistic regression of game results on those rows, with the PeSTO score held fixed.

    python tuning/texel.py extract data/quiet-labeled.epd tuning/features.npz   # ~1-2 min
    python tuning/texel.py check tuning/features.npz      # features * current values == evaluate()
    python tuning/texel.py fit tuning/features.npz        # ~10 min, prints fitted vs current values

The data set is zurichess's quiet-labeled.v7.epd (1.4M quiet positions with game results):
https://bitbucket.org/zurichess/tuner/downloads/quiet-labeled.v7.epd.gz (unzip into data/).

Mobility columns are extracted as candidates only: they fit well but cost about 10 us per
evaluation in Python, which loses more Elo through speed than they gain.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import evaluation as E  # noqa: E402
from position import Position  # noqa: E402

NAMES = []


def _add(name):
    NAMES.append(name)
    return len(NAMES) - 1


DOUBLED = (_add("doubled_mg"), _add("doubled_eg"))
ISOLATED = (_add("isolated_mg"), _add("isolated_eg"))
PASSED = [(_add(f"passed{r}_mg"), _add(f"passed{r}_eg")) for r in range(8)]
CONNECTED = [(_add(f"connected{r}_mg"), _add(f"connected{r}_eg")) for r in range(8)]
KING_ENEMY = _add("passed_king_enemy_eg")
KING_OWN = _add("passed_king_own_eg")
SHIELD = [_add(f"shield{d}_mg") for d in range(4)]
SHIELD_MISSING = _add("shield_missing_mg")
SHIELD_OPEN = _add("shield_open_mg")
BISHOP_PAIR = (_add("bishop_pair_mg"), _add("bishop_pair_eg"))
ROOK_OPEN = (_add("rook_open_mg"), _add("rook_open_eg"))
ROOK_HALF_OPEN = (_add("rook_half_open_mg"), _add("rook_half_open_eg"))
MOBILITY = {kind: (_add(f"mobility{kind}_mg"), _add(f"mobility{kind}_eg")) for kind in (2, 3, 4, 5)}
STEPS = {2: (21, 19, 12, 8, -21, -19, -12, -8), 3: (11, 9, -11, -9), 4: (10, -10, 1, -1),
         5: (11, 9, -11, -9, 10, -10, 1, -1)}


def current_values():
    """The values evaluation.py uses now, in NAMES order (0 for candidate terms)."""
    values = {
        "doubled_mg": E.DOUBLED[0], "doubled_eg": E.DOUBLED[1],
        "isolated_mg": E.ISOLATED[0], "isolated_eg": E.ISOLATED[1],
        "passed_king_enemy_eg": E.PASSED_KING_ENEMY, "passed_king_own_eg": E.PASSED_KING_OWN,
        "shield_missing_mg": E.SHIELD_MISSING, "shield_open_mg": E.SHIELD_OPEN,
        "bishop_pair_mg": E.BISHOP_PAIR[0], "bishop_pair_eg": E.BISHOP_PAIR[1],
        "rook_open_mg": E.ROOK_OPEN[0], "rook_open_eg": E.ROOK_OPEN[1],
        "rook_half_open_mg": E.ROOK_HALF_OPEN[0], "rook_half_open_eg": E.ROOK_HALF_OPEN[1],
    }
    for r in range(8):
        values[f"passed{r}_mg"], values[f"passed{r}_eg"] = E.PASSED_MG[r], E.PASSED_EG[r]
        values[f"connected{r}_mg"], values[f"connected{r}_eg"] = E.CONNECTED_MG[r], E.CONNECTED_EG[r]
    for d in range(4):
        values[f"shield{d}_mg"] = E.SHIELD_BY_DISTANCE[d]
    return np.array([values.get(name, 0) for name in NAMES], dtype=np.float64)


def features(pos):
    """Feature counts of a position, white minus black, in NAMES order."""
    board = pos.board
    row = [0] * len(NAMES)
    white = [[] for _ in range(10)]
    black = [[] for _ in range(10)]
    bishops = {1: 0, -1: 0}
    for sq in range(21, 99):
        piece = board[sq]
        if piece == 1:
            white[sq % 10].append(sq // 10 - 2)
        elif piece == -1:
            black[sq % 10].append(sq // 10 - 2)
        elif piece == 3 or piece == -3:
            bishops[piece // 3] += 1
    black_max = [max(r) if r else -1 for r in black]
    white_min = [min(r) if r else 8 for r in white]
    kings = {1: pos.kings[1], -1: pos.kings[-1]}

    def both(pair, amount):
        row[pair[0]] += amount
        row[pair[1]] += amount

    for side, own, enemy in ((1, white, black), (-1, black, white)):
        for f in range(1, 9):
            ranks = own[f]
            if not ranks:
                continue
            if len(ranks) > 1:
                both(DOUBLED, side * (len(ranks) - 1))
            if not own[f - 1] and not own[f + 1]:
                both(ISOLATED, side * len(ranks))
            for y in ranks:
                sq = 20 + f + 10 * y
                if side == 1:
                    rel = y
                    passed = max(black_max[f - 1], black_max[f], black_max[f + 1]) <= y
                else:
                    rel = 7 - y
                    passed = min(white_min[f - 1], white_min[f], white_min[f + 1]) >= y
                if (board[sq - 10 * side - 1] == side or board[sq - 10 * side + 1] == side
                        or board[sq - 1] == side or board[sq + 1] == side):
                    both(CONNECTED[rel], side)
                if passed:
                    both(PASSED[rel], side)
                    weight = E.PASSED_KING_WEIGHT[rel]
                    if weight:
                        stop = sq + 10 * side
                        row[KING_ENEMY] += side * weight * E.DISTANCE[kings[-side]][stop]
                        row[KING_OWN] -= side * weight * E.DISTANCE[kings[side]][stop]
        king = kings[side]
        king_file, king_rank = king % 10, king // 10 - 2
        for f in (king_file - 1, king_file, king_file + 1):
            if f < 1 or f > 8:
                continue
            nearest = 9
            for y in own[f]:
                ahead = (y - king_rank) * side
                if 0 < ahead < nearest:
                    nearest = ahead
            if nearest <= 3:
                row[SHIELD[nearest]] += side
            else:
                row[SHIELD_MISSING] += side
                if not enemy[f]:
                    row[SHIELD_OPEN] += side
        if bishops[side] >= 2:
            both(BISHOP_PAIR, side)
        for sq in range(21, 99):
            kind = board[sq] * side
            if not 2 <= kind <= 5:
                continue
            moves = 0
            for step in STEPS[kind]:
                target = sq + step
                piece = board[target]
                if kind == 2:
                    moves += piece != 7 and piece * side <= 0
                    continue
                while piece == 0:
                    moves += 1
                    target += step
                    piece = board[target]
                moves += piece != 7 and piece * side < 0
            both(MOBILITY[kind], side * moves)
            if kind == 4 and not own[sq % 10]:
                both(ROOK_HALF_OPEN if enemy[sq % 10] else ROOK_OPEN, side)
    return row


def extract(epd_path, out_path):
    rows, base, phases, results = [], [], [], []
    scores = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}
    with open(epd_path) as epd:
        for count, line in enumerate(epd):
            fen, _, result = line.partition(" c9 ")
            pos = Position(fen + " 0 1")
            rows.append(features(pos))
            base.append((pos.mg, pos.eg))
            phases.append(min(pos.phase, E.MAX_PHASE))
            results.append(scores[result.strip().strip(";").strip('"')])
            if count % 200_000 == 0:
                print(count, flush=True)
    np.savez(out_path, X=np.array(rows, dtype=np.int16), base=np.array(base, dtype=np.int32),
             phase=np.array(phases, dtype=np.int8), y=np.array(results, dtype=np.float32),
             names=np.array(NAMES))


def load(path):
    data = np.load(path)
    assert list(data["names"]) == NAMES, "features file is from another version; extract again"
    mg_weight = data["phase"].astype(np.float64) / E.MAX_PHASE
    is_mg = np.array([name.endswith("_mg") for name in NAMES], dtype=np.float64)
    columns = data["X"] * (mg_weight[:, None] * is_mg + (1 - mg_weight)[:, None] * (1 - is_mg))
    base = data["base"][:, 0] * mg_weight + data["base"][:, 1] * (1 - mg_weight)
    return columns, base, data["y"].astype(np.float64)


def error(evals, results, k):
    return np.mean((results - 1 / (1 + 10 ** (-k * evals / 400))) ** 2)


def fit(path, iterations=800):
    columns, base, results = load(path)
    k = min(np.linspace(0.6, 2.0, 57), key=lambda k: error(base, results, k))
    print(f"K {k:.3f}  error with PeSTO only {error(base, results, k):.6f}, "
          f"with current values {error(base + columns @ current_values(), results, k):.6f}")
    c = k * np.log(10) / 400
    w = np.zeros(len(NAMES))
    m = np.zeros_like(w)
    v = np.zeros_like(w)
    for step in range(1, iterations + 1):  # Adam on mean squared error
        p = 1 / (1 + np.exp(-c * (base + columns @ w)))
        grad = columns.T @ ((p - results) * p * (1 - p) * c) * (2 / len(results))
        m = 0.9 * m + 0.1 * grad
        v = 0.999 * v + 0.001 * grad * grad
        w -= (m / (1 - 0.9 ** step)) / (np.sqrt(v / (1 - 0.999 ** step)) + 1e-12)
        if step % 200 == 0:
            print(step, f"{error(base + columns @ w, results, k):.6f}", flush=True)
    for name, value, now in zip(NAMES, w, current_values()):
        print(f"{name:22} {value:8.1f}   (now {now:g})")


def check(path, epd_path="data/quiet-labeled.epd", count=200):
    columns, base, _ = load(path)
    values = current_values()
    mobility = [i for i, name in enumerate(NAMES) if name.startswith("mobility")]
    values[mobility] = 0
    with open(epd_path) as epd:
        for i, line in zip(range(count), epd):
            pos = Position(line.split(" c9 ")[0] + " 0 1")
            score = (E.evaluate(pos) - E.TEMPO) * pos.side
            assert abs(score - (base[i] + columns[i] @ values)) <= 1.01, (i, line)
    print(f"features match evaluate() on {count} positions")


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    {"extract": extract, "fit": fit, "check": check}[command](*args)
