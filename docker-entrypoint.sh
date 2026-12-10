#!/bin/sh
# Virtual display for the (headed) Chromium, then the app. (xvfb-run can hang when it is PID 1 in a container.)
rm -f /tmp/.X99-lock
# A previous container's browser lock (same profile, different hostname) would make Chromium refuse to start.
rm -f "${WA_DATA_DIR:-/data}"/browser_profile/Singleton*
Xvfb :99 -screen 0 1280x900x24 -nolisten tcp &
export DISPLAY=:99
for i in 1 2 3 4 5 6 7 8 9 10; do [ -e /tmp/.X11-unix/X99 ] && break; sleep 0.5; done
exec python main.py
