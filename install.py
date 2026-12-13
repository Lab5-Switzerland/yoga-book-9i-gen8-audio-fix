#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Lab5 - Dennis Riegelsberger
# SPDX-License-Identifier: GPL-3.0-or-later
# @url: https://lab5.ch
#
# Built with <3
# Lab5

"""Install the Lenovo 82YQ speaker fix for the current desktop user."""
import argparse
import copy
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

PAYLOAD = Path(__file__).resolve().parent / "files"
STOCK = Path("/usr/share/alsa/ucm2")
WP = "wireplumber.service"
UNIT = "yoga9-82yq-speaker-reload.service"
HELPER = "yoga9-82yq-speaker-reload.sh"
DROP = "91-yoga9-82yq-speaker-ucm.conf"
OVERLAY = "yoga9-82yq-ucm2"
CARD = "hw:CARD=sofhdadsp"
FORCE = "iface=CARD,name=Speaker Force Firmware Load"
MIXER_FIELDS = ("PlaybackMixerElem", "PlaybackVolume", "PlaybackMasterElem", "PlaybackSwitch")


class SetupError(Exception):
    """Report a failed prerequisite or verification check to the user."""
    pass


def require(condition, message):
    """Raise SetupError with the given explanation if the condition is false."""
    if not condition:
        raise SetupError(message)


def run(*args, env=None):
    """Run a command without a shell and return its trimmed standard output.

    A nonzero exit or a 30-second timeout is reported to the caller.
    """
    return subprocess.run(args, env=env, check=True, text=True, capture_output=True, timeout=30).stdout.strip()


def systemctl(*args):
    """Run a systemctl command in the current user's session, not system-wide."""
    return run("systemctl", "--user", *args)


def mixer_value(element):
    """Read the ALSA control's raw value string without changing it."""
    out = run("amixer", "-D", CARD, "cget", element, env=dict(os.environ, LC_ALL="C"))
    value = re.search(r"^\s*:\s*values=([^\n]+)$", out, flags=re.MULTILINE)
    require(value is not None, f"Could not read ALSA control: {element}")
    return value[1].strip()


def check_device():
    """Require the supported laptop, bound amp driver, ALSA control and WirePlumber user unit."""
    dmi = Path("/sys/class/dmi/id")
    require((dmi / "product_name").read_text().strip() == "82YQ" and
            (dmi / "product_version").read_text().strip() == "Yoga Book 9 13IRU8",
            "This fix is only for the Lenovo 82YQ / Yoga Book 9 13IRU8.")
    codecs = Path("/sys/bus/hdaudio/devices")
    require(any((c / "subsystem_id").is_file() and (c / "vendor_id").is_file() and
                (c / "subsystem_id").read_text().strip() == "0x17aa3881" and
                (c / "vendor_id").read_text().strip() == "0x10ec0287" for c in codecs.glob("*")),
            "Realtek ALC287 codec with subsystem ID 17aa:3881 not found. Check the kernel and firmware first.")
    driver = Path("/sys/bus/i2c/devices/i2c-TIAS2781:00/driver")
    require(driver.is_symlink() and driver.resolve().name == "tas2781-hda",
            "The TAS2781 driver is not bound. Check the kernel and firmware first.")
    require(mixer_value(FORCE) in ("on", "off"), "The TAS2781 ALSA control is missing.")
    require(systemctl("show", WP, "-p", "LoadState", "--value") == "loaded",
            "The WirePlumber user service was not found. Run this from your logged-in desktop session.")
    print("Device OK: 82YQ / 13IRU8, ALC287 17aa:3881 and TAS2781.")


def overlay_files(overlay):
    """Plan an overlay with one local speaker override and links to the stock UCM files.

    Map each destination to bytes for a regular file or a Path for a symlink target.
    """
    speaker = Path("HDA/HiFi-spk.conf")
    require((STOCK / speaker).is_file(), f"Missing stock UCM file: {STOCK / speaker}")
    files = {overlay / speaker: (PAYLOAD / speaker.name).read_bytes()}
    for directory in (Path("."), Path("HDA")):
        for source in (STOCK / directory).iterdir():
            relative = source.relative_to(STOCK)
            if relative not in (Path("HDA"), speaker):
                files[overlay / relative] = source
    return files


def installation_files(config):
    """Plan all overlay, helper and systemd destinations beneath the given config directory."""
    alsa = config / "alsa"
    units = config / "systemd/user"
    files = overlay_files(alsa / OVERLAY)
    files[alsa / HELPER] = (PAYLOAD / HELPER).read_bytes()
    files[units / UNIT] = (PAYLOAD / UNIT).read_bytes()
    files[units / f"{WP}.d" / DROP] = (PAYLOAD / DROP).read_bytes()
    return files


def content_matches(path, value):
    """Check for the exact symlink target or identical contents in a regular file."""
    if isinstance(value, Path):
        return path.is_symlink() and path.readlink() == value
    return not path.is_symlink() and path.is_file() and path.read_bytes() == value


def install_files(config):
    """Install only missing files and links and return the paths added.

    Reject conflicts before writing. On an I/O error or interrupt, remove files
    and links created by this call and leave pre-existing ones alone.
    """
    files = installation_files(config)
    parents = {p for path in files for p in path.parents if p == config or config in p.parents}
    # Check the shallowest directories first, so a parent symlink is rejected before its children.
    for parent in sorted(parents, key=lambda p: len(p.parts)):
        require(not parent.is_symlink() and (not parent.exists() or parent.is_dir()),
                f"Unexpected configuration path (not a regular directory): {parent}")
    overlay = config / "alsa" / OVERLAY
    for directory in (overlay, overlay / "HDA"):
        if directory.is_dir():
            for path in directory.iterdir():
                require(path in files or path == overlay / "HDA", f"Unexpected file in the overlay: {path}")
    for path, value in files.items():
        require(not os.path.lexists(path) or content_matches(path, value),
                f"An existing file differs and will not be overwritten: {path}")

    created = []
    try:
        for path, value in files.items():
            if content_matches(path, value):
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(value, Path):
                path.symlink_to(value)
                created.append(path)
            else:
                with path.open("xb") as out:
                    created.append(path)
                    out.write(value)
    except (OSError, KeyboardInterrupt):
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    return created


def ucm_dump(root=None):
    """Read the stock or supplied UCM profile as comparable data.

    Normalize ALSA's generated UCM instance prefixes so they do not cause a false diff.
    """
    env = dict(os.environ, LC_ALL="C")
    if root is None:
        env.pop("ALSA_CONFIG_UCM2", None)
    else:
        env["ALSA_CONFIG_UCM2"] = str(root)
    data = run("alsaucm", "-c", "hw:sofhdadsp", "dump", "json", env=env)
    return json.loads(re.sub(r"_ucm[0-9]+\.", "_ucm.", data))


def compare_ucm(stock, candidate):
    """Require the overlay to remove only the four expected speaker mixer properties."""
    expected = copy.deepcopy(stock)
    values = expected["Verbs"]["HiFi"]["Devices"]["Speaker"]["Values"]
    require(tuple(values.get(k) for k in MIXER_FIELDS) ==
            ("Speaker", "Speaker Playback Volume", "Master", "Speaker Playback Switch"),
            "The stock profile differs from the supported version. Do not install the override without reviewing it.")
    for key in MIXER_FIELDS:
        del values[key]
    require(candidate == expected,
            "The override changes more than the speaker mixer. Stopping without installing it.")
    print("UCM check OK: only four built-in speaker mixer properties are removed.")


def stage_and_check():
    """Test a temporary UCM overlay and validate the helper and unit before installing."""
    # Use the caller's scratch directory or the logged-in user's runtime directory.
    temp_dir = os.environ.get("TMPDIR") or os.environ.get("XDG_RUNTIME_DIR")
    require(bool(temp_dir) and Path(temp_dir).is_dir(), "No temporary user directory (TMPDIR/XDG_RUNTIME_DIR).")
    with tempfile.TemporaryDirectory(prefix="yoga9-ucm-check-", dir=temp_dir) as work:
        overlay = Path(work) / OVERLAY
        for path, value in overlay_files(overlay).items():
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(value, Path):
                path.symlink_to(value)
            else:
                path.write_bytes(value)
        compare_ucm(ucm_dump(), ucm_dump(overlay))
    run("bash", "-n", PAYLOAD / HELPER)
    run("systemd-analyze", "--user", "verify", "--recursive-errors=no", PAYLOAD / UNIT)


def check_levels():
    """Verify that Master and both speaker paths are at 0 dB and not hardware-muted."""
    for name, expected in (("Master Playback Volume", "87"), ("Speaker Playback Volume", "87,87"),
                           ("DAC2 Playback Volume", "87,87"), ("Master Playback Switch", "on"),
                           ("Speaker Playback Switch", "on,on"), ("Bass Speaker Playback Switch", "on,on")):
        actual = mixer_value(f"name={name}")
        require(actual == expected,
                f"Hardware output has an unexpected setting: {name}={actual}, expected {expected}. "
                "Stop playback, select the internal speakers in your sound settings, unmute and briefly set them to 100%, then run the check again (see README).")
    print("ALSA levels OK: both speaker paths and Master are at 0 dB and not hardware-muted.")


def config_directory():
    """Return ~/.config, rejecting a different XDG_CONFIG_HOME."""
    standard = Path.home() / ".config"
    chosen = Path(os.environ.get("XDG_CONFIG_HOME") or standard)
    require(chosen == standard, "This installer expects the standard ~/.config (nonstandard XDG_CONFIG_HOME).")
    return standard


def enable_reload(config):
    """Enable the DSP reload unit for WirePlumber and verify the link without starting the unit."""
    installed = config / "systemd/user" / UNIT
    systemctl("enable", UNIT)
    require(systemctl("is-enabled", UNIT) == "enabled", f"Automatic startup is not enabled for {UNIT}.")
    link = installed.parent / f"{WP}.wants" / UNIT
    require(link.is_symlink() and link.resolve() == installed and
            UNIT in systemctl("show", WP, "-p", "Wants", "--value").split(),
            "WirePlumber is not configured to start the reload service.")


def check_status(config):
    """Read back the running overlay, amp reload flag, and speaker mixer settings."""
    require(systemctl("show", UNIT, "-p", "UnitFileState", "--value") == "enabled",
            "Automatic startup is not enabled. Run install.py without options first.")
    require(systemctl("show", UNIT, "-p", "ActiveState", "--value") == "active" and
            systemctl("show", UNIT, "-p", "Result", "--value") == "success",
            f"{UNIT} has not started successfully; check again after the audio session starts.")
    pid = int(systemctl("show", WP, "-p", "MainPID", "--value"))
    overlay = config / "alsa" / OVERLAY
    require(pid > 0 and b"ALSA_CONFIG_UCM2=" + os.fsencode(overlay) in
            Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"),
            "The running WirePlumber instance is not using the overlay yet.")
    require(mixer_value(FORCE) == "on", "TAS2781 reload is not active.")
    print("TAS2781 reload: on (automatic startup enabled).")

    sinks = json.loads(run("pactl", "-f", "json", "list", "sinks"))
    speaker = [s for s in sinks if s.get("active_port") == "[Out] Speaker" and
               s.get("properties", {}).get("api.alsa.path") == "hw:sofhdadsp"]
    require(len(speaker) == 1, "The internal speaker route was not found. Select the HiFi profile in your sound settings.")
    require(not {"HW_VOLUME_CTRL", "HW_MUTE_CTRL"}.intersection(speaker[0]["flags"]),
            "The internal speaker route is still using hardware volume or mute.")
    check_levels()
    print("Built-in speakers: software volume and mute active.")


def main():
    """Dispatch the preflight check, live status check, or user-local installation."""
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="check prerequisites and UCM without installing")
    modes.add_argument("--status", action="store_true", help="check the running configuration and automatic startup")
    args = parser.parse_args()
    require(os.geteuid() != 0, "Run this as your desktop user, without sudo.")
    config = config_directory()
    check_device()
    if args.status:
        check_status(config)
        return

    stage_and_check()
    check_levels()
    if args.check:
        print("Check only: nothing installed and no service restarted.")
        return

    installed = config / "systemd/user" / UNIT
    existing = systemctl("show", UNIT, "-p", "FragmentPath", "--value")
    require(not existing or Path(existing) == installed, f"A unit with the same name is loaded from another path: {existing}")
    configured_env = shlex.split(systemctl("show", WP, "-p", "Environment", "--value"))
    expected_env = f"ALSA_CONFIG_UCM2={config / 'alsa' / OVERLAY}"
    require(all(e == expected_env for e in configured_env if e.startswith("ALSA_CONFIG_UCM2=")),
            "WirePlumber is already configured with a different ALSA UCM2 overlay.")
    created = install_files(config)
    enable_reload(config)
    print(f"Installed: {len(created)} new files or links; automatic startup enabled. No service restarted.")
    print("To apply, stop playback and run: systemctl --user restart wireplumber.service")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(f"Stopped ({exc.cmd[0]}, exit {exc.returncode}): {exc.stderr.strip() or exc.stdout.strip()}", file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, KeyError, SetupError, subprocess.TimeoutExpired) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        sys.exit(1)
