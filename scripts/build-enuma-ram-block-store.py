#!/usr/bin/env python3
"""Select the r64 Data-store backend or append the no-persistence backend."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from enuma_store_provider import require_fresh_ram_archive, selected

ROOT = Path(__file__).resolve().parents[1]
RAMBLOCK_BASE_SHA256 = "772d47a069c50c9bf92f6c9292668340e005a61d996651033d9af2b6474b897c"


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"RamBlock data-store seam differs: {old.splitlines()[0]}")
    return text.replace(old, new, 1)


def stage_ramblock(text):
    if hashlib.sha256(text.encode()).hexdigest() != RAMBLOCK_BASE_SHA256:
        raise ValueError("NativeRamBlock.cpp is not the public 036dcadd RamBlock source")
    # The static native kernel cannot resolve an optional weak_import to NULL.
    # Match the production store-ramblock staging: make the absent release hook
    # an explicit null function pointer instead of binding to the pmgr stub.
    text = replace_once(
        text,
        'bool ml_static_mfree_prepare(vm_offset_t, vm_size_t) __attribute__((weak_import));\n',
        'static bool (*const ml_static_mfree_prepare)(vm_offset_t, vm_size_t) = nullptr;\n',
    )
    text = replace_once(
        text,
        '  static bool discardRequested() { uint32_t v = 0; return PE_parse_boot_argn("data-reset", &v, sizeof v) && (v == 1 || v == 2); }\n',
        '  static bool discardRequested() {\n'
        '    uint32_t v = 0;\n'
        '    if (PE_parse_boot_argn("data-reset", &v, sizeof v) && (v == 1 || v == 2)) return true;\n'
        '    v = 0;\n'
        '    return PE_parse_boot_argn("sheng-data-reset", &v, sizeof v) && (v == 1 || v == 2);\n'
        '  }\n',
    )
    text = replace_once(
        text,
        '        native_data_persist_header = static_cast<uint32_t>(overlay.header);\n',
        '''        if (result == persist::Open::Kept && mode == 2) {
          uint32_t autoInit = 0;
          if (!PE_parse_boot_argn("data-auto-init", &autoInit, sizeof autoInit))
            PE_parse_boot_argn("sheng-data-auto-init", &autoInit, sizeof autoInit);
          if ((autoInit >= 1 && overlay.header == 1) || (autoInit == 2 && overlay.header == 3)) {
            IOLog("NativeRamBlock: auto-initializing persistent store (header=%d, mode=%u)\\n",
                  overlay.header, autoInit);
            result = overlay.open(ops, pages, seedHash, false, overlayBits, true);
          }
        }
        native_data_persist_header = static_cast<uint32_t>(overlay.header);
''',
    )
    return text


def build_r64(out):
    source = ROOT / 'drivers/RamBlock/NativeRamBlock.cpp'
    staged = out / 'NativeRamBlock.data-store.cpp'
    staged.write_text(stage_ramblock(source.read_text()))
    obj = out / 'NativeRamBlock.data-store.o'
    command = json.loads((out / 'compile-command.json').read_text())
    command = [str(staged) if arg.endswith('/NativeRamBlock.cpp') else arg for arg in command]
    command[command.index('-o') + 1] = str(obj)
    command.extend(['-I', str(ROOT / 'drivers/RamBlock')])
    record = ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json'
    cwd = json.loads(record.read_text().strip().rstrip(','))['directory']
    result = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    (out / 'NativeRamBlock.data-store.log').write_text(result.stdout)
    if result.returncode:
        lines = result.stdout.splitlines()
        diagnostic = lines[:12] + [line for line in lines if any(
            word in line for word in ('Assertion', 'PLEASE', 'Stack dump', 'LLVM ERROR'))][:8]
        print("Data-store RamBlock clang failed; diagnostic head:")
        print('\n'.join(diagnostic))
        raise SystemExit(result.returncode)
    data = obj.read_bytes()
    for marker in (b'sheng-data-reset', b'sheng-data-auto-init',
                   b'auto-initializing persistent store'):
        if marker not in data:
            raise ValueError(f'r64 RamBlock object lacks {marker.decode()}')
    os.replace(obj, out / 'NativeRamBlock.o')
    # Re-run the base ABI audit and binding generator on the replaced object.
    # It refreshes bindings.json, RamBlock.o and libRamBlock.a for the final
    # link-time "re-audit the actual compiled storage object" check.
    subprocess.run([sys.executable, str(ROOT / 'scripts/build-virtio-mmio-bindings.py'),
                    '--component', 'RamBlock', '--directory', str(out)], cwd=ROOT, check=True)
    print('self-checked: r64 Data-store RamBlock audited and installed')


def main():
    provider = selected()
    out = ROOT / 'build/ram-block'
    require_fresh_ram_archive(out / 'libRamBlock.a')
    if provider == 'r64':
        build_r64(out)
        return
    source = ROOT / 'kits/enuma/EnumaRamBlockStore.cpp'
    obj = out / 'EnumaRamBlockStore.o'
    command = json.loads((out / 'compile-command.json').read_text())
    command = [str(source) if arg.endswith('/NativeRamBlock.cpp') else arg for arg in command]
    command[command.index('-o') + 1] = str(obj)
    record = ROOT / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json'
    cwd = json.loads(record.read_text().strip().rstrip(','))['directory']
    subprocess.run(command, cwd=cwd, check=True)
    subprocess.run(['xcrun', 'ar', 'rcs', out / 'libRamBlock.a', obj], check=True)
    print('self-checked: enuma volatile RAM-root backend, persistence mode=0; no hardware I/O')


if __name__ == '__main__':
    main()
