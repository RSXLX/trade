#!/usr/bin/env bash
set -euo pipefail

usage() {
  printf '用法：%s {funding|entry-quality-v2|timepair-profile}\n' "$0"
  printf '  funding          启动 TimePairFunding 策略\n'
  printf '  entry-quality-v2 启动 EntryQualityV2 策略\n'
  printf '  timepair-profile 启动 TimePairProfile 策略\n'
}

if [ "$#" -ne 1 ]; then
  usage
  exit 2
fi

case "$1" in
  funding)
    strategy="WideV2OptPeakLockConfirm360d_TimePairFunding"
    ;;
  entry-quality-v2)
    strategy="WideV2OptPeakLockConfirm360d_EntryQualityV2"
    ;;
  timepair-profile)
    strategy="WideV2OptPeakLockConfirm360d_TimePairProfile"
    ;;
  *)
    usage
    exit 2
    ;;
esac

if [ ! -f "user_data/config_widev2_dryrun.json" ]; then
  printf '缺少运行配置：user_data/config_widev2_dryrun.json\n'
  printf '请先创建：cp user_data/config_widev2_dryrun.example.json user_data/config_widev2_dryrun.json\n'
  exit 1
fi

printf '正在启动 Freqtrade UI，策略：%s\n' "$strategy"
printf '启动后访问：http://127.0.0.1:8080\n'
FT_STRATEGY="$strategy" docker compose up -d
