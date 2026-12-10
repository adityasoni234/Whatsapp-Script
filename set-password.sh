#!/usr/bin/env bash
# Sets the login password used when the app is reached from other devices. Restart the app afterwards.
cd "$(dirname "$0")/backend" && ../.venv/bin/python -m app.core.passwd
