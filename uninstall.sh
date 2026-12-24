#!/bin/sh
set -eu

fail() {
    printf 'Mist uninstall: %s\n' "$*" >&2
    exit 1
}

[ "$#" -le 1 ] || fail "Usage: sudo mist-uninstall [--yes]"
case "${1:-}" in
    --help|-h)
        printf '%s\n' "Usage: sudo mist-uninstall [--yes]"
        printf '%s\n' "Restores saved system settings and removes Mist launchers; Debian packages remain installed."
        exit 0
        ;;
    --yes) ;;
    '') ;;
    *) fail "Usage: sudo mist-uninstall [--yes]" ;;
esac
[ "$(id -u)" -eq 0 ] || fail "Run with sudo: sudo mist-uninstall"
if [ "${1:-}" != --yes ]; then
    [ -t 0 ] || fail "Run interactively or pass --yes to confirm uninstall."
    printf '%s' "Restore the previous login settings and remove Mist launchers? [y/N] "
    read -r confirmation
    [ "$confirmation" = y ] || [ "$confirmation" = Y ] || exit 0
fi
STATE_DIR=/var/lib/mist
STATE_FILE=$STATE_DIR/install-state
[ ! -L "$STATE_DIR" ] && [ ! -L "$STATE_FILE" ] \
    || fail "Refusing to read symlinked install state."
[ -r "$STATE_FILE" ] || fail "No Mist install-state file was found at $STATE_FILE."

status=
target_user=
home_dir=
prior_default_target=
prior_greetd_enabled=
prior_display_manager_link=
video_group_added=0
greetd_video_group_added=0
greetd_input_group_added=0
mako_dir_created=0
mako_config_created=0
mako_config_checksum=
labwc_rc_created=0
labwc_rc_checksum=
greetd_config_checksum=
greetd_pam_env_checksum=
pam_service_checksum=
backup_suffix=
while IFS='=' read -r key value; do
    case "$key" in
        status) status=$value ;;
        target_user) target_user=$value ;;
        home_dir) home_dir=$value ;;
        prior_default_target) prior_default_target=$value ;;
        prior_greetd_enabled) prior_greetd_enabled=$value ;;
        prior_display_manager_link) prior_display_manager_link=$value ;;
        video_group_added) video_group_added=$value ;;
        greetd_video_group_added) greetd_video_group_added=$value ;;
        greetd_input_group_added) greetd_input_group_added=$value ;;
        mako_dir_created) mako_dir_created=$value ;;
        mako_config_created) mako_config_created=$value ;;
        mako_config_checksum) mako_config_checksum=$value ;;
        labwc_rc_created) labwc_rc_created=$value ;;
        labwc_rc_checksum) labwc_rc_checksum=$value ;;
        greetd_config_checksum) greetd_config_checksum=$value ;;
        greetd_pam_env_checksum) greetd_pam_env_checksum=$value ;;
        pam_service_checksum) pam_service_checksum=$value ;;
        backup_suffix) backup_suffix=$value ;;
    esac
done < "$STATE_FILE"

[ "$status" = installed ] || fail "Installation did not complete; use the recovery steps in docs/INSTALL.md."
[ -n "$target_user" ] && [ -n "$home_dir" ] || fail "Install state is incomplete."
case "$prior_default_target" in
    -*|*[!A-Za-z0-9_.@-]*|'') fail "Install state has an invalid default target." ;;
esac
case "$prior_default_target" in
    *.target) ;;
    *) fail "Install state has an invalid default target." ;;
esac
case "$backup_suffix" in
    *[!0-9.]*|'') fail "Install state has an invalid backup suffix." ;;
esac
user_record=$(getent passwd "$target_user" || true)
[ -n "$user_record" ] || fail "The original desktop user no longer exists: $target_user"
current_home=$(printf '%s\n' "$user_record" | cut -d: -f6)
[ "$current_home" = "$home_dir" ] || fail "The user's home directory changed since installation; review it manually."

for destination in /etc/greetd/config.toml /etc/greetd/mist-wayland.pam_env.conf /etc/pam.d/mist-wayland; do
    if [ -e "$destination" ] && [ ! -f "$destination" ] && [ ! -L "$destination" ]; then
        fail "Refusing to restore over a non-file system config: $destination"
    fi
    backup="$destination.pre-mist.$backup_suffix"
    if [ -L "$backup" ] || { [ -e "$backup" ] && [ ! -f "$backup" ]; }; then
        fail "Refusing to restore from a non-regular backup: $backup"
    fi
done

systemctl disable --now greetd.service 2>/dev/null || true

restore_config() {
    destination=$1
    expected_checksum=$2
    backup="$destination.pre-mist.$backup_suffix"
    if [ -e "$destination" ] || [ -L "$destination" ]; then
        preserve_current=0
        if [ -L "$destination" ]; then
            preserve_current=1
        elif [ -n "$expected_checksum" ]; then
            current_checksum=$(sha256sum "$destination" | cut -d ' ' -f1)
            [ "$current_checksum" = "$expected_checksum" ] || preserve_current=1
        fi
        if [ "$preserve_current" -eq 1 ]; then
            post_backup="$destination.post-mist-uninstall.$backup_suffix.$$"
            cp -a "$destination" "$post_backup"
            printf 'Saved post-install changes to %s\n' "$post_backup"
        fi
    fi
    if [ -e "$backup" ] || [ -L "$backup" ]; then
        rm -f "$destination"
        install -d -m 0755 "$(dirname "$destination")"
        cp -a "$backup" "$destination"
    else
        rm -f "$destination"
    fi
}
restore_config /etc/greetd/config.toml "$greetd_config_checksum"
restore_config /etc/greetd/mist-wayland.pam_env.conf "$greetd_pam_env_checksum"
restore_config /etc/pam.d/mist-wayland "$pam_service_checksum"

if [ "$prior_greetd_enabled" = enabled ]; then
    systemctl enable greetd.service
fi
display_manager=/etc/systemd/system/display-manager.service
if [ -n "$prior_display_manager_link" ]; then
    current_manager=$(readlink -f "$display_manager" 2>/dev/null || true)
    case "$current_manager" in
        *greetd*) rm -f "$display_manager" ;;
        '') ;;
        *) printf 'Keeping the current display-manager link changed after Mist installation.\n' >&2 ;;
    esac
    case "$prior_display_manager_link" in
        /*) prior_manager_path=$prior_display_manager_link ;;
        *) prior_manager_path=$(readlink -m "/etc/systemd/system/$prior_display_manager_link") ;;
    esac
    if [ ! -e "$display_manager" ] && [ -e "$prior_manager_path" ]; then
        ln -s -- "$prior_display_manager_link" "$display_manager"
    elif [ ! -e "$prior_manager_path" ]; then
        printf 'Warning: previous display-manager target is missing; not restoring %s.\n' \
            "$prior_display_manager_link" >&2
    fi
fi
current_default_target=$(systemctl get-default 2>/dev/null || true)
if [ "$current_default_target" = graphical.target ]; then
    systemctl set-default "$prior_default_target"
elif [ "$current_default_target" != "$prior_default_target" ]; then
    printf 'Keeping the default target changed after Mist installation: %s\n' \
        "$current_default_target" >&2
fi
systemctl daemon-reload

remove_user_config_if_unchanged() {
    path=$1
    expected_checksum=$2
    label=$3
    if [ ! -e "$path" ]; then
        return
    fi
    if [ -L "$path" ]; then
        printf 'Keeping symlinked %s: %s\n' "$label" "$path"
        return
    fi
    if [ ! -f "$path" ]; then
        printf 'Keeping non-file %s: %s\n' "$label" "$path"
        return
    fi
    current_checksum=$(sha256sum "$path" | cut -d ' ' -f1)
    if [ -n "$expected_checksum" ] && [ "$current_checksum" = "$expected_checksum" ]; then
        rm -f "$path"
    else
        printf 'Keeping modified %s: %s\n' "$label" "$path"
    fi
}
if [ "$mako_config_created" = 1 ]; then
    remove_user_config_if_unchanged "$home_dir/.config/mako/config" \
        "$mako_config_checksum" "Mako config"
fi
if [ "$mako_dir_created" = 1 ]; then
    rmdir "$home_dir/.config/mako" 2>/dev/null || true
fi
if [ "$labwc_rc_created" = 1 ]; then
    remove_user_config_if_unchanged "$home_dir/.config/labwc/rc.xml" \
        "$labwc_rc_checksum" "labwc config"
    rmdir "$home_dir/.config/labwc" 2>/dev/null || true
fi

if [ "$video_group_added" = 1 ] && id -nG "$target_user" | grep -qw video; then
    gpasswd -d "$target_user" video >/dev/null
fi
if getent passwd _greetd >/dev/null; then
    if [ "$greetd_video_group_added" = 1 ] && id -nG _greetd | grep -qw video; then
        gpasswd -d _greetd video >/dev/null
    fi
    if [ "$greetd_input_group_added" = 1 ] && id -nG _greetd | grep -qw input; then
        gpasswd -d _greetd input >/dev/null
    fi
fi

rm -f \
    /usr/bin/mist-shell \
    /usr/bin/mist-doctor \
    /usr/bin/mist-brightness \
    /usr/bin/mist-session \
    /usr/bin/mist-uninstall \
    /usr/share/wayland-sessions/mist.desktop \
    /usr/lib/mist/mist_shell/__init__.py \
    /usr/lib/mist/mist_shell/applications.py \
    /usr/lib/mist/mist_shell/input_settings.py \
    /usr/lib/mist/mist_shell/main.py \
    /usr/lib/mist/mist_shell/network.py \
    /usr/lib/mist/mist_shell/preferences.py \
    /usr/lib/mist/mist_shell/power.py \
    /usr/lib/mist/mist_shell/keyboard.py \
    /usr/lib/mist/mist_shell/doctor.py \
    /usr/lib/mist/mist_shell/services.py \
    /usr/lib/mist/mist_shell/style.css \
    "$STATE_FILE"
rmdir /usr/lib/mist/mist_shell /usr/lib/mist 2>/dev/null || true
rmdir "$STATE_DIR" 2>/dev/null || true

printf '%s\n' "Mist launchers and session configuration have been removed."
printf '%s\n' "Debian packages were left installed so shared system dependencies are not removed."
printf '%s\n' "User preferences and keyboard environment settings were kept."
