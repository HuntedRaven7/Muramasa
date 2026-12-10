kind: manual
description: |
  Kitty 0.51.1 terminal from upstream's pinned self-contained release bundle.
  The bundle carries its own Python and libraries under /opt/kitty.
  Only its launchers and desktop integration are linked into the /usr layout.

variables:
  strip-binaries: ""
sources:
- kind: remote
  filename: kitty.txz
  (?):
  - arch == "x86_64":
      url: 'github_releases:kovidgoyal/kitty/releases/download/v%{kitty-version}/kitty-%{kitty-version}-x86_64.txz'
      ref: '%{kitty-amd64-sha256}'
  - arch == "aarch64":
      url: 'github_releases:kovidgoyal/kitty/releases/download/v%{kitty-version}/kitty-%{kitty-version}-arm64.txz'
      ref: '%{kitty-arm64-sha256}'

build-depends:
- core/sandbox-tools.bst
- freedesktop-sdk.bst:bootstrap/xz.bst

config:
  install-commands:
  - |
    set -eu
    rm -rf "%{install-root}/opt/kitty"
    mkdir -p "%{install-root}/opt/kitty" "%{install-root}%{bindir}" \
             "%{install-root}%{datadir}"
    tar -xf kitty.txz -C "%{install-root}/opt/kitty" \
        --strip-components=1 --exclude='share/doc'
    for tool in kitty kitten slangc; do
      ln -sf "/opt/kitty/bin/$tool" "%{install-root}%{bindir}/$tool"
    done
    cp -a "%{install-root}/opt/kitty/share/." "%{install-root}%{datadir}/"
