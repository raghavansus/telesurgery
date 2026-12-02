#!/bin/sh
# Motion Scaling study launcher: starts the force display (bar graphs, opens in
# your browser) and the simulation driven by the Motion Scaling device. When the
# simulation exits, the display it started is stopped too.
#
# Usage: sh scripts/launch_motion_scale.sh [--phantom=N] [--variant=M]
#                                          [--translation-scale=X] [--rotation-scale=Y]
#   --phantom           0-3 original, 4-7 XL (default 0)
#   --translation-scale device mm -> wire mm  (default 1.0; 0.5 = wire moves half as far)
#   --rotation-scale    device deg -> wire deg (default 1.0)
#   (write options as --key=value, not "--key value")
#
# Environment:
#   MS_PORT=/dev/tty.usbserial-XXXX   serial port (default: auto-detect; the device can
#                                     be plugged in after launch, it is picked up within ~2 s)
#   NO_DISPLAY=1                      do not start the force display
#   SOFA_GUI=imgui|glfw|batch         GUI (default imgui)
#   SOFA_EXTRA="-n 200"               extra runSofa options (e.g. a step count with batch)
#
# Run it with `sh` (macOS refuses to execute files created from the Claude app directly).

cd "$(dirname "$0")/.."
. scripts/sofa_env.sh

DISPLAY_PID=""
if [ "${NO_DISPLAY:-0}" != "1" ]; then
    if curl -s -o /dev/null --max-time 1 http://localhost:8765/state; then
        echo "Force display already running: http://localhost:8765"
    else
        python3 tools/force_display.py --open > /tmp/force_display.log 2>&1 &
        DISPLAY_PID=$!
        echo "Force display started (pid $DISPLAY_PID): http://localhost:8765"
    fi
    echo "Participant view (top / front): http://localhost:8765/participant"
fi
trap '[ -n "$DISPLAY_PID" ] && kill "$DISPLAY_PID" 2>/dev/null' EXIT INT TERM

if [ -z "${MS_PORT:-}" ] && ! ls /dev/tty.usbserial* /dev/tty.usbmodem* >/dev/null 2>&1; then
    echo "No Motion Scaling device detected yet. Plug it in: the simulation keeps looking and"
    echo "starts following it as soon as it appears (the wire stays put until then)."
fi

# runSofa's --argv takes ONE value per occurrence; extra values after it are silently
# dropped (so "--argv --phantom=3 --translation-scale=0.5" loses the scale). Give every
# option its own --argv.
n=$#
while [ "$n" -gt 0 ]; do
    a=$1; shift
    set -- "$@" --argv "$a"
    n=$((n - 1))
done

# shellcheck disable=SC2086
runSofa -l SofaPython3 -g "${SOFA_GUI:-imgui}" -a ${SOFA_EXTRA:-} motion_scale_control.py "$@"
