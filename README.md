<!--
SPDX-FileCopyrightText: 2026 Lab5 - Dennis Riegelsberger
SPDX-License-Identifier: GPL-3.0-or-later

Built with <3
Lab5
-->

# Lenovo Yoga Book 9i Gen 8: Linux speaker fix

This fixes thin, quiet sound from the built-in speakers on the Lenovo Yoga Book 9i Gen 8 (`82YQ` / `13IRU8`). It keeps bass and treble in balance when you change the volume and restores the bass amplifier's settings when playback starts again after idle. It uses the driver and firmware already installed on your system.

## Compatibility

- **Hardware:** Lenovo `82YQ` / `13IRU8` with the Realtek ALC287 codec (codec subsystem `17aa:3881`) and TI TAS2781 amps. This is not for other Yoga Book generations or the single-screen Yoga 9i.
- **Tested:** Kubuntu 26.10, kernel `7.3.0-11-generic`, PipeWire `1.6.8`, WirePlumber `0.5.17` and `alsa-ucm-conf` `1.2.16.1`. Music sounded right after a pause and after waking from system suspend. A fresh OS install was not tested.
- **May also work:** Ubuntu, Linux Mint and Debian. There is no KDE or Plasma dependency, but the audio stack and the ALSA HiFi speaker profile must be compatible. These distributions have not been tested.

You need Python 3, Bash, `alsa-utils`, `alsa-ucm-conf`, PipeWire with `pipewire-pulse`, and a systemd user session running WirePlumber. Your kernel and firmware must already support the TAS2781 on this model; the installer does not add that support.[1] If ALSA does not find the amp or its `Speaker Force Firmware Load` control, stop at the check below.

## Install

Download the repo with **Code → Download ZIP** on GitHub, unpack it, and open a terminal in the extracted folder. Select the built-in speakers and stop playback and recording before applying the fix. Run as your desktop user, **without `sudo`**:

```sh
python3 install.py --check
```

The check installs nothing. If it reports non-neutral hardware levels, stop all audio, unmute the built-in speakers and temporarily set their volume to 100% in your desktop sound settings. Run the check again. If it still fails, do not force the install or raise the amp's analog gain.

```sh
python3 install.py && systemctl --user restart wireplumber.service
python3 install.py --status
```

The installer puts the fix under `~/.config`, refuses to overwrite differing files, and leaves the service restart to you. If the status check reports that the audio session is still starting, retry it after a few seconds. Turn the volume back down before testing music. Check playback again after a pause and after suspend.

## What changes

- The stock UCM speaker route changes the tweeter path's hardware volume but leaves the bass DAC alone. The speaker-only UCM2 override removes that hardware mixer mapping, so PipeWire scales and mutes the shared stereo signal before it splits. It leaves the microphone and HDMI mappings alone.[2]
- The bass amp can wake without restoring its DSP settings. When systemd starts WirePlumber, it also runs a one-shot user service. The service waits for the ALSA control and sets `Speaker Force Firmware Load=on` with `amixer`. The driver then reloads the DSP settings each time the speaker PCM is opened. The script exits, and power saving stays enabled.[3]

## Undo

Stop playback and recording first. These commands disable both changes; they leave the unused source files in `~/.config`.

```sh
systemctl --user disable --now yoga9-82yq-speaker-reload.service
amixer -D 'hw:CARD=sofhdadsp' cset 'iface=CARD,name=Speaker Force Firmware Load' off
rm -- "$HOME/.config/systemd/user/wireplumber.service.d/91-yoga9-82yq-speaker-ucm.conf"
systemctl --user daemon-reload && systemctl --user restart wireplumber.service
```

## License and credits

Copyright © 2026 Lab5 - Dennis Riegelsberger

@url: <https://lab5.ch>

This project's files are available under the GNU General Public License, version 3 or (at your option) any later version. See [LICENSE](LICENSE) (`GPL-3.0-or-later`). No kernel or firmware files are included. The overlay uses the ALSA configuration already installed by your distribution.

Thanks to the kernel and ALSA contributors and the Omarchy Yoga Book 9 contributors who documented the volume and resume behavior.[1][2][3]

Andrew Godwin's notes for Gen 9 provided a useful comparison. That model's firmware is not used here.[4]

## Sources

[1] https://github.com/torvalds/linux/commit/64e0924ed3b446fdd758dfab582e0e961863a116 — Linux: ALC269 fixup for Lenovo Yoga Book 9i 13IRU8 audio
[2] https://github.com/pybe/Omarchy-LenovoYogaBook9/pull/20 — Omarchy Yoga Book 9: preserve speaker balance when lowering SOF volume
[3] https://github.com/pybe/Omarchy-LenovoYogaBook9/pull/22 — Omarchy Yoga Book 9: reload the TAS2781 calibration on each open
[4] https://github.com/andrewgodwin/lenovo-yoga-book-9/tree/daec781eacfb8385a2122fbc639883fbd2ff32a2 — Andrew Godwin: Linux tweaks for the Yoga Book 9 Gen 9 (83FF)

---

Built with <3\
Lab5
