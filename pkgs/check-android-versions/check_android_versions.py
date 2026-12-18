#!/usr/bin/env python3
"""Update Android SDK versions to the newest stable ones packaged by a nixpkgs source tree."""

import argparse
import json
import os
import re
import sys

REPO_JSON = "pkgs/development/mobile/androidenv/repo.json"


def version_key(v: str):
    return tuple(int(x) for x in v.split("."))


def latest(versions, pattern: str) -> str:
    return max((v for v in versions if re.fullmatch(pattern, v)), key=version_key)


def set_github_output(name: str, value: str) -> None:
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        delimiter = "GHADELIMITER"
        with open(github_output, "a") as f:
            f.write(f"{name}<<{delimiter}\n{value}\n{delimiter}\n")
    else:
        print(f"[output] {name}={value!r}")


class Updater:
    def __init__(self):
        self.changes = []
        self.files = {}

    def read(self, path: str) -> str:
        if path not in self.files:
            with open(path) as f:
                self.files[path] = f.read()
        return self.files[path]

    def has(self, path: str, pattern: str) -> bool:
        return re.search(pattern, self.read(path), re.MULTILINE) is not None

    def bump(self, path: str, pattern: str, target: str, label: str) -> None:
        """Sets the first capture group of pattern in path to target when target is newer."""
        text = self.read(path)
        match = re.search(pattern, text, re.MULTILINE)
        if not match:
            raise SystemExit(f"ERROR: could not find {label} in {path}")
        current = match.group(1)
        if version_key(target) > version_key(current):
            self.files[path] = text[: match.start(1)] + target + text[match.end(1) :]
            self.changes.append(f"- {label}: `{current}` → `{target}`")

    def write(self) -> None:
        for path, text in self.files.items():
            with open(path, "w") as f:
                f.write(text)


SHELL_BUILD_TOOLS = r'buildToolsVersion\s*=\s*"([^"]+)"'
SHELL_PLATFORM = r'platformVersions\s*=\s*\[\s*"([^"]+)"\s*\]'
CATALOG_COMPILE_SDK = r'^compileSdk\s*=\s*"([^"]+)"'
CATALOG_BUILD_TOOLS = r'^buildTools\s*=\s*"([^"]+)"'
CATALOG_NDK = r'^ndk\s*=\s*"([^"]+)"'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shell_file", help="nix file declaring buildToolsVersion and platformVersions")
    parser.add_argument("--nixpkgs", required=True, help="nixpkgs source tree the shell is built from")
    parser.add_argument(
        "--versions-file",
        help="Gradle version catalog whose compileSdk, buildTools and ndk entries are kept in sync when present",
    )
    args = parser.parse_args()

    with open(os.path.join(args.nixpkgs, REPO_JSON)) as f:
        packages = json.load(f)["packages"]

    build_tools = latest(packages["build-tools"], r"\d+\.\d+\.\d+")
    platform = latest(packages["platforms"], r"\d+\.\d+|\d+")
    ndk = latest(packages["ndk"], r"\d+\.\d+\.\d+")
    print(f"Newest in nixpkgs: build-tools {build_tools}, platform android-{platform}, NDK {ndk}")

    updater = Updater()
    catalog = args.versions_file
    minor_platforms = catalog is not None and updater.has(catalog, CATALOG_COMPILE_SDK)
    # A plain "37" compileSdk compiles against android-37.0, so the shell may only move to minor
    # platforms when the catalog moves compileSdk with it.
    if not minor_platforms:
        platform = platform.split(".")[0]

    updater.bump(args.shell_file, SHELL_BUILD_TOOLS, build_tools, "build-tools")
    updater.bump(args.shell_file, SHELL_PLATFORM, platform, "platform")
    if minor_platforms:
        updater.bump(catalog, CATALOG_COMPILE_SDK, platform if "." in platform else f"{platform}.0", "compileSdk")
    if catalog and updater.has(catalog, CATALOG_BUILD_TOOLS):
        updater.bump(catalog, CATALOG_BUILD_TOOLS, build_tools, "buildTools")
    if catalog and updater.has(catalog, CATALOG_NDK):
        updater.bump(catalog, CATALOG_NDK, ndk, "NDK")

    if not updater.changes:
        print("All Android SDK versions are up to date.")
        set_github_output("updated", "false")
        return 0

    updater.write()
    print("Updates:\n" + "\n".join(updater.changes))
    set_github_output("updated", "true")
    set_github_output(
        "pr_body",
        "Automated update of Android SDK versions to the newest stable ones in the locked nixpkgs.\n\n"
        "## Changes\n\n" + "\n".join(updater.changes),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
