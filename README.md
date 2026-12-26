# chess-bot
Independent Project

Project structure
- `pieces.py` contains the chess piece classes and movement rules.
- `game.py` contains the board/game logic and command-line game.
- `bots.py` contains the bots: `SearchBot` (alpha-beta search) and `RandomBot`.
- `search.py` and `evaluation.py` are the search and the position evaluation; `position.py` is the fast board.
- `gui.py` contains the simple Tkinter graphical interface.
- `knowledge.py` plays opening book and endgame tablebase moves (see `data/README.md`).
- `player.py` picks each move (book, tablebase, then search) and `timeman.py` decides how long to think.
- `uci.py` runs the bot as a UCI engine (an adapter from the UCI protocol to `player.py`); `perft.py` checks move generation.
- `match.py` plays bots against each other; `bench.py` measures search speed.
- `scripts/sprt.bat` (Windows) or `scripts/sprt.sh` tests a change against the last merged
  version with fastchess; see `scripts/README.md`.

Run the graphical game from the project folder:

```powershell
python gui.py
```

Or run the command-line game:

```powershell
python game.py
```

The project requires Python, Tkinter, and the packages in `requirements.txt`
(`python -m pip install -r requirements.txt`).

Run the tests with `python -m unittest`.

Current To-Do
- make chess functional game
    - Implement en passant, check, promotion, check
- random player
- simulations
- dependency injection on board creation

Future
- add opening reference data and use adapter pattern to implement to game
- same for endgame
- do what we're doing for mancala for middle game
