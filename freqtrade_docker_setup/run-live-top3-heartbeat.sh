#!/usr/bin/env bash
set -euo pipefail

cd /Users/sxlx/Documents/trade
/usr/bin/python3 freqtrade_docker_setup/user_data/update_live_top3_pairs.py --restart
