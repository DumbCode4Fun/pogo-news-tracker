"""Reading the installed game from a phone over USB. Read-only.

Only these are asked of the phone: which devices are connected, its model, the
installed game's version and file paths, and copies of those files. Nothing is
started, changed or installed. This module is the only place that runs another
program (adb).
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

PACKAGE = "com.nianticlabs.pokemongo"
_APK_PATH = re.compile(r"/data/app/[A-Za-z0-9_./=~+-]+\.apk")


class PhoneError(RuntimeError):
    pass


def find_adb(env=os.environ) -> str:
    """Prefer the SDK's adb: a second, different adb would restart the running one."""
    if env.get("ADB"):
        return env["ADB"]
    local = env.get("LOCALAPPDATA")
    if local:
        sdk = Path(local) / "Android" / "Sdk" / "platform-tools" / "adb.exe"
        if sdk.exists():
            return str(sdk)
    found = shutil.which("adb")
    if not found:
        raise PhoneError("adb was not found; set the ADB environment variable to its path")
    return found


def _run(adb, *arguments, timeout=60) -> str:
    try:
        done = subprocess.run([adb, *arguments], capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PhoneError(f"adb failed ({type(exc).__name__})") from exc
    if done.returncode:
        raise PhoneError("adb: " + done.stderr.decode("utf-8", "replace").strip()[:200])
    return done.stdout.decode("utf-8", "replace")


class Phone:
    """The connected phone of the given model."""

    def __init__(self, model, adb=None, run=_run):
        self.adb = adb or find_adb()
        self.run = run
        serials = [line.split("\t")[0] for line in self.run(self.adb, "devices").splitlines()
                   if line.endswith("\tdevice")]
        matching = [s for s in serials
                    if self.run(self.adb, "-s", s, "shell", "getprop",
                                "ro.product.model").strip() == model]
        if len(matching) != 1:
            raise PhoneError(f"expected one connected phone of model {model}, "
                             f"found {len(matching)}")
        self.serial = matching[0]

    def _shell(self, *command) -> str:
        return self.run(self.adb, "-s", self.serial, "shell", *command)

    def version(self) -> dict:
        report = self._shell("dumpsys", "package", PACKAGE)
        code = re.search(r"versionCode=(\d+)", report)
        name = re.search(r"versionName=([0-9][0-9A-Za-z._-]{0,30})", report)
        if not code or not name:
            raise PhoneError("the game is not installed on this phone")
        return {"code": int(code.group(1)), "name": name.group(1)}

    def copy_app(self, folder: Path) -> list:
        paths = [line.removeprefix("package:").strip()
                 for line in self._shell("pm", "path", PACKAGE).splitlines() if line.strip()]
        if not paths or not all(_APK_PATH.fullmatch(p) and ".." not in p for p in paths):
            raise PhoneError("unexpected app file paths")
        copies = []
        for number, path in enumerate(paths):
            target = folder / f"{number}.apk"
            self.run(self.adb, "-s", self.serial, "pull", path, str(target), timeout=600)
            copies.append(target)
        return copies
