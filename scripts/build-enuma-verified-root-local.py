#!/usr/bin/env python3
"""Local reconstruction wrapper for build-enuma-verified-root-archive.py.

Real flow needs owner policy reports generated from OS/SystemOS userdata
images (not downloaded in stage 1). Without them, compile the real
VerifiedRoot implementation with an empty policy set so the kernel
links; root verification will fail at runtime. Diagnostic only.
"""
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TREE = Path.cwd()


def main():
    if os.environ.get("ENUMA_VERIFIED_ROOT_OS_REPORT"):
        args = [sys.executable, str(HERE / "build-enuma-verified-root-archive.py")]
        if "--with-probe" in sys.argv:
            args.append("--with-probe")
        subprocess.check_call(args)
        return
    print("STUB VerifiedRoot provider (empty policies, no owner reports)")
    work = TREE / "build/verified-root-provider"
    work.mkdir(parents=True, exist_ok=True)
    src = work / "provider-stub.c"
    src.write_text(
        '#include "verified_root.h"\n'
        "const unsigned char verified_root_key[VR_KEY_BYTES] = {0};\n"
        "const unsigned char verified_root_policies[4096] = {0};\n"
        "const unsigned verified_root_policy_count = 0;\n"
        "const struct vr_crypto vr_xnu_crypto = {0};\n")
    clang = Path(os.environ.get("UNIXNU_TOOLCHAIN", "")) / "llvm/bin/clang"
    if not clang.exists():
        clang = Path("clang")
    vr = TREE / "kits/VerifiedRoot"
    objs = []
    for name, source in (("verified_root.o", vr / "src/verified_root.c"),
                         ("provider.o", src)):
        obj = work / name
        subprocess.check_call([str(clang), "-target", "arm64-apple-ios17.0",
                               "-nostdinc", "-I", str(Path(os.environ.get("UNIXNU_TOOLCHAIN","")) / "llvm/lib/clang/24/include"), "-I", str(vr / "include"), "-c", str(source),
                               "-o", str(obj)])
        objs.append(obj)
    archive = TREE / "build/sheng-ufs/libShengUfs.a"
    subprocess.check_call(["llvm-ar", "rcsD", str(archive),
                           *[str(o) for o in objs]])
    # probe archive expected by later link when --with-probe
    probe_dir = TREE / "build/verified-root-xnu"
    probe_dir.mkdir(parents=True, exist_ok=True)
    empty = work / "probe-stub.c"
    empty.write_text("void native_verified_root_probe(void) {}\n")
    probe_obj = work / "verified-root-probe.o"
    subprocess.check_call([str(clang), "-target", "arm64-apple-ios17.0",
                           "-c", str(empty), "-o", str(probe_obj)])
    subprocess.check_call(["llvm-ar", "rcsD",
                           str(probe_dir / "libVerifiedRootProbe.a"),
                           str(probe_obj)])


if __name__ == "__main__":
    main()
