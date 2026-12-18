#!/bin/sh
cd "$(dirname "$0")" || exit 1
./setup.sh "$@"
RC=$?
echo
printf 'Press Return to close this window. '
read _
exit $RC
