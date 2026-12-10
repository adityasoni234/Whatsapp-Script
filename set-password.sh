#!/usr/bin/env bash
# Sets the login username and password. Restart the app afterwards.
cd "$(dirname "$0")/backend" && ../.venv/bin/python -m app.core.passwd
