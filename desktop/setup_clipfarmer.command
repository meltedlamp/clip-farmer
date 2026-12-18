#!/bin/sh
cd "$(dirname "$0")" || exit 1
exec ./setup_clipfarmer.sh "$@"
