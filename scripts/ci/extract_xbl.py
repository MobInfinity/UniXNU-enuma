#!/usr/bin/env python3
"""Extract vendor DXE modules + panel XMLs from enuma xbl.img FV.

Written for stage1 reconstruction: author's extract_enuma_xbl.py /
enuma_vendor_import.py are not in the public repos. Parses the EFI
firmware volume at the documented offset, walks FFS files/sections,
and emits Binaries/enuma/<Module>/<Module>.efi + .inf and
Binaries/enuma/RawFiles/*.xml matching EnumaInputs/*.inc.
"""
import hashlib
import pathlib
import struct
import sys
import uuid

FV_OFF = 0x888B0
FV_LEN = 0x270000

SECTION_TYPES = {0x01: "COMPRESSION", 0x02: "GUID_DEFINED", 0x10: "PE32",
                 0x11: "PIC", 0x12: "TE", 0x13: "DXE_DEPEX", 0x14: "VERSION",
                 0x15: "UI", 0x16: "COMPAT16", 0x17: "FV_IMAGE",
                 0x18: "FREEFORM_SUBTYPE_GUID", 0x19: "RAW", 0x1B: "PEI_DEPEX"}


def parse_sections(buf, start, end):
    sections = []
    off = start
    while off + 4 <= end:
        size = buf[off] | (buf[off + 1] << 8) | (buf[off + 2] << 16)
        stype = buf[off + 3]
        if size < 4 or off + size > end:
            break
        sections.append((stype, buf[off + 4:off + size]))
        off += (size + 3) & ~3
    return sections


def unwrap(data):
    """Outer FV contains a gzip GUID_DEFINED section wrapping the real FV."""
    import gzip
    fv = data[FV_OFF:FV_OFF + FV_LEN]
    assert fv[40:44] == b"_FVH", "outer FV signature mismatch"
    off = struct.unpack("<H", fv[48:50])[0]
    while off + 24 <= len(fv):
        size = fv[off + 20] | (fv[off + 21] << 8) | (fv[off + 22] << 16)
        if size < 24:
            break
        if fv[off + 18] == 0x0B:  # FV_IMAGE with GUID_DEFINED gzip section
            s = off + 24
            ssize = fv[s] | (fv[s + 1] << 8) | (fv[s + 2] << 16)
            inner = gzip.decompress(fv[s + 24:s + ssize])
            sig = inner.find(b"_FVH")
            assert sig >= 40, "inner FV signature not found"
            return inner[sig - 40:]
        off += (size + 7) & ~7
    raise SystemExit("no nested FV found")


def main(xbl_path, out_root, whitelist=None):
    data = pathlib.Path(xbl_path).read_bytes()
    fv = unwrap(data)
    assert fv[40:44] == b"_FVH", "FV signature mismatch"
    header_len = struct.unpack("<H", fv[48:50])[0]
    # block map follows header fields; first file after header_len
    off = header_len
    files = []
    while off + 24 <= len(fv):
        guid = uuid.UUID(bytes_le=fv[off:off + 16])
        ftype = fv[off + 18]
        size = fv[off + 20] | (fv[off + 21] << 8) | (fv[off + 22] << 16)
        if size < 24 or off + size > len(fv):
            break
        if ftype != 0xF0:  # skip free space
            sections = parse_sections(fv, off + 24, off + size)
            ui = None
            pe32 = None
            raw = None
            for stype, payload in sections:
                if stype == 0x15:
                    ui = payload.decode("utf-16-le", "replace").rstrip("\x00")
                elif stype in (0x10, 0x12):
                    pe32 = payload
                elif stype == 0x19:
                    raw = payload
            files.append({"guid": str(guid), "type": ftype, "size": size,
                          "ui": ui, "pe32": pe32, "raw": raw,
                          "sections": [SECTION_TYPES.get(s, hex(s)) for s, _ in sections]})
        off += (size + 7) & ~7
    print(f"FFS files: {len(files)}")
    for f in files:
        print(f"  type={f['type']:#04x} size={f['size']:7d} ui={f['ui']!r} "
              f"pe32={len(f['pe32']) if f['pe32'] else 0} raw={len(f['raw']) if f['raw'] else 0} "
              f"guid={f['guid']} sections={f['sections']}")
    if out_root:
        out = pathlib.Path(out_root)
        for f in files:
            if f["pe32"] and f["ui"] and (whitelist is None or f["ui"] in whitelist):
                name = f["ui"]
                d = out / name
                d.mkdir(parents=True, exist_ok=True)
                (d / f"{name}.efi").write_bytes(f["pe32"])
                (d / f"{name}.inf").write_text(
                    "[Defines]\n"
                    "  INF_VERSION                    = 0x00010005\n"
                    f"  BASE_NAME                      = {name}\n"
                    f"  FILE_GUID                      = {f['guid']}\n"
                    "  MODULE_TYPE                    = DXE_DRIVER\n"
                    "  VERSION_STRING                 = 1.0\n\n"
                    "[Binaries.AARCH64]\n"
                    f"  PE32|{name}.efi|*\n\n"
                    "[Depex]\n"
                    "  TRUE\n")
                print(f"wrote {name} sha256={hashlib.sha256(f['pe32']).hexdigest()}")
            elif f["raw"] and f["ui"] and True and (whitelist is None or f["ui"] in whitelist):
                d = out / "RawFiles"
                d.mkdir(parents=True, exist_ok=True)
                (d / f["ui"]).write_bytes(f["raw"])
                print(f"wrote RawFiles/{f['ui']} sha256={hashlib.sha256(f['raw']).hexdigest()}")


if __name__ == "__main__":
    wl=set(pathlib.Path(sys.argv[3]).read_text().split()) if len(sys.argv)>3 else None
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None, wl)
