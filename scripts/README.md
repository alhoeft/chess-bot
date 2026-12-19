# Automatic strength tests (SPRT)

Every engine change should be checked by playing the new version against the previous one.
`sprt.bat` (Windows) and `sprt.sh` (Linux/macOS) do this with
[fastchess](https://github.com/Disservin/fastchess), a fast match runner that talks to both
versions through `uci.py`:

- **new** is your working copy (`C:\Users\alhoe\chess-bot`), including uncommitted changes.
- **base** is `origin/main` (the latest merged version) by default, checked out as a git worktree
  in `..\chess-bot-base` so the two never mix.
- Games start from random positions of the **8moves_v3** opening suite (balanced 8-move openings
  from the Stockfish testing books), and each opening is played twice with colors swapped.
- Both engines get `OwnBook=false` and an empty `SyzygyPath`, so `data/book.bin` and the
  tablebases don't decide games: the test measures search and evaluation only.
- The **SPRT** (sequential probability ratio test) stops as soon as the result is clear: either
  "new is at least `Elo1` better" (H1 accepted, LLR reaches +2.94) or "new is not better than
  `Elo0`" (H0 accepted, LLR reaches -2.94). Big improvements finish in a few hundred games;
  changes worth a few Elo can take thousands.

## Windows setup (once)

1. Install **Git** (https://git-scm.com/download/win) and **Python** if you haven't, and from the
   repo folder install the packages: `python -m pip install -r requirements.txt`.
2. Make sure the repo knows about GitHub: `git fetch origin` should work without errors.
3. That's it. The first run downloads fastchess and the opening suite into `tools\` (ignored by git).

## Running a test

Open PowerShell or Command Prompt in `C:\Users\alhoe\chess-bot`, make your engine change (on a
branch or uncommitted), and run:

```
scripts\sprt.bat
```

Options (all optional):

```
scripts\sprt.bat -TC 20+0.2              # time control per side: seconds+increment (default 10+0.1)
scripts\sprt.bat -Base abc1234           # another baseline: branch, tag or commit (default origin/main)
scripts\sprt.bat -Elo0 0 -Elo1 20        # SPRT bounds (default 0 and 10)
scripts\sprt.bat -Concurrency 4          # games at once (default: CPU cores - 1)
```

Leave the computer alone while it runs: other heavy programs slow one engine down at random
and make the result noisy. Press **Ctrl+C** to stop. To resume an interrupted run:
`cd games` then `..\tools\fastchess\fastchess.exe -config file=config.json`.

## Reading the result

fastchess prints a summary every 10 games and at the end, for example:

```
Results of new vs base (10+0.1, NULL, NULL, 8moves_v3.pgn):
Elo: 35.20 +/- 22.10, nElo: 48.50 +/- 30.40
Games: 400, Wins: 160, Losses: 120, Draws: 120, Points: 220.0 (55.00 %)
LLR: 2.96 (100.5%) (-2.94, 2.94) [0.00, 10.00]
```

- **LLR reaches 2.94: the change passed.** Merge it.
- **LLR reaches -2.94: the change failed.** It is not an improvement of at least `Elo0`.
- **Elo +/-** is the estimated difference with its 95% error bar; it is only trustworthy once
  the bar is small.

Every game is saved in `games\sprt-<date>.pgn` (ignored by git), which any chess GUI can open
to look at what went wrong.

## Choosing settings

- **Time control:** 10+0.1 is a good default: fast enough to play a few hundred games an hour
  on a laptop, long enough that the search reaches a sensible depth. Check important changes
  (time management especially) at a longer control such as 30+0.3 too, since results can differ.
- **Bounds:** `[0, 10]` suits normal changes. For changes you expect to be big (a new
  evaluation term, a new search feature) `[0, 20]` finishes faster. For pure speed-ups or
  refactors that should play identically, use `-Elo0 -10 -Elo1 0` ("not worse").
- **Concurrency:** one game per physical core, minus one for the system. More than that makes
  the engines lose time to each other.

## Quick checks without fastchess

`python match.py search search --games 20 --time 0.2` plays in-process games between two
copies of the current bot. It is useful for smoke tests but cannot compare two versions;
use the SPRT script for that.
