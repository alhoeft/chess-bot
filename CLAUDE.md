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
| `pieces.py` | `Piece` base class and `Rook`, `Bishop`, `Queen`, `Knight`, `King`, `Pawn`. Each piece stores its own `color`, `x_pos`, `y_pos`, `has_moved` and returns pseudo-legal target squares from `get_moves(board, en_passant_target)`. |
| `game.py` | `Chess` class: board setup, `move()` (handles castling, en passant, promotion), `legal_moves(x, y)`, check detection, checkmate/stalemate in `winning_eval()`, and a text game in `play()`. |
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
python perft.py 3  # perft from the start position (expect 8902)
```

No CI yet. Run the tests before every commit.

### Conventions and representations

- Board is `numpy` 8x8 `object` array of piece instances or `None`, indexed **`board[y, x]`** (row first).
- `x` = file (0 = a, 7 = h), `y` = rank (0 = rank 1, white's back row; 7 = black's back row).
- Colors are the strings `"white"` and `"black"`. `Chess.turn` holds the side to move. `Chess.push()` makes a move and flips the turn; the older `gui.py`/`play()` code calls `move()` and flips `turn` by hand.
- `Chess.from_fen(fen)` builds a position and `to_fen()` exports one (move counters are not tracked); `Chess.all_legal_moves()` lists the side to move's legal moves. Castling rights are stored as `has_moved` on the king and rooks.
- A move is a tuple `(old_x, old_y, new_x, new_y)` (`Move` alias in `bots.py`). Promotion defaults to queen when `promote_to` is `None`.
- Bot interface: a class with `choose_move(self, legal_moves: list[Move]) -> Move`. The GUI builds the legal move list and calls it. A searching bot will need the game state too, so this interface is expected to change.
- Style: PEP 8, 4-space indents, classes in CamelCase, methods in snake_case, type hints used lightly. Keep new code in the same style.

### Known limitations (relevant to strength and speed)

- Legality is checked by `copy.deepcopy` of the whole game for every candidate move, and `is_square_attacked` scans all 64 squares. Perft runs at about 5,000 nodes/s, far too slow for deep search.
- No draw rules yet: threefold repetition, 50-move rule, insufficient material.
- No make/unmake (undo) move and no position hashing.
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
