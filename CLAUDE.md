# CLAUDE.md

Shared context for Claude (Claude Code in the terminal and the Claude project for this repo).
Keep it short and current. Update the "Plan and key decisions" section whenever a decision is made.

## Goal

Build a chess bot with the **highest rating possible** while keeping think time **under 1 minute per move**.
Every engine change should be judged against that: does it make the bot stronger at a fixed time budget?

- Hard limit: under 60 s per move. Leave a safety margin (e.g. aim for a configurable budget well under 60 s).
- Strength is measured by playing games against a baseline (previous version, or a reference engine), not by feel.

## Current code (as of Dec 2026)

Plain Python, no package, run from the repo root. Python 3.14, Tkinter, and `requirements.txt` (NumPy, python-chess).

| File | What it does |
|---|---|
| `position.py` | Fast rules core for search: `Position` with a 120-square integer mailbox, `legal_moves()`, `make(move)` / `unmake()`, `is_attacked()`, FEN in/out, and `perft()`. make/unmake also update a Zobrist `hash`, the eval sums (`mg`, `eg`, `phase`), a pawn-only `pawn_hash` and a `material` signature (piece counts in 4-bit fields). Also `make_null()`, `pseudo_captures()`, `is_repetition()`. Precomputed tables: `RAYS`/`KNIGHT_JUMPS`/`KING_JUMPS` for move generation, `ATTACK_RELATION` and `LINE` so search can skip most `is_attacked()` calls. About 1.5M perft nodes/s (bulk-counted). |
| `evaluation.py` | `evaluate(position)`: PeSTO material + piece-square tables (kept incrementally by Position) plus Texel-tuned terms: doubled/isolated/connected/passed pawns, king distance to passed pawns, king pawn shelter, bishop pair, rooks on open/half-open files. Tapered middlegame/endgame, side to move's view. Pawn terms are cached by `pawn_hash`, king terms by pawn hash + king squares; cache entries hold only tuples (lists made garbage collection pauses lose games on time). |
| `search.py` | `Searcher.search(position, seconds)`: negamax alpha-beta with PVS, iterative deepening, aspiration windows, quiescence, transposition table (also for quiescence), eval cache, hash move tried before move generation, MVV-LVA/killer/history ordering, null move, reverse futility, razoring, futility, late move pruning, log LMR, IIR, check extension, repetition and 50-move draws. Garbage collection is off while it searches. |
| `game.py` | `Chess` class: friendly `(x, y)` wrapper around `Position` used by the GUI, text game and `uci.py` (`legal_moves(x, y)`, `push()`, `winning_eval()`, `board[y, x]` grid of `Piece` objects, text game in `play()`). |
| `pieces.py` | `Piece` display classes (`Rook`, `Bishop`, `Queen`, `Knight`, `King`, `Pawn`) with `color`, `x_pos`, `y_pos`. Used for GUI images and to name promotion choices; no move logic. |
| `bots.py` | Bot strategies: `SearchBot` (uses `search.py`, default 5 s per move, hard cap 50 s) and `RandomBot`. |
| `gui.py` | Tkinter GUI: human picks a color and plays against `SearchBot` (`BOT_MOVE_TIME`, searched in a background thread). Pieces are PNG images from `assets/pieces/<set>/<size>/` (`PIECE_SET` picks the set; see `assets/pieces/README.md`). |
| `knowledge.py` | Opening book (Polyglot) and Syzygy tablebase lookups via python-chess. `Knowledge().lookup(game)` returns a move or `None`; the GUI and `player.py` try it before asking the bot. Data files go in `data/` (not committed, see `data/README.md`). |
| `uci.py` | UCI front end (`python uci.py`) so match runners (fastchess, cutechess-cli), lichess-bot and chess GUIs can drive the bot. Adapter pattern: `UCIEngine` only translates between UCI text and `Player`, including the options `OwnBook`, `SyzygyPath`, `Move Overhead`. |
| `player.py` | `Player.choose_move(game, limits)`: book/tablebase lookup, then the bot's search. Knows nothing about UCI. |
| `timeman.py` | `SearchLimits` (clock, move time, depth, in seconds) and `time_budget()`, which turns them into the soft and hard search limits. |
| `match.py` | In-process games between two bots with a score and Elo estimate: `python match.py search random --games 20 --time 0.2`. Smoke tests only; it can't compare two versions. |
| `scripts/` | SPRT strength test of the working copy against `origin/main` with fastchess: `scripts\sprt.bat` (Windows) or `scripts/sprt.sh`. Guide in `scripts/README.md`. Downloads go to `tools/`, games to `games/` (both ignored). |
| `tuning/texel.py` | Texel tuning of the eval terms on the zurichess quiet-labeled positions (`data/quiet-labeled.epd`): `extract`, `check`, `fit`. |
| `bench.py` | Search speed benchmark: depth and nodes/s on fixed positions: `python bench.py 1 5`; `--depth 11` gives time and nodes to a fixed depth (compare time to depth, not nodes/s). |
| `perft.py` | Perft node counter for checking move generation: `python perft.py <depth> ["<fen>"]`. |
| `tests/` | `unittest` suite: perft, search (mates, tactics, time budget), incremental hash/eval, UCI protocol, FEN round trips, book and tablebase lookups (tiny KQvK/KRvK tables in `tests/data/syzygy`). |

Run:

```
python gui.py      # GUI, play against the bot
python game.py     # text game, two humans, moves like "e2 e4"
python uci.py      # UCI engine on stdin/stdout
python -m unittest # tests (a few seconds)
python perft.py 5  # perft from the start position (expect 4865609, ~3 s); add --divide to debug
```

No CI yet. Run the tests before every commit.

### Conventions and representations

- Search code should use `Position` directly. Its board is a flat list of 120 ints: square = `21 + x + 10 * y`, pieces `PAWN..KING` = 1..6 for white and negative for black, `0` empty, `OFF` = 7 off-board. Sides are `WHITE = 1`, `BLACK = -1`. A move is an int `from | to << 7 | promotion << 14 | flag << 17` (flags: normal, double push, en passant, castle). Castling rights are a 4-bit mask.
- `Chess.board` is a `numpy` 8x8 `object` array of piece instances or `None`, indexed **`board[y, x]`** (row first), rebuilt after each `push()`; it is for display only.
- `x` = file (0 = a, 7 = h), `y` = rank (0 = rank 1, white's back row; 7 = black's back row).
- Colors are the strings `"white"` and `"black"`. `Chess.turn` holds the side to move. `Chess.push()` makes a move and flips the turn; the GUI and the text game both use it.
- `Chess.from_fen(fen)` builds a position and `to_fen()` exports one (with halfmove and fullmove counters); `Chess.all_legal_moves()` lists the side to move's legal moves, with each promotion listed once.
- A move is a tuple `(old_x, old_y, new_x, new_y)` (`Move` alias in `bots.py`). Promotion defaults to queen when `promote_to` is `None`.
- Bot interface: `choose_move(self, game, time_limit=None) -> int`, where `game` is a `Chess` and the result is a `position.py` move int; play it with `game.push_move(move)`.
- Scores are centipawns from the side to move's view; mate scores are `MATE - ply` (`search.MATE_BOUND` separates them).
- Style: PEP 8, 4-space indents, classes in CamelCase, methods in snake_case, type hints used lightly. Keep new code in the same style.

### Known limitations (relevant to strength and speed)

- Search is pure Python. Pruning now skips the cheap nodes, so nodes/s is lower than before but each depth needs far fewer nodes. Compare versions by time to a fixed depth and by matches.
- Evaluation has pawn structure, passed pawns, king shelter, bishop pair and rook files, but no mobility (it fits the data well but costs ~10 us per eval in Python, more than it gains) and no king attack terms.
- Time management: `timeman.py` gives the search a soft limit of remaining/movestogo (30 if not given) + 3/4 of the increment and a hard limit of 4x that (at most a third of the clock, always capped at 50 s). The search stops starting iterations at the soft limit scaled by `search.time_scale()`: down to 0.55x when the best move has been stable for 5+ iterations, up to 1.5x (x1.5 more if the score drops) when it just changed. No pondering.
- `Chess.winning_eval()` now ends games on threefold repetition, the 50-move rule and insufficient material (K vs K, K+minor vs K).
- `import chess` means the python-chess library. Our own game module is `game.py`; never name a file `chess.py` again.

## Working rules for Claude

- Measure, don't guess: when changing search or evaluation, compare against the previous version over a batch of games at a fixed time per move, and report the result.
- Respect the time limit in any search code: use iterative deepening with a time check, never a fixed depth that can blow past the budget.
- Verify move generation changes with perft counts from the standard positions before trusting them.
- Keep the GUI working; it is how Addie plays against the bot.
- Run `python bench.py 1` before and after speed changes, and the SPRT script (`scripts/sprt.sh` or `scripts\sprt.bat`, new working copy vs `origin/main`) for strength changes. Report the final Elo, games and LLR.

## Plan and key decisions

_To be filled in as planning progresses. Record each decision with a date and a one-line reason._

- 2026-12-18: Shared context with the Claude project lives in this file.
- 2026-12-18: Test automatically, not with a training/test split of game data (to avoid bias toward one skill level). Three layers: perft for correctness; local engine-vs-engine matches with SPRT (fastchess or cutechess-cli, against the previous version or a weakened Stockfish) for day-to-day strength; a Lichess BOT account via lichess-bot for a public rating. All of them talk to the bot through `uci.py`.
- 2026-12-18: Move generation verified correct by perft on the five standard positions (depth 3 to 4). Speed is the next bottleneck before real time controls.
- 2026-12-18: Opening book (Polyglot) and endgame tablebases (Syzygy, 3-4-5 piece) handle the start and end of the game, so search effort goes to the middlegame. Renamed `chess.py` to `game.py` so python-chess can be used to read them. Next: speed up move generation.
- 2026-12-18: Own fast move generator (`position.py`: integer mailbox, make/unmake, pin-aware legality) instead of python-chess internally, so the core stays ours and search can update eval/hash inside make/unmake. Perft went from ~7k to ~1.7M nodes/s and matches python-chess on 57k random-game positions. Next: alpha-beta search with iterative deepening.
- 2026-12-18: First search bot: negamax alpha-beta (PVS, iterative deepening, quiescence, TT, killers/history, null move, LMR) with PeSTO piece-square evaluation kept incrementally in make/unmake. Beat RandomBot 20-0 at 0.2 s/move; ~170k nodes/s. Next: time management refinements and SPRT matches against this version.
- 2026-12-19: Time management with soft/hard limits and best-move stability scaling; SPRT testing with fastchess (`scripts/sprt.bat`, 8moves_v3 openings, book off, vs `origin/main`). New time management vs the old: +108 +/- 31 Elo over 298 games at 8+0.08, H1 accepted [0, 10]. Next: evaluation terms (pawn structure, king safety, mobility) and search speed, each checked with the SPRT script.
- 2026-12-19: Evaluation terms beyond PeSTO are fitted by Texel tuning (`tuning/texel.py`, zurichess quiet-labeled set), not picked by hand: hand-picked pawn/king/bishop-pair values gave +6 +/- 31 Elo (280 games), the tuned ones +39 +/- 35 (280 games) at 8+0.08. Final version (tuned terms + rook files) vs main: +39 +/- 19 Elo, 840 games, LLR 2.96, H1 accepted [0, 10]. Mobility left out: it costs more speed in Python than it gains. Eval caches must hold only tuples (lists caused GC pauses and time losses).
- 2026-12-26: `uci.py` is a pure Adapter: move choice moved to `player.py` and time budgeting to `timeman.py`, to make the pattern clear and keep protocol code separate from playing code. No change in play intended.
- 2026-12-26: Faster search. Fewer nodes: futility, razoring, late move pruning, log LMR, IIR, history malus, quiescence in the TT, no losing captures to pawns. Cheaper nodes: hash move before move generation, ray tables, eval cache (about half of evals repeat), LINE/ATTACK_RELATION instead of most `is_attacked()` calls, GC off. vs main: +243 +/- 40 Elo, 192 games at 8+0.08, LLR 2.96, H1 accepted [0, 10]. Tried and dropped: generating only captures in futile nodes at depth <= 2 (3% faster, -34 +/- 33 Elo).
