#!/bin/sh
# Starts the force simulator display (two bar graphs: wall contact force and
# insertion resistance, each full at its maximum force). Run this in its own terminal tab, then open the
# printed URL; start the simulation as usual in another tab.
#
# Usage: sh scripts/launch_force_display.sh [--demo] [--open] [--wall-max-mN N] [--insertion-max-mN N]
#        [--http-port N] [--udp-port N]
# (Run it with `sh`: macOS refuses to execute files created from the Claude app directly.)
cd "$(dirname "$0")/.."
exec python3 tools/force_display.py "$@"
