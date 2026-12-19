"""Static evaluation: material plus piece-square tables, tapered between middlegame and endgame.

The values are the PeSTO tables (Ronald Friederich's Rofchade, via the Chess Programming Wiki,
https://www.chessprogramming.org/PeSTO%27s_Evaluation_Function). They are tuned as a set, so
they make a strong evaluation on their own.

Position keeps the sums up to date in make/unmake (`mg`, `eg`, `phase`), so evaluating a
position costs a few arithmetic operations instead of a board scan. The tables here are indexed
by piece code (negative for black, which wraps to the end of the 13-entry list) and mailbox square,
and already include the sign: white pieces add, black pieces subtract.
"""

# Piece order everywhere below: pawn, knight, bishop, rook, queen, king.
MG_VALUE = (82, 337, 365, 477, 1025, 0)
EG_VALUE = (94, 281, 297, 512, 936, 0)
PHASE_WEIGHT = (0, 1, 1, 2, 4, 0)
MAX_PHASE = 24  # 4 knights/bishops + 4 rooks * 2 + 2 queens * 4

# Tables are written from white's point of view with rank 8 on the first row,
# so index 0 is a8 and index 63 is h1.
MG_TABLES = (
    (  # pawn
        0, 0, 0, 0, 0, 0, 0, 0,
        98, 134, 61, 95, 68, 126, 34, -11,
        -6, 7, 26, 31, 65, 56, 25, -20,
        -14, 13, 6, 21, 23, 12, 17, -23,
        -27, -2, -5, 12, 17, 6, 10, -25,
        -26, -4, -4, -10, 3, 3, 33, -12,
        -35, -1, -20, -23, -15, 24, 38, -22,
        0, 0, 0, 0, 0, 0, 0, 0,
    ),
    (  # knight
        -167, -89, -34, -49, 61, -97, -15, -107,
        -73, -41, 72, 36, 23, 62, 7, -17,
        -47, 60, 37, 65, 84, 129, 73, 44,
        -9, 17, 19, 53, 37, 69, 18, 22,
        -13, 4, 16, 13, 28, 19, 21, -8,
        -23, -9, 12, 10, 19, 17, 25, -16,
        -29, -53, -12, -3, -1, 18, -14, -19,
        -105, -21, -58, -33, -17, -28, -19, -23,
    ),
    (  # bishop
        -29, 4, -82, -37, -25, -42, 7, -8,
        -26, 16, -18, -13, 30, 59, 18, -47,
        -16, 37, 43, 40, 35, 50, 37, -2,
        -4, 5, 19, 50, 37, 37, 7, -2,
        -6, 13, 13, 26, 34, 12, 10, 4,
        0, 15, 15, 15, 14, 27, 18, 10,
        4, 15, 16, 0, 7, 21, 33, 1,
        -33, -3, -14, -21, -13, -12, -39, -21,
    ),
    (  # rook
        32, 42, 32, 51, 63, 9, 31, 43,
        27, 32, 58, 62, 80, 67, 26, 44,
        -5, 19, 26, 36, 17, 45, 61, 16,
        -24, -11, 7, 26, 24, 35, -8, -20,
        -36, -26, -12, -1, 9, -7, 6, -23,
        -45, -25, -16, -17, 3, 0, -5, -33,
        -44, -16, -20, -9, -1, 11, -6, -71,
        -19, -13, 1, 17, 16, 7, -37, -26,
    ),
    (  # queen
        -28, 0, 29, 12, 59, 44, 43, 45,
        -24, -39, -5, 1, -16, 57, 28, 54,
        -13, -17, 7, 8, 29, 56, 47, 57,
        -27, -27, -16, -16, -1, 17, -2, 1,
        -9, -26, -9, -10, -2, -4, 3, -3,
        -14, 2, -11, -2, -5, 2, 14, 5,
        -35, -8, 11, 2, 8, 15, -3, 1,
        -1, -18, -9, 10, -15, -25, -31, -50,
    ),
    (  # king
        -65, 23, 16, -15, -56, -34, 2, 13,
        29, -1, -20, -7, -8, -4, -38, -29,
        -9, 24, 2, -16, -20, 6, 22, -22,
        -17, -20, -12, -27, -30, -25, -14, -36,
        -49, -1, -27, -39, -46, -44, -33, -51,
        -14, -14, -22, -46, -44, -30, -15, -27,
        1, 7, -8, -64, -43, -16, 9, 8,
        -15, 36, 12, -54, 8, -28, 24, 14,
    ),
)

EG_TABLES = (
    (  # pawn
        0, 0, 0, 0, 0, 0, 0, 0,
        178, 173, 158, 134, 147, 132, 165, 187,
        94, 100, 85, 67, 56, 53, 82, 84,
        32, 24, 13, 5, -2, 4, 17, 17,
        13, 9, -3, -7, -7, -8, 3, -1,
        4, 7, -6, 1, 0, -5, -1, -8,
        13, 8, 8, 10, 13, 0, 2, -7,
        0, 0, 0, 0, 0, 0, 0, 0,
    ),
    (  # knight
        -58, -38, -13, -28, -31, -27, -63, -99,
        -25, -8, -25, -2, -9, -25, -24, -52,
        -24, -20, 10, 9, -1, -9, -19, -41,
        -17, 3, 22, 22, 22, 11, 8, -18,
        -18, -6, 16, 25, 16, 17, 4, -18,
        -23, -3, -1, 15, 10, -3, -20, -22,
        -42, -20, -10, -5, -2, -20, -23, -44,
        -29, -51, -23, -15, -22, -18, -50, -64,
    ),
    (  # bishop
        -14, -21, -11, -8, -7, -9, -17, -24,
        -8, -4, 7, -12, -3, -13, -4, -14,
        2, -8, 0, -1, -2, 6, 0, 4,
        -3, 9, 12, 9, 14, 10, 3, 2,
        -6, 3, 13, 19, 7, 10, -3, -9,
        -12, -3, 8, 10, 13, 3, -7, -15,
        -14, -18, -7, -1, 4, -9, -15, -27,
        -23, -9, -23, -5, -9, -16, -5, -17,
    ),
    (  # rook
        13, 10, 18, 15, 12, 12, 8, 5,
        11, 13, 13, 11, -3, 3, 8, 3,
        7, 7, 7, 5, 4, -3, -5, -3,
        4, 3, 13, 1, 2, 1, -1, 2,
        3, 5, 8, 4, -5, -6, -8, -11,
        -4, 0, -5, -1, -7, -12, -8, -16,
        -6, -6, 0, 2, -9, -9, -11, -3,
        -9, 2, 3, -1, -5, -13, 4, -20,
    ),
    (  # queen
        -9, 22, 22, 27, 27, 19, 10, 20,
        -17, 20, 32, 41, 58, 25, 30, 0,
        -20, 6, 9, 49, 47, 35, 19, 9,
        3, 22, 24, 45, 57, 40, 57, 36,
        -18, 28, 19, 47, 31, 34, 39, 23,
        -16, -27, 15, 6, 9, 17, 10, 5,
        -22, -23, -30, -16, -16, -23, -36, -32,
        -33, -28, -22, -43, -5, -32, -20, -41,
    ),
    (  # king
        -74, -35, -18, -18, -11, 15, 4, -17,
        -12, 17, 14, 17, 17, 38, 23, 11,
        10, 17, 23, 15, 20, 45, 44, 13,
        -8, 22, 24, 27, 26, 33, 26, 3,
        -18, -4, 21, 24, 27, 23, 9, -11,
        -19, -3, 11, 21, 23, 16, 7, -9,
        -27, -11, 4, 13, 14, 4, -5, -17,
        -53, -34, -21, -11, -28, -14, -24, -43,
    ),
)


def _build(values, tables):
    """13 lists of 120 ints, indexed [piece code][mailbox square], signed for the piece's side."""
    result = [[0] * 120 for _ in range(13)]
    for kind in range(6):
        piece = kind + 1
        for y in range(8):
            for x in range(8):
                sq = 21 + x + 10 * y
                white_index = (7 - y) * 8 + x  # tables have rank 8 first
                black_index = y * 8 + x  # black sees the board mirrored
                result[piece][sq] = values[kind] + tables[kind][white_index]
                result[-piece][sq] = -(values[kind] + tables[kind][black_index])
    return result


MG = _build(MG_VALUE, MG_TABLES)
EG = _build(EG_VALUE, EG_TABLES)
PHASE = [0] * 13
for _kind in range(6):
    PHASE[_kind + 1] = PHASE[-(_kind + 1)] = PHASE_WEIGHT[_kind]

# Material signature: Position.material is the sum of MATERIAL[piece] over the board, so it
# holds a 4-bit count for each piece code (white pawn .. black king). Captures and promotions
# update it in make/unmake, which makes "how many bishops does white have?" a shift and a mask.
MATERIAL = [0] * 13
for _piece in range(-6, 7):
    if _piece:
        MATERIAL[_piece] = 1 << (4 * (_piece % 13))


def count_shift(piece):
    """Bit offset of piece's count in Position.material."""
    return 4 * (piece % 13)


W_BISHOPS, B_BISHOPS = count_shift(3), count_shift(-3)
W_ROOKS, B_ROOKS = count_shift(4), count_shift(-4)
# White knights, bishops, rooks, queens are fields 2..5 (bits 8..23); black's are fields 8..11
# (bits 32..47), because -5 % 13 = 8 and -2 % 13 = 11.
W_PIECES_MASK = 0xFFFF00
B_PIECES_MASK = 0xFFFF << 32

TEMPO = 10  # small bonus for the side to move

# ---- Pawn structure and king terms ------------------------------------------------------
# Pawn structure depends only on the pawns, so it is cached by Position.pawn_hash (a Zobrist
# hash of the pawns only). The terms that also depend on the kings (shelter, king distance to
# passed pawns) are cached a second time under the pawn hash combined with both king squares.
# Most positions in a search hit both caches. Values are (middlegame, endgame) centipawns,
# added on top of the PeSTO tables.

# The values were fitted by Texel tuning (logistic regression of game results on 1.4M quiet
# positions from the zurichess quiet-labeled set) with the PeSTO tables held fixed. The pawn
# tables already reward advanced pawns, so the passed pawn bonuses by rank come out small or
# negative; most of a passer's value is in the king distance terms.
BISHOP_PAIR = (18, 40)
DOUBLED = (-8, -23)  # per extra pawn on a file
ISOLATED = (-5, -5)
# Passed pawn bonus by relative rank (0 = own back rank, 7 = promotion rank).
PASSED_MG = (0, -5, -12, -16, 5, -4, -35, 0)
PASSED_EG = (0, -4, 0, 1, 7, 7, -28, 0)
# Endgame: enemy king far from the passer's stop square is good, own king far is bad.
PASSED_KING_ENEMY = 11
PASSED_KING_OWN = 6
PASSED_KING_WEIGHT = (0, 0, 0, 1, 2, 3, 4, 0)
# Pawn defended by another pawn or standing next to one, by relative rank.
CONNECTED_MG = (0, 7, 8, 9, 15, 19, 60, 0)
CONNECTED_EG = (0, -4, 3, -2, -2, 0, 20, 0)
# Middlegame king shelter: own pawns on the king's file and the files next to it.
SHIELD_BY_DISTANCE = (0, 4, 0, -6)  # nearest own pawn 1, 2, 3 ranks ahead of the king
SHIELD_MISSING = -7  # no own pawn ahead on that file (or 4+ ranks away)
SHIELD_OPEN = -22  # extra when the file has no pawns at all
# Rook on a file without own pawns: open (no pawns at all) or half-open (only enemy pawns).
ROOK_OPEN = (33, 5)
ROOK_HALF_OPEN = (11, 20)

PAWN_CACHE = {}
KING_CACHE = {}
# Entries hold only ints and tuples, so Python's garbage collector stops tracking them; with
# lists inside, full collections over a big cache took long enough to lose games on time.
CACHE_MAX = 1 << 17

# Keys that mix the king squares into the pawn hash for KING_CACHE.
_king_rng = __import__("random").Random(20261219)
KING_KEY_WHITE = [_king_rng.getrandbits(64) for _ in range(120)]
KING_KEY_BLACK = [_king_rng.getrandbits(64) for _ in range(120)]
del _king_rng

# Chebyshev distance between two mailbox squares.
DISTANCE = [[max(abs(a % 10 - b % 10), abs(a // 10 - b // 10)) for b in range(120)]
            for a in range(120)]


def pawn_terms(board):
    """Pawn structure from white's point of view: (mg, eg, passers, white files, black files,
    rook file bonuses). passers lists (square, relative rank, side) of passed pawns; files[f] are
    the ranks of that side's pawns on file f (1..8; 0 and 9 stay empty)."""
    white = [[] for _ in range(10)]
    black = [[] for _ in range(10)]
    # list.index scans in C, which is much faster than a Python loop over the board.
    for code, files in ((1, white), (-1, black)):
        index = board.index
        sq = 20
        try:
            while True:
                sq = index(code, sq + 1, 99)
                files[sq % 10].append(sq // 10 - 2)
        except ValueError:
            pass
    # Most advanced black pawn and least advanced white pawn per file, for passed pawn tests.
    black_max = [max(ranks) if ranks else -1 for ranks in black]
    white_min = [min(ranks) if ranks else 8 for ranks in white]

    mg = eg = 0
    passers = []
    for side, own in ((1, white), (-1, black)):
        side_mg = side_eg = 0
        for f in range(1, 9):
            ranks = own[f]
            if not ranks:
                continue
            count = len(ranks)
            if count > 1:
                side_mg += DOUBLED[0] * (count - 1)
                side_eg += DOUBLED[1] * (count - 1)
            if not own[f - 1] and not own[f + 1]:
                side_mg += ISOLATED[0] * count
                side_eg += ISOLATED[1] * count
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
                    side_mg += CONNECTED_MG[rel]
                    side_eg += CONNECTED_EG[rel]
                if passed:
                    side_mg += PASSED_MG[rel]
                    side_eg += PASSED_EG[rel]
                    if PASSED_KING_WEIGHT[rel]:
                        passers.append((sq, rel, side))
        mg += side_mg * side
        eg += side_eg * side
    # Bonus for a rook of each side on each file, signed for white's point of view.
    rook_files = []
    for side, own, enemy in ((1, white, black), (-1, black, white)):
        mg_bonus = [0] * 10
        eg_bonus = [0] * 10
        for f in range(1, 9):
            if not own[f]:
                bonus = ROOK_HALF_OPEN if enemy[f] else ROOK_OPEN
                mg_bonus[f] = bonus[0] * side
                eg_bonus[f] = bonus[1] * side
        rook_files += [tuple(mg_bonus), tuple(eg_bonus)]
    return (mg, eg, tuple(passers), tuple(map(tuple, white)), tuple(map(tuple, black)),
            tuple(rook_files))


def king_terms(entry, white_king, black_king):
    """King shelter and king distance to passed pawns added to the pawn terms: (mg, eg) from
    white's point of view, then the rook file bonuses (white mg, white eg, black mg, black eg)."""
    mg, eg, passers, white, black, rook_files = entry
    for sq, rel, side in passers:
        stop = sq + 10 * side
        if side == 1:
            own_king, enemy_king = white_king, black_king
        else:
            own_king, enemy_king = black_king, white_king
        eg += side * PASSED_KING_WEIGHT[rel] * (PASSED_KING_ENEMY * DISTANCE[enemy_king][stop]
                                                - PASSED_KING_OWN * DISTANCE[own_king][stop])
    for side, king, own, enemy in ((1, white_king, white, black), (-1, black_king, black, white)):
        king_file = king % 10
        king_rank = king // 10 - 2
        shelter = 0
        for f in (king_file - 1, king_file, king_file + 1):
            if f < 1 or f > 8:
                continue
            nearest = 9
            for y in own[f]:
                ahead = (y - king_rank) * side
                if 0 < ahead < nearest:
                    nearest = ahead
            if nearest <= 3:
                shelter += SHIELD_BY_DISTANCE[nearest]
            else:
                shelter += SHIELD_MISSING
                if not enemy[f]:
                    shelter += SHIELD_OPEN
        mg += shelter * side
    return (mg, eg, *rook_files)


def evaluate(position, pawn_cache=PAWN_CACHE, king_cache=KING_CACHE):
    """Score in centipawns from the side to move's point of view."""
    phase = position.phase
    if phase > MAX_PHASE:
        phase = MAX_PHASE
    mg = position.mg
    eg = position.eg

    pawn_key = position.pawn_hash
    kings = position.kings
    white_king = kings[1]
    black_king = kings[-1]
    key = pawn_key ^ KING_KEY_WHITE[white_king] ^ KING_KEY_BLACK[black_king]
    terms = king_cache.get(key)
    if terms is None:
        entry = pawn_cache.get(pawn_key)
        if entry is None:
            if len(pawn_cache) >= CACHE_MAX:
                pawn_cache.clear()
            entry = pawn_cache[pawn_key] = pawn_terms(position.board)
        if len(king_cache) >= CACHE_MAX:
            king_cache.clear()
        terms = king_cache[key] = king_terms(entry, white_king, black_king)
    mg += terms[0]
    eg += terms[1]

    material = position.material
    count = material >> W_ROOKS & 15
    if count:
        index = position.board.index  # finds the rooks in C, faster than scanning in Python
        rook_mg, rook_eg = terms[2], terms[3]
        sq = 20
        for _ in range(count):
            sq = index(4, sq + 1)
            mg += rook_mg[sq % 10]
            eg += rook_eg[sq % 10]
    count = material >> B_ROOKS & 15
    if count:
        index = position.board.index
        rook_mg, rook_eg = terms[4], terms[5]
        sq = 20
        for _ in range(count):
            sq = index(-4, sq + 1)
            mg += rook_mg[sq % 10]
            eg += rook_eg[sq % 10]
    if material >> W_BISHOPS & 15 >= 2:
        mg += BISHOP_PAIR[0]
        eg += BISHOP_PAIR[1]
    if material >> B_BISHOPS & 15 >= 2:
        mg -= BISHOP_PAIR[0]
        eg -= BISHOP_PAIR[1]

    # Divide after applying the side so mirrored positions round the same way.
    return (mg * phase + eg * (MAX_PHASE - phase)) * position.side // MAX_PHASE + TEMPO


def full_scores(board):
    """(mg, eg, phase) computed from scratch; Position uses it on set_fen and tests check it."""
    mg = eg = phase = 0
    for sq in range(120):
        piece = board[sq]
        if piece and piece != 7:
            mg += MG[piece][sq]
            eg += EG[piece][sq]
            phase += PHASE[piece]
    return mg, eg, phase
