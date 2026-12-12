#!/usr/bin/env python3
"""
Cross-platform Xiaomi 13 Pro (nuwa / SM8550) DTB & Hardware Memory-Map Extractor.
Works on Windows/Linux/macOS without requiring `dtc` or `unpack_bootimg` by
carving DTB blobs (magic 0xd00dfeed) directly from vendor_boot.img / boot.img / dtbo.img
and parsing the Flattened Device Tree (FDT) binary format in pure Python.
"""

import os
import re
import struct
import sys

DTB_MAGIC = b"\xd0\x0d\xfe\xed"
FDT_BEGIN_NODE = 0x00000001
FDT_END_NODE = 0x00000002
FDT_PROP = 0x00000003
FDT_NOP = 0x00000004
FDT_END = 0x00000009


def _align4(offset: int) -> int:
    return (offset + 3) & ~3


def _read_cstr(buf: bytes, offset: int) -> str:
    end = buf.find(b"\x00", offset)
    if end == -1:
        end = len(buf)
    return buf[offset:end].decode("utf-8", errors="replace")


def _format_prop_value(name: str, raw: bytes) -> str:
    if not raw:
        return ""
    # Heuristic: printable null-terminated string(s)
    if raw.endswith(b"\x00") and len(raw) > 1:
        parts = raw[:-1].split(b"\x00")
        if all(all(32 <= b < 127 for b in p) and len(p) > 0 for p in parts):
            return ", ".join(f'"{p.decode("ascii")}"' for p in parts)
    if len(raw) % 4 == 0:
        cells = struct.unpack(f">{len(raw) // 4}I", raw)
        return "<" + " ".join(f"0x{c:08x}" for c in cells) + ">"
    return "[" + " ".join(f"{b:02x}" for b in raw) + "]"


def dtb_to_dts(blob: bytes) -> str:
    """Parse a single FDT/DTB binary blob into human-readable DTS text."""
    if len(blob) < 40 or blob[:4] != DTB_MAGIC:
        raise ValueError("Invalid DTB header")
    (
        _magic,
        totalsize,
        off_dt_struct,
        off_dt_strings,
        _off_mem_rsvmap,
        _version,
        _last_comp_version,
        _boot_cpuid_phys,
        size_dt_strings,
        size_dt_struct,
    ) = struct.unpack(">10I", blob[:40])

    if totalsize > len(blob) or off_dt_struct + size_dt_struct > totalsize:
        raise ValueError("Truncated DTB blob")

    strings = blob[off_dt_strings : off_dt_strings + size_dt_strings]
    struct_buf = blob[off_dt_struct : off_dt_struct + size_dt_struct]

    lines = ["/dts-v1/;", ""]
    pos = 0
    depth = 0

    while pos + 4 <= len(struct_buf):
        token = struct.unpack(">I", struct_buf[pos : pos + 4])[0]
        pos += 4
        if token == FDT_BEGIN_NODE:
            name = _read_cstr(struct_buf, pos)
            pos = _align4(pos + len(name.encode("utf-8", errors="replace")) + 1)
            indent = "\t" * depth
            node_label = "/" if name == "" and depth == 0 else name
            lines.append(f"{indent}{node_label} {{")
            depth += 1
        elif token == FDT_END_NODE:
            depth = max(0, depth - 1)
            indent = "\t" * depth
            lines.append(f"{indent}}};")
        elif token == FDT_PROP:
            if pos + 8 > len(struct_buf):
                break
            prop_len, nameoff = struct.unpack(">II", struct_buf[pos : pos + 8])
            pos += 8
            prop_val = struct_buf[pos : pos + prop_len]
            pos = _align4(pos + prop_len)
            prop_name = _read_cstr(strings, nameoff)
            indent = "\t" * depth
            if prop_len == 0:
                lines.append(f"{indent}{prop_name};")
            else:
                formatted = _format_prop_value(prop_name, prop_val)
                lines.append(f"{indent}{prop_name} = {formatted};")
        elif token == FDT_NOP:
            continue
        elif token == FDT_END:
            break
        else:
            break

    return "\n".join(lines) + "\n"


def extract_blocks(dts_text: str, pattern: str) -> list[str]:
    matches = []
    for m in re.finditer(pattern, dts_text):
        start = m.start()
        brace_open = dts_text.find("{", start)
        if brace_open == -1:
            continue
        depth = 0
        for i in range(brace_open, len(dts_text)):
            if dts_text[i] == "{":
                depth += 1
            elif dts_text[i] == "}":
                depth -= 1
                if depth == 0:
                    matches.append(dts_text[start : i + 1])
                    break
    return matches


def main() -> int:
    img_dir = sys.argv[1] if len(sys.argv) > 1 else "./stock_images"
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "./dtb/extracted_nuwa"
    raw_dir = os.path.join(out_dir, "raw")
    dts_dir = os.path.join(out_dir, "dts")
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(dts_dir, exist_ok=True)

    scan_targets = []
    for root, _, files in os.walk(img_dir):
        for f in sorted(files):
            if f.endswith((".img", ".dtb", ".bin")) or f == "dtb":
                scan_targets.append(os.path.join(root, f))

    if not scan_targets:
        print(f"[!] No image files found in {img_dir}", file=sys.stderr)
        return 1

    found_dts = []
    seen_hashes = set()
    idx = 0

    for target in scan_targets:
        print(f"[*] Scanning {target} ...")
        with open(target, "rb") as fp:
            data = fp.read()
        offset = 0
        while True:
            pos = data.find(DTB_MAGIC, offset)
            if pos == -1 or pos + 40 > len(data):
                break
            totalsize = struct.unpack(">I", data[pos + 4 : pos + 8])[0]
            if 64 < totalsize <= len(data) - pos:
                blob = data[pos : pos + totalsize]
                try:
                    dts_text = dtb_to_dts(blob)
                    sig = hash(blob)
                    if sig not in seen_hashes:
                        seen_hashes.add(sig)
                        dtb_file = os.path.join(raw_dir, f"nuwa_blob_{idx}.dtb")
                        dts_file = os.path.join(dts_dir, f"nuwa_blob_{idx}.dts")
                        with open(dtb_file, "wb") as out_b:
                            out_b.write(blob)
                        with open(dts_file, "w", encoding="utf-8") as out_s:
                            out_s.write(dts_text)
                        found_dts.append((dts_file, dts_text))
                        idx += 1
                except Exception:
                    pass
            offset = pos + 4

    print(f"[+] Extracted and decompiled {len(found_dts)} unique DTB blobs into {dts_dir}")

    # Score DTS blobs to identify primary base SoC DTB (has GICv3, timer, reserved-memory)
    scored = []
    for path, text in found_dts:
        score = 0
        low = text.lower()
        if "arm,gic-v3" in low:
            score += 20
        if "arm,armv8-timer" in low:
            score += 10
        if "reserved-memory" in low:
            score += 10
        if "kalama" in low or "sm8550" in low:
            score += 8
        if "nuwa" in low:
            score += 5
        if "interrupt-controller@" in low:
            score += 5
        if "memory@" in low or "\tmemory {" in low:
            score += 5
        if "serial@" in low:
            score += 3
        scored.append((score, len(text), path, text))

    scored.sort(reverse=True)
    report_lines = [
        "# Xiaomi 13 Pro (nuwa / SM8550) Extracted Hardware Memory Map\n\n",
        f"Extracted `{len(found_dts)}` unique DTB blobs from `{img_dir}`.\n\n",
    ]

    if scored:
        _, _, primary_path, primary_text = scored[0]
        report_lines.append(f"**Primary Matched DTS:** `{os.path.basename(primary_path)}`\n\n")

        # Also list all matching nuwa/kalama blobs for reference
        nuwa_matches = [os.path.basename(p) for sc, _, p, _ in scored if sc >= 5]
        if nuwa_matches:
            report_lines.append("**Matched Blobs:** " + ", ".join(f"`{m}`" for m in nuwa_matches[:15]) + "\n\n")

        # Combine primary + any nuwa-specific overlays for block extraction
        combined_text = primary_text
        for sc, _, _, txt in scored[1:]:
            if "nuwa" in txt.lower():
                combined_text += "\n" + txt

        sections = [
            ("Physical RAM (`memory`)", r"\bmemory(?:@[0-9a-fA-F]+)?\s*\{"),
            ("Reserved Memory & Framebuffer (`reserved-memory`)", r"\breserved-memory\s*\{"),
            ("Interrupt Controller (`GICv3`)", r"\binterrupt-controller@[0-9a-fA-F]+\s*\{"),
            ("ARM Architected Timer (`timer`)", r"\btimer\s*\{[^}]*arm,armv8-timer"),
            ("Qualcomm GENI Serial / UART", r"\b(?:serial|qcom,qup_uart)@[0-9a-fA-F]+\s*\{"),
            ("UFS Storage Controller", r"\bufshc@[0-9a-fA-F]+\s*\{"),
            ("Display / Framebuffer (`framebuffer` / `qcom,mdss`)", r"\b(framebuffer|qcom,mdss_mdp|mdss_mdp)@[0-9a-fA-F]+\s*\{"),
            ("SPMI PMIC Arbiter (`spmi`)", r"\bspmi@[0-9a-fA-F]+\s*\{"),
            ("TLMM Pin Controller (`pinctrl`)", r"\bpinctrl@[0-9a-fA-F]+\s*\{"),
        ]

        for title, regex in sections:
            report_lines.append(f"## {title}\n```dts\n")
            blocks = extract_blocks(combined_text, regex)
            if blocks:
                for b in blocks[:8]:
                    report_lines.append(b.strip() + "\n\n")
            else:
                report_lines.append("// Not found in primary DTS; inspect other dtbo blobs.\n")
            report_lines.append("```\n\n")
    else:
        report_lines.append("No valid DTB blobs found.\n")

    report_path = os.path.join(out_dir, "NUWA_HW_MAP.md")
    with open(report_path, "w", encoding="utf-8") as out:
        out.writelines(report_lines)

    print(f"[+] Hardware memory map saved to: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
