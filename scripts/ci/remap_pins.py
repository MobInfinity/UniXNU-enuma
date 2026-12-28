#!/usr/bin/env python3
"""Remap only the toolchain path in r64 input-pins from local host to CI.

External dependency paths and the compiler cwd intentionally keep their
local-host values: build-enuma-r64-observation.relocate_tree() rewrites
them to the CI tree itself and verifies the generated KASAN ignorelist
against the pinned hash after mapping paths back. Touching those entries
breaks that check (observed in CI round 2). Only the compiler tool path
is not relocated by that code, so remap just OLD/toolchain -> CI toolchain
and refresh tool/command hashes.
"""
import hashlib, json, os, pathlib, sys

OLD_TOOLCHAIN = "/home/hatch/workspace/unixnu-build/toolchain"

def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def remap(snapshot, workspace):
    new_toolchain = f"{workspace}/toolchain"
    pins_p = snapshot / "input-pins.json"
    cmd_p = snapshot / "compile-command.json"
    cmd = cmd_p.read_text().replace(OLD_TOOLCHAIN, new_toolchain)
    cmd_p.write_text(cmd)
    pins = json.loads(pins_p.read_text().replace(OLD_TOOLCHAIN, new_toolchain))
    pins["command_sha256"] = hashlib.sha256(cmd.encode()).hexdigest()
    for tool in pins["tools"].values():
        if pathlib.Path(tool["path"]).exists():
            tool["sha256"] = sha(tool["path"])
    pins_p.write_text(json.dumps(pins, indent=2) + "\n")
    print(f"remapped toolchain path in {snapshot}")

if __name__ == "__main__":
    workspace = os.environ["GITHUB_WORKSPACE"]
    for snap in sys.argv[1:]:
        remap(pathlib.Path(snap), workspace)
