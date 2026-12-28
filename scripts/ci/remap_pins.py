#!/usr/bin/env python3
"""Remap r64 input-pins absolute paths from the local build host to CI.

The pins were frozen on a local machine (/home/hatch/workspace/unixnu-build).
In CI the same layout lives under $GITHUB_WORKSPACE. Rewrite the prefix in
input-pins.json + compile-command.json (device repo and assembled tree copy)
and recompute hashes for tools/external dependencies present in CI.
"""
import hashlib, json, os, pathlib, sys

OLD = "/home/hatch/workspace/unixnu-build"

def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def remap(snapshot, workspace):
    pins_p = snapshot / "input-pins.json"
    cmd_p = snapshot / "compile-command.json"
    cmd = cmd_p.read_text().replace(OLD, workspace)
    cmd_p.write_text(cmd)
    pins = json.loads(pins_p.read_text().replace(OLD, workspace))
    pins["command_sha256"] = hashlib.sha256(cmd.encode()).hexdigest()
    for tool in pins["tools"].values():
        if pathlib.Path(tool["path"]).exists():
            tool["sha256"] = sha(tool["path"])
    missing = 0
    for item in pins["dependencies"]:
        if item["root"] == "external":
            p = pathlib.Path(item["path"])
            if p.exists():
                item["sha256"] = sha(p)
            else:
                missing += 1
                print("missing external dep:", item["path"])
    pins_p.write_text(json.dumps(pins, indent=2) + "\n")
    print(f"remapped {snapshot}: missing={missing}")

if __name__ == "__main__":
    workspace = os.environ["GITHUB_WORKSPACE"]
    for snap in sys.argv[1:]:
        remap(pathlib.Path(snap), workspace)
