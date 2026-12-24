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
[ -x "$REPO_ROOT/uninstall.sh" ] || fail "Missing uninstaller: $REPO_ROOT/uninstall.sh"

# Do not silently replace another display manager.
if [ -L /etc/systemd/system/display-manager.service ]; then
    manager=$(readlink -f /etc/systemd/system/display-manager.service || true)
    case "$manager" in
        *greetd*) ;;
        *) fail "A different display manager is configured. Remove it or install Mist without changing login first." ;;
    esac
fi
[ ! -L /etc/greetd ] || fail "Refusing to write through a symlinked /etc/greetd directory."
for path in /etc/greetd/config.toml /etc/greetd/mist-wayland.pam_env.conf /etc/pam.d/mist-wayland; do
    [ ! -L "$path" ] || fail "Refusing to replace a symlinked system config: $path"
    if [ -e "$path" ] && [ ! -f "$path" ]; then
        fail "Expected an existing system config to be a regular file: $path"
    fi
done

HOME_DIR=$(getent passwd "$TARGET_USER" | cut -d: -f6)
TARGET_GROUP=$(id -gn "$TARGET_USER")
[ -n "$HOME_DIR" ] && [ -d "$HOME_DIR" ] || fail "Could not find the home directory for $TARGET_USER"

STATE_DIR=/var/lib/mist
STATE_FILE=$STATE_DIR/install-state
[ ! -L "$STATE_DIR" ] || fail "Refusing to use a symlinked install-state directory."
[ ! -e "$STATE_FILE" ] && [ ! -L "$STATE_FILE" ] \
    || fail "Mist already has installation state. Uninstall it before reinstalling."
prior_default_target=$(systemctl get-default 2>/dev/null || printf 'multi-user.target')
prior_greetd_enabled=$(systemctl is-enabled greetd.service 2>/dev/null || true)
prior_display_manager_link=$(readlink /etc/systemd/system/display-manager.service 2>/dev/null || true)
video_group_added=0
if getent group video >/dev/null && ! id -nG "$TARGET_USER" | grep -qw video; then
    video_group_added=1
fi
mako_dir_created=0
mako_config_created=0
if [ ! -L "$HOME_DIR/.config/mako" ]; then
    [ -d "$HOME_DIR/.config/mako" ] || mako_dir_created=1
    [ -e "$HOME_DIR/.config/mako/config" ] || [ -L "$HOME_DIR/.config/mako/config" ] || mako_config_created=1
fi
labwc_rc_created=0
if [ ! -L "$HOME_DIR/.config/labwc" ] && [ ! -e "$HOME_DIR/.config/labwc/rc.xml" ] && [ ! -L "$HOME_DIR/.config/labwc/rc.xml" ]; then
    labwc_rc_created=1
fi
backup_suffix="$(date +%Y%m%d%H%M%S).$$"
install -d -m 0700 "$STATE_DIR"
write_install_state() {
    state_temp=$(mktemp "$STATE_DIR/.install-state.XXXXXX")
    chmod 0600 "$state_temp"
    cat > "$state_temp" <<STATE
status=$install_status
target_user=$TARGET_USER
home_dir=$HOME_DIR
prior_default_target=$prior_default_target
prior_greetd_enabled=$prior_greetd_enabled
prior_display_manager_link=$prior_display_manager_link
video_group_added=$video_group_added
greetd_video_group_added=$greetd_video_group_added
greetd_input_group_added=$greetd_input_group_added
mako_dir_created=$mako_dir_created
mako_config_created=$mako_config_created
mako_config_checksum=$mako_config_checksum
labwc_rc_created=$labwc_rc_created
labwc_rc_checksum=$labwc_rc_checksum
greetd_config_checksum=$greetd_config_checksum
greetd_pam_env_checksum=$greetd_pam_env_checksum
pam_service_checksum=$pam_service_checksum
backup_suffix=$backup_suffix
STATE
    mv -f "$state_temp" "$STATE_FILE"
}
install_status=installing
greetd_video_group_added=0
greetd_input_group_added=0
mako_config_checksum=
labwc_rc_checksum=
greetd_config_checksum=
greetd_pam_env_checksum=
pam_service_checksum=
write_install_state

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
if [ ! -e "$POLICY_RC" ] && [ ! -L "$POLICY_RC" ]; then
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
install -m 0644 "$REPO_ROOT/src/mist_shell/applications.py" /usr/lib/mist/mist_shell/applications.py
install -m 0644 "$REPO_ROOT/src/mist_shell/main.py" /usr/lib/mist/mist_shell/main.py
install -m 0644 "$REPO_ROOT/src/mist_shell/network.py" /usr/lib/mist/mist_shell/network.py
install -m 0644 "$REPO_ROOT/src/mist_shell/preferences.py" /usr/lib/mist/mist_shell/preferences.py
install -m 0644 "$REPO_ROOT/src/mist_shell/power.py" /usr/lib/mist/mist_shell/power.py
install -m 0644 "$REPO_ROOT/src/mist_shell/keyboard.py" /usr/lib/mist/mist_shell/keyboard.py
install -m 0644 "$REPO_ROOT/src/mist_shell/input_settings.py" /usr/lib/mist/mist_shell/input_settings.py
install -m 0644 "$REPO_ROOT/src/mist_shell/doctor.py" /usr/lib/mist/mist_shell/doctor.py
install -m 0644 "$REPO_ROOT/src/mist_shell/services.py" /usr/lib/mist/mist_shell/services.py
install -m 0644 "$REPO_ROOT/src/mist_shell/style.css" /usr/lib/mist/mist_shell/style.css
install -m 0755 "$REPO_ROOT/bin/mist-shell" /usr/bin/mist-shell
install -m 0755 "$REPO_ROOT/bin/mist-doctor" /usr/bin/mist-doctor
install -m 0755 "$REPO_ROOT/bin/mist-brightness" /usr/bin/mist-brightness
install -m 0755 "$REPO_ROOT/bin/mist-session" /usr/bin/mist-session
install -m 0755 "$REPO_ROOT/uninstall.sh" /usr/bin/mist-uninstall
install -D -m 0644 "$REPO_ROOT/packaging/wayland-sessions/mist.desktop" \
    /usr/share/wayland-sessions/mist.desktop

# Keep the user's existing Mako settings if they already have a config.
# Do not write through a symlinked directory managed by the user.
if [ -L "$HOME_DIR/.config/mako" ]; then
    printf 'Keeping symlinked Mako config directory: %s\n' "$HOME_DIR/.config/mako"
else
    if [ ! -d "$HOME_DIR/.config/mako" ]; then
        install -d -o "$TARGET_USER" -g "$TARGET_GROUP" -m 0755 "$HOME_DIR/.config/mako"
    fi
    if [ ! -e "$HOME_DIR/.config/mako/config" ] && [ ! -L "$HOME_DIR/.config/mako/config" ]; then
        install -o "$TARGET_USER" -g "$TARGET_GROUP" -m 0644 \
            "$REPO_ROOT/config/mako/config" "$HOME_DIR/.config/mako/config"
    fi
    if [ "$mako_config_created" -eq 1 ]; then
        mako_config_checksum=$(sha256sum "$HOME_DIR/.config/mako/config" | cut -d ' ' -f1)
    fi
fi

# Debian's brightness-udev rules grant backlight access to the video group.
# Apply this without removing any of the user's existing supplementary groups.
if [ "$video_group_added" -eq 1 ]; then
    usermod -a -G video "$TARGET_USER"
    echo "Added $TARGET_USER to video; brightness access applies after the next login."
elif ! getent group video >/dev/null; then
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
if [ "$labwc_rc_created" -eq 1 ]; then
    labwc_rc_checksum=$(sha256sum "$LABWC_CONFIG_DIR/rc.xml" | cut -d ' ' -f1)
fi

# Debian's greetd package creates the dedicated _greetd system account.
# Use that account rather than making a second, package-unmanaged greeter.
GREETER_USER=_greetd
getent passwd "$GREETER_USER" >/dev/null \
    || fail "The Debian greetd package did not create its _greetd account."
for group in video input; do
    if getent group "$group" >/dev/null && ! id -nG "$GREETER_USER" | grep -qw "$group"; then
        usermod -a -G "$group" "$GREETER_USER"
        if [ "$group" = video ]; then
            greetd_video_group_added=1
        else
            greetd_input_group_added=1
        fi
    fi
done
write_install_state

# Preserve any previous greetd and Mist-named PAM settings before installing.
if [ ! -d /etc/greetd ]; then
    install -d -m 0755 /etc/greetd
fi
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
greetd_config_checksum=$(sha256sum /etc/greetd/config.toml | cut -d ' ' -f1)
greetd_pam_env_checksum=$(sha256sum /etc/greetd/mist-wayland.pam_env.conf | cut -d ' ' -f1)
pam_service_checksum=$(sha256sum /etc/pam.d/mist-wayland | cut -d ' ' -f1)

systemctl set-default graphical.target
systemctl enable greetd.service
install_status=installed
write_install_state

printf '\nMist is installed. Restart the computer to open the Mist login screen.\n'
printf 'If the graphical login does not work, use Ctrl+Alt+F2 to open a text console.\n'
printf 'After a completed install, run sudo mist-uninstall to restore saved system settings.\n'
printf 'If installation failed partway, follow the manual recovery steps in docs/INSTALL.md.\n'
