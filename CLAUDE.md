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
| `position.py` | Fast rules core for search: `Position` with a 120-square integer mailbox, `legal_moves()`, `make(move)` / `unmake()`, `is_attacked()`, FEN in/out, and `perft()`. About 1.7M perft nodes/s (bulk-counted). |
| `game.py` | `Chess` class: friendly `(x, y)` wrapper around `Position` used by the GUI, text game and `uci.py` (`legal_moves(x, y)`, `push()`, `winning_eval()`, `board[y, x]` grid of `Piece` objects, text game in `play()`). |
| `pieces.py` | `Piece` display classes (`Rook`, `Bishop`, `Queen`, `Knight`, `King`, `Pawn`) with `color`, `x_pos`, `y_pos`. Used for GUI images and to name promotion choices; no move logic. |
| `bots.py` | Bot strategies. Currently only `RandomBot`. |
| `gui.py` | Tkinter GUI: human picks a color and plays against a bot (`RandomBot`). Pieces are PNG images from `assets/pieces/<set>/<size>/` (`PIECE_SET` picks the set; see `assets/pieces/README.md`). |
| `knowledge.py` | Opening book (Polyglot) and Syzygy tablebase lookups via python-chess. `Knowledge().lookup(game)` returns a move or `None`; the GUI and `uci.py` try it before asking the bot. Data files go in `data/` (not committed, see `data/README.md`). |
| `uci.py` | UCI front end (`python uci.py`) so match runners (fastchess, cutechess-cli), lichess-bot and chess GUIs can drive the bot. |
| `perft.py` | Perft node counter for checking move generation: `python perft.py <depth> ["<fen>"]`. |
| `tests/` | `unittest` suite: perft, UCI protocol, FEN round trips, book and tablebase lookups (tiny KQvK/KRvK tables in `tests/data/syzygy`). |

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
- Bot interface: a class with `choose_move(self, legal_moves: list[Move]) -> Move`. The GUI builds the legal move list and calls it. A searching bot will need the game state too, so this interface is expected to change.
- Style: PEP 8, 4-space indents, classes in CamelCase, methods in snake_case, type hints used lightly. Keep new code in the same style.

### Known limitations (relevant to strength and speed)

- Move generation is pure Python, about 1.7M perft nodes/s bulk-counted (1M/s with a make/unmake per node). Evaluation will now be the main cost in search.
- No draw rules yet: threefold repetition, insufficient material. `Position.halfmove` is tracked, but nothing ends the game on the 50-move rule yet.
- No position hashing (Zobrist) yet; it belongs in `Position.make`/`unmake` when search needs a transposition table.
- `uci.py` ignores the clock and answers `go` immediately; a searching bot must add time management.
- `import chess` means the python-chess library. Our own game module is `game.py`; never name a file `chess.py` again.

## Working rules for Claude

- Measure, don't guess: when changing search or evaluation, compare against the previous version over a batch of games at a fixed time per move, and report the result.
- Respect the time limit in any search code: use iterative deepening with a time check, never a fixed depth that can blow past the budget.
- Verify move generation changes with perft counts from the standard positions before trusting them.
- Keep the GUI working; it is how Addie plays against the bot.

## Plan and key decisions

_To be filled in as planning progresses. Record each decision with a date and a one-line reason._

- 2026-12-18: Shared context with the Claude project lives in this file.
- 2026-12-18: Test automatically, not with a training/test split of game data (to avoid bias toward one skill level). Three layers: perft for correctness; local engine-vs-engine matches with SPRT (fastchess or cutechess-cli, against the previous version or a weakened Stockfish) for day-to-day strength; a Lichess BOT account via lichess-bot for a public rating. All of them talk to the bot through `uci.py`.
- 2026-12-18: Move generation verified correct by perft on the five standard positions (depth 3 to 4). Speed is the next bottleneck before real time controls.
- 2026-12-18: Opening book (Polyglot) and endgame tablebases (Syzygy, 3-4-5 piece) handle the start and end of the game, so search effort goes to the middlegame. Renamed `chess.py` to `game.py` so python-chess can be used to read them. Next: speed up move generation.
- 2026-12-18: Own fast move generator (`position.py`: integer mailbox, make/unmake, pin-aware legality) instead of python-chess internally, so the core stays ours and search can update eval/hash inside make/unmake. Perft went from ~7k to ~1.7M nodes/s and matches python-chess on 57k random-game positions. Next: alpha-beta search with iterative deepening.
