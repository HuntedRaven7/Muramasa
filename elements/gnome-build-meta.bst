kind: junction

description: |
  GNOME Build Meta junction. Our FSDK junction references its SDK elements so
  they can come from the GNOME artifact cache. This copy predates Dakota's
  51.2 pin; the nested plugin junctions reuse Dakota's pinned copies, while
  the SDK elements keep our own pin and keys.

sources:
- kind: git_repo
  url: gnome:gnome-build-meta.git
  track: 'gnome-51'
  ref: '51.1-36-g8a89846df11e86cee57c728a86a247e61d604b84'
- kind: patch_queue
  path: patches/gnome-build-meta

config:
  options:
    arch: '%{arch}'
    x86_64_v3: false
    # Dakota compiles in each element's sandbox. Keep that value so our recc
    # environment matches the one behind the published GNOME cache.
    recc: passthrough
    (?):
    - arch == "x86_64" and x86_64_v3:
        x86_64_v3: true

  overrides:
    # Dakota's FSDK is 26.08.6 with a different override set, including the
    # kernel. Ours is 26.08.4 with GNOME SDK overrides, so mapping this to
    # Dakota would re-key the whole graph.
    freedesktop-sdk.bst: freedesktop-sdk.bst
    # Both plugin junctions carry Dakota's exact pins. Reusing Dakota's copies
    # keeps the cache keys GNOME's plugin-built elements had in Dakota.
    plugins/buildstream-plugins.bst: dakota.bst:plugins/buildstream-plugins.bst
    plugins/buildstream-plugins-community.bst: dakota.bst:plugins/buildstream-plugins-community.bst
