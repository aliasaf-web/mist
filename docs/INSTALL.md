# Install Mist on Debian

This installer is for a **clean Debian 13 (trixie) system** with a normal user account. It installs the Mist shell, small system components, and a graphical greetd login. It does not install a browser, office suite, or other everyday apps. The installer records the prior system default target, greetd state, and Mist-created config files for rollback.

## Install from this GitHub repository

Clone the repository, then run the installer as root and give it the normal desktop user's account name:

```sh
git clone https://github.com/aliasaf-web/mist.git
cd mist
sudo ./install.sh YOUR_USER_NAME
```

The installer will:

- Install the packages listed in `debian/mist-runtime-packages.txt` from Debian's repositories.
- Install Mist's shell and session files under `/usr`.
- Keep an existing Mako config and its directory permissions; otherwise install Mist's small notification style.
- Add the user to Debian's `video` group so the `brightness-udev` rules can grant backlight access. This applies after logging out and back in; on systems with unusual group policies, review the change.
- Add a labwc config only if you do not already have one. It provides four workspaces (**Super+1–4** to switch, **Super+Shift+1–4** to move a window) and standard volume, mute, microphone-mute, and brightness keys.
- Back up existing greetd and Mist-named PAM settings before installing Mist's greetd config and Wayland session PAM stack.
- Enable greetd and set the computer to start a graphical session after reboot.
- Install `mist-uninstall` and save rollback state in `/var/lib/mist/install-state`; the uninstaller restores previous greetd/PAM settings and the original default target, removes only unchanged Mist-created user config, and leaves Debian packages installed.

Restart the computer to open the Mist login screen.

## Pre-install compatibility check

Before considering a system installation, boot a Debian 13 live environment and run the read-only report from this checkout:

```sh
./bin/mist-doctor
./bin/mist-doctor --json
```

This inventories the live kernel's view of graphics, network, battery, Bluetooth, backlight, audio, and input devices, plus session/software state. It also simulates package upgrades against locally cached APT indexes; that result may be stale, and the report does not refresh indexes or install packages. `ABSENT` means the live kernel did not expose that class; it can be expected for optional hardware such as a battery on a desktop. `PRESENT` does not prove the feature works. Save the output and use it to prioritize interactive tests. The report does not install Mist or change the system.

## First-boot checks

Before using this as your main login path, test it on a spare Debian 13 machine and keep a text console available. Check that the Mist login appears, a normal user can sign in, the panel and controls open, and logout returns to the greeter. In a terminal started from Mist, check the logind session type:

```sh
loginctl show-session "$XDG_SESSION_ID" -p Type
```

It should report `Type=wayland`. Check the login service if anything fails:

```sh
systemctl status greetd.service
journalctl -b -u greetd.service
```

Do not mark any hardware checklist item as working until you have tested it on each target computer.

## Recovery and uninstall

Keep access to a text console. If the graphical login fails, press **Ctrl+Alt+F2** and sign in. If the installation completed and `mist-uninstall` is available, run:

```sh
sudo mist-uninstall
```

This prompts for confirmation, disables Mist's greetd session, restores the prior system default target and backed-up greetd/PAM files, reverses group memberships Mist added, and removes Mist launchers. Use `sudo mist-uninstall --yes` only when invoking it non-interactively. It deliberately leaves Debian packages installed because dependencies may be shared. Modified Mist-created user configs are kept rather than deleted; modified system configs are copied to `.post-mist-uninstall.*` before the prior file is restored.

If installation stopped before its state was marked complete, use manual recovery from the console:

```sh
sudo systemctl disable --now greetd.service
sudo systemctl set-default multi-user.target
```

Restore the corresponding `/etc/greetd/*.pre-mist.*` or `/etc/pam.d/*.pre-mist.*` backups if they existed. The installer leaves those backups in place. Inspect `/var/lib/mist/install-state` before retrying an interrupted installation. After manually reviewing and recovering any partial changes, remove that marker to permit a fresh install; do not remove it before the machine's state is understood.

## Updates and ongoing maintenance

Mist includes a **System updates** control that opens an interactive terminal for `sudo apt update && sudo apt upgrade`. You must authorize the operation and review APT's proposed changes before confirming. Mist does not alter APT sources or automatically install updates. Read [MAINTENANCE.md](MAINTENANCE.md) for the update and recovery guidance, and verify the installed system's security repositories and privilege policy before relying on it.

## Important limits

- The script currently accepts Debian 13 `trixie` only. It stops on other Debian releases rather than guessing package compatibility.
- This repository has not yet been tested on your actual PC or laptop. Graphics, Wi-Fi, Bluetooth, sleep, and input behavior depend on the hardware and firmware.
- Mist is still being built. Network radio on/off, wired-link status, battery and sound status, volume, basic session actions, and launching installed apps are present. The Wi-Fi screen can scan visible access points, request connections to open, WPA/WPA2 personal, and WPA3-SAE personal networks, and manually join hidden networks using those security types plus PEAP, TTLS, and EAP-TLS enterprise authentication. WPA3 transition access points use WPA-PSK when advertised. The Wi-Fi screen lists and forgets saved profiles without showing stored credentials. Mist supports WPA-Enterprise PEAP/MSCHAPv2, TTLS/PAP or MSCHAPv2, and EAP-TLS with a trusted CA certificate; EAP-TLS also requires the user's client certificate and private key. Other enterprise methods and WEP are not supported. Bluetooth pairing is provided by the Blueman utility launched from Mist, not by a native Mist pairing screen. The actual libnm and GTK flow, Blueman/wdisplays/pavucontrol launch, brightness permissions, installer, and login must still be tested on a clean Debian 13 machine and your target hardware.
- NetworkManager may not manage an interface that is explicitly configured in `/etc/network/interfaces`. The installer leaves that file alone.
