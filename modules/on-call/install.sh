#!/bin/sh
# Installs or updates the on-call agent on a Mac. It needs neither crew nor Herdr; for the page in Herdr run ./module install on-call at the top of this repo. Settings, customers and history in ~/.oncall-agent are never changed.
#   ./install.sh             update what is there, in the way it runs now; the first time: always
#   ./install.sh always      it always runs
#   ./install.sh on-demand   it runs only while on-call is on (oncall power on, or the On-call page in Herdr)
set -e
cd "$(dirname "$0")"
home="$HOME/.oncall-agent"; mode="${1:-}"
case "$mode" in ""|always|on-demand) ;; *) sed -n '2,5p' "$0"; exit 2 ;; esac
[ "$(uname)" = Darwin ] || { echo "This needs a Mac. Elsewhere: Docker, see README.md."; exit 1; }
first=; [ -d "$home/app/oncall_agent" ] || first=1
new=; mkdir -p -m 700 "$home"
for f in config customers; do [ -e "$home/$f.json" ] || { install -m 600 "config/$f.example.json" "$home/$f.json"; new=1; }; done
if [ -n "$new" ]; then echo "New settings are in $home. Edit config.json and customers.json, store the keys (README.md, Install on a Mac, steps 3 to 5), then run this again."; exit 0; fi
if [ -z "$first" ]; then
  # A restart would start these investigations again. No answer means that it does not run, so nothing can be interrupted.
  n=$(curl -s -m 10 "http://127.0.0.1:$(cat "$home/data/port" 2>/dev/null || echo 8787)/api/state" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["active"]))' 2>/dev/null || echo 0)
  [ "$n" = 0 ] || { echo "$n alerts are in work. Nothing was changed. Try again when they are done."; exit 1; }
fi
case "$mode" in
  always) make install FIRST= ;;
  on-demand) make on-demand FIRST= ;;
  *) if [ -n "$first" ]; then make install FIRST=; else make deploy FIRST=; fi ;;
esac
echo "Done. Check it: oncall status. One version back: make -C $(pwd) rollback"
