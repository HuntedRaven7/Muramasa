kind: manual
description: Qt 6 declarative/QML runtime from Qt's pinned online prebuilt archive.

variables:
  strip-binaries: ""
build-depends:
- core/sandbox-tools.bst
- freedesktop-sdk.bst:components/libarchive.bst
- compositor/qt6-base.bst

sources:
- kind: remote
  filename: qtdeclarative.7z
  (?):
  - arch == "x86_64":
      url: 'https://download.qt.io/online/qtsdkrepository/linux_x64/desktop/qt6_%{qt6-repo-version}/qt6_%{qt6-repo-version}/qt.qt6.%{qt6-repo-version}.linux_gcc_64/%{qt6-version}-0-%{qt6-amd64-build}qtdeclarative-Linux-RHEL_9_6-GCC-Linux-RHEL_9_6-X86_64.7z'
      ref: '%{qt6-amd64-declarative-sha256}'
  - arch == "aarch64":
      url: 'https://download.qt.io/online/qtsdkrepository/linux_arm64/desktop/qt6_%{qt6-repo-version}/qt6_%{qt6-repo-version}/qt.qt6.%{qt6-repo-version}.linux_gcc_arm64/%{qt6-version}-0-%{qt6-arm64-build}qtdeclarative-Linux-Ubuntu_24_04-GCC-Linux-Ubuntu_24_04-AARCH64.7z'
      ref: '%{qt6-arm64-declarative-sha256}'

config:
  install-commands:
  - |
    set -eu
    mkdir qt-install
    bsdtar -xf qtdeclarative.7z -C qt-install
    test -f qt-install/lib/libQt6Qml.so.6
    cp -a qt-install/. "%{install-root}%{prefix}/"
