#!/usr/bin/env bash
# SPRT match: the current working tree ("new") against a git ref ("base", default origin/main).
# Linux/macOS version of scripts/sprt.ps1; see scripts/README.md for what it does and why.
#
#   scripts/sprt.sh                          # new vs origin/main at 10+0.1
#   BASE=abc123 TC=20+0.2 scripts/sprt.sh    # another baseline or time control
#
# Settings (environment variables): BASE, TC, ELO0, ELO1, ROUNDS, CONCURRENCY, PYTHON.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
BASE="${BASE:-origin/main}"
TC="${TC:-10+0.1}"
ELO0="${ELO0:-0}"
ELO1="${ELO1:-10}"
ROUNDS="${ROUNDS:-5000}"
CORES="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)"
CONCURRENCY="${CONCURRENCY:-$(( CORES > 1 ? CORES - 1 : 1 ))}"
PYTHON="$(command -v "${PYTHON:-python3}")"
TOOLS="$REPO/tools"
BASE_DIR="$(dirname "$REPO")/chess-bot-base"
FASTCHESS="$TOOLS/fastchess/fastchess"
OPENINGS="$TOOLS/openings/8moves_v3.pgn"

mkdir -p "$TOOLS" "$REPO/games"

if [ ! -x "$FASTCHESS" ]; then
    echo "Downloading fastchess..."
    case "$(uname -s)" in
        Linux) asset=fastchess-linux-x86-64.tar ;;
        Darwin) asset=fastchess-macos-x86-64.tar ;;  # check the releases page if this fails
        *) echo "Unsupported OS: use scripts/sprt.ps1 on Windows"; exit 1 ;;
    esac
    curl -fsSL -o "$TOOLS/$asset" "https://github.com/Disservin/fastchess/releases/latest/download/$asset"
    mkdir -p "$TOOLS/fastchess"
    tar -xf "$TOOLS/$asset" -C "$TOOLS/fastchess" --strip-components=1 --wildcards '*/fastchess'
    rm "$TOOLS/$asset"
fi

if [ ! -f "$OPENINGS" ]; then
    echo "Downloading the 8moves_v3 opening suite..."
    mkdir -p "$TOOLS/openings"
    curl -fsSL -o "$TOOLS/openings/8moves_v3.pgn.zip" \
        "https://raw.githubusercontent.com/official-stockfish/books/master/8moves_v3.pgn.zip"
    (cd "$TOOLS/openings" && unzip -o -q 8moves_v3.pgn.zip && rm 8moves_v3.pgn.zip)
fi

# The baseline is a git worktree next to the repo, checked out at BASE (fetched first, so
# origin/main is the latest merged version).
git -C "$REPO" fetch --quiet origin || echo "git fetch failed; using the local copy of $BASE"
if [ ! -d "$BASE_DIR" ]; then
    git -C "$REPO" worktree add --detach "$BASE_DIR" "$BASE"
else
    git -C "$BASE_DIR" checkout --quiet --detach "$BASE"
fi
echo "new:  $REPO (working tree, $(git -C "$REPO" rev-parse --short HEAD) + uncommitted changes)"
echo "base: $BASE_DIR ($BASE = $(git -C "$BASE_DIR" rev-parse --short HEAD))"

STAMP="$(date +%Y%m%d-%H%M%S)"
cd "$REPO/games"  # fastchess saves config.json here; resume with: fastchess -config file=config.json
"$FASTCHESS" \
    -engine name=new cmd="$PYTHON" args=uci.py dir="$REPO" \
    -engine name=base cmd="$PYTHON" args=uci.py dir="$BASE_DIR" \
    -each proto=uci tc="$TC" option.OwnBook=false option.SyzygyPath="<empty>" \
    -openings file="$OPENINGS" format=pgn order=random \
    -repeat -games 2 -rounds "$ROUNDS" -concurrency "$CONCURRENCY" \
    -sprt elo0="$ELO0" elo1="$ELO1" alpha=0.05 beta=0.05 \
    -resign movecount=3 score=800 twosided=true \
    -draw movenumber=40 movecount=8 score=10 \
    -recover -report penta=true -ratinginterval 10 \
    -pgnout file="$REPO/games/sprt-$STAMP.pgn"
