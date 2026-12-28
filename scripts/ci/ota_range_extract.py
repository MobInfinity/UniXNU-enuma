#!/usr/bin/env python3
"""Range-extract dtbo/vendor_boot from MIUI recovery zip payload.bin.

Avoids downloading the 4.5GB ROM: reads zip central directory and OTA
payload manifest via HTTP range, then fetches only the operations for
the requested partitions.
"""
import bz2
import hashlib
import lzma
import pathlib
import struct
import sys
import urllib.request

URL = ("https://cdnorg.d.miui.com/OS1.0.3.0.TKZCNXM/"
       "miui_ENUMA_OS1.0.3.0.TKZCNXM_e1128c5324_13.0.zip")
PAYLOAD_LHOFF = 3644  # from zip central directory (logs/miui-zip-entries.json)


def rng(a, b):
    req = urllib.request.Request(URL, headers={"Range": f"bytes={a}-{b}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def varint(buf, off):
    result = shift = 0
    while True:
        byte = buf[off]
        off += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, off
        shift += 7


def fields(buf):
    off = 0
    while off < len(buf):
        tag, off = varint(buf, off)
        num, wire = tag >> 3, tag & 7
        if wire == 0:
            val, off = varint(buf, off)
            yield num, val
        elif wire == 2:
            length, off = varint(buf, off)
            yield num, buf[off:off + length]
            off += length
        elif wire == 5:
            yield num, buf[off:off + 4]
            off += 4
        elif wire == 1:
            yield num, buf[off:off + 8]
            off += 8
        else:
            raise ValueError(f"wire type {wire}")


def parse_extents(buf_list):
    extents = []
    for buf in buf_list:
        start = num = 0
        for n, v in fields(buf):
            if n == 1:
                start = v
            elif n == 2:
                num = v
        extents.append((start, num))
    return extents


def main(out_dir, wanted):
    lh = rng(PAYLOAD_LHOFF, PAYLOAD_LHOFF + 29)
    assert lh[:4] == b"PK\x03\x04"
    nlen, elen = struct.unpack("<HH", lh[26:30])
    payload_off = PAYLOAD_LHOFF + 30 + nlen + elen
    head = rng(payload_off, payload_off + 23)
    assert head[:4] == b"CrAU", head[:4]
    version, manifest_size = struct.unpack(">QQ", head[4:20])
    sig_size = struct.unpack(">I", head[20:24])[0] if version == 2 else 0
    print(f"payload v{version} manifest {manifest_size} sig {sig_size} data@{payload_off}")
    manifest = rng(payload_off + 24, payload_off + 24 + manifest_size - 1)
    data_base = payload_off + 24 + manifest_size + sig_size
    block_size = 4096
    partitions = {}
    for num, val in fields(manifest):
        if num == 3:
            block_size = val
        elif num == 13:
            name = None
            ops = []
            new_size = None
            for n, v in fields(val):
                if n == 1:
                    name = v.decode()
                elif n == 7:
                    for n2, v2 in fields(v):
                        if n2 == 1:
                            new_size = v2
                elif n == 8:
                    op = {"dst": []}
                    for n2, v2 in fields(v):
                        if n2 == 1:
                            op["type"] = v2
                        elif n2 == 2:
                            op["data_offset"] = v2
                        elif n2 == 3:
                            op["data_length"] = v2
                        elif n2 == 6:
                            op["dst"].append(v2)
                    op["dst"] = parse_extents(op["dst"])
                    ops.append(op)
            partitions[name] = (new_size, ops)
    print("partitions:", {k: v[0] for k, v in partitions.items()})
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name in wanted:
        new_size, ops = partitions[name]
        img = bytearray(new_size)
        for op in ops:
            t = op["type"]
            if t == 6:  # ZERO
                chunk = b""
            else:
                raw = rng(data_base + op["data_offset"],
                          data_base + op["data_offset"] + op["data_length"] - 1)
                if t == 0:  # REPLACE
                    chunk = raw
                elif t == 1:  # REPLACE_BZ
                    chunk = bz2.decompress(raw)
                elif t == 8:  # REPLACE_XZ
                    chunk = lzma.decompress(raw)
                else:
                    raise SystemExit(f"{name}: unsupported op type {t}")
            pos = 0
            for start, num in op["dst"]:
                length = num * block_size
                img[start * block_size:start * block_size + length] = \
                    chunk[pos:pos + length].ljust(length, b"\x00")
                pos += length
        path = out / f"{name}.img"
        path.write_bytes(img)
        print(name, new_size, hashlib.sha256(img).hexdigest(), path)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
