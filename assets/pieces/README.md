# Piece images

`gui.py` draws pieces from `assets/pieces/<set>/<size>/<color><letter>.png`,
where `<color>` is `w` or `b` and `<letter>` is one of `P N B R Q K`
(for example `mpchess/48/wN.png`). The GUI picks the largest size that fits
a board square. `ChessGUI.PIECE_SET` in `gui.py` picks the set.

To use your own images, make a new folder such as `assets/pieces/mine/56/`
with the twelve PNG files (transparent background, square), then set
`PIECE_SET = "mine"`.

The PNGs here were rendered from the SVGs in the
[lichess repository](https://github.com/lichess-org/lila/tree/master/public/piece)
at 32, 40, 48, 56 and 64 px.

| Set | Author | License |
|---|---|---|
| `mpchess` | [Maxime Chupin](https://github.com/chupinmaxime) | [GPLv3+](https://www.gnu.org/licenses/gpl-3.0.txt) |
