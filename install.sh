#!/bin/sh
# The short way to ./module: ./install.sh installs crew, ./install.sh <module> another one. `./module` says what else it can do.
cd "$(dirname "$0")" && [ $# -gt 0 ] || set -- crew
exec ./module install "$@"
