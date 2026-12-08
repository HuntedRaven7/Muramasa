# ujust commands

`ujust <recipe>` runs a recipe from the image's `/usr/share/ujust/ujust.just`
through a thin wrapper. The image supplies the commands; the owner supplies all
configuration and hooks after installation. No shell configuration is shipped
in this repository.

## Recipe metadata

Every recipe in `files/agent/ujust.just` carries a three-line header:

```
# ujust:args=[]
# ujust:group=setup
# Install the Homebrew extras (including Docker) from the system Brewfile.
install-docker:
```

- `# ujust:args=` describes the recipe's arguments (`[]` for none, `<issue>`
  for `confirm issue`).
- `# ujust:group=` is a short grouping label (`setup`, `query`, `session`,
  `issue`) used by documentation and tooling.
- The last line is a plain human-readable summary. `just --list` shows this
  line, so keep it a single sentence with no metadata prefix.

`tests/ujust_metadata_lint.py` enforces these headers and rejects colliding
recipe or alias names. It runs in `just test` and in CI's `validate` job.

## Owner hooks

Selected recipes run hooks at defined lifecycle points. Hooks live only in the
owner's home:

```
~/.config/muramasa/hooks/<event>.d/<name>
```

The image ships no hook files. An owner creates the directory and drops in
executable files; non-executable entries and `*.sample` files are skipped.
Hook names and event names containing `/`, `.` or `..` are rejected. Hooks run
in name order, receive any arguments from the invocation, and a failing hook
logs to stderr without stopping the recipe or later hooks. Missing directories
are silent no-ops.

Events currently invoked by shipped recipes:

| Event | When |
| --- | --- |
| `pre-install-docker` / `post-install-docker` | Around the Homebrew bundle and Docker service setup |
| `pre-install-system-flatpaks` / `post-install-system-flatpaks` | Around the system Flatpak bundle |
| `pre-verify-steam` / `post-verify-steam` | Around the Steam launcher checks |

Example, owned entirely by the user after installation:

```sh
mkdir -p ~/.config/muramasa/hooks/post-install-docker.d
cat > ~/.config/muramasa/hooks/post-install-docker.d/10-notify <<'EOF'
#!/bin/bash
notify-send "Docker is ready"
EOF
chmod +x ~/.config/muramasa/hooks/post-install-docker.d/10-notify
```

## Idempotency markers

Repeatable setup recipes record completion under the owner's state directory:

```
~/.local/state/muramasa/done/<name>
```

`ujust-done <check|mark|ensure> <name>` manages those markers. `check` tests
for a marker, `mark` creates or refreshes one, and `ensure` creates it atomically
with `noclobber` — it returns failure if the marker already exists, so a recipe
can skip work that is already done. Names are validated the same way as hook
names.

Shipped recipes use marker names `brew-bundle`, `flatpak-install` and
`steam-verify`. An owner can inspect or clear them directly:

```sh
ujust-done check brew-bundle && echo "bundle already installed"
rm ~/.local/state/muramasa/done/steam-verify   # re-run ujust verify-steam
```

Markers are runtime state, not image configuration; nothing is written to the
image or to a shared location.
