kind: meson
description: |
  Umbriel Wayland compositor (noctalia-dev/umbriel). The project has no release
  or tag yet, so it is built from a reviewed main-branch commit. Its own meson
  install provides /usr/bin/umbriel, the Wayland session entry and the packaged
  default config; this element ships no compositor or shell configuration.
build-depends:
- core/sandbox-tools.bst
- freedesktop-sdk.bst:public-stacks/buildsystem-meson.bst
- freedesktop-sdk.bst:components/wayland.bst
- freedesktop-sdk.bst:components/wayland-protocols.bst
- freedesktop-sdk.bst:components/libxkbcommon.bst
- freedesktop-sdk.bst:components/libinput.bst
- freedesktop-sdk.bst:components/libei.bst
- freedesktop-sdk.bst:components/pixman.bst
- freedesktop-sdk.bst:components/tomlplusplus.bst
- compositor/nlohmann-json.bst
- compositor/wlroots.bst
- freedesktop-sdk.bst:components/cairo.bst
- freedesktop-sdk.bst:components/pango.bst
- freedesktop-sdk.bst:components/libdrm.bst
- freedesktop-sdk.bst:components/libdisplay-info.bst
- freedesktop-sdk.bst:components/lcms.bst
- freedesktop-sdk.bst:components/systemd-libs.bst
- freedesktop-sdk.bst:components/xorg-lib-xcb.bst
- freedesktop-sdk.bst:components/xcb-util-wm.bst
- freedesktop-sdk.bst:components/xwayland.bst
- freedesktop-sdk.bst:components/libglvnd.bst
- freedesktop-sdk.bst:extensions/mesa/mesa.bst
variables:
  meson-local: >-
    -Dtests=disabled
    -Dharness=disabled
    -Dtracy=disabled
sources:
- kind: git_repo
  url: github:noctalia-dev/umbriel.git
  track: main
  ref: '%{umbriel-ref}'
