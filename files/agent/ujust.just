# Muramasa ujust commands. Installed to /usr/share/ujust/ujust.just.
# User overrides belong in ~/.config/muramasa/ujust.just and are sourced by
# `ujust user` when present.

# ujust:args=[]
# ujust:group=query
# Show all available commands.
default:
    @just --justfile /usr/share/ujust/ujust.just --list

# ujust:args=[]
# ujust:group=query
# Print image provenance and current stream.
status:
    @echo "Image: $(grep PRETTY_NAME /etc/os-release)"
    @echo "Kernel: $(uname -r)"
    @cat /usr/share/muramasa/kernel-version 2>/dev/null || true

# ujust:args=[]
# ujust:group=setup
# Install the Homebrew extras (including Docker) from the system Brewfile.
install-docker:
    #!/usr/bin/env bash
    set -euo pipefail
    ujust-done ensure brew-bundle || { echo "Homebrew bundle already installed"; exit 0; }
    ujust-hook pre-install-docker
    brew bundle --file /etc/muramasa/brew/Brewfile
    sudo systemctl enable --now docker-brew.service
    ujust-hook post-install-docker
    echo "Docker installed. Add your user to the 'docker' group and re-login."

# ujust:args=[]
# ujust:group=query
# List the Brewfile that will be installed.
brew-list:
    @cat /etc/muramasa/brew/Brewfile

# ujust:args=[]
# ujust:group=session
# Start the Umbriel session manually (normally started from tty1 autologin).
start-umbriel:
    @exec /usr/bin/umbriel

# ujust:args=[]
# ujust:group=setup
# Enroll the Muramasa development Secure Boot key (requires MOK management).
enroll-secure-boot-key:
    #!/usr/bin/env bash
    set -euo pipefail
    cert=/usr/share/muramasa/secure-boot/secure-boot.crt
    if command -v mokutil >/dev/null 2>&1; then
        mokutil --import "$cert"
        echo "Reboot and complete MOK enrollment in the firmware UI."
    else
        echo "mokutil is unavailable; copy $cert to your firmware key store manually."
    fi

# ujust:args=[]
# ujust:group=issue
# Capture system state, review it, and file a user-reviewed issue.
report:
    #!/usr/bin/env bash
    set -euo pipefail
    command -v gh >/dev/null 2>&1 || { echo "gh is required for reporting" >&2; exit 1; }
    body=$(mktemp)
    {
        echo "## Image"; ujust status || true
        echo; echo "## Kernel"; uname -a
        echo; echo "## Failed units"; systemctl --failed --no-pager || true
        echo; echo "## Compositor"; command -v umbriel || true
    } > "$body"
    echo "--- report preview ---"; cat "$body"; echo "----------------------"
    read -r -p "Publish this as a GitHub issue? [y/N] " answer
    [ "$answer" = "y" ] || { echo "Aborted"; exit 0; }
    gh issue create --repo HuntedRaven7/Muramasa \
      --title "Muramasa report: $(date -u +%Y-%m-%dT%H:%M:%SZ)" \
      --body-file "$body"
    rm -f "$body"

# ujust:args=<issue>
# ujust:group=issue
# Add a hardware fingerprint to an existing issue.
confirm issue:
    #!/usr/bin/env bash
    set -euo pipefail
    { echo "Confirmed on:"; ujust status || true; uname -a; } \
      | gh issue comment "{{issue}}" --repo HuntedRaven7/Muramasa --body-file -

# ujust:args=<issue>
# ujust:group=issue
# Confirm a fix works after a nightly update.
verify issue:
    #!/usr/bin/env bash
    set -euo pipefail
    { echo "Verified on:"; ujust status || true; uname -a; } \
      | gh issue comment "{{issue}}" --repo HuntedRaven7/Muramasa --body-file -

# ujust:args=[]
# ujust:group=setup
# Install the default system Flatpaks (Bazaar) from the Brewfile.
install-system-flatpaks:
    #!/usr/bin/env bash
    set -euo pipefail
    ujust-done ensure flatpak-install || { echo "System Flatpaks already installed"; exit 0; }
    ujust-hook pre-install-system-flatpaks
    brew bundle --file /usr/share/muramasa/brew/system-flatpaks.Brewfile
    ujust-hook post-install-system-flatpaks

# ujust:args=[]
# ujust:group=setup
# Verify the native Steam launcher installed in the image.
verify-steam:
    #!/usr/bin/env bash
    set -euo pipefail
    ujust-done ensure steam-verify || { echo "Steam already verified"; exit 0; }
    ujust-hook pre-verify-steam
    test -x /usr/bin/steam
    test -x /usr/lib/steam/steam.sh
    ujust-hook post-verify-steam
    echo "Native Steam launcher is installed. The client self-updates on first launch."

# ujust:args=[]
# ujust:group=setup
# Download the configured Voxtype model (models are not shipped in the image).
setup-voxtype:
    @voxtype setup --download

# ujust:args=[]
# ujust:group=query
# Show the agent contributor guidance shipped in the image.
agent-docs:
    @cat /usr/share/muramasa/agent/AGENTS.md

# ujust:args=[]
# ujust:group=query
# Apply user-level overrides if present.
user:
    #!/usr/bin/env bash
    set -euo pipefail
    f="${HOME}/.config/muramasa/ujust.just"
    if [ -f "$f" ]; then exec just --justfile "$f" --list; fi
    echo "No user overrides at $f"
