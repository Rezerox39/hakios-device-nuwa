# hakiOS Device Support — Xiaomi 13 Pro (`nuwa`)

Port of **hakiOS** (XNU Kernel + OpenCore ARM64) for the **Xiaomi 13 Pro (`nuwa`)** powered by the Qualcomm Snapdragon 8 Gen 2 (`SM8550-AB` / `kalama`).

## Device Specifications
- **Codename:** `nuwa`
- **SoC:** Qualcomm Snapdragon 8 Gen 2 (`SM8550-AB` / `kalama`)
- **CPU Topology:** 1x Cortex-X3 + 2x Cortex-A715 + 2x Cortex-A710 + 3x Cortex-A510 (8 cores, ARMv9-A)
- **GPU:** Adreno 740 (Target driver: `graphics/arcturus` on `common` branch; Milestone 1 uses `gpu=0` software rendering)
- **Display:** 6.73" Samsung E6 LTPO AMOLED (3200×1440)
- **Storage / RAM:** UFS 4.0 / LPDDR5X (8GB / 12GB)

## Hardware Bring-Up Status

| Subsystem | Status | Notes |
| :--- | :--- | :--- |
| **Bootloader / OpenCore Chainload** | 🟢 Working | `xnu-opencore` + OpenDuet (`HeaderVersion=4`, `fastboot boot` from RAM) -> `loader.efi` (`platform nuwa`) |
| **Early Serial Console (GENI UART)** | 🟡 In Progress | Screen console (`console_screen=1`) verified; GENI UART (`0x00a9c000`) untested with physical serial cable |
| **GICv3 Interrupts & Arch Timer** | 🟢 Working | GICD `0x17100000`, GICR `0x17180000`, virtual timer PPI 27 (`19.2 MHz`) verified on `cpus=1` |
| **Simple Framebuffer (Boot Console)** | 🟢 Working | `MiniIOMobileFramebuffer` (`1440×3200`, `0xB8000000`, `gpu=0`) verified on hardware |
| **RAMDisk RootFS (`/bin/sh`)** | 🟢 Working | **Milestone 1 Complete:** `apfs` RAMDisk (`rd=md0`) + `launchd` (PID 1) -> interactive `# ` shell |
| **SPMI PMIC Arbiter v7** | 🔴 Not Started | Upstream `drivers/board/spmi.h` v7 (test `buttons=1` read-only first) |
| **Graphics (`arcturus` / Adreno 740)** | 🔴 Not Started | Upstream `graphics/arcturus` (`common` branch) integration |
| **UFS 4.0 Storage** | 🔴 Not Started | `ufshc@1d84000` detected by OpenDuet; `phone_ufs_check` (`ufs_native=1`) next |
| **Touchscreen / USB-C** | 🔴 Not Started | `fts@0` (`st,spi`, IRQ GPIO 25, RST GPIO 24, `st_fts_m2.ftb`) identified in `nuwa` DTBO |

## Repository Structure
- `docs/` — Architecture, Milestone 1 bring-up plan (`NUWA_BRINGUP_PLAN.md`), and hardware memory maps
- `dtb/` — Extracted and annotated Device Tree sources for `nuwa` (`SM8550`)
- `opencore/` — OpenCore ARM64 `config.plist` (`xnu-opencore` schema) for `nuwa`
- `patches/` — Modular XNU kernel / OpenCore patches for `SM8550` platform bring-up
- `scripts/` — Hardware extraction (`extract_nuwa_hw.sh`) and image packaging helpers
- `.github/workflows/` — CI validation for scripts, plist configs, and repository structure

## Related Repositories
- **Kernel Fork:** https://github.com/Rezerox39/hakios-xnu-kernel (branch: `bringup/nuwa-sm8550`)
- **OpenCore Fork:** https://github.com/Rezerox39/xnu-opencore (branch: `bringup/nuwa-sm8550`)
- **Upstream hakiOS Kernel:** https://github.com/oosexgang/hakios-xnu-kernel (default branch: `common`)
- **Upstream OpenCore:** https://github.com/oosexgang/xnu-opencore

## Build & Flash Instructions (Milestone 1)
1. Extract the live/stock DTB from your `nuwa` device (or `vendor_boot.img` + `dtbo.img`):
   ```bash
   ./scripts/extract_nuwa_hw.sh ./stock_images
   ```
   Verify all memory carveouts, GICv3, GENI UART, and framebuffer addresses in `dtb/extracted_nuwa/NUWA_HW_MAP.md` and update `opencore/config.plist` and the kernel `arch/arm64/boot/dts/nuwa/` package.
2. Build the `bringup` XNU kernel from `Rezerox39/hakios-xnu-kernel` (`bringup/nuwa-sm8550` branch):
   ```bash
   KCONFIG_FRAGMENTS=bringup kernel/build.sh
   ```
3. Build the EFI bundle and bootable `boot.img` using `xnu-opencore` / `tools/opencore.sh` (`PayloadBase` / `FramebufferBase` verified against `NUWA_HW_MAP.md`).
4. Boot temporarily from RAM without overwriting stock Android partitions:
   ```bash
   fastboot boot hakios-nuwa-boot.img
   ```
