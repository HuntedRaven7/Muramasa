# projectbluefin/dakota at a commit whose build.yml push run on testing passed.
# Its elements keep the cache keys from that build, so they download from the
# Bluefin and GNOME caches instead of building here. Move the two pins in
# include/versions.yml together when updating this junction.
#
# Pass only the options that match Dakota's build. Passing our signing option
# or enabling Dakota's gaming option would re-key cached elements.
kind: junction

sources:
- kind: tar
  url: https://github.com/projectbluefin/dakota/archive/%{dakota-ref}.tar.gz
  ref: '%{dakota-tarball-sha256}'

config:
  options:
    arch: '%{arch}'
    x86_64_v3: false
    (?):
    - arch == "x86_64" and x86_64_v3:
        x86_64_v3: true
