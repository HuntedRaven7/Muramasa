kind: meson
description: |
  wlroots 0.20, required by Umbriel. FSDK 26.08 does not carry wlroots, so it is
  built from the upstream pinned tag. Umbriel checks WLR_HAS_SESSION,
  WLR_HAS_LIBINPUT_BACKEND and WLR_HAS_XWAYLAND at configure time, and umbrielfx
  needs EGL headers; wlroots enables those features only with the dependencies
  below present in its own build sandbox.

build-depends:
- core/sandbox-tools.bst
- freedesktop-sdk.bst:public-stacks/buildsystem-meson.bst
- freedesktop-sdk.bst:components/meson.bst
- freedesktop-sdk.bst:components/wayland.bst
- freedesktop-sdk.bst:components/wayland-protocols.bst
- freedesktop-sdk.bst:components/libdrm.bst
- freedesktop-sdk.bst:components/libinput.bst
- freedesktop-sdk.bst:components/libxkbcommon.bst
- freedesktop-sdk.bst:components/pixman.bst
- freedesktop-sdk.bst:components/libdisplay-info.bst
- freedesktop-sdk.bst:components/libseat.bst
- freedesktop-sdk.bst:components/systemd-libs.bst
- freedesktop-sdk.bst:components/xwayland.bst
- freedesktop-sdk.bst:components/xorg-lib-xcb.bst
- freedesktop-sdk.bst:components/xcb-util-wm.bst
- freedesktop-sdk.bst:components/libglvnd.bst
- freedesktop-sdk.bst:extensions/mesa/mesa.bst

sources:
- kind: git_repo
  url: freedesktop:wlroots/wlroots.git
  track: '0.20.*'
  ref: '%{wlroots-ref}'
