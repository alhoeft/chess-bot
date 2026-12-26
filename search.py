"""Alpha-beta search on position.Position.

- Negamax with principal variation search (PVS), iterative deepening and aspiration windows.
- Quiescence search over captures, with delta pruning and no captures that lose a bigger piece to
  a pawn; replies to checks are searched in full.
- Transposition table (a dict keyed by the Zobrist hash), also used by quiescence, and a cache of
  static evaluations.
- Move ordering: hash move (before generating the rest), MVV-LVA captures, two killer moves per
  ply, history heuristic (with a penalty for quiet moves that failed), losing captures last.
- Pruning: null move, reverse futility, razoring, futility, late move pruning, late move
  reductions, internal iterative reduction. Check extension.
- ATTACK_RELATION and LINE (position.py) skip most of the "is a king attacked?" tests.
- Draws: repetition (one earlier occurrence counts inside the search) and the 50-move rule.

Time: `search()` takes a hard limit (never exceeded: the search aborts mid-iteration and returns
the best move found so far) and a soft limit (no new iteration starts after it). The soft limit
is scaled after each iteration: shorter when the best move has stayed the same for several
iterations, longer when the best move just changed or the score dropped.
"""
import gc
import math
import time

from evaluation import evaluate
from position import (ATTACK_BIT, ATTACK_RELATION, EMPTY, EN_PASSANT, LINE, ON_LINE, PAWN, QUEEN,
                      move_to_uci)

INF = 1_000_000
MATE = 100_000
MATE_BOUND = MATE - 1000  # scores beyond this are mates

EXACT, LOWER, UPPER = 0, 1, 2
TT_MAX_ENTRIES = 1_500_000  # checked between searches; twice this clears the table mid-search
EVAL_CACHE_MAX = 1_000_000

# Piece values for move ordering and delta pruning (index = piece type).
ORDER_VALUE = (0, 100, 320, 330, 500, 900, 20000, 0)
DELTA_MARGIN = 200
RFP_MARGIN = 100  # reverse futility, per ply of depth left
RFP_DEPTH = 6
FUTILITY_MARGIN = 100  # futility pruning of quiet moves: base + per ply of depth left
FUTILITY_PER_PLY = 100
FUTILITY_DEPTH = 4
RAZOR_MARGIN = 300  # razoring, per ply of depth left
RAZOR_DEPTH = 2
# Late move pruning: at these depths, stop looking at quiet moves after this many moves.
LMP_COUNT = (0, 6, 9, 14, 21)
LMP_DEPTH = len(LMP_COUNT) - 1
IIR_DEPTH = 4  # reduce by one ply from this depth when there is no hash move
HISTORY_MAX = 16384
MAX_PLY = 128

# Late move reductions by depth and move number (both capped at 63).
LMR = [[int(0.8 + math.log(depth) * math.log(number) / 1.9) if depth > 2 and number > 2 else 0
        for number in range(1, 65)] for depth in range(1, 65)]
LMR.insert(0, LMR[0])

# Soft-limit scale by how many iterations in a row kept the same best move (index capped at 5).
STABILITY_SCALE = (1.5, 1.2, 1.0, 0.85, 0.7, 0.55)


class SearchAborted(Exception):
    pass


class Searcher:
    def __init__(self, tt_max_entries=TT_MAX_ENTRIES):
        self.tt = {}
        self.eval_cache = {}  # static evaluations by position hash; about half of them repeat
        self.tt_max_entries = tt_max_entries
        self.stop_requested = False
        self.history = [0] * 16384  # quiet move scores by from and to square
        self.reset_stats()

    def reset_stats(self):
        self.nodes = 0
        self.seldepth = 0

    def new_game(self):
        self.tt.clear()
        self.eval_cache.clear()
        self.history = [0] * 16384

    def stop(self):
        self.stop_requested = True

    # ---- Driver --------------------------------------------------------------

    def search(self, position, time_limit=5.0, max_depth=64, info=None, soft_limit=None):
        """Best move for the side to move within time_limit seconds (the hard limit).

        soft_limit (default half of time_limit) is the usual time to spend; see time_scale().

        Returns (move, score, depth). move is None only if there are no legal moves.
        info, if given, is called after each finished iteration with a dict
        (depth, seldepth, score, nodes, nps, time, pv), e.g. to print UCI info lines.
        """
        # The search makes no reference cycles, and collections over its big tables cause pauses.
        gc_was_enabled = gc.isenabled()
        gc.disable()
        try:
            return self.iterate(position, time_limit, max_depth, info, soft_limit)
        finally:
            if gc_was_enabled:
                gc.enable()

    def iterate(self, position, time_limit, max_depth, info, soft_limit):
        """Iterative deepening: search depth 1, 2, 3... until the time runs out."""
        self.stop_requested = False
        self.reset_stats()
        self.start = time.perf_counter()
        self.hard_deadline = self.start + time_limit
        soft = time_limit * 0.5 if soft_limit is None else min(soft_limit, time_limit)
        self.killers = [[0, 0] for _ in range(MAX_PLY + 2)]
        self.history = [value // 4 for value in self.history]  # still a good first guess
        if len(self.tt) > self.tt_max_entries:
            self.tt.clear()

        legal = position.legal_moves()
        if not legal:
            return None, 0, 0
        self.root_best = legal[0]
        best_move, best_score, completed_depth = legal[0], 0, 0
        if len(legal) == 1:
            max_depth = min(max_depth, 1)  # forced move: just get a score

        score = 0
        stable = 0
        for depth in range(1, max_depth + 1):
            try:
                score = self.aspiration(position, depth, score)
            except SearchAborted:
                # The first root move searched is the previous best, so any move that has
                # since beaten it is at least as good a choice.
                best_move = self.root_best
                break
            previous_move, previous_score = best_move, best_score
            best_move, best_score, completed_depth = self.root_best, score, depth
            stable = stable + 1 if best_move == previous_move else 0
            if info is not None:
                elapsed = time.perf_counter() - self.start
                info({
                    "depth": depth,
                    "seldepth": self.seldepth,
                    "score": score,
                    "nodes": self.nodes,
                    "nps": int(self.nodes / max(elapsed, 1e-6)),
                    "time": elapsed,
                    "pv": self.principal_variation(position, depth),
                })
            if abs(score) > MATE_BOUND and depth > 2 * (MATE - abs(score)) + 2:
                break  # a forced mate was found and verified
            scale = time_scale(depth, stable, previous_score, score)
            if time.perf_counter() - self.start >= soft * scale:
                break
        return best_move, best_score, completed_depth

    def aspiration(self, position, depth, previous):
        if depth < 4 or abs(previous) > MATE_BOUND:
            return self.negamax(position, depth, -INF, INF, 0, True, position.in_check())
        window = 40
        alpha, beta = previous - window, previous + window
        while True:
            score = self.negamax(position, depth, alpha, beta, 0, True, position.in_check())
            if score <= alpha:
                alpha = max(-INF, alpha - window)
            elif score >= beta:
                beta = min(INF, beta + window)
            else:
                return score
            window *= 2
            if window > 1000:
                alpha, beta = -INF, INF

    def principal_variation(self, position, depth):
        pv = []
        seen = set()
        for _ in range(depth):
            entry = self.tt.get(position.hash)
            if entry is None or not entry[3] or position.hash in seen:
                break
            move = entry[3]
            if move not in position.legal_moves():
                break
            seen.add(position.hash)
            pv.append(move)
            position.make(move)
            if position.is_repetition():
                break  # the game is drawn here; match runners warn about PVs that go on
        for _ in pv:
            position.unmake()
        return pv

    # ---- Search --------------------------------------------------------------

    def negamax(self, pos, depth, alpha, beta, ply, allow_null, in_check):
        self.nodes += 1
        if self.nodes & 2047 == 0:
            self.check_time()

        root = ply == 0
        pv_node = beta - alpha > 1
        side = pos.side

        if not root:
            if pos.halfmove >= 4 and (pos.halfmove >= 100 or pos.is_repetition()):
                return 0
            # Mate distance pruning: no line from here beats a mate already found closer to the root.
            if alpha < -MATE + ply:
                alpha = -MATE + ply
            if beta > MATE - ply - 1:
                beta = MATE - ply - 1
            if alpha >= beta:
                return alpha
            if ply >= MAX_PLY:
                return evaluate(pos)

        if in_check:
            depth += 1
        if depth <= 0:
            return self.quiesce(pos, alpha, beta, ply)

        key = pos.hash
        entry = self.tt.get(key)
        hash_move = 0
        if entry is not None:
            entry_depth, flag, entry_score, hash_move = entry
            if entry_depth >= depth and not pv_node and not root:
                if entry_score > MATE_BOUND:
                    entry_score -= ply
                elif entry_score < -MATE_BOUND:
                    entry_score += ply
                if (flag == EXACT or (flag == LOWER and entry_score >= beta)
                        or (flag == UPPER and entry_score <= alpha)):
                    return entry_score

        if depth >= IIR_DEPTH and not hash_move:
            depth -= 1  # no idea what to try first: a cheaper search finds a hash move for next time

        futile = False
        if not pv_node and not in_check:
            static_eval = self.eval_cache.get(key)
            if static_eval is None:
                static_eval = self.evaluate(pos)
            # Reverse futility: far above beta at low depth, assume it holds.
            if (depth <= RFP_DEPTH and static_eval - RFP_MARGIN * depth >= beta
                    and -MATE_BOUND < beta < MATE_BOUND):
                return static_eval
            # Razoring: far below alpha near the leaves, only captures could help.
            if depth <= RAZOR_DEPTH and static_eval + RAZOR_MARGIN * depth <= alpha:
                score = self.quiesce(pos, alpha, beta, ply)
                if score <= alpha:
                    return score
            # Futility: quiet moves won't bring the score up to alpha (used in the move loop).
            futile_score = static_eval + FUTILITY_MARGIN + FUTILITY_PER_PLY * depth
            futile = depth <= FUTILITY_DEPTH and futile_score <= alpha and alpha > -MATE_BOUND
            # Null move: if passing still beats beta, a real move will too.
            if (allow_null and depth >= 3 and static_eval >= beta
                    and pos.has_non_pawn_material(side)):
                reduction = 3 + depth // 4 + min((static_eval - beta) // 200, 2)
                pos.make_null()
                try:
                    score = -self.negamax(pos, depth - 1 - reduction, -beta, -beta + 1, ply + 1, False, False)
                finally:
                    pos.unmake_null()
                if score >= beta:
                    return beta if score > MATE_BOUND else score

        board = pos.board
        killers = self.killers[ply]
        history = self.history
        make = pos.make
        unmake = pos.unmake
        is_attacked = pos.is_attacked
        line_attacked = pos.line_attacked
        kings = pos.kings

        own_king = kings[side]
        own_line = LINE[own_king]
        enemy_king = kings[-side]
        king_relation = ATTACK_RELATION[enemy_king]

        best_score = -INF
        best_move = 0
        original_alpha = alpha
        legal = 0
        lmp_count = LMP_COUNT[depth] if depth <= LMP_DEPTH and not pv_node and not in_check else 1000
        quiets_tried = []
        lmr = LMR[depth if depth < 64 else 63]
        for move in self.ordered_moves(pos, hash_move, ply):
            from_sq = move & 127
            to_sq = move >> 7 & 127
            special = move >> 14  # promotion, en passant, castling or double push
            quiet = board[to_sq] == EMPTY and (not special or special >> 3 and special >> 3 != EN_PASSANT)
            if (quiet and legal and best_score > -MATE_BOUND and (futile or legal >= lmp_count)
                    and not king_relation[to_sq] & ATTACK_BIT[board[from_sq]]):
                # Futility and late move pruning (moves that may give check stay). A skipped
                # futile move might be worth up to futile_score, so the bound must allow for it.
                if futile and futile_score > best_score:
                    best_score = futile_score
                continue
            make(move)
            # Only king moves, evasions, en passant and pieces on a line with the king can
            # leave the king attacked.
            line = own_line[from_sq]
            if (is_attacked(kings[side], -side) if in_check or from_sq == own_king or special
                    else line is not None and line_attacked(line, -side)):
                unmake()
                continue
            gives_check = ((king_relation[to_sq] & ATTACK_BIT[board[to_sq]]
                            or king_relation[from_sq] & ON_LINE or special)
                           and is_attacked(enemy_king, side))
            legal += 1
            try:
                if legal == 1:
                    score = -self.negamax(pos, depth - 1, -beta, -alpha, ply + 1, True, gives_check)
                else:
                    reduction = 0
                    if quiet and depth > 2 and legal > 2 and not in_check and not gives_check:
                        reduction = lmr[legal if legal < 64 else 63]
                        if reduction:
                            if pv_node or move == killers[0] or move == killers[1]:
                                reduction -= 1
                            reduction -= history[move & 16383] // 6000
                            if reduction < 0:
                                reduction = 0
                            elif reduction > depth - 2:
                                reduction = depth - 2
                    score = -self.negamax(pos, depth - 1 - reduction, -alpha - 1, -alpha, ply + 1, True,
                                          gives_check)
                    if score > alpha and reduction:
                        score = -self.negamax(pos, depth - 1, -alpha - 1, -alpha, ply + 1, True, gives_check)
                    if alpha < score < beta:
                        score = -self.negamax(pos, depth - 1, -beta, -alpha, ply + 1, True, gives_check)
            finally:
                unmake()

            if score > best_score:
                best_score = score
                best_move = move
                if score > alpha:
                    alpha = score
                    if root:
                        self.root_best = move
                    if score >= beta:
                        if quiet:
                            if killers[0] != move:
                                killers[1] = killers[0]
                                killers[0] = move
                            # Reward this move and mark down the quiet moves that failed before
                            # it. Changes shrink as a value nears +/- HISTORY_MAX.
                            bonus = min(32 * depth * depth, 2000)
                            index = move & 16383
                            history[index] += bonus - history[index] * bonus // HISTORY_MAX
                            for other in quiets_tried:
                                index = other & 16383
                                history[index] -= bonus + history[index] * bonus // HISTORY_MAX
                        break
            if quiet:
                quiets_tried.append(move)

        if legal == 0:
            return -MATE + ply if in_check else 0

        if best_score >= beta:
            flag = LOWER
        elif best_score > original_alpha:
            flag = EXACT
        else:
            flag = UPPER
            best_move = hash_move  # keep the old hash move when nothing beat alpha
        stored = best_score
        if stored > MATE_BOUND:
            stored += ply
        elif stored < -MATE_BOUND:
            stored -= ply
        self.tt[key] = (depth, flag, stored, best_move)
        return best_score

    def quiesce(self, pos, alpha, beta, ply):
        self.nodes += 1
        if self.nodes & 2047 == 0:
            self.check_time()
        if ply > self.seldepth:
            self.seldepth = ply

        # Captures often transpose, so quiescence results go in the transposition table too (as
        # depth 0). Any entry is at least as deep as this search.
        key = pos.hash
        entry = self.tt.get(key)
        if entry is not None:
            _, flag, score, _ = entry
            if -MATE_BOUND < score < MATE_BOUND and (
                    flag == EXACT or (flag == LOWER and score >= beta)
                    or (flag == UPPER and score <= alpha)):
                return score

        original_alpha = alpha
        stand_pat = self.eval_cache.get(key)
        if stand_pat is None:
            stand_pat = self.evaluate(pos)
        if stand_pat >= beta:
            return stand_pat
        if stand_pat > alpha:
            alpha = stand_pat
        if ply >= MAX_PLY:
            return stand_pat

        board = pos.board
        side = pos.side
        best = stand_pat
        scored = []
        enemy_pawn = -side
        ahead = 10 * side
        for move in pos.pseudo_captures():
            to_sq = move >> 7 & 127
            victim = PAWN if move >> 17 == EN_PASSANT else -board[to_sq] * side
            gain = ORDER_VALUE[victim]
            if move >> 14 & 7:
                gain += ORDER_VALUE[QUEEN] - ORDER_VALUE[PAWN]
            # Delta pruning: even winning this piece for free can't raise alpha.
            limit = stand_pat + gain + DELTA_MARGIN
            if limit <= alpha:
                if limit > best:
                    best = limit  # keeps the stored upper bound honest about the skipped move
                continue
            attacker = ORDER_VALUE[board[move & 127] * side]
            # Skip captures that lose material: a bigger piece takes something defended by a pawn.
            if attacker > gain + 50 and (board[to_sq + ahead - 1] == enemy_pawn
                                         or board[to_sq + ahead + 1] == enemy_pawn):
                continue
            scored.append((gain * 8 - attacker // 100, move))
        scored.sort(reverse=True)

        make = pos.make
        unmake = pos.unmake
        is_attacked = pos.is_attacked
        line_attacked = pos.line_attacked
        kings = pos.kings
        own_king = kings[side]
        own_line = LINE[own_king]
        enemy_king = kings[-side]
        king_relation = ATTACK_RELATION[enemy_king]
        for _, move in scored:
            make(move)
            from_sq = move & 127
            line = own_line[from_sq]
            if (is_attacked(kings[side], -side) if from_sq == own_king or move >> 17
                    else line is not None and line_attacked(line, -side)):
                unmake()
                continue
            to_sq = move >> 7 & 127
            gives_check = ((king_relation[to_sq] & ATTACK_BIT[board[to_sq]]
                            or king_relation[from_sq] & ON_LINE or move >> 17)
                           and is_attacked(enemy_king, side))
            try:
                if gives_check:
                    # Standing pat in check is unsound: search every reply (the check extension
                    # makes this one ply).
                    score = -self.negamax(pos, 0, -beta, -alpha, ply + 1, False, True)
                else:
                    score = -self.quiesce(pos, -beta, -alpha, ply + 1)
            finally:
                unmake()
            if score > best:
                best = score
                if score > alpha:
                    alpha = score
                    if score >= beta:
                        break
        if entry is None:
            flag = LOWER if best >= beta else EXACT if best > original_alpha else UPPER
            self.tt[key] = (0, flag, best, 0)
        return best

    def evaluate(self, pos):
        """evaluate() and remember the result in eval_cache."""
        cache = self.eval_cache
        if len(cache) >= EVAL_CACHE_MAX:
            cache.clear()
        score = cache[pos.hash] = evaluate(pos)
        return score

    def ordered_moves(self, pos, hash_move, ply):
        """Yield the pseudo-legal moves, most promising first. The hash move comes before the
        others are even generated, since it often causes a cutoff on its own."""
        if hash_move:
            yield hash_move
        board = pos.board
        side = pos.side
        killer1, killer2 = self.killers[ply]
        history = self.history
        enemy_pawn = -side
        ahead = 10 * side
        scored = []
        for move in pos.pseudo_legal_moves():
            to_sq = move >> 7 & 127
            victim = board[to_sq]
            if victim or move >> 14 & 7 or move >> 17 == EN_PASSANT:
                gain = ORDER_VALUE[-victim * side] if victim else ORDER_VALUE[PAWN]
                gain += ORDER_VALUE[move >> 14 & 7]
                attacker = ORDER_VALUE[board[move & 127] * side]
                score = 1_000_000 + gain * 8 - attacker // 100
                if attacker > gain + 50 and (board[to_sq + ahead - 1] == enemy_pawn
                                             or board[to_sq + ahead + 1] == enemy_pawn):
                    score -= 2_000_000  # loses material: try it last
            elif move == killer1:
                score = 900_000
            elif move == killer2:
                score = 800_000
            else:
                score = history[move & 16383]
            scored.append((score, move))
        scored.sort(reverse=True)
        for _, move in scored:
            if move != hash_move:
                yield move

    def check_time(self):
        if self.stop_requested or time.perf_counter() >= self.hard_deadline:
            raise SearchAborted
        if len(self.tt) > 2 * self.tt_max_entries:
            self.tt.clear()  # keeps memory bounded in long searches


def time_scale(depth, stable, previous_score, score):
    """How much of the soft limit to use before stopping, after a finished iteration.

    The first iterations are too shallow to say anything, so they use the plain soft limit.
    After that, a best move that has survived several iterations means more time is unlikely
    to change it (stop sooner), while a new best move or a falling score means the position
    is unclear (keep searching). The hard limit always applies on top of this.
    """
    if depth < 5:
        return 1.0
    scale = STABILITY_SCALE[min(stable, len(STABILITY_SCALE) - 1)]
    drop = previous_score - score
    if drop > 20 and abs(score) < MATE_BOUND:
        scale *= 1 + min(drop, 100) / 200  # up to 1.5x when the score falls a pawn or more
    return scale


def format_score(score):
    """UCI score text: 'cp 35' or 'mate 3' / 'mate -2'."""
    if score > MATE_BOUND:
        return f"mate {(MATE - score + 1) // 2}"
    if score < -MATE_BOUND:
        return f"mate -{(MATE + score) // 2}"
    return f"cp {score}"


def format_info(data):
    pv = " ".join(move_to_uci(move) for move in data["pv"])
    return (f"info depth {data['depth']} seldepth {data['seldepth']} score {format_score(data['score'])} "
            f"nodes {data['nodes']} nps {data['nps']} time {int(data['time'] * 1000)} pv {pv}")
