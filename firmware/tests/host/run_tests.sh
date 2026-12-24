#!/bin/sh
# Host tests for the firmware helpers. No board required.
set -eu
cd "$(dirname "$0")"
ROOT="$(cd ../.. && pwd)"
INC="$ROOT/bird_weather_recorder"
g++ -std=c++17 -Wall -Wextra -Werror -I "$INC" test_unshuffle.cpp -o /tmp/bwr_test_unshuffle
g++ -std=c++17 -Wall -Wextra -Werror -I "$INC" test_config.cpp -o /tmp/bwr_test_config
/tmp/bwr_test_unshuffle
/tmp/bwr_test_config
python3 "$ROOT/tools/pio_framing_sim.py"
