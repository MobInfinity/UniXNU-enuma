#!/usr/bin/env python3
"""Build sm8250-xiaomi-enuma.dtb: vendor_boot DTB blob0 + dtbo entry07 overlay.
Inputs are proprietary partition images fetched at CI time; output stays in CI.
"""
import hashlib, pathlib, struct, subprocess, sys

def sha(b): return hashlib.sha256(b).hexdigest()

def main(dtbo_path, vendor_boot_path, out_path):
    dtbo = pathlib.Path(dtbo_path).read_bytes()
    magic, total, hdr, esz, count, eoff, page, _ = struct.unpack('>8I', dtbo[:32])
    assert magic == 0xD7B7AB1E, hex(magic)
    assert count > 7
    size, off = struct.unpack('>II', dtbo[eoff + 7 * esz: eoff + 7 * esz + 8])
    entry07 = dtbo[off:off + size]
    print('dtbo entry07', size, sha(entry07))
    vb = pathlib.Path(vendor_boot_path).read_bytes()
    assert vb[:8] == b'VNDRBOOT'
    version, page_size = struct.unpack('<II', vb[8:16])
    ramdisk_size, = struct.unpack('<I', vb[24:28])
    header_size, dtb_size = struct.unpack('<II', vb[2096:2104])
    dtb_off = page_size + ((ramdisk_size + page_size - 1) // page_size) * page_size
    blob = vb[dtb_off:dtb_off + dtb_size]
    # blob may contain concatenated DTBs; take first by FDT totalsize
    assert blob[:4] == b'\xd0\x0d\xfe\xed'
    fdt_total, = struct.unpack('>I', blob[4:8])
    blob0 = blob[:fdt_total]
    print('vendor_boot blob0', fdt_total, sha(blob0), 'dtb_size', dtb_size)
    out = pathlib.Path(out_path); out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.parent
    (tmp / 'vendor-boot-blob0.dtb').write_bytes(blob0)
    (tmp / 'dtbo-entry07.dtbo').write_bytes(entry07)
    subprocess.run(['fdtoverlay', '-i', str(tmp / 'vendor-boot-blob0.dtb'),
                    '-o', str(out), str(tmp / 'dtbo-entry07.dtbo')], check=True)
    print('dtb', out.stat().st_size, sha(out.read_bytes()))

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3])
