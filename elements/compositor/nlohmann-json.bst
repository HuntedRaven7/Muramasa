kind: cmake
description: |
  nlohmann_json, required by Umbriel. Not present in FSDK 26.08.
build-depends:
- core/sandbox-tools.bst
- freedesktop-sdk.bst:public-stacks/buildsystem-cmake.bst
- freedesktop-sdk.bst:components/cmake.bst
variables:
  cmake-local: >-
    -DJSON_BuildTests=OFF
    -DJSON_Install=ON
sources:
- kind: git_repo
  url: github:nlohmann/json.git
  track: v3.11.3
  ref: '%{nlohmann-json-ref}'
