kind: meson
description: |
  gamescope, the Valve games compositor. Kept alongside Umbriel rather than
  replacing it: the gaming session is launched explicitly via the desktop
  entry installed by gaming/session.bst.

variables:
  meson-local: >-
    --wrap-mode=nodownload
    -Denable_openvr_support=false
    -Denable_tests=false
    -Dbenchmark=disabled
build-depends:
- freedesktop-sdk.bst:public-stacks/buildsystem-meson.bst
- freedesktop-sdk.bst:components/meson.bst
- freedesktop-sdk.bst:components/xorg-lib-xdamage.bst
- freedesktop-sdk.bst:components/git.bst
- freedesktop-sdk.bst:components/glslang.bst
- freedesktop-sdk.bst:components/pkg-config.bst
- freedesktop-sdk.bst:components/vulkan-headers.bst
- freedesktop-sdk.bst:components/wayland-protocols.bst
- freedesktop-sdk.bst:components/xwayland.bst
- freedesktop-sdk.bst:components/libdrm.bst
- freedesktop-sdk.bst:components/vulkan-icd-loader.bst
- freedesktop-sdk.bst:extensions/mesa/mesa.bst
- freedesktop-sdk.bst:components/pixman.bst
- compositor/wlroots.bst
- freedesktop-sdk.bst:components/xorg-lib-xcb.bst
- freedesktop-sdk.bst:components/xorg-lib-x11.bst
- freedesktop-sdk.bst:components/xorg-lib-xcomposite.bst
- freedesktop-sdk.bst:components/xorg-lib-xcursor.bst
- freedesktop-sdk.bst:components/xorg-lib-xrender.bst
- freedesktop-sdk.bst:components/xorg-lib-xext.bst
- freedesktop-sdk.bst:components/xorg-lib-xfixes.bst
- freedesktop-sdk.bst:components/xorg-lib-xxf86vm.bst
- freedesktop-sdk.bst:components/xorg-lib-xtst.bst
- freedesktop-sdk.bst:components/libxkbcommon.bst
- freedesktop-sdk.bst:components/systemd-libs.bst
- freedesktop-sdk.bst:components/libdisplay-info.bst
- freedesktop-sdk.bst:components/libdecor.bst
- freedesktop-sdk.bst:components/libinput.bst
- freedesktop-sdk.bst:components/xorg-lib-xi.bst
- dakota.bst:gaming/xorg-lib-xres.bst
- dakota.bst:gaming/xorg-lib-xmu.bst
- dakota.bst:gaming/luajit.bst

sources:
- kind: git_repo
  url: github:ValveSoftware/gamescope.git
  track: master
  ref: '%{gamescope-ref}'
- kind: git_repo
  url: github:g-truc/glm.git
  ref: '%{gamescope-glm-ref}'
  directory: subprojects/glm
- kind: git_repo
  url: github:nothings/stb.git
  ref: '%{gamescope-stb-ref}'
  directory: subprojects/stb
- kind: git_repo
  url: github:Joshua-Ashton/vkroots.git
  ref: '%{gamescope-vkroots-ref}'
  directory: subprojects/vkroots
- kind: git_repo
  url: freedesktop:emersion/libliftoff.git
  ref: '%{gamescope-libliftoff-ref}'
  directory: subprojects/libliftoff
config:
  configure-commands:
  - |
    cp subprojects/packagefiles/glm/meson.build subprojects/glm/meson.build
    cp subprojects/packagefiles/stb/meson.build subprojects/stb/meson.build
    %{meson}
