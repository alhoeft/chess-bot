# Opening book and endgame tablebases

These files are large, so they are not committed (see `.gitignore`). The bot works without them;
each one it finds is used automatically by `knowledge.py` (GUI and `uci.py`).

## Opening book: `data/book.bin`

Any **Polyglot** `.bin` opening book. Save it as `data/book.bin`, or point `CHESS_BOT_BOOK` at it.
The bot plays a weighted random book move while the position is in the book.

## Endgame tablebases: `data/syzygy/`

**Syzygy** tables (`.rtbw` and `.rtbz` files) in `data/syzygy/`, or point `CHESS_BOT_SYZYGY` at the folder.
The 3-4-5 piece set is about 1 GB and covers all endings with up to 5 pieces:
https://tablebase.lichess.ovh/tables/standard/3-4-5/ (mirrors are listed at https://syzygy-tables.info).

Download both the `.rtbw` (win/draw/loss) and `.rtbz` (distance to zeroing) files.

## Tuning data: `data/quiet-labeled.epd`

Only needed to re-fit evaluation values with `tuning/texel.py`: zurichess's 1.4M quiet positions
with game results, https://bitbucket.org/zurichess/tuner/downloads/quiet-labeled.v7.epd.gz
(unzip and rename to `data/quiet-labeled.epd`).
