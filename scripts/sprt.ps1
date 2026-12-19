# SPRT match on Windows: the current working tree ("new") against a git ref ("base", default
# origin/main), using fastchess. See scripts/README.md for the step-by-step guide.
#
#   scripts\sprt.bat                              # new vs origin/main at 10+0.1
#   scripts\sprt.bat -TC 20+0.2 -Base abc123      # another time control or baseline
#
# The first run downloads fastchess and the 8moves_v3 opening suite into tools\ (not committed)
# and creates the baseline as a git worktree in ..\chess-bot-base.
param(
    [string]$Base = "origin/main",   # git ref of the baseline: a branch, tag or commit
    [string]$TC = "10+0.1",          # time control: seconds+increment per side
    [double]$Elo0 = 0,               # SPRT H0: new is no better than this (Elo)
    [double]$Elo1 = 10,              # SPRT H1: new is at least this much better (Elo)
    [int]$Rounds = 5000,             # maximum game pairs (the SPRT usually stops much sooner)
    [int]$Concurrency = 0,           # games at once; 0 = physical cores - 1
    [string]$Python = "",            # python.exe to run the engines; default: python on PATH
    [string]$Fastchess = ""          # fastchess executable; default: tools\fastchess\fastchess.exe
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # makes Invoke-WebRequest much faster
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Tools = Join-Path $Repo "tools"
$Games = Join-Path $Repo "games"
$BaseDir = Join-Path (Split-Path $Repo -Parent) "chess-bot-base"
$Openings = Join-Path $Tools "openings\8moves_v3.pgn"
New-Item -ItemType Directory -Force -Path $Tools, $Games | Out-Null

# Python: the real interpreter path (also works with the py launcher or a virtual environment).
if (-not $Python) {
    $launcher = if (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "py" }
    $Python = (& $launcher -c "import sys; print(sys.executable)").Trim()
}
& $Python -c "import chess, numpy" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Python at $Python can't import chess/numpy. Run: python -m pip install -r requirements.txt"
}

# fastchess: download the latest Windows release once.
if (-not $Fastchess) {
    $Fastchess = Join-Path $Tools "fastchess\fastchess.exe"
    if (-not (Test-Path $Fastchess)) {
        Write-Host "Downloading fastchess..."
        $zip = Join-Path $Tools "fastchess.zip"
        $unpacked = Join-Path $Tools "fastchess-download"
        Invoke-WebRequest -UseBasicParsing -OutFile $zip `
            "https://github.com/Disservin/fastchess/releases/latest/download/fastchess-windows-x86-64.zip"
        Expand-Archive -Force -Path $zip -DestinationPath $unpacked
        New-Item -ItemType Directory -Force -Path (Split-Path $Fastchess) | Out-Null
        $exe = Get-ChildItem -Path $unpacked -Recurse -Filter fastchess.exe | Select-Object -First 1
        Copy-Item $exe.FullName $Fastchess
        Remove-Item -Recurse -Force $zip, $unpacked
    }
}

$Fastchess = (Resolve-Path $Fastchess).Path

# Opening suite: 8moves_v3 from the Stockfish testing books (balanced 8-move openings).
if (-not (Test-Path $Openings)) {
    Write-Host "Downloading the 8moves_v3 opening suite..."
    $zip = Join-Path $Tools "8moves_v3.pgn.zip"
    Invoke-WebRequest -UseBasicParsing -OutFile $zip `
        "https://raw.githubusercontent.com/official-stockfish/books/master/8moves_v3.pgn.zip"
    Expand-Archive -Force -Path $zip -DestinationPath (Split-Path $Openings)
    Remove-Item $zip
}

# Baseline: a git worktree next to the repo, checked out at $Base (fetched first, so
# origin/main is the latest merged version).
git -C $Repo fetch --quiet origin
if ($LASTEXITCODE -ne 0) { Write-Warning "git fetch failed; using the local copy of $Base" }
if (-not (Test-Path $BaseDir)) {
    git -C $Repo worktree add --detach $BaseDir $Base
} else {
    git -C $BaseDir checkout --quiet --detach $Base
}
if ($LASTEXITCODE -ne 0) { throw "Could not check out $Base in $BaseDir" }

if ($Concurrency -le 0) {
    $cores = (Get-CimInstance Win32_Processor | Measure-Object -Property NumberOfCores -Sum).Sum
    $Concurrency = [Math]::Max(1, $cores - 1)
}

$newCommit = (git -C $Repo rev-parse --short HEAD)
$baseCommit = (git -C $BaseDir rev-parse --short HEAD)
Write-Host "new:  $Repo (working tree, $newCommit + uncommitted changes)"
Write-Host "base: $BaseDir ($Base = $baseCommit)"
Write-Host "tc $TC, SPRT [$Elo0, $Elo1], $Concurrency games at once. Ctrl+C stops."

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$fastchessArgs = @(
    "-engine", "name=new", "cmd=$Python", "args=uci.py", "dir=$Repo",
    "-engine", "name=base", "cmd=$Python", "args=uci.py", "dir=$BaseDir",
    "-each", "proto=uci", "tc=$TC", "option.OwnBook=false", "option.SyzygyPath=<empty>",
    "-openings", "file=$Openings", "format=pgn", "order=random",
    "-repeat", "-games", "2", "-rounds", "$Rounds", "-concurrency", "$Concurrency",
    "-sprt", "elo0=$Elo0", "elo1=$Elo1", "alpha=0.05", "beta=0.05",
    "-resign", "movecount=3", "score=800", "twosided=true",
    "-draw", "movenumber=40", "movecount=8", "score=10",
    "-recover", "-report", "penta=true", "-ratinginterval", "10",
    "-pgnout", "file=$(Join-Path $Games "sprt-$stamp.pgn")"
)
# fastchess saves config.json in games\; resume an interrupted run with:
#   cd games; ..\tools\fastchess\fastchess.exe -config file=config.json
Push-Location $Games
try {
    & $Fastchess @fastchessArgs
} finally {
    Pop-Location
}
