#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Lab5 - Dennis Riegelsberger
# SPDX-License-Identifier: GPL-3.0-or-later
# @url: https://lab5.ch
#
# Built with <3
# Lab5

# Arm the stock TAS2781 per-open DSP reload only on this Yoga Book generation.
set -euo pipefail
shopt -s nullglob
export LC_ALL=C

dmi=/sys/class/dmi/id
if [[ ! -r $dmi/product_name || ! -r $dmi/product_version ]] ||
   [[ $(< "$dmi/product_name") != '82YQ' || $(< "$dmi/product_version") != 'Yoga Book 9 13IRU8' ]]; then
  printf 'Speaker reload not applied: this is not a Lenovo 82YQ / 13IRU8.\n'
  exit 0
fi

card='hw:CARD=sofhdadsp'
control='iface=CARD,name=Speaker Force Firmware Load'

# Return success when sysfs exposes the Realtek ALC287 with this model's Lenovo subsystem ID.
codec_ready() {
  local c
  for c in /sys/bus/hdaudio/devices/*; do
    if [[ -r $c/subsystem_id && -r $c/vendor_id ]] &&
       [[ $(< "$c/subsystem_id") == '0x17aa3881' && $(< "$c/vendor_id") == '0x10ec0287' ]]; then
      return 0
    fi
  done
  return 1
}

# The TAS mixer control can appear after the sound card (asynchronous probe).
for ((attempt=1; attempt<=20; attempt++)); do
  if codec_ready &&
     /usr/bin/amixer -D "$card" cget "$control" >/dev/null 2>&1 &&
     /usr/bin/amixer -q -D "$card" cset "$control" on &&
     actual=$(/usr/bin/amixer -D "$card" cget "$control") &&
     [[ $actual == *$'\n  : values=on' ]]; then
    printf '82YQ / ALC287 17aa3881: Speaker Force Firmware Load is on (ALSA read-back).\n'
    exit 0
  fi
  if ((attempt < 20)); then /usr/bin/sleep 1; fi
done
printf 'Speaker reload not applied: the expected codec/control was not ready or verification failed.\n' >&2
exit 1
