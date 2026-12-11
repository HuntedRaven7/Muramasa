kind: manual
description: |
  Qt 6 base from Qt's pinned online prebuilt archives. The Qt binaries and
  Qt's own ICU 73 libraries are installed under the image prefix. No Qt
  sources are compiled.

variables:
  strip-binaries: ""
build-depends:
- core/sandbox-tools.bst
- freedesktop-sdk.bst:components/libarchive.bst

sources:
- kind: remote
  filename: qtbase.7z
  (?):
  - arch == "x86_64":
      url: 'https://download.qt.io/online/qtsdkrepository/linux_x64/desktop/qt6_%{qt6-repo-version}/qt6_%{qt6-repo-version}/qt.qt6.%{qt6-repo-version}.linux_gcc_64/%{qt6-version}-0-%{qt6-amd64-build}qtbase-Linux-RHEL_9_6-GCC-Linux-RHEL_9_6-X86_64.7z'
      ref: '%{qt6-amd64-base-sha256}'
  - arch == "aarch64":
      url: 'https://download.qt.io/online/qtsdkrepository/linux_arm64/desktop/qt6_%{qt6-repo-version}/qt6_%{qt6-repo-version}/qt.qt6.%{qt6-repo-version}.linux_gcc_arm64/%{qt6-version}-0-%{qt6-arm64-build}qtbase-Linux-Ubuntu_24_04-GCC-Linux-Ubuntu_24_04-AARCH64.7z'
      ref: '%{qt6-arm64-base-sha256}'
- kind: remote
  filename: qt-icu.7z
  (?):
  - arch == "x86_64":
      url: 'https://download.qt.io/online/qtsdkrepository/linux_x64/desktop/qt6_%{qt6-repo-version}/qt6_%{qt6-repo-version}/qt.qt6.%{qt6-repo-version}.linux_gcc_64/%{qt6-version}-0-%{qt6-amd64-build}icu-linux-Rhel8.6-x86_64.7z'
      ref: '%{qt6-amd64-icu-sha256}'
  - arch == "aarch64":
      url: 'https://download.qt.io/online/qtsdkrepository/linux_arm64/desktop/qt6_%{qt6-repo-version}/qt6_%{qt6-repo-version}/qt.qt6.%{qt6-repo-version}.linux_gcc_arm64/%{qt6-version}-0-%{qt6-arm64-build}icu-linux-Debian11.6-arm64.7z'
      ref: '%{qt6-arm64-icu-sha256}'

config:
  install-commands:
  - |
    set -eu
    mkdir qt-install
    bsdtar -xf qtbase.7z -C qt-install
    bsdtar -xf qt-icu.7z -C qt-install/lib
    test -f qt-install/lib/libQt6Core.so.6
    test -f qt-install/lib/libicuuc.so.73
    cp -a qt-install/. "%{install-root}%{prefix}/"
