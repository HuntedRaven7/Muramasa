kind: autotools
description: X Res extension client library used by gamescope.

sources:
- kind: git_repo
  url: freedesktop:xorg/lib/libxres.git
  ref: '%{gamescope-xres-ref}'

build-depends:
- freedesktop-sdk.bst:public-stacks/buildsystem-autotools.bst
- freedesktop-sdk.bst:components/xorg-util-macros.bst

depends:
- freedesktop-sdk.bst:public-stacks/runtime-minimal.bst
- freedesktop-sdk.bst:components/xorg-lib-x11.bst
- freedesktop-sdk.bst:components/xorg-lib-xext.bst
