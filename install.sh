#!/bin/sh
set -eu

# Install Mist on a clean Debian 13 (trixie) system and make it the graphical
# login session. This script changes system packages and login startup.

fail() {
    printf 'Mist install: %s\n' "$*" >&2
    exit 1
}

[ "$(id -u)" -eq 0 ] || fail "Run with sudo: sudo ./install.sh [user]"

TARGET_USER=${1:-${SUDO_USER:-}}
[ -n "$TARGET_USER" ] || fail "Give the normal desktop user name: sudo ./install.sh USER"
[ "$TARGET_USER" != root ] || fail "Do not install Mist for root."
getent passwd "$TARGET_USER" >/dev/null || fail "User does not exist: $TARGET_USER"

. /etc/os-release
[ "${ID:-}" = debian ] || fail "This installer supports Debian only."
[ "${VERSION_CODENAME:-}" = trixie ] || fail "This release has not been checked yet. Expected Debian 13 trixie."

REPO_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PACKAGES_FILE="$REPO_ROOT/debian/mist-runtime-packages.txt"
[ -r "$PACKAGES_FILE" ] || fail "Missing package list: $PACKAGES_FILE"

# Do not silently replace another display manager.
if [ -L /etc/systemd/system/display-manager.service ]; then
    manager=$(readlink -f /etc/systemd/system/display-manager.service || true)
    case "$manager" in
        *greetd*) ;;
        *) fail "A different display manager is configured. Remove it or install Mist without changing login first." ;;
    esac
fi

HOME_DIR=$(getent passwd "$TARGET_USER" | cut -d: -f6)
TARGET_GROUP=$(id -gn "$TARGET_USER")
[ -n "$HOME_DIR" ] && [ -d "$HOME_DIR" ] || fail "Could not find the home directory for $TARGET_USER"

printf '%s\n' "Installing Mist dependencies on Debian ${VERSION_ID:-13}..."
apt-get update

# Prevent package setup from starting a login manager before Mist's intended
# greeter configuration has been written. Preserve an administrator's policy.
POLICY_RC=/usr/sbin/policy-rc.d
CREATED_POLICY_RC=0
cleanup_policy() {
    if [ "$CREATED_POLICY_RC" -eq 1 ]; then
        rm -f "$POLICY_RC"
    fi
}
trap cleanup_policy EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
if [ ! -e "$POLICY_RC" ]; then
    # Set the cleanup flag before touching the path so an interruption during
    # creation cannot leave a stale service-start guard behind.
    CREATED_POLICY_RC=1
    cat > "$POLICY_RC" <<'POLICY'
#!/bin/sh
exit 101
POLICY
    chmod 0755 "$POLICY_RC"
fi
sed -e '/^[[:space:]]*#/d' -e '/^[[:space:]]*$/d' "$PACKAGES_FILE" \
    | xargs -r apt-get install -y --no-install-recommends
cleanup_policy
CREATED_POLICY_RC=0
trap - EXIT HUP INT TERM

# Put Mist's Python module and launchers in standard system locations.
install -d -m 0755 /usr/lib/mist/mist_shell
install -m 0644 "$REPO_ROOT/src/mist_shell/__init__.py" /usr/lib/mist/mist_shell/__init__.py
install -m 0644 "$REPO_ROOT/src/mist_shell/main.py" /usr/lib/mist/mist_shell/main.py
install -m 0644 "$REPO_ROOT/src/mist_shell/network.py" /usr/lib/mist/mist_shell/network.py
install -m 0644 "$REPO_ROOT/src/mist_shell/preferences.py" /usr/lib/mist/mist_shell/preferences.py
install -m 0644 "$REPO_ROOT/src/mist_shell/power.py" /usr/lib/mist/mist_shell/power.py
install -m 0644 "$REPO_ROOT/src/mist_shell/keyboard.py" /usr/lib/mist/mist_shell/keyboard.py
install -m 0644 "$REPO_ROOT/src/mist_shell/doctor.py" /usr/lib/mist/mist_shell/doctor.py
install -m 0644 "$REPO_ROOT/src/mist_shell/services.py" /usr/lib/mist/mist_shell/services.py
install -m 0644 "$REPO_ROOT/src/mist_shell/style.css" /usr/lib/mist/mist_shell/style.css
install -m 0755 "$REPO_ROOT/bin/mist-shell" /usr/bin/mist-shell
install -m 0755 "$REPO_ROOT/bin/mist-doctor" /usr/bin/mist-doctor
install -m 0755 "$REPO_ROOT/bin/mist-brightness" /usr/bin/mist-brightness
install -m 0755 "$REPO_ROOT/bin/mist-session" /usr/bin/mist-session
install -D -m 0644 "$REPO_ROOT/packaging/wayland-sessions/mist.desktop" \
    /usr/share/wayland-sessions/mist.desktop

# Keep the user's existing Mako settings if they already have a config.
if [ ! -d "$HOME_DIR/.config/mako" ]; then
    install -d -o "$TARGET_USER" -g "$TARGET_GROUP" -m 0755 "$HOME_DIR/.config/mako"
fi
if [ ! -e "$HOME_DIR/.config/mako/config" ]; then
    install -o "$TARGET_USER" -g "$TARGET_GROUP" -m 0644 \
        "$REPO_ROOT/config/mako/config" "$HOME_DIR/.config/mako/config"
fi

# Debian's brightness-udev rules grant backlight access to the video group.
# Apply this without removing any of the user's existing supplementary groups.
if getent group video >/dev/null; then
    if ! id -nG "$TARGET_USER" | tr ' ' '\n' | grep -qx video; then
        usermod -a -G video "$TARGET_USER"
        echo "Added $TARGET_USER to video; brightness access applies after the next login."
    fi
else
    echo "Warning: video group not found; backlight brightness may not be writable." >&2
fi

# Set up four usable workspaces only when the user has no existing labwc config.
LABWC_CONFIG_DIR="$HOME_DIR/.config/labwc"
if [ ! -L "$LABWC_CONFIG_DIR" ]; then
    if [ ! -d "$LABWC_CONFIG_DIR" ]; then
        install -d -o "$TARGET_USER" -g "$TARGET_GROUP" -m 0755 "$LABWC_CONFIG_DIR"
    fi
    if [ ! -e "$LABWC_CONFIG_DIR/rc.xml" ] && [ ! -L "$LABWC_CONFIG_DIR/rc.xml" ]; then
        install -o "$TARGET_USER" -g "$TARGET_GROUP" -m 0644 \
            "$REPO_ROOT/packaging/labwc/rc.xml" "$LABWC_CONFIG_DIR/rc.xml"
    fi
fi

# Debian's greetd package creates the dedicated _greetd system account.
# Use that account rather than making a second, package-unmanaged greeter.
GREETER_USER=_greetd
getent passwd "$GREETER_USER" >/dev/null \
    || fail "The Debian greetd package did not create its _greetd account."
for group in video input; do
    if getent group "$group" >/dev/null; then
        usermod -a -G "$group" "$GREETER_USER"
    fi
done

# Preserve any previous greetd and Mist-named PAM settings before installing.
if [ ! -d /etc/greetd ]; then
    install -d -m 0755 /etc/greetd
fi
backup_suffix="$(date +%Y%m%d%H%M%S).$$"
for path in /etc/greetd/config.toml /etc/greetd/mist-wayland.pam_env.conf /etc/pam.d/mist-wayland; do
    if [ -e "$path" ]; then
        backup="$path.pre-mist.$backup_suffix"
        cp -a "$path" "$backup"
        printf 'Saved previous settings to %s\n' "$backup"
    fi
done
install -m 0644 "$REPO_ROOT/packaging/pam/mist-wayland.pam_env.conf" \
    /etc/greetd/mist-wayland.pam_env.conf
install -m 0644 "$REPO_ROOT/packaging/pam/mist-wayland" /etc/pam.d/mist-wayland
install -m 0644 "$REPO_ROOT/packaging/greetd/config.toml.example" /etc/greetd/config.toml

systemctl set-default graphical.target
systemctl enable greetd.service

printf '\nMist is installed. Restart the computer to open the Mist login screen.\n'
printf 'If the graphical login does not work, use Ctrl+Alt+F2 to open a text console.\n'
printf 'Restore the saved /etc/greetd/config.toml backup or disable greetd.service to recover.\n'
