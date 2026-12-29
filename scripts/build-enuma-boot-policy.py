#!/usr/bin/env python3
"""Build the upstream enuma launchd policy and first-boot prefs archive.

The production profile links package/BootWatchdogPolicy.c and
package/EnumaFirstBootPrefs.c into libEnumaBootWatchdogPolicy.a and calls both
from load_init_program() after the persistent Data volume is mounted and
before launchd is executed.  Format2 has the same XNU compile records, so this
script replays the bsd/kern/kern_exec.o record for the two standalone C files.
"""
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DEVICE = Path(os.environ["UNIXNU_DEVICE"])
RECORD = ROOT / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd/DEVELOPMENT/kern_exec.o.json"
OUT = ROOT / "build/enuma-boot-policy"


def command_from_record(record, source, obj):
    arguments = record["arguments"]
    command = []
    index = 0
    while index < len(arguments):
        value = arguments[index]
        if value == record["file"]:
            command.append(str(source))
        elif value == "-o":
            command.extend(("-o", str(obj)))
            index += 1
        elif value in ("-MF", "-MT", "-MQ", "-MJ"):
            index += 1
        elif value in ("-MD", "-MMD", "-MP"):
            pass
        elif value.startswith("-W") and not value.startswith("-Wno-"):
            pass
        else:
            command.append(value)
        index += 1
    if command.count(str(source)) != 1 or command.count("-o") != 1:
        raise ValueError("unexpected XNU compile record source/output arguments")
    command.extend((
        "-I", str(DEVICE / "package"), "-mgeneral-regs-only",
        "-Wno-error",
    ))
    return command


def build():
    record = json.loads(RECORD.read_text().strip().rstrip(","))
    OUT.mkdir(parents=True, exist_ok=True)
    objects = []
    timing_stub = OUT / "EnumaBootTimingStub.c"
    timing_stub.write_text(
        "/* EnumaUsbCdc.cpp provides the real mark; this CI image has no USB addon yet. */\n"
        "__attribute__((weak)) void enuma_boot_timing_mark_now(unsigned id) { (void)id; }\n"
    )
    sources = (
        ("BootWatchdogPolicy", DEVICE / "package/BootWatchdogPolicy.c"),
        ("EnumaFirstBootPrefs", DEVICE / "package/EnumaFirstBootPrefs.c"),
        ("EnumaBootTimingStub", timing_stub),
    )
    for name, source in sources:
        obj = OUT / (name + ".o")
        command = command_from_record(record, source, obj)
        proc = subprocess.run(command, cwd=record["directory"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        (OUT / (name + ".log")).write_text(proc.stdout)
        if proc.returncode:
            lines = proc.stdout.splitlines()
            print(f"{name}: XNU compile failed rc={proc.returncode}")
            print("\n".join(lines[-40:]))
            raise SystemExit(proc.returncode)
        objects.append(obj)
    archive = OUT / "libEnumaBootWatchdogPolicy.a"
    archive.unlink(missing_ok=True)
    subprocess.run(["xcrun", "ar", "rcs", str(archive), *map(str, objects)], check=True)
    symbols = subprocess.check_output(["llvm-nm", "-g", str(archive)], text=True)
    for symbol in ("_sheng_boot_watchdog_policy", "_enuma_first_boot_prefs_prepare"):
        if symbol not in symbols.split():
            raise ValueError(f"boot policy archive lacks {symbol}")
    expected = {
        "BootWatchdogPolicy.o": (b"sheng-disable-watchdogd", b"enuma launch policy"),
        "EnumaFirstBootPrefs.o": (b"enuma ls dirs", b"enuma skip-setup plists"),
    }
    for obj in objects:
        if obj.name not in expected:
            continue
        data = obj.read_bytes()
        for marker in expected[obj.name]:
            if marker not in data:
                raise ValueError(f"{obj.name} lacks marker {marker.decode()}")
    print("self-checked: upstream boot watchdog policy + first-boot prefs archive built")


if __name__ == "__main__":
    build()
