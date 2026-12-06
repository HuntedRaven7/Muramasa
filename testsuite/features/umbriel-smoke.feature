Feature: Umbriel desktop smoke
  A Muramasa image ships an Umbriel Wayland session that can be started
  headlessly, with the expected compositor tooling, and leaves shell
  configuration to the image owner.

  Scenario: Compositor and session are installed
    Given a built Muramasa image
    When the image contents are inspected
    Then /usr/bin/umbriel exists
    And /usr/share/wayland-sessions/umbriel.desktop exists
    And /usr/share/umbriel/config.toml exists

  Scenario: Umbriel session starts headlessly
    Given a built Muramasa image
    When Umbriel is started with headless wlroots backends
    Then a Wayland socket appears before the startup timeout
    And the running session type is wayland

  Scenario: Failed startup is diagnosable
    Given a built Muramasa image
    When the compositor publishes no Wayland socket before the timeout
    Then the startup check fails
    And the compositor log is printed

  Scenario: WC tooling is present
    Given a built Muramasa image
    When the image contents are inspected
    Then the compositor helper binaries are installed
    And the Flatpak app store tools are installed
    And the voice and gaming tools are installed

  Scenario: Shell responsibilities are not baked in
    Given a built Muramasa image
    When the image contents are inspected
    Then no wallpaper manager is installed
    And no shell configuration is installed

  Scenario: Boot assets and identity
    Given a built Muramasa image
    When the image contents are inspected
    Then a Unified Kernel Image exists in /boot/EFI/Linux
    And the OGC kernel version is recorded
    And os-release identifies Muramasa
