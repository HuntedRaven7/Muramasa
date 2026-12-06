---
name: muramasa-troubleshooting
description: Diagnose build failures, cache misses, boot problems, and compositor startup issues in Muramasa.
---

# Troubleshooting

## Build fails immediately
- Run `just check-pins`. Placeholder pins are the most common cause.
- Confirm the FSDK junction `ref` matches `fsdk-ref` in `include/versions.yml`.
- Check that every `path:` under a `kind: local` source exists in the repo.
- A `Missing required kernel option` error means `make olddefconfig` dropped
  the option. `CONFIG_SCHED_CLASS_EXT` also needs `CONFIG_BPF_JIT` and
  `CONFIG_DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT` so BTF can be enabled.
- `FATAL: no kernel build tree found under /usr/lib/modules` means the kernel
  element's `build` symlink is dangling; it must be replaced after
  `modules_install`, not left pointing at the build sandbox.
- NVIDIA's `make` failing in `__sub-make` with BTF errors means the driver's
  build sandbox is missing `pahole`, which `pahole.sh` calls because the OGC
  kernel enables `DEBUG_INFO_BTF`.
- `XML::Parser perl module is required for intltool` means `intltool.bst` is
  missing its `perl-xml-parser.bst` build dependency; `make: not found` means
  it also needs `bootstrap/make.bst` explicitly.

## Cache miss on every run
- Verify `BST_CACHE_REF=ghcr.io/huntedraven7/muramasa-cache`.
- `BST_CACHE_KEY` must be unset on a failed build so partial caches are not
  published. This is handled by the build workflow.

## Image boots to a text console
- Umbriel starts from the tty1 autologin configured in `files/session/`.
- Check `/usr/share/muramasa/kernel-version` and that
  `/boot/EFI/Linux/muramasa.efi` exists.
- Confirm the kernel has `CONFIG_SCHED_CLASS_EXT` and `CONFIG_NTSYNC`; the OGC
  element fails the build when either is dropped.

## Compositor starts but the shell is missing
- That is expected. Quickshell configuration is intentionally supplied by the
  image owner after installation. Do not add it to the repository.
