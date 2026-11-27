#!/bin/sh
# Runs a command against an invisible GTK display (broadway): nothing shows on screen.
# tools/headless.sh python3 tools/hub-snapshot.py out.png
gtk4-broadwayd :7 >/dev/null 2>&1 &
pid=$!
sleep 0.5
GDK_BACKEND=broadway BROADWAY_DISPLAY=:7 "$@"
status=$?
kill $pid 2>/dev/null
exit $status
