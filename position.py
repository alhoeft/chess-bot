"""Fast board representation for search: integer mailbox with make/unmake.

The board is a flat list of 120 ints (a 10x12 "mailbox"): the 8x8 board sits in the middle
and is surrounded by OFF squares, so a piece walking off the edge always lands on OFF and
no bounds checks are needed. Square of file x (0 = a) and rank y (0 = rank 1) is 21 + x + 10 * y.

Pieces are ints: PAWN..KING for white, the negatives for black, EMPTY for an empty square.
Sides are WHITE = 1 and BLACK = -1, so `piece * side > 0` means "my piece".

A move is an int: from | to << 7 | promotion piece type << 14 | flag << 17.

make/unmake also keep a Zobrist hash (`hash`, for the transposition table and repetition checks)
and the evaluation sums (`mg`, `eg`, `phase`, see evaluation.py) up to date, plus a pawn-only
hash (`pawn_hash`, key of evaluation.py's pawn cache) and a material signature (`material`, piece
counts in 4-bit fields, see evaluation.MATERIAL).
"""
import random

from evaluation import B_PIECES_MASK, EG, MATERIAL, MG, PHASE, W_PIECES_MASK, full_scores

EMPTY, PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 0, 1, 2, 3, 4, 5, 6
OFF = 7
WHITE, BLACK = 1, -1

# Move flags.
NORMAL, DOUBLE_PUSH, EN_PASSANT, CASTLE = 0, 1, 2, 3

# Castling rights bits.
WHITE_KINGSIDE, WHITE_QUEENSIDE, BLACK_KINGSIDE, BLACK_QUEENSIDE = 1, 2, 4, 8

KNIGHT_STEPS = (21, 19, 12, 8, -21, -19, -12, -8)
BISHOP_STEPS = (11, 9, -11, -9)
ROOK_STEPS = (10, -10, 1, -1)
KING_STEPS = ROOK_STEPS + BISHOP_STEPS

SQUARES = tuple(21 + x + 10 * y for y in range(8) for x in range(8))
FILES = "abcdefgh"
LETTERS = {PAWN: "p", KNIGHT: "n", BISHOP: "b", ROOK: "r", QUEEN: "q", KING: "k"}
PIECE_TYPES = {letter: piece for piece, letter in LETTERS.items()}

E1, H1, A1, E8, H8, A8 = 25, 28, 21, 95, 98, 91

# castling &= CASTLING_MASK[square] for both squares of a move clears the rights it loses.
CASTLING_MASK = [15] * 120
CASTLING_MASK[E1] = 15 & ~(WHITE_KINGSIDE | WHITE_QUEENSIDE)
CASTLING_MASK[H1] = 15 & ~WHITE_KINGSIDE
CASTLING_MASK[A1] = 15 & ~WHITE_QUEENSIDE
CASTLING_MASK[E8] = 15 & ~(BLACK_KINGSIDE | BLACK_QUEENSIDE)
CASTLING_MASK[H8] = 15 & ~BLACK_KINGSIDE
CASTLING_MASK[A8] = 15 & ~BLACK_QUEENSIDE

# Pieces of each side, for "is this an enemy?" tests that must also reject OFF.
PIECES_OF = {
    WHITE: frozenset(range(1, 7)),
    BLACK: frozenset(range(-6, 0)),
}

# Empty-board attack relation between a king square and another square, one bit per kind of
# attacker: ATTACK_RELATION[king][sq] & ATTACK_BIT[piece] is nonzero if that piece on sq would
# attack the king with nothing in between. Search uses it to skip most is_attacked() calls:
# a piece that is not on a line with its own king can't be pinned, and a move whose squares
# have no relation to the enemy king can't give check.
ON_LINE = 1 << QUEEN
ATTACK_BIT = [0] * 13
for _piece in (PAWN, KNIGHT, BISHOP, ROOK, QUEEN):
    ATTACK_BIT[_piece] = ATTACK_BIT[-_piece] = 1 << _piece
ATTACK_BIT[-PAWN] = 1  # pawns of the two sides attack in opposite directions


def _attack_relation(king):
    relation = [0] * 120
    if king not in SQUARES:
        return relation
    for steps, bit in ((BISHOP_STEPS, 1 << BISHOP), (ROOK_STEPS, 1 << ROOK)):
        for step in steps:
            sq = king + step
            while sq in SQUARES:
                relation[sq] = bit | ON_LINE
                sq += step
    for side in (WHITE, BLACK):
        for sq in (king - 10 * side - 1, king - 10 * side + 1):
            if sq in SQUARES:
                relation[sq] |= ATTACK_BIT[PAWN * side]
    for step in KNIGHT_STEPS:
        if king + step in SQUARES:
            relation[king + step] |= 1 << KNIGHT
    return relation


# LINE[king][sq] = (squares from the king out through sq to the edge, the slider that moves along
# that line: BISHOP or ROOK), or None if they don't share a line.
LINE = [[None] * 120 for _ in range(120)]
for _king in SQUARES:
    for _steps, _slider in ((BISHOP_STEPS, BISHOP), (ROOK_STEPS, ROOK)):
        for _step in _steps:
            _squares = []
            _sq = _king + _step
            while _sq in SQUARES:
                _squares.append(_sq)
                _sq += _step
            for _sq in _squares:
                LINE[_king][_sq] = (tuple(_squares), _slider)

ATTACK_RELATION = [_attack_relation(king) for king in range(120)]



def _jumps(steps):
    """Per square, the board squares these single steps reach."""
    return [tuple(sq + step for step in steps if sq + step in SQUARES) if sq in SQUARES else ()
            for sq in range(120)]


def _rays(steps):
    """Per square, one tuple of squares per direction, nearest first. Precomputed so that move
    generation loops over tuples instead of stepping square by square and testing for OFF."""
    table = []
    for sq in range(120):
        rays = []
        for step in steps if sq in SQUARES else ():
            ray = []
            to = sq + step
            while to in SQUARES:
                ray.append(to)
                to += step
            if ray:
                rays.append(tuple(ray))
        table.append(tuple(rays))
    return table


KNIGHT_JUMPS = _jumps(KNIGHT_STEPS)
KING_JUMPS = _jumps(KING_STEPS)
# Indexed by piece type; only bishop, rook and queen have rays.
RAYS = (None, None, None, _rays(BISHOP_STEPS), _rays(ROOK_STEPS), _rays(KING_STEPS))

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

# Zobrist keys: ZOBRIST[piece][square] (negative pieces wrap to the end of the list),
# plus keys for the side to move, castling rights and the en passant square.
_rng = random.Random(20261218)
ZOBRIST = [[_rng.getrandbits(64) for _ in range(120)] for _ in range(13)]
ZOBRIST[EMPTY] = [0] * 120
ZOBRIST_SIDE = _rng.getrandbits(64)
ZOBRIST_CASTLING = [_rng.getrandbits(64) for _ in range(16)]
ZOBRIST_EP = [_rng.getrandbits(64) for _ in range(120)]
ZOBRIST_EP[0] = 0
del _rng


def square(x, y):
    return 21 + x + 10 * y


def coords(sq):
    """(x, y) of a mailbox square."""
    return sq % 10 - 1, sq // 10 - 2


def square_name(sq):
    x, y = coords(sq)
    return f"{FILES[x]}{y + 1}"


def encode_move(from_sq, to_sq, promotion=0, flag=NORMAL):
    return from_sq | to_sq << 7 | promotion << 14 | flag << 17


def move_from(move):
    return move & 127


def move_to(move):
    return move >> 7 & 127


def move_promotion(move):
    return move >> 14 & 7


def move_flag(move):
    return move >> 17


def move_to_uci(move):
    text = square_name(move & 127) + square_name(move >> 7 & 127)
    promotion = move >> 14 & 7
    if promotion:
        text += LETTERS[promotion]
    return text


class Position:
    def __init__(self, fen=START_FEN):
        self.board = [OFF] * 120
        self.side = WHITE
        self.castling = 0
        self.ep = 0  # square a pawn can capture onto en passant, 0 if none
        self.halfmove = 0
        self.fullmove = 1
        self.kings = [0, 0, 0]  # kings[WHITE] and kings[BLACK] (index -1)
        self.history = []
        self.hash = 0
        self.mg = self.eg = self.phase = 0
        self.pawn_hash = 0
        self.material = 0
        self.set_fen(fen)

    # ---- FEN -------------------------------------------------------------

    def set_fen(self, fen):
        fields = fen.split()
        placement = fields[0]
        turn = fields[1] if len(fields) > 1 else "w"
        castling = fields[2] if len(fields) > 2 else "-"
        en_passant = fields[3] if len(fields) > 3 else "-"
        halfmove = fields[4] if len(fields) > 4 else "0"
        fullmove = fields[5] if len(fields) > 5 else "1"

        board = [OFF] * 120
        for sq in SQUARES:
            board[sq] = EMPTY
        for rank_index, rank_text in enumerate(placement.split("/")):
            y = 7 - rank_index
            x = 0
            for char in rank_text:
                if char.isdigit():
                    x += int(char)
                    continue
                piece = PIECE_TYPES[char.lower()]
                if char.islower():
                    piece = -piece
                board[square(x, y)] = piece
                if piece == KING:
                    self.kings[WHITE] = square(x, y)
                elif piece == -KING:
                    self.kings[BLACK] = square(x, y)
                x += 1
        self.board = board

        rights = {"K": WHITE_KINGSIDE, "Q": WHITE_QUEENSIDE, "k": BLACK_KINGSIDE, "q": BLACK_QUEENSIDE}
        needs = {  # king and rook squares each right needs
            WHITE_KINGSIDE: ((E1, KING), (H1, ROOK)),
            WHITE_QUEENSIDE: ((E1, KING), (A1, ROOK)),
            BLACK_KINGSIDE: ((E8, -KING), (H8, -ROOK)),
            BLACK_QUEENSIDE: ((E8, -KING), (A8, -ROOK)),
        }
        self.castling = 0
        for char in castling:
            right = rights.get(char)
            if right and all(board[sq] == piece for sq, piece in needs[right]):
                self.castling |= right

        self.side = WHITE if turn == "w" else BLACK
        if en_passant == "-":
            self.ep = 0
        else:
            self.ep = square(FILES.index(en_passant[0]), int(en_passant[1]) - 1)
        self.halfmove = int(halfmove) if halfmove.isdigit() else 0
        self.fullmove = int(fullmove) if fullmove.isdigit() else 1
        self.history = []
        self.hash = self.compute_hash()
        self.mg, self.eg, self.phase = full_scores(board)
        self.pawn_hash = self.compute_pawn_hash()
        self.material = self.compute_material()

    def compute_hash(self):
        """Zobrist hash from scratch (make/unmake update it incrementally)."""
        key = 0
        for sq in SQUARES:
            key ^= ZOBRIST[self.board[sq]][sq]
        if self.side == BLACK:
            key ^= ZOBRIST_SIDE
        return key ^ ZOBRIST_CASTLING[self.castling] ^ ZOBRIST_EP[self.ep]

    def compute_pawn_hash(self):
        """Zobrist hash of the pawns only (make/unmake update it incrementally)."""
        key = 0
        for sq in SQUARES:
            piece = self.board[sq]
            if piece == PAWN or piece == -PAWN:
                key ^= ZOBRIST[piece][sq]
        return key

    def compute_material(self):
        """Material signature from scratch (make/unmake update it incrementally)."""
        total = 0
        for sq in SQUARES:
            piece = self.board[sq]
            if piece:
                total += MATERIAL[piece]
        return total

    def fen(self):
        ranks = []
        for y in range(7, -1, -1):
            text, empty = "", 0
            for x in range(8):
                piece = self.board[square(x, y)]
                if piece == EMPTY:
                    empty += 1
                    continue
                if empty:
                    text += str(empty)
                    empty = 0
                letter = LETTERS[abs(piece)]
                text += letter.upper() if piece > 0 else letter
            if empty:
                text += str(empty)
            ranks.append(text)
        castling = "".join(
            letter for bit, letter in ((WHITE_KINGSIDE, "K"), (WHITE_QUEENSIDE, "Q"),
                                       (BLACK_KINGSIDE, "k"), (BLACK_QUEENSIDE, "q"))
            if self.castling & bit
        )
        en_passant = square_name(self.ep) if self.ep else "-"
        turn = "w" if self.side == WHITE else "b"
        return f"{'/'.join(ranks)} {turn} {castling or '-'} {en_passant} {self.halfmove} {self.fullmove}"

    # ---- Attacks -----------------------------------------------------------

    def is_attacked(self, sq, by):
        """True if side `by` attacks square sq. Looks outward from sq instead of scanning the board."""
        board = self.board
        pawn = PAWN * by
        behind = sq - 10 * by
        if board[behind - 1] == pawn or board[behind + 1] == pawn:
            return True
        knight = KNIGHT * by
        for step in KNIGHT_STEPS:
            if board[sq + step] == knight:
                return True
        bishop, rook, queen, king = BISHOP * by, ROOK * by, QUEEN * by, KING * by
        for step in BISHOP_STEPS:
            target = sq + step
            piece = board[target]
            if piece == king:
                return True
            while piece == EMPTY:
                target += step
                piece = board[target]
            if piece == bishop or piece == queen:
                return True
        for step in ROOK_STEPS:
            target = sq + step
            piece = board[target]
            if piece == king:
                return True
            while piece == EMPTY:
                target += step
                piece = board[target]
            if piece == rook or piece == queen:
                return True
        return False

    def line_attacked(self, line, by):
        """True if a slider of side `by` attacks the king along line, an entry of LINE. Much
        cheaper than is_attacked() when only this line can have changed."""
        board = self.board
        squares, slider = line
        for sq in squares:
            piece = board[sq]
            if piece:
                return piece == slider * by or piece == QUEEN * by
        return False

    def in_check(self, side=None):
        side = side or self.side
        return self.is_attacked(self.kings[side], -side)

    def pinned_squares(self, side):
        """Squares of side's pieces that are pinned to their own king."""
        board = self.board
        king_sq = self.kings[side]
        pinned = set()
        enemy_bishop, enemy_rook, enemy_queen = -BISHOP * side, -ROOK * side, -QUEEN * side
        for steps, slider in ((BISHOP_STEPS, enemy_bishop), (ROOK_STEPS, enemy_rook)):
            for step in steps:
                target = king_sq + step
                piece = board[target]
                while piece == EMPTY:
                    target += step
                    piece = board[target]
                if piece == OFF or piece * side < 0:
                    continue
                blocker = target
                target += step
                piece = board[target]
                while piece == EMPTY:
                    target += step
                    piece = board[target]
                if piece == slider or piece == enemy_queen:
                    pinned.add(blocker)
        return pinned

    # ---- Move generation -----------------------------------------------------

    def pseudo_legal_moves(self):
        """All moves that obey piece movement rules, ignoring whether the own king is left in check.
        Castling moves are fully checked here (including attacked squares)."""
        board = self.board
        side = self.side
        enemies = PIECES_OF[-side]
        moves = []
        append = moves.append
        forward = 10 * side
        start_low, start_high = (31, 38) if side == WHITE else (81, 88)
        promo_low, promo_high = (91, 98) if side == WHITE else (21, 28)
        ep = self.ep

        own = PIECES_OF[side]
        for sq in [sq for sq in SQUARES if board[sq] in own]:
            piece = board[sq] * side
            if piece == PAWN:
                to = sq + forward
                if board[to] == EMPTY:
                    if promo_low <= to <= promo_high:
                        for promotion in (QUEEN, ROOK, BISHOP, KNIGHT):
                            append(sq | to << 7 | promotion << 14)
                    else:
                        append(sq | to << 7)
                        if start_low <= sq <= start_high and board[to + forward] == EMPTY:
                            append(sq | (to + forward) << 7 | DOUBLE_PUSH << 17)
                for to in (sq + forward - 1, sq + forward + 1):
                    if board[to] in enemies:
                        if promo_low <= to <= promo_high:
                            for promotion in (QUEEN, ROOK, BISHOP, KNIGHT):
                                append(sq | to << 7 | promotion << 14)
                        else:
                            append(sq | to << 7)
                    elif to == ep:
                        append(sq | to << 7 | EN_PASSANT << 17)
            elif piece == KNIGHT or piece == KING:
                for to in (KNIGHT_JUMPS if piece == KNIGHT else KING_JUMPS)[sq]:
                    target = board[to]
                    if target == EMPTY or target in enemies:
                        append(sq | to << 7)
            else:
                for ray in RAYS[piece][sq]:
                    for to in ray:
                        target = board[to]
                        if target:
                            if target in enemies:
                                append(sq | to << 7)
                            break
                        append(sq | to << 7)

        if self.castling:
            self._castling_moves(append)
        return moves

    def _castling_moves(self, append):
        board = self.board
        side = self.side
        if side == WHITE:
            king_sq, kingside, queenside = E1, WHITE_KINGSIDE, WHITE_QUEENSIDE
        else:
            king_sq, kingside, queenside = E8, BLACK_KINGSIDE, BLACK_QUEENSIDE
        rights = self.castling
        if not rights & (kingside | queenside) or self.is_attacked(king_sq, -side):
            return
        if (rights & kingside and board[king_sq + 1] == EMPTY and board[king_sq + 2] == EMPTY
                and not self.is_attacked(king_sq + 1, -side)
                and not self.is_attacked(king_sq + 2, -side)):
            append(king_sq | (king_sq + 2) << 7 | CASTLE << 17)
        if (rights & queenside and board[king_sq - 1] == EMPTY and board[king_sq - 2] == EMPTY
                and board[king_sq - 3] == EMPTY
                and not self.is_attacked(king_sq - 1, -side)
                and not self.is_attacked(king_sq - 2, -side)):
            append(king_sq | (king_sq - 2) << 7 | CASTLE << 17)

    def legal_moves(self):
        """All legal moves. Only moves that could expose the king (king moves, pinned pieces,
        en passant, or any move while in check) are tried with make/unmake."""
        side = self.side
        king_sq = self.kings[side]
        checked = self.is_attacked(king_sq, -side)
        pinned = self.pinned_squares(side)
        legal = []
        for move in self.pseudo_legal_moves():
            from_sq = move & 127
            flag = move >> 17
            if flag == CASTLE or not (checked or from_sq == king_sq or from_sq in pinned
                                      or flag == EN_PASSANT):
                legal.append(move)
                continue
            self.make(move)
            if not self.is_attacked(self.kings[side], -side):
                legal.append(move)
            self.unmake()
        return legal

    # ---- Make / unmake -------------------------------------------------------

    def make(self, move):
        board = self.board
        side = self.side
        from_sq = move & 127
        to_sq = move >> 7 & 127
        flag = move >> 17
        piece = board[from_sq]
        captured = board[to_sq]
        castling = self.castling
        key = self.hash
        mg = self.mg
        eg = self.eg
        pawn_key = self.pawn_hash
        material = self.material
        self.history.append((move, captured, castling, self.ep, self.halfmove,
                             key, mg, eg, self.phase, pawn_key, material))

        board[to_sq] = piece
        board[from_sq] = EMPTY
        zp = ZOBRIST[piece]
        key ^= zp[from_sq] ^ zp[to_sq] ^ ZOBRIST_SIDE ^ ZOBRIST_EP[self.ep]
        mg += MG[piece][to_sq] - MG[piece][from_sq]
        eg += EG[piece][to_sq] - EG[piece][from_sq]
        kind = piece * side
        if kind == PAWN:
            pawn_key ^= zp[from_sq] ^ zp[to_sq]
        if captured:
            key ^= ZOBRIST[captured][to_sq]
            mg -= MG[captured][to_sq]
            eg -= EG[captured][to_sq]
            self.phase -= PHASE[captured]
            material -= MATERIAL[captured]
            if captured == -PAWN * side:
                pawn_key ^= ZOBRIST[captured][to_sq]
        if flag:
            if flag == EN_PASSANT:
                ep_sq = to_sq - 10 * side
                pawn = board[ep_sq]
                board[ep_sq] = EMPTY
                key ^= ZOBRIST[pawn][ep_sq]
                pawn_key ^= ZOBRIST[pawn][ep_sq]
                material -= MATERIAL[pawn]
                mg -= MG[pawn][ep_sq]
                eg -= EG[pawn][ep_sq]
            elif flag == CASTLE:
                if to_sq > from_sq:
                    rook_from, rook_to = from_sq + 3, from_sq + 1
                else:
                    rook_from, rook_to = from_sq - 4, from_sq - 1
                rook = board[rook_from]
                board[rook_to] = rook
                board[rook_from] = EMPTY
                key ^= ZOBRIST[rook][rook_from] ^ ZOBRIST[rook][rook_to]
                mg += MG[rook][rook_to] - MG[rook][rook_from]
                eg += EG[rook][rook_to] - EG[rook][rook_from]
        promotion = move >> 14 & 7
        if promotion:
            promoted = promotion * side
            board[to_sq] = promoted
            key ^= zp[to_sq] ^ ZOBRIST[promoted][to_sq]
            mg += MG[promoted][to_sq] - MG[piece][to_sq]
            eg += EG[promoted][to_sq] - EG[piece][to_sq]
            self.phase += PHASE[promoted]
            pawn_key ^= zp[to_sq]
            material += MATERIAL[promoted] - MATERIAL[piece]
        if kind == KING:
            self.kings[side] = to_sq

        castling &= CASTLING_MASK[from_sq] & CASTLING_MASK[to_sq]
        if castling != self.castling:
            key ^= ZOBRIST_CASTLING[self.castling] ^ ZOBRIST_CASTLING[castling]
            self.castling = castling
        if flag == DOUBLE_PUSH:
            self.ep = from_sq + 10 * side
            key ^= ZOBRIST_EP[self.ep]
        else:
            self.ep = 0
        if captured or piece == PAWN * side:
            self.halfmove = 0
        else:
            self.halfmove += 1
        if side == BLACK:
            self.fullmove += 1
        self.side = -side
        self.hash = key
        self.mg = mg
        self.eg = eg
        self.pawn_hash = pawn_key
        self.material = material

    def unmake(self):
        (move, captured, self.castling, self.ep, self.halfmove,
         self.hash, self.mg, self.eg, self.phase, self.pawn_hash, self.material) = self.history.pop()
        board = self.board
        side = -self.side
        self.side = side
        if side == BLACK:
            self.fullmove -= 1
        from_sq = move & 127
        to_sq = move >> 7 & 127
        flag = move >> 17
        piece = board[to_sq]
        if move >> 14 & 7:
            piece = PAWN * side
        board[from_sq] = piece
        board[to_sq] = captured
        if flag == EN_PASSANT:
            board[to_sq - 10 * side] = -PAWN * side
        elif flag == CASTLE:
            if to_sq > from_sq:
                board[from_sq + 3] = board[from_sq + 1]
                board[from_sq + 1] = EMPTY
            else:
                board[from_sq - 4] = board[from_sq - 1]
                board[from_sq - 1] = EMPTY
        if piece == KING * side:
            self.kings[side] = from_sq

    def make_null(self):
        """Pass the turn (for null-move pruning in search). Undo with unmake_null()."""
        self.history.append((0, EMPTY, self.castling, self.ep, self.halfmove,
                             self.hash, self.mg, self.eg, self.phase, self.pawn_hash, self.material))
        self.hash ^= ZOBRIST_SIDE ^ ZOBRIST_EP[self.ep]
        self.ep = 0
        self.halfmove = 0  # repetition checks must not look back across a null move
        self.side = -self.side

    def unmake_null(self):
        (_, _, self.castling, self.ep, self.halfmove,
         self.hash, self.mg, self.eg, self.phase, self.pawn_hash, self.material) = self.history.pop()
        self.side = -self.side

    # ---- Captures and draws (for search) -------------------------------------

    def pseudo_captures(self):
        """Pseudo-legal captures and queen promotions, for quiescence search."""
        board = self.board
        side = self.side
        enemies = PIECES_OF[-side]
        moves = []
        append = moves.append
        forward = 10 * side
        promo_low, promo_high = (91, 98) if side == WHITE else (21, 28)
        ep = self.ep
        promo = QUEEN << 14

        own = PIECES_OF[side]
        for sq in [sq for sq in SQUARES if board[sq] in own]:
            piece = board[sq] * side
            if piece == PAWN:
                to = sq + forward
                promoting = promo_low <= to <= promo_high
                if promoting and board[to] == EMPTY:
                    append(sq | to << 7 | promo)
                for to in (sq + forward - 1, sq + forward + 1):
                    if board[to] in enemies:
                        append(sq | to << 7 | promo if promoting else sq | to << 7)
                    elif to == ep:
                        append(sq | to << 7 | EN_PASSANT << 17)
            elif piece == KNIGHT or piece == KING:
                for to in (KNIGHT_JUMPS if piece == KNIGHT else KING_JUMPS)[sq]:
                    if board[to] in enemies:
                        append(sq | to << 7)
            else:
                for ray in RAYS[piece][sq]:
                    for to in ray:
                        target = board[to]
                        if target:
                            if target in enemies:
                                append(sq | to << 7)
                            break
        return moves

    def is_repetition(self, count=1):
        """True if the current position occurred `count` times before (since the last capture
        or pawn move). count=1 is what search uses; count=2 is a threefold repetition."""
        key = self.hash
        history = self.history
        seen = 0
        last = len(history) - self.halfmove
        if last < 0:
            last = 0
        for index in range(len(history) - 2, last - 1, -2):
            if history[index][5] == key:
                seen += 1
                if seen >= count:
                    return True
        return False

    def has_non_pawn_material(self, side):
        """True if side has a knight, bishop, rook or queen (read from the material signature)."""
        return bool(self.material & (W_PIECES_MASK if side == WHITE else B_PIECES_MASK))

    # ---- Helpers -------------------------------------------------------------

    def find_move(self, from_sq, to_sq, promotion=0):
        """The legal move matching these squares (promotion defaults to queen), or None."""
        for move in self.legal_moves():
            if move & 127 == from_sq and move >> 7 & 127 == to_sq:
                move_promo = move >> 14 & 7
                if move_promo == 0 or move_promo == (promotion or QUEEN):
                    return move
        return None

    def copy(self):
        clone = Position.__new__(Position)
        clone.board = self.board[:]
        clone.side = self.side
        clone.castling = self.castling
        clone.ep = self.ep
        clone.halfmove = self.halfmove
        clone.fullmove = self.fullmove
        clone.kings = self.kings[:]
        clone.history = self.history[:]
        clone.hash = self.hash
        clone.mg, clone.eg, clone.phase = self.mg, self.eg, self.phase
        clone.pawn_hash, clone.material = self.pawn_hash, self.material
        return clone


def perft(position, depth):
    """Count leaf nodes of the legal move tree (bulk-counts at depth 1)."""
    moves = position.legal_moves()
    if depth <= 1:
        return len(moves) if depth == 1 else 1
    total = 0
    for move in moves:
        position.make(move)
        total += perft(position, depth - 1)
        position.unmake()
    return total
