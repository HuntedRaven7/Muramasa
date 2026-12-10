kind: manual
description: |
  Tailscale CLI and daemon from pinned prebuilt upstream release tarballs.
  The tarball SHA-256 is pinned in include/versions.yml; the bundled unit is
  patched to the image's /usr/bin layout and enabled by a systemd preset.

variables:
  strip-binaries: ""
sources:
- kind: tar
  (?):
  - arch == "x86_64":
      url: tailscale_pkgs:tailscale_%{tailscale-amd64-version}_amd64.tgz
      ref: '%{tailscale-amd64-sha256}'
  - arch == "aarch64":
      url: tailscale_pkgs:tailscale_%{tailscale-arm64-version}_arm64.tgz
      ref: '%{tailscale-arm64-sha256}'

build-depends:
- core/sandbox-tools.bst
- freedesktop-sdk.bst:public-stacks/runtime-minimal.bst
- freedesktop-sdk.bst:components/sed.bst

config:
  install-commands:
  - |
    install -Dm755 -t "%{install-root}%{bindir}" tailscale tailscaled
  - |
    sed -e 's|/usr/sbin/tailscaled|%{bindir}/tailscaled|' \
        -e '/EnvironmentFile=/d' \
        systemd/tailscaled.service > tailscaled.service.patched
    sed -i '/^\[Service\]/a Environment=FLAGS=' tailscaled.service.patched
    sed -i '/^\[Service\]/a Environment=PORT=41641' tailscaled.service.patched
    install -Dm644 -t "%{install-root}%{indep-libdir}/systemd/system" tailscaled.service.patched
    mv "%{install-root}%{indep-libdir}/systemd/system/tailscaled.service.patched" \
       "%{install-root}%{indep-libdir}/systemd/system/tailscaled.service"
  - |
    install -d "%{install-root}%{indep-libdir}/systemd/system-preset"
    cat > "%{install-root}%{indep-libdir}/systemd/system-preset/80-tailscale.preset" <<'PRESET'
    enable tailscaled.service
    PRESET
