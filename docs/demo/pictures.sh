#!/bin/bash
# Makes every picture of the documents, dark and light, from invented data in a Herdr and a home folder of their own. Look at each one before you commit it.
#   docs/demo/pictures.sh up       the demo home, with every module (from the last commit)
#   docs/demo/pictures.sh take     all pictures, to docs/images; or: take <name> …
#   docs/demo/pictures.sh end      stop it and delete the home
set -e
here=$(cd "$(dirname "$0")" && pwd); repo=$(cd "$here/../.." && pwd); run=$repo/tests/clean/run.sh; t=/private/tmp/hcl-pics; out=$repo/docs/images; port=8811; app='$HOME/.config/herdr-app'
at() { $run sh pics "$*"; }
size() { at "echo '{\"state\": \"windowed\", \"bounds\": [120.0, 80.0, 1440.0, 900.0]}' > $app/window.json"; }   # every picture is 2880 x 1800
case $1 in
  up)
    $run new pics > /dev/null; cp "$here/bin/claude" $t/bin/
    at "git clone -q \$(cat '$repo/ADDRESS') ~/.local/share/herdr-orchestra; cd ~/.local/share/herdr-orchestra; for m in claude-usage github-prs jira crew; do ./module install \$m > /dev/null; done; mkdir -p ~/.oncall-agent/data; for n in 1 2; do ./module install on-call on-demand > /dev/null 2>&1 || true; done; ./module list"
    at "crew fetch > /dev/null; python3 '$here/chats.py'"
    at "launchctl bootout gui/0/me.crew.recorder; sleep 1"   # it would replace the invented lists
    at "cd '$repo/modules/on-call'; nohup python3 -m oncall_agent demo alarm $port > ~/demo.log 2>&1 & echo \$! > ~/demo.pid; echo $port > ~/.oncall-agent/data/port"
    at "herdr-app do app.quit > /dev/null; sleep 3"; size; $run up pics; at "python3 '$here/data.py'; herdr-app do layout.switch '{\"name\":\"herdr-orchestra\"}'; mkdir -p $app/mods/demo-driver; cp '$here'/driver/* $app/mods/demo-driver/" ;;
  take) shift; mkdir -p "$out"; at "PICS='$out' python3 '$here/take.py' $*"; [ $# -gt 0 ] || uv run -q --no-project --with playwright python3 "$here/web.py" http://127.0.0.1:$port "$out"; uv run -q --no-project --with pillow python3 "$here/small.py" "$out" ;;
  end) [ ! -e $t/home/demo.pid ] || kill "$(cat $t/home/demo.pid)" || true; $run end pics ;;
  *) sed -n 2,5p "$0"; exit 1 ;;
esac
