#!/bin/bash
# Proves a setup prompt: a new agent in a Herdr and home folder that are new gets that one line and nothing else.
#   tests/clean/run.sh new <name>            an empty home, a Herdr that was opened once, the last commit as the public repository
#   tests/clean/run.sh ask <name> "<text>"   give the agent the prompt, or the next answer
#   tests/clean/run.sh sh <name> <command>   run something in that home
#   tests/clean/run.sh up <name>             start that Herdr again
#   tests/clean/run.sh end <name>            stop that Herdr and its jobs, and delete the home
# Nothing real is reached: the agent is in a box (box.sb), gh and acli are stand-ins with invented data, launchd is one too. The on-call agent looks for its keys in an empty folder, never in your Keychain. Only Claude is real, with your own login.
set -e
here=$(cd "$(dirname "$0")" && pwd); repo=$(cd "$here/../.." && pwd); do=$1; name=$2; shift 2; t=/private/tmp/hcl-$name; app=${HERDR_APP:-$(ls -d /Applications/Herdr.app ~/Applications/Herdr.app 2>/dev/null | head -1)}
url=$(cat "$repo/ADDRESS")
env_() { env -i HOME=$t/home USER=$USER LOGNAME=$USER TERM=xterm-256color LANG=en_US.UTF-8 TMPDIR=$t/tmp SHELL=/bin/zsh PATH=$t/bin:$t/home/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin \
  HC_SESSION=hcl-$name ONCALL_SECRETS_DIR=$t/secrets "$@"; }
# Hidden and in the background, so it takes no focus
up() { local e=(); while IFS= read -r l; do case $l in _=*|PWD=*|SHLVL=*) ;; *) e+=(--env "$l") ;; esac; done < <(env_ env); open -n -g -j "${e[@]}" "$app"; sleep 9; }
case $do in
  new) [ ! -e $t ] || { echo "$t is there. End it first."; exit 1; }
    mkdir -p $t/home/Library $t/home/.demo $t/bin $t/tmp $t/secrets; ln -s ~/Library/Keychains $t/home/Library/Keychains; echo "{\"hasCompletedOnboarding\": true}" > $t/home/.claude.json
    cp "$here/bin/launchctl" "$repo/docs/demo/bin/gh" "$repo/docs/demo/bin/acli" $t/bin/; ln -s "$(command -v hc)" "$(command -v herdr-app)" $t/bin/
    git clone -q --bare "$repo" $t/repo.git; printf '[url "file://%s"]\n\tinsteadOf = %s\n' $t/repo.git "$url" > $t/home/.gitconfig
    up; env_ herdr-app do app.quit > /dev/null; sleep 3; echo '{"frame.welcomed": "finished"}' > $t/home/.config/herdr-app/shared.json; up; env_ herdr-app status | tail -5 ;;
  ask) cd $t/home; more=; [ ! -e $t/asked ] || more=--continue; touch $t/asked
    env_ sandbox-exec -D REAL="$HOME" -f "$here/box.sb" claude -p "$1" $more --allowedTools Bash Read Write Edit Glob Grep WebFetch < /dev/null 2>&1 | grep -v "^Warning: this sign-in" | tee -a $t/talk.txt ;;
  sh) cd $t/home; env_ /bin/bash -c "$*" ;;
  up) env_ herdr-app do app.quit > /dev/null || true; sleep 3; up ;;
  end) for f in $t/home/.jobs/*.pid; do l=$(basename "$f" .pid); [ ! -e "$f" ] || env_ launchctl bootout gui/0/$l || true; done
    env_ herdr-app do app.quit > /dev/null 2>&1 || true; sleep 2; env_ hc server stop > /dev/null 2>&1 || true; rm -rf $t ;;
esac
