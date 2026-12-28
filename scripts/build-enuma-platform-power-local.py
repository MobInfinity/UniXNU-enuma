#!/usr/bin/env python3
"""Local reconstruction wrapper for build-enuma-platform-power.py.

Author's flow needs a reference prelink candidate + manifest from his
external inputs, which are not public. Two-pass approach:
  pass 1 (no candidate yet): emit a stub archive providing
         sheng_pmgr_run/sheng_pmgr_observation/sheng_pmgr_checkpoint so
         the kernel links and the prelink step produces a candidate.
  pass 2 (candidate exists): generate inputs.json from local paths and
         run the real builder against our own candidate/manifest.
Deviation recorded in STAGE1-LOG.md; stub must never ship in a boot
image intended to run (pmgr=2 would no-op instead of publishing PMGR).
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TREE = Path.cwd()
# tree = UniXNU/out/enuma/<os>/<config>/tree
WORK = TREE.parent
UNIXNU = TREE.parents[4]
DEVICE = UNIXNU.parent / "enuma/UniXNU-enuma"
CANDIDATE = WORK / "kernel/kernel.macho"
MANIFEST = WORK / "kernel/kernel.json"
DONOR = UNIXNU / "out/ipsw/21H461/kernelcache.decompressed"
OUT = TREE / "build/sheng-platform-power"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stub():
    OUT.mkdir(parents=True, exist_ok=True)
    src = OUT / "pmgr-stub.c"
    src.write_text(
        "volatile unsigned long long sheng_pmgr_observation[16];\n"
        "void sheng_pmgr_checkpoint(void) {}\n"
        "void sheng_pmgr_run(void) {}\n"
        "int enuma_torch_set(int level) { (void)level; return -1; }\n"
        "void (*arm64_platform_sleep_hook)(int) = 0;\n"
        "void ml_static_mfree_prepare(void) {}\n"
        "int native_ufs_store_write_cached(void) { return -1; }\n")
    obj = OUT / "pmgr-stub.o"
    clang = os.environ.get("UNIXNU_TOOLCHAIN", "") + "/llvm/bin/clang"
    if not Path(clang).exists():
        clang = "clang"
    subprocess.check_call([clang, "-target", "arm64-apple-ios17.0",
                           "-c", str(src), "-o", str(obj)])
    archive = OUT / "libShengPlatformPower.a"
    archive.unlink(missing_ok=True)
    subprocess.check_call(["llvm-ar", "rcs", str(archive), str(obj)])
    print("STUB libShengPlatformPower.a (pass 1, no candidate yet)")


def extra_stubs(archive):
    src = OUT / "extra-stubs.c"
    src.write_text(
        "int enuma_torch_set(int level) { (void)level; return -1; }\n"
        "void (*arm64_platform_sleep_hook)(int) = 0;\n"
        "void ml_static_mfree_prepare(void) {}\n"
        "int native_ufs_store_write_cached(void) { return -1; }\n")
    obj = OUT / "extra-stubs.o"
    clang = Path(os.environ.get("UNIXNU_TOOLCHAIN", "")) / "llvm/bin/clang"
    subprocess.check_call([str(clang), "-target", "arm64-apple-ios17.0",
                           "-c", str(src), "-o", str(obj)])
    subprocess.check_call(["llvm-ar", "rcsD", str(archive), str(obj)])


def real():
    inputs = {
        "tree": str(TREE),
        "base": str(UNIXNU),
        "source": str(TREE / "kits/enuma/ShengPlatformPower.cpp"),
        "compile_record": str(TREE / "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837"
                                     "/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json"),
        "donor": str(DONOR),
        "donor_sha256": sha256(DONOR),
        "candidate": str(CANDIDATE),
        "candidate_sha256": sha256(CANDIDATE),
        "manifest": str(MANIFEST),
        "manifest_sha256": sha256(MANIFEST),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    inputs_path = OUT / "inputs.json"
    inputs_path.write_text(json.dumps(inputs, indent=2) + "\n")
    print(f"real platform-power build with local candidate {CANDIDATE}")
    subprocess.check_call([sys.executable,
                           str(HERE / "build-enuma-platform-power.py"),
                           "--inputs", str(inputs_path)])
    extra_stubs(OUT / "libShengPlatformPower.a")


if __name__ == "__main__":
    if CANDIDATE.is_file() and MANIFEST.is_file() and DONOR.is_file():
        real()
    else:
        stub()
