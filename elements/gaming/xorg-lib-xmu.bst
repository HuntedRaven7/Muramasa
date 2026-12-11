kind: autotools
description: X miscellaneous utilities client library used by gamescope.

sources:
- kind: git_repo
  url: freedesktop:xorg/lib/libxmu.git
  ref: '%{gamescope-xmu-ref}'

build-depends:
- freedesktop-sdk.bst:public-stacks/buildsystem-autotools.bst
- freedesktop-sdk.bst:components/xorg-util-macros.bst

depends:
- freedesktop-sdk.bst:public-stacks/runtime-minimal.bst
- freedesktop-sdk.bst:components/xorg-lib-x11.bst
- freedesktop-sdk.bst:components/xorg-lib-xext.bst
- freedesktop-sdk.bst:components/xorg-lib-xt.bst
