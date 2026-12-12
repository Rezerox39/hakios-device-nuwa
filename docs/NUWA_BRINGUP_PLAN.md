# Xiaomi 13 Pro (`nuwa` / SM8550) — Milestone 1 Bring-Up Plan

**Goal:** Boot the hakiOS XNU kernel via `xnu-opencore` (OpenDuet UEFI shim) to a RAMDisk shell (`/bin/sh`) with early UART/framebuffer console logging on the Xiaomi 13 Pro (`nuwa`, Snapdragon 8 Gen 2 / `SM8550-AB` / `kalama`), without touching UFS storage (`fastboot boot` from RAM only).

---

## 1. Upstream Architecture Summary

### Boot Chain (`xnu-opencore` / `boot/opencore/`)
```text
fastboot boot
  └─▶ Qualcomm ABL (Android Bootloader)
        └─▶ OpenDuet (freestanding AArch64 UEFI shim, Platform/OpenDuet/)
              └─▶ arch/arm64/boot/loader.efi (hakiOS EFI loader)
                    └─▶ XNU Kernel (mach.development.bcm2837) + RAMDisk (root.img)
```
- **No per-phone Mu-Silicium EDK2 port is required** when using `xnu-opencore` / OpenDuet: `xnu-opencore` dumps or reads device metadata, packages `OpenDuet.bin` + `loader.efi` + `kernel` + `root.img` + `device-tree.dtb` into a compressed Android `boot.img`, and boots from RAM.
- **SoC Awareness:** `boot/opencore/Library/OcSocLib.py` already maps `'kalama': 'sm8550'` (`MSM_IDS[519] = 'sm8550'`), and `device/qcom/sm8xxx.json` defines the baseline Snapdragon 8-series profile (`cpus=8`, `bootcpu=7`, `thermal=0`, `console_screen=1`).

### Kernel & Build System (`hakios-xnu-kernel`, `common` branch)
- **Kernel base:** Apple XNU (`xnu-12377.121.6`, Darwin 26/27) with Kconfig (`Kconfig`, `drivers/board/Kconfig`), LLVM toolchain (`clang`, `ld.lld`, `llvm-objcopy`), and Python 3.12+ tooling (`tools/boards.py`, `tools/defconfig.py`, `tools/opencore.sh`).
- **Common Snapdragon Drivers (`drivers/board/`):** Drivers are data-driven via `board.dts` and `soc.dtsi` rather than hardcoded per chip (`Documentation/chipsets.md`).
- **Bring-up Defconfig Fragment:** `KCONFIG_FRAGMENTS=bringup kernel/build.sh` builds only the common Snapdragon drivers for initial chip bring-up.
- **Graphics (`graphics/arcturus/`):** Targets Adreno A6xx/A7xx PM4/GMEM, but Milestone 1 explicitly disables GPU acceleration (`gpu=0`) and relies on the UEFI/simple framebuffer (`console_screen=1`, `MiniIOMobileFramebuffer`).

---

## 2. Exact Files to Create & Modify

### A. `hakios-xnu-kernel` (`bringup/nuwa-sm8550` branch)

1. **Declarative Device Manifest (`device/xiaomi/nuwa/`):**
   Generate the starter manifest using:
   ```sh
   tools/opencore.sh init-device nuwa --soc sm8550 --vendor xiaomi --title "Xiaomi 13 Pro"
   ```
   Creates/configures:
   - `device/xiaomi/nuwa/product.json` — Set `soc: "sm8550"`, `soc_family: "sm8xxx"`, `display: { width: 1440, height: 3200 }` (or panel native), `framebuffer` (from DTB), `boot.header_version: 4`, `boot.page: 4096`, `bootargs` with `gpu=0`, `cpus=1` (initial bring-up) -> `cpus=8` (SMP).
   - `device/xiaomi/nuwa/board.mk` & `device/xiaomi/nuwa/hakios_nuwa.mk` — Product makefile includes (`device/common/HakiOSConfig.mk`).

2. **Device Tree Package (`arch/arm64/boot/dts/nuwa/`):**
   After extracting the live FDT from `nuwa` (`adb shell su -c 'cat /sys/firmware/fdt' > fdt.dtb` or `scripts/extract_nuwa_hw.sh`):
   ```sh
   tools/boards.py new nuwa --soc sm8550 --dts phone.dts --description "Xiaomi 13 Pro"
   tools/boards.py check
   tools/boards.py doctor nuwa
   ```
   Generates and populates:
   - `arch/arm64/boot/dts/nuwa/soc.dtsi`:
     - `platform { io-base; io-size; }` — SoC peripheral I/O window derived from `NUWA_HW_MAP.md` (covering GENI UART, GICv3, TLMM, GCC).
     - `interrupt-controller` — GICv3 Distributor (`GICD`) and Redistributor (`GICR`) base addresses + architected timer PPIs.
     - `psci` & `core-shift` — CPU MPIDR topology (1x X3 + 2x A715 + 2x A710 + 3x A510) for SMP bring-up after single-core (`cpus=1`) succeeds.
     - `spmi { }` — SM8550 uses **PMIC Arbiter v7** (two SPMI buses behind one arbiter, `qcom,bus-id`). Per `Documentation/chipsets.md`, v7 support in `drivers/board/spmi.h` has not yet been hardware-verified on a phone; keep write-capable SPMI drivers disabled in Milestone 1 and test `buttons=1` (read-only) only after shell boot.
     - `clocks { }` — Use `backlight { type = "soft"; }` initially so `dispcc` offsets are not required for Milestone 1.
   - `arch/arm64/boot/dts/nuwa/board.dts`:
     - `uefi` / `loader { fb-base = <...>; }` — Physical framebuffer address from `NUWA_HW_MAP.md` / `loader.efi` log (`display W x H at ADDRESS`).
     - `features = <>;` — Empty for Milestone 1 (`bringup` / `phone_first`).

3. **Loader & Payload Memory Layout (`arch/arm64/boot/src/conventions.h`):**
   - Verify that `PAYLOAD_BASE` (default `0xF0000000`, 64 MB) does not collide with any `reserved-memory` carveouts (TZ, hypervisor, ADSP, framebuffer) in `NUWA_HW_MAP.md`. If it overlaps on SM8550, override via `LOADER_CFLAGS="-DPAYLOAD_BASE=... -DPAYLOAD_MAX_SIZE=..."`.

4. **Board/SoC Driver Verification (`drivers/board/`):**
   - **GENI UART / Early Console:** Verify `drivers/board/` UART/console output against `nuwa`'s debug GENI serial-engine base address from `NUWA_HW_MAP.md`.
   - **TLMM (`drivers/board/tlmm.h`):** Check `nuwa` DTB `pinctrl` node—if SM8550 uses a single `reg` block vs. tiled `reg-names`, note it for Milestone 2 (not required for Milestone 1 RAMDisk shell).

### B. `xnu-opencore` (`bringup/nuwa-sm8550` branch)

1. **Device Config (`opencore/config.plist`):**
   - Use `Docs/Sample.plist` schema (`Booter.Fastboot`, `Booter.Loader`, `DeviceTree`, `Kernel`, `NVRAM`, `PlatformInfo`, `UEFI`).
   - Validate with `Utilities/ocvalidate` before building `EFI/`.
   - Set `NVRAM` `boot-args` for Milestone 1:
     `-v cpus=1 console_screen=1 console_scale=2 serial=3 -s launchd_unsecure_cache=1 thermal=0 gpu=0`
2. **SoC / OpenDuet Verification (`Library/OcSocLib.py`, `Platform/OpenDuet/`):**
   - Verify `OcSocLib.py` `sm8550` (`kalama`) detection against `nuwa`'s stock `boot.img` / `fdt.dtb` (`soc-id` 519).
   - Verify `UEFI.PayloadBase` and `Booter.Loader.FramebufferBase` match `nuwa`'s physical RAM map.

---

## 3. Milestone 1 Step-by-Step Execution & Verification

1. **Extract Hardware Map (on host with stock `vendor_boot.img` / `dtbo.img` or rooted `adb`):**
   ```sh
   ./scripts/extract_nuwa_hw.sh ./stock_images
   # Inspect dtb/extracted_nuwa/NUWA_HW_MAP.md
   ```
2. **Validate Kernel & Board Package (host, no phone needed):**
   ```sh
   tools/boards.py check
   tools/boards.py doctor nuwa
   KCONFIG_FRAGMENTS=bringup kernel/build.sh
   make qemu   # Verify kernel + loader boots to RAMDisk shell in QEMU
   ```
3. **Build & Boot `nuwa` from RAM:**
   ```sh
   tools/opencore.sh build boot/opencore/out/nuwa/dump --add-board
   fastboot boot out/target/product/nuwa/boot.img
   ```
4. **Milestone 1 Pass Criteria:**
   - OpenDuet launches `arch/arm64/boot/loader.efi` and prints `display W x H at ADDRESS`.
   - Early XNU boot log appears on GENI UART (`serial=3`) and/or screen (`console_screen=1`).
   - Kernel matches `nuwa` board entry, initializes GICv3 + architected timer on `cpus=1`, mounts `root.img` RAMDisk, and drops to `/bin/sh`.
