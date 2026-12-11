kind: manual
description: LuaJIT development files for gamescope's Lua scripting support.

sources:
- kind: git_repo
  url: github:LuaJIT/LuaJIT.git
  ref: '%{gamescope-luajit-ref}'

build-depends:
- freedesktop-sdk.bst:public-stacks/buildsystem-make.bst

variables:
  strip-binaries: ""

config:
  build-commands:
  - |
    multilib="%{libdir}"
    make PREFIX="%{prefix}" MULTILIB="${multilib#%{prefix}/}" BUILDMODE=dynamic
  install-commands:
  - |
    multilib="%{libdir}"
    make PREFIX="%{prefix}" MULTILIB="${multilib#%{prefix}/}" DESTDIR="%{install-root}" install
  - find "%{install-root}" -name '*.a' -delete
