# Terminal9 virtual machine

`9vm` replaces the current pane with a headless Debian 13 virtual machine.
The guest's serial console runs in the pane; QEMU has no graphical display,
desktop session, or host display integration. This is separate from
`9sandbox`, which remains the offline bubblewrap sandbox described in
[SANDBOX.md](SANDBOX.md).

## First launch

On each regular Terminal9 startup, a background check looks for the Debian
cloud image. If it is missing, Terminal9 downloads and SHA-512-verifies it
without blocking the window. This contacts `cloud.debian.org` over HTTPS; if
the download fails, Terminal9 still opens and retries on a later startup.
RAM sessions skip the check. Guest provisioning happens the first time `9vm`
is started.

Terminal9 downloads Debian's generic-cloud qcow2 image and verifies it against
Debian's published SHA-512 manifest. Cloud-init prepares a guest with a
`terminal9` account, passwordless `sudo`, serial auto-login, and Terminal9's
restricted host-control commands. The image download is about 330 MiB and may
take several minutes.

The prepared guest configures DHCP on its QEMU network interface and installs
Debian 13's standard deb822 sources in
`/etc/apt/sources.list.d/debian.sources`. Cloud-init refreshes package indexes
during provisioning. The `terminal9` home is `/home/terminal9`, with
`Documents`, `Downloads`, `Projects`, and `Workspace` directories; a welcome
note is in `~/README.txt`, and the shell prompt shows the full current path.
If the VM was provisioned offline or package indexes are stale, run
`sudo apt update` before `sudo apt install PACKAGE`.

Before QEMU starts, the root-owned disk-key helper requests a fresh password
through the host's `sudo` policy using the masked askpass dialog. The password
is sent only to `sudo` and is not stored by Terminal9. The sudo timestamp is
cleared immediately after unlocking. Passwordless sudo is rejected.

The VM uses 4 GiB of guest RAM and a 24 GiB virtual disk. It uses KVM when
available and falls back to slower QEMU software emulation. Install the
`qemu-system-x86`, `qemu-utils`, `genisoimage`, and `ca-certificates` packages
on the host; the Terminal9 Debian package declares these dependencies.

## Virtual disks

The verified Debian image and prepared headless base are stored under
`~/.local/share/terminal9/vm/debian-13/` (or
`$XDG_DATA_HOME/terminal9/vm/debian-13/`). Each VM gets a separate qcow2
copy-on-write disk in `~/.local/share/terminal9/vms/`.

- Unsaved VM workspaces are discarded when the pane closes.
- Run `9save` in the guest to open the name/overwrite dialog and keep its disk.
- Run `9open` in a VM pane to select a different saved VM.
- Run `9vmopen` from any pane to start a saved VM directly.
- Run `9vmpause` inside a saved VM to save RAM/device state, stop QEMU, and
  return to a regular pane. Run `9save` first for an unsaved VM. `9vmopen`
  resumes the paused state.
- Run `9delete` in a VM or `9vmdelete` from any pane to delete a saved disk,
  after confirmation.

VM overlays use QEMU's LUKS encryption. A root-owned per-user key is released
through sudo before QEMU starts; the key is held in `/dev/shm` only while the
VM runs. Legacy plaintext disks are copied to an encrypted disk on first open.
The original remains as an unencrypted backup; remove it only after verifying
the encrypted copy. The per-user key is stored under `/var/lib/terminal9`;
back it up securely because losing it makes encrypted VM disks and pause
states unrecoverable.

`9vmpause` stores RAM/device state as an authenticated AES-GCM migration stream
in the VM workspace. It uses the same per-user key, so secrets that existed
only in guest memory are encrypted at rest too. The key is on the host, so this
does not protect against root access or offline theft of an unencrypted host
filesystem. Use full-disk encryption for that threat. After resuming, network
connections may need to be re-established because host-side NAT connections
are not preserved. Older saved VM guests do not gain the `9vmpause` command
automatically.
The prepared cloud-init base is versioned; new VMs get the current guest
commands, while existing saved VM disks are not modified automatically.

Typing `exit` at the guest's serial login shuts down the VM and replaces the
pane with a fresh regular shell. Closing the pane/window requests a guest
powerdown over a private local QMP socket; QEMU is isolated from the terminal's
process group so pane hangup cannot immediately kill it. If the guest does not
respond within 45 seconds, Terminal9 uses a termination fallback. Only saved
VM workspaces remain.
`Ctrl+C` is passed through the serial console to interrupt the foreground guest
program; it does not quit QEMU. At an idle shell prompt it clears the current
input line and leaves the VM running.

## Networking and host boundary

The guest uses QEMU user-mode NAT with outbound networking enabled by default.
There are no inbound port forwards. The host QEMU process remains in Terminal9's
per-pane network cgroup, which blocks non-loopback inbound connections. Network
requests and their remote effects are not rolled back when the VM exits. As
with any networked guest, it can contact reachable services through its
user-mode NAT gateway.

The VM does not mount host directories, the user's home, display sockets, or
desktop session sockets. Files written to a saved VM disk persist in that VM;
they do not modify host files. This is a VM boundary, not protection against
host compromise through a QEMU or kernel vulnerability.

Guest GUI applications have no display to attach to and will not be shown.
