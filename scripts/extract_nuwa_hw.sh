#!/usr/bin/env bash
set -euo pipefail

# Usage: ./scripts/extract_nuwa_hw.sh <path_to_images_dir>
# Expected files in <path_to_images_dir>: vendor_boot.img (or boot.img) and dtbo.img

IMG_DIR="${1:-./stock_images}"
OUT_DIR="./dtb/extracted_nuwa"
mkdir -p "$OUT_DIR/raw" "$OUT_DIR/dts"

echo "[*] Checking dependencies..."
for cmd in dtc python3; do
    if ! command -v "$cmd" &>/dev/null; then
        echo "[!] Missing required tool: $cmd (install device-tree-compiler and python3)"
        exit 1
    fi
done

echo "[*] Extracting DTBs from images in $IMG_DIR..."
if [[ -f "$IMG_DIR/vendor_boot.img" ]]; then
    if command -v unpack_bootimg &>/dev/null; then
        unpack_bootimg --boot_img "$IMG_DIR/vendor_boot.img" --out "$OUT_DIR/raw/vendor_boot"
    elif command -v magiskboot &>/dev/null; then
        (cd "$OUT_DIR/raw" && magiskboot unpack "$IMG_DIR/vendor_boot.img")
    else
        echo "[!] Install Android unpack_bootimg or magiskboot to unpack vendor_boot.img"
        exit 1
    fi
elif [[ -f "$IMG_DIR/boot.img" ]]; then
    if command -v unpack_bootimg &>/dev/null; then
        unpack_bootimg --boot_img "$IMG_DIR/boot.img" --out "$OUT_DIR/raw/boot"
    elif command -v magiskboot &>/dev/null; then
        (cd "$OUT_DIR/raw" && magiskboot unpack "$IMG_DIR/boot.img")
    else
        echo "[!] Install Android unpack_bootimg or magiskboot to unpack boot.img"
        exit 1
    fi
fi

# Carve concatenated DTB blobs (magic: 0xd00dfeed) from unpacked vendor_boot / boot / dtbo
python3 - "$IMG_DIR" "$OUT_DIR" << 'EOF'
import os, sys, struct, subprocess, re

img_dir = sys.argv[1]
out_dir = sys.argv[2]
raw_dir = os.path.join(out_dir, "raw")
dts_dir = os.path.join(out_dir, "dts")

DTB_MAGIC = b"\xd0\x0d\xfe\xed"
found_dtbs = []

# Scan raw directory, boot.img, vendor_boot.img, and dtbo.img for DTB headers
scan_targets = []
for root, _, files in os.walk(raw_dir):
    for f in files:
        if not f.endswith(".dtb"):
            scan_targets.append(os.path.join(root, f))

for img_name in ("dtbo.img", "dtb.img", "vendor_boot.img", "boot.img"):
    p = os.path.join(img_dir, img_name)
    if os.path.exists(p):
        scan_targets.append(p)

idx = 0
for target in scan_targets:
    with open(target, "rb") as fp:
        data = fp.read()
    offset = 0
    while True:
        pos = data.find(DTB_MAGIC, offset)
        if pos == -1 or pos + 8 > len(data):
            break
        totalsize = struct.unpack(">I", data[pos+4:pos+8])[0]
        if 64 < totalsize <= len(data) - pos:
            dtb_blob = data[pos:pos+totalsize]
            dtb_file = os.path.join(raw_dir, f"nuwa_blob_{idx}.dtb")
            dts_file = os.path.join(dts_dir, f"nuwa_blob_{idx}.dts")
            with open(dtb_file, "wb") as out_fp:
                out_fp.write(dtb_blob)
            res = subprocess.run(["dtc", "-I", "dtb", "-O", "dts", "-o", dts_file, dtb_file],
                                 capture_output=True, text=True)
            if res.returncode == 0:
                found_dtbs.append(dts_file)
                idx += 1
        offset = pos + 4

print(f"[+] Decompiled {len(found_dtbs)} valid DTB blobs into {dts_dir}")

report_lines = [
    "# Xiaomi 13 Pro (nuwa / SM8550) Extracted Hardware Memory Map\n",
    "Generated automatically from stock device trees.\n\n"
]

def extract_blocks(dts_text, pattern):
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
                    matches.append(dts_text[start:i+1])
                    break
    return matches

nuwa_dts = None
for dts_path in found_dtbs:
    with open(dts_path, "r", errors="ignore") as f:
        content = f.read()
    if "nuwa" in content.lower() or "kalama" in content.lower() or "sm8550" in content.lower():
        nuwa_dts = (dts_path, content)
        break

if not nuwa_dts and found_dtbs:
    with open(found_dtbs[0], "r", errors="ignore") as f:
        nuwa_dts = (found_dtbs[0], f.read())

if nuwa_dts:
    path, text = nuwa_dts
    report_lines.append(f"**Primary Matched DTS:** `{os.path.basename(path)}`\n\n")

    sections = [
        ("Physical RAM (`memory`)", r"\bmemory(?:@[0-9a-fA-F]+)?\s*\{"),
        ("Reserved Memory & Framebuffer (`reserved-memory`)", r"\breserved-memory\s*\{"),
        ("Interrupt Controller (`GICv3`)", r"\binterrupt-controller@[0-9a-fA-F]+\s*\{"),
        ("ARM Architected Timer (`timer`)", r"\btimer\s*\{[^}]*arm,armv8-timer"),
        ("Qualcomm GENI Serial / UART", r"\bserial@[0-9a-fA-F]+\s*\{"),
        ("UFS Storage Controller", r"\bufshc@[0-9a-fA-F]+\s*\{"),
        ("Display / Framebuffer (`framebuffer` / `qcom,mdss`)", r"\b(framebuffer|qcom,mdss_mdp)@[0-9a-fA-F]+\s*\{")
    ]

    for title, regex in sections:
        report_lines.append(f"## {title}\n```dts\n")
        blocks = extract_blocks(text, regex)
        if blocks:
            for b in blocks[:8]:
                report_lines.append(b.strip() + "\n\n")
        else:
            report_lines.append("// Not found in primary DTS; inspect dtbo blobs.\n")
        report_lines.append("```\n\n")
else:
    report_lines.append("No DTB blobs could be parsed. Verify vendor_boot.img, boot.img, or dtbo.img paths.\n")

report_path = os.path.join(out_dir, "NUWA_HW_MAP.md")
with open(report_path, "w") as out:
    out.writelines(report_lines)

print(f"[+] Hardware memory map saved to: {report_path}")
EOF
