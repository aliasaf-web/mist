# Updates and recovery

## Review and install package updates

Mist's **System updates** control opens a terminal for Debian's package manager. The quick panel also shows a cached update summary and a **Recheck** action; rechecking is local-only and never contacts repositories or installs packages. It runs:

```sh
sudo apt update && sudo apt upgrade
```

The terminal asks for administrator authorization, displays the proposed package changes, and asks before applying the upgrade. Review the package list and do not confirm changes you do not want. Mist does not install updates automatically and does not alter APT repository configuration. The account must be authorized to use `sudo`, and the configured Debian repositories must include the security updates you expect to receive.

If the desktop control is unavailable, open the installed terminal from Apps and run the commands above. If `sudo` is not configured for the account, use an administrator-approved maintenance procedure rather than changing privilege settings just to make the button work.

Updates to the kernel or core session packages may require a restart. Save your work and restart when appropriate. `mist-doctor` reports packages that appear upgradeable using APT's local metadata and warns when that metadata is absent or over seven days old. It does not contact repositories or install anything, so use the System updates control to refresh indexes and review the actual proposals. Mist does not set an automatic update or reboot policy.

## Troubleshooting and recovery

- Run `mist-doctor` for a read-only inventory of the current system, session, kernel-visible devices, and whether an active APT security source appears configured. Source detection does not verify signatures, repository freshness, or that the current release is correctly configured; its findings do not prove that hardware works.
- For login problems, use a text console and inspect `systemctl status greetd.service` and `journalctl -b -u greetd.service`.
- For broader session errors, inspect `journalctl -b` and look for Mist, labwc, Mako, or swayidle messages. Mist also captures session-process output in `$XDG_STATE_HOME/mist/session.log` (normally `~/.local/state/mist/session.log`) with owner-only permissions; the previous log is rotated at session startup if it exceeds 1 MiB. If the Mist shell exits unexpectedly, the session launcher retries it once after a one-second delay; a second failure ends the session instead of creating a restart loop. Missing notification, PolicyKit, or idle-lock helpers are also logged as warnings.
- Keep a working text-console login available until the graphical login has been tested.
- To undo a completed Mist installation, follow the recovery and uninstall procedure in [INSTALL.md](INSTALL.md). Do not remove the install-state file to bypass recovery checks until the partial system changes have been reviewed.

## Open maintenance work

The target Debian installation and its APT sources must be checked against current Debian security-update guidance before sign-off. Automatic updates, reboot policy, and update notifications are not enabled by Mist; decide those policies for the target computers and record the decision in `DESKTOP_FEATURE_CHECKLIST.md`.
