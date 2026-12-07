#!/usr/bin/env bash
# Set up (or update) homefarm on the Pi. The owner runs it; safe to run again.
#
#   bash ~/homefarm_src/pi/deploy/setup.sh
#
# ~/homefarm_src = this repository, copied from the PC with scp (pi/deploy/DEPLOY.md step 1).
# It never uses sudo and never deletes anything. It:
#   1. checks the apt packages of pi/deploy/apt-packages.txt (prints the sudo command if any is missing);
#   2. makes /home/gusdn/homefarm/{app,data,logs} (and data/{images,captures,logs,scans,calib});
#   3. makes the venv /home/gusdn/homefarm/venv with --system-site-packages (apt python3-opencv,
#      python3-lgpio, python3-gpiozero) and installs requirements-pi.txt into it;
#   4. copies pi/, calib/, scan/ and config/config.example.json + config.schema.json into app/
#      (the PC's config/config.json is never copied; it holds PC paths);
#   5. links app/data -> ../data and app/logs -> ../logs (the code writes under its own folder);
#   6. creates app/config/config.json for the Pi, or adds the keys it lacks (owner values kept),
#      and validates it.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BASE="${HOMEFARM_BASE:-/home/gusdn/homefarm}"
APP="$BASE/app"
VENV="$BASE/venv"

echo "source: $SRC"
echo "target: $BASE"

# 1. apt packages
missing=()
while read -r pkg; do
  [[ -z "$pkg" || "$pkg" == \#* ]] && continue
  dpkg -s "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
done < "$SRC/pi/deploy/apt-packages.txt"
if (( ${#missing[@]} )); then
  echo "missing apt packages. Run this first, then run setup.sh again:"
  echo "  sudo apt install -y ${missing[*]}"
  exit 1
fi

# 2. folders
mkdir -p "$APP" "$BASE/logs" "$BASE/data"/{images,captures,logs,scans,calib}

# 3. venv
if [[ ! -x "$VENV/bin/python" ]]; then
  python3 -m venv --system-site-packages "$VENV"
fi
"$VENV/bin/python" -m pip install --quiet -r "$SRC/requirements-pi.txt"

# 4. code (copy over the old copy; nothing is deleted)
for pkg in pi calib scan; do
  mkdir -p "$APP/$pkg"
  (cd "$SRC/$pkg" && find . -type d -name __pycache__ -prune -o -type f -print) | while read -r f; do
    mkdir -p "$APP/$pkg/$(dirname "$f")"
    cp "$SRC/$pkg/$f" "$APP/$pkg/$f"
  done
done
mkdir -p "$APP/config"
cp "$SRC/config/config.example.json" "$SRC/config/config.schema.json" "$APP/config/"
cp "$SRC/requirements-pi.txt" "$APP/"

# 5. data and logs live beside app/
for name in data logs; do
  if [[ -e "$APP/$name" && ! -L "$APP/$name" ]]; then
    echo "$APP/$name exists and is not a link; move it aside by hand, then run setup.sh again"
    exit 1
  fi
  ln -sfn "$BASE/$name" "$APP/$name"
done

# 6. the Pi's own config
"$VENV/bin/python" "$SRC/pi/deploy/make_pi_config.py" --app "$APP" --data "$BASE/data"
(cd "$APP" && "$VENV/bin/python" -m pi.config_loader --config config/config.json)

echo "done. Next: pi/deploy/DEPLOY.md step 3 (config.txt lines, reboot)."
