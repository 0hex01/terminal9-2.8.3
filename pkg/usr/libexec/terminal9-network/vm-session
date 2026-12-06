#!/usr/bin/python3 -I
"""Launch a headless Debian VM in a Terminal9 pane."""
import hashlib
import fcntl
import json
import os
from pathlib import Path
import re
import selectors
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import urllib.request


IMAGE_NAME = "debian-13-genericcloud-amd64.qcow2"
IMAGE_ROOT = "https://cloud.debian.org/images/cloud/trixie/latest"
PREPARED_NAME = "terminal9-debian13-headless-v3.qcow2"
INSTANCE_ID = "terminal9-headless-v3"
DISK_NAME = "terminal9-vm-encrypted.qcow2"
LEGACY_DISK_NAME = "terminal9-vm.qcow2"
DISK_SIZE = "24G"
MEMORY_MB = "4096"
CPUS = "2"
READY_MARKER = "TERMINAL9_VM_READY"
CONTROL_PORT = "/dev/virtio-ports/org.terminal9.control"
PAUSE_TAG = "terminal9-migration-v2"
PAUSE_REQUEST = ".terminal9-vmpause-request"
SUSPENDED_MARKER = ".terminal9-vm-suspended"
STATE_FILE = ".terminal9-vm-state.enc"
SECRET_ID = "terminal9-vm-key"
CONTROL_CODES = {
    "clear": b"C", "save": b"V", "open": b"O", "delete": b"D",
    "vm-open": b"Q", "vm-delete": b"X",
    "vm-pause": b"U",
    "private-on": b"P", "private-off": b"p", "private-status": b"?",
}

GUEST_CONTROL = r"""#!/usr/bin/python3
import os
import sys

commands = {
    "9clear": {"": "clear"},
    "9save": {"": "save"},
    "9open": {"": "open"},
    "9delete": {"": "delete"},
    "9vmopen": {"": "vm-open"},
    "9vmdelete": {"": "vm-delete"},
    "9vmpause": {"": "vm-pause"},
    "9private": {"on": "private-on", "off": "private-off",
                 "status": "private-status"},
}
name = os.path.basename(sys.argv[0])
args = commands.get(name)
action = sys.argv[1] if len(sys.argv) == 2 else ""
if args is None or action not in args or len(sys.argv) > 2:
    options = "|".join(arg for arg in args or {} if arg)
    sys.exit("Usage: " + name + (" " + options if options else ""))
fd = os.open("/dev/virtio-ports/org.terminal9.control", os.O_RDWR | os.O_NOCTTY)
try:
    os.write(fd, (args[action] + "\n").encode())
    response = bytearray()
    while not response.endswith(b"\n"):
        data = os.read(fd, 1)
        if not data:
            raise OSError("Terminal9 host-control channel closed")
        response.extend(data)
    print(response.decode(errors="replace").strip())
finally:
    os.close(fd)
"""


def require_tool(name):
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"required VM tool is missing: {name}")
    return path


def vm_data_dir():
    root = os.environ.get("XDG_DATA_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "share")
    path = os.path.abspath(os.path.join(root, "terminal9", "vm", "debian-13"))
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def fetch(url, destination):
    request = urllib.request.Request(url, headers={"User-Agent": "Terminal9/2.8.3 VM setup"})
    with urllib.request.urlopen(request, timeout=60) as response, open(destination, "wb") as output:
        shutil.copyfileobj(response, output, length=1024 * 1024)


def download_verified_image(target_dir):
    image = os.path.join(target_dir, IMAGE_NAME)
    if os.path.isfile(image) and os.path.getsize(image) > 100 * 1024 * 1024:
        return image

    with tempfile.TemporaryDirectory(prefix=".download-", dir=target_dir) as tmp:
        sums = os.path.join(tmp, "SHA512SUMS")
        partial = os.path.join(tmp, IMAGE_NAME)
        fetch(f"{IMAGE_ROOT}/SHA512SUMS", sums)
        with open(sums, encoding="ascii") as handle:
            manifest = handle.read()
        match = re.search(
            rf"^([0-9a-fA-F]{{128}})\s+\*?{re.escape(IMAGE_NAME)}$",
            manifest, re.MULTILINE,
        )
        if not match:
            raise RuntimeError("Debian SHA512SUMS does not list the selected cloud image")
        expected = match.group(1).lower()
        print(f"Downloading Debian cloud image ({IMAGE_NAME}, about 330 MiB)...", flush=True)
        fetch(f"{IMAGE_ROOT}/{IMAGE_NAME}", partial)
        digest = hashlib.sha512()
        with open(partial, "rb") as image_file:
            for block in iter(lambda: image_file.read(1024 * 1024), b""):
                digest.update(block)
        if digest.hexdigest() != expected:
            raise RuntimeError("Debian cloud image SHA-512 verification failed")
        os.replace(partial, image)
    os.chmod(image, 0o600)
    return image


def ensure_cloud_image(target_dir):
    lock_path = os.path.join(target_dir, ".image-download.lock")
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        image = os.path.join(target_dir, IMAGE_NAME)
        if os.path.isfile(image) and os.path.getsize(image) > 100 * 1024 * 1024:
            print("Debian VM image is already cached.", flush=True)
            return image
        return download_verified_image(target_dir)
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


def cloud_config():
    control = textwrap.indent(GUEST_CONTROL.strip(), "      ")
    return f"""#cloud-config
disable_root: true
ssh_pwauth: false
hostname: terminal9-vm
package_update: true
apt:
  preserve_sources_list: true
users:
  - default
  - name: terminal9
    groups: [adm, sudo]
    shell: /bin/bash
    lock_passwd: true
    sudo: ["ALL=(ALL) NOPASSWD:ALL"]
write_files:
  - path: /etc/systemd/system/serial-getty@ttyS0.service.d/terminal9.conf
    permissions: '0644'
    content: |
      [Service]
      ExecStart=
      ExecStart=-/sbin/agetty --autologin terminal9 --noclear %I 115200
  - path: /etc/udev/rules.d/99-terminal9-vm-control.rules
    permissions: '0644'
    content: |
      SUBSYSTEM=="virtio-ports", GROUP="terminal9", MODE="0660"
  - path: /etc/apt/sources.list.d/debian.sources
    permissions: '0644'
    content: |
      Types: deb
      URIs: http://deb.debian.org/debian
      Suites: trixie trixie-updates
      Components: main contrib non-free non-free-firmware
      Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

      Types: deb
      URIs: http://security.debian.org/debian-security
      Suites: trixie-security
      Components: main contrib non-free non-free-firmware
      Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
  - path: /home/terminal9/.bash_logout
    owner: terminal9:terminal9
    defer: true
    permissions: '0600'
    content: |
      if [ "$(/usr/bin/tty 2>/dev/null)" = "/dev/ttyS0" ]; then
        /usr/bin/sudo /usr/sbin/poweroff
      fi
  - path: /home/terminal9/.bashrc
    owner: terminal9:terminal9
    defer: true
    append: true
    permissions: '0644'
    content: |
      if [[ $- == *i* ]]; then
        PS1='\\u@\\h:$PWD\\$ '
        if [ -z "$TERMINAL9_VM_WELCOME_SHOWN" ]; then
          export TERMINAL9_VM_WELCOME_SHOWN=1
          printf '\\nTerminal9 Debian VM\\nHome: %s\\n' "$HOME"
          printf 'Default folders: Documents Downloads Projects Workspace\\n'
          printf 'Run pwd and ls -la to inspect paths. Before installing packages, run: sudo apt update\\n\\n'
          ls -1 "$HOME"
        fi
      fi
  - path: /home/terminal9/README.txt
    owner: terminal9:terminal9
    defer: true
    permissions: '0644'
    content: |
      Terminal9 Debian VM

      Home directory: /home/terminal9
      Default folders: Documents, Downloads, Projects, Workspace
      The shell prompt displays the full current directory.

      Before installing packages, run:
        sudo apt update
        sudo apt install PACKAGE

      Inspect the current directory with pwd and ls -la. No host folders are mounted.
  - path: /usr/local/bin/terminal9-vm-control
    permissions: '0755'
    content: |
{control}
runcmd:
  - [systemctl, daemon-reload]
  - [systemctl, enable, serial-getty@ttyS0.service]
  - [bash, -lc, "for c in 9clear 9save 9open 9delete 9vmopen 9vmdelete 9vmpause 9private; do ln -sf /usr/local/bin/terminal9-vm-control /usr/local/bin/$c; done"]
  - [bash, -lc, "udevadm control --reload-rules; udevadm trigger --subsystem-match=virtio-ports"]
  - [mkdir, -p, /home/terminal9/Documents, /home/terminal9/Downloads, /home/terminal9/Projects, /home/terminal9/Workspace]
  - [chown, -R, terminal9:terminal9, /home/terminal9]
  - [bash, -lc, "echo {READY_MARKER} >/dev/ttyS0; sleep 1; /usr/sbin/poweroff"]
"""


def network_config():
    return """version: 2
renderer: networkd
ethernets:
  terminal9-uplink:
    match:
      name: "en*"
    dhcp4: true
    dhcp6: false
"""


def qemu_accel(mode=None):
    mode = mode or ("kvm" if os.access("/dev/kvm", os.R_OK | os.W_OK) else "tcg")
    if mode == "kvm":
        return ["-machine", "q35,accel=kvm", "-cpu", "host"]
    if mode == "tcg":
        return ["-machine", "q35,accel=tcg", "-cpu", "max"]
    raise RuntimeError("saved VM state has an unsupported QEMU accelerator")


def qemu_base_args(name, disk, seed=None, accel_mode=None, key_file=None,
                   incoming=None):
    args = [
        require_tool("qemu-system-x86_64"), *qemu_accel(accel_mode),
        "-m", MEMORY_MB, "-smp", CPUS, "-name", name,
    ]
    if key_file:
        args.extend(["-object", f"secret,id={SECRET_ID},file={key_file}"])
    drive = f"file={disk},if=virtio,format=qcow2,cache=none"
    if key_file:
        drive += f",encrypt.key-secret={SECRET_ID}"
    args.extend([
        "-drive", drive,
        "-nic", "user,model=virtio-net-pci,restrict=off",
        "-display", "none",
        "-chardev", "stdio,id=serial0,signal=off",
        "-serial", "chardev:serial0", "-monitor", "none",
        "-no-reboot",
    ])
    if incoming:
        args.extend(["-incoming", incoming])
    if seed:
        args.extend(["-drive", f"file={seed},media=cdrom,readonly=on"])
    return args


def prepare_base(target_dir):
    prepared = os.path.join(target_dir, PREPARED_NAME)
    if os.path.isfile(prepared) and os.path.getsize(prepared) > 100 * 1024 * 1024:
        return prepared
    qemu_img = require_tool("qemu-img")
    iso_tool = require_tool("genisoimage")
    base = ensure_cloud_image(target_dir)
    with tempfile.TemporaryDirectory(prefix=".provision-", dir=target_dir) as tmp:
        overlay = os.path.join(tmp, "prepared.qcow2")
        seed = os.path.join(tmp, "seed.iso")
        user_data = os.path.join(tmp, "user-data")
        meta_data = os.path.join(tmp, "meta-data")
        net_data = os.path.join(tmp, "network-config")
        Path(user_data).write_text(cloud_config(), encoding="utf-8")
        Path(meta_data).write_text(
            f"instance-id: {INSTANCE_ID}\nlocal-hostname: terminal9-vm\n",
            encoding="ascii",
        )
        Path(net_data).write_text(network_config(), encoding="ascii")
        subprocess.run([
            iso_tool, "-output", seed, "-volid", "cidata", "-joliet", "-rock",
            user_data, meta_data, net_data,
        ], check=True, stdout=subprocess.DEVNULL)
        subprocess.run([
            qemu_img, "create", "-f", "qcow2", "-F", "qcow2", "-b", base,
            overlay, DISK_SIZE,
        ], check=True, stdout=subprocess.DEVNULL)
        command = qemu_base_args("terminal9-vm-provision", overlay, seed)
        process = subprocess.Popen(command, stdin=None, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, bufsize=1)
        ready = False
        deadline = time.monotonic() + 600
        try:
            assert process.stdout is not None
            selector = selectors.DefaultSelector()
            selector.register(process.stdout, selectors.EVENT_READ)
            while process.poll() is None and time.monotonic() < deadline:
                for key, _ in selector.select(timeout=1):
                    line = key.fileobj.readline()
                    if line:
                        sys.stdout.write(line)
                        sys.stdout.flush()
                        ready = ready or READY_MARKER in line
            selector.close()
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
                raise RuntimeError("Debian VM provisioning timed out")
            if process.returncode != 0 or not ready:
                raise RuntimeError("Debian VM provisioning failed before the ready marker")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        subprocess.run([qemu_img, "check", overlay], check=True,
                       stdout=subprocess.DEVNULL)
        os.replace(overlay, prepared)
    os.chmod(prepared, 0o400)
    return prepared


def _check_encrypted_disk(disk, key_file):
    subprocess.run([
        require_tool("qemu-img"), "check", "--object",
        f"secret,id={SECRET_ID},file={key_file}", "--image-opts",
        f"driver=qcow2,file.filename={disk},encrypt.key-secret={SECRET_ID}",
    ], check=True, stdout=subprocess.DEVNULL)


def _encrypt_legacy_disk(legacy, encrypted, workspace, key_file):
    if os.path.exists(os.path.join(workspace, SUSPENDED_MARKER)):
        raise RuntimeError(
            "this legacy VM has an older suspended-state marker; resume it before encrypting")
    vm_message("Terminal9: encrypting this legacy VM disk; the original remains as an "
               "unencrypted backup.")
    with tempfile.TemporaryDirectory(prefix=".terminal9-encrypt-", dir=workspace) as temp:
        migrated = os.path.join(temp, DISK_NAME)
        subprocess.run([
            require_tool("qemu-img"), "convert", "-p", "--object",
            f"secret,id={SECRET_ID},file={key_file}", "-f", "qcow2", "-O", "qcow2",
            "-o", f"encrypt.format=luks,encrypt.key-secret={SECRET_ID}",
            legacy, migrated,
        ], check=True)
        _check_encrypted_disk(migrated, key_file)
        os.chmod(migrated, 0o600)
        os.replace(migrated, encrypted)
    vm_message("Terminal9: encrypted VM is ready. Remove the plaintext backup only "
               "after confirming this copy works.")


def create_overlay(prepared, workspace, key_file):
    os.makedirs(workspace, mode=0o700, exist_ok=True)
    os.chmod(workspace, 0o700)
    disk = os.path.join(workspace, DISK_NAME)
    legacy = os.path.join(workspace, LEGACY_DISK_NAME)
    if os.path.isfile(disk):
        return disk
    if os.path.isfile(legacy):
        _encrypt_legacy_disk(legacy, disk, workspace, key_file)
        return disk
    with tempfile.TemporaryDirectory(prefix=".terminal9-disk-", dir=workspace) as temp:
        created = os.path.join(temp, DISK_NAME)
        subprocess.run([
            require_tool("qemu-img"), "create", "--object",
            f"secret,id={SECRET_ID},file={key_file}", "-f", "qcow2",
            "-o", f"encrypt.format=luks,encrypt.key-secret={SECRET_ID}",
            "-F", "qcow2", "-b", prepared, created, DISK_SIZE,
        ], check=True)
        _check_encrypted_disk(created, key_file)
        os.chmod(created, 0o600)
        os.replace(created, disk)
    return disk


def control_bridge(control_socket, pane_socket, stop):
    deadline = time.monotonic() + 20
    while not stop.is_set() and not os.path.exists(control_socket):
        if time.monotonic() >= deadline:
            return
        time.sleep(0.05)
    if stop.is_set():
        return
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as guest:
            guest.settimeout(1)
            guest.connect(control_socket)
            pending = bytearray()
            while not stop.is_set():
                try:
                    data = guest.recv(256)
                except socket.timeout:
                    continue
                if not data:
                    return
                pending.extend(data)
                while b"\n" in pending:
                    raw, _, tail = pending.partition(b"\n")
                    pending = bytearray(tail)
                    code = CONTROL_CODES.get(raw.decode("ascii", errors="ignore").strip())
                    if not code:
                        reply = "Unknown Terminal9 VM control command"
                    else:
                        try:
                            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as pane:
                                pane.settimeout(300)
                                pane.connect(pane_socket)
                                pane.sendall(code)
                                reply = pane.recv(256).decode(errors="replace")
                        except OSError as exc:
                            reply = f"Terminal9 host control failed: {exc}"
                    guest.sendall(reply.replace("\n", " ").encode() + b"\n")
    except OSError:
        return


def qmp_response(reader):
    while line := reader.readline():
        response = json.loads(line)
        if "error" in response:
            raise RuntimeError(f"QEMU monitor error: {response['error']}")
        if "return" in response:
            return response["return"]
    raise RuntimeError("QEMU monitor closed before replying")


def qmp_call(qmp_socket, command, arguments=None):
    deadline = time.monotonic() + 5
    while True:
        monitor = None
        try:
            monitor = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            monitor.settimeout(3)
            monitor.connect(qmp_socket)
            break
        except OSError:
            if monitor is not None:
                monitor.close()
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)

    with monitor, monitor.makefile("r", encoding="utf-8") as reader:
        greeting = json.loads(reader.readline())
        if "QMP" not in greeting:
            raise RuntimeError("QEMU monitor returned an invalid greeting")
        monitor.sendall(b'{"execute":"qmp_capabilities"}\r\n')
        qmp_response(reader)
        request = {"execute": command}
        if arguments is not None:
            request["arguments"] = arguments
        monitor.sendall(json.dumps(request).encode("utf-8") + b"\r\n")
        return qmp_response(reader)


def qmp_hmp(qmp_socket, command_line, ignore_missing=False):
    result = qmp_call(qmp_socket, "human-monitor-command",
                      {"command-line": command_line})
    if isinstance(result, str) and result.lower().startswith("error"):
        if ignore_missing and ("not found" in result.lower() or
                               "does not exist" in result.lower()):
            return result
        raise RuntimeError(f"QEMU monitor command failed: {result}")
    return result


def request_guest_powerdown(qmp_socket):
    qmp_call(qmp_socket, "system_powerdown")


def write_state_marker(workspace, name, content):
    path = os.path.join(workspace, name)
    fd, temporary = tempfile.mkstemp(prefix=".terminal9-state-", dir=workspace)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as marker:
            marker.write(content)
            marker.flush()
            os.fsync(marker.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(workspace, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def read_suspended_state(workspace):
    marker = os.path.join(workspace, SUSPENDED_MARKER)
    if not os.path.isfile(marker):
        return None
    try:
        state = json.loads(Path(marker).read_text(encoding="ascii"))
        if (state.get("version") != 2 or state.get("tag") != PAUSE_TAG or
                state.get("accel") not in ("kvm", "tcg") or
                not os.path.isfile(os.path.join(workspace, STATE_FILE))):
            raise RuntimeError("saved VM state marker is invalid")
        return state
    except (OSError, ValueError, AttributeError) as exc:
        raise RuntimeError(f"could not read saved VM state marker: {exc}") from exc


def state_crypto_uri(action, workspace, key_file):
    helper = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "vm-state-crypt.py")
    if not os.path.isfile(helper):
        helper = "/usr/libexec/terminal9-network/vm-state-crypt"
    command = [
        "/usr/bin/python3", "-I", helper, action, "--key-file", key_file,
        "--path", os.path.join(workspace, STATE_FILE),
    ]
    return "exec:" + shlex.join(command)


def resume_suspended_vm(process, qmp_socket, workspace, state):
    marker = os.path.join(workspace, SUSPENDED_MARKER)
    try:
        deadline = time.monotonic() + 600
        while True:
            if process.poll() is not None:
                raise RuntimeError("QEMU exited before loading the saved VM state")
            status = qmp_call(qmp_socket, "query-status")
            if status.get("status") not in ("prelaunch", "inmigrate"):
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("timed out loading the saved VM state")
            time.sleep(0.1)
        if not status.get("running"):
            qmp_call(qmp_socket, "cont")
        os.unlink(marker)
        os.unlink(os.path.join(workspace, STATE_FILE))
        vm_message("Terminal9: resumed the paused VM state.")
    except (OSError, RuntimeError, ValueError) as exc:
        try:
            qmp_call(qmp_socket, "quit")
        except (OSError, RuntimeError, ValueError):
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        raise RuntimeError(f"could not resume paused VM state: {exc}") from exc


def wait_for_migration(qmp_socket, process, timeout=600):
    deadline = time.monotonic() + timeout
    while True:
        if process.poll() is not None:
            raise RuntimeError("QEMU exited while saving VM state")
        status = qmp_call(qmp_socket, "query-migrate")
        phase = status.get("status")
        if phase == "completed":
            return
        if phase in ("failed", "cancelled"):
            raise RuntimeError(status.get("error-desc") or
                               f"QEMU migration {phase}")
        if time.monotonic() >= deadline:
            raise RuntimeError("timed out saving VM state")
        time.sleep(0.25)


def pause_vm(process, qmp_socket, workspace, accel_mode, key_file):
    request = os.path.join(workspace, PAUSE_REQUEST)
    try:
        os.unlink(request)
        qmp_call(qmp_socket, "stop")
        marker_data = json.dumps({
            "version": 2, "tag": PAUSE_TAG, "accel": accel_mode,
        }) + "\n"
        write_state_marker(workspace, SUSPENDED_MARKER, marker_data)
        qmp_call(qmp_socket, "migrate", {
            "uri": state_crypto_uri("encrypt", workspace, key_file),
        })
        wait_for_migration(qmp_socket, process)
    except (OSError, RuntimeError, ValueError) as exc:
        try:
            qmp_call(qmp_socket, "migrate_cancel")
        except (OSError, RuntimeError, ValueError):
            pass
        try:
            qmp_call(qmp_socket, "cont")
        except (OSError, RuntimeError, ValueError):
            pass
        for name in (SUSPENDED_MARKER, STATE_FILE):
            try:
                os.unlink(os.path.join(workspace, name))
            except OSError:
                pass
        vm_message(f"Terminal9 VM: pause failed; VM remains active: {exc}")
        return False

    try:
        qmp_call(qmp_socket, "quit")
    except (OSError, RuntimeError, ValueError):
        pass
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    vm_message("Terminal9: VM state saved; use 9vmopen to resume.")
    return True


def vm_message(message):
    try:
        print(message, file=sys.stderr, flush=True)
    except OSError:
        pass


def _helper_path(source_name, installed_name):
    local = os.path.join(os.path.dirname(os.path.abspath(__file__)), source_name)
    if os.path.isfile(local):
        return local
    installed = os.path.join("/usr/libexec/terminal9-network", installed_name)
    if os.path.isfile(installed):
        return installed
    raise RuntimeError(f"Terminal9 helper is missing: {installed_name}")


def _root_owned_key_helper():
    candidates = (
        "/usr/libexec/terminal9-network/vm-key-helper",
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "vm-key-helper.py"),
    )
    for candidate in candidates:
        try:
            info = os.stat(candidate, follow_symlinks=False)
        except OSError:
            continue
        if (stat.S_ISREG(info.st_mode) and info.st_uid == 0 and
                not (info.st_mode & 0o022)):
            return candidate
    raise RuntimeError("a root-owned VM key helper is missing; reinstall Terminal9")


def unlock_vm_key():
    helper = _root_owned_key_helper()
    askpass = _helper_path("askpass.py", "askpass")
    env = os.environ.copy()
    env["SUDO_ASKPASS"] = askpass
    env["TERMINAL9_ASKPASS_TITLE"] = "Unlock Terminal9 VM"
    env["TERMINAL9_ASKPASS_NOTICE"] = (
        "sudo releases the VM's root-owned encryption key; Terminal9 does not store your password.")
    prompt = "Enter the password required by sudo to unlock the VM disk:"
    try:
        probe = subprocess.run(
            ["/usr/bin/sudo", "-n", "-k", "--", "/usr/bin/true"],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=15,
        )
        if probe.returncode == 0:
            raise RuntimeError("sudo does not require a password here; Terminal9 cannot verify one")
        result = subprocess.run(
            ["/usr/bin/sudo", "-A", "-k", "-p", prompt, "--", helper, "export-key"],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=180,
        )
    finally:
        cleared = subprocess.run(
            ["/usr/bin/sudo", "-k"], stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
        if cleared.returncode != 0:
            raise RuntimeError("could not clear the sudo timestamp after VM unlock")
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(detail or "sudo could not unlock the VM disk")
    key = result.stdout
    if len(key) != 64 or any(c not in b"0123456789abcdef" for c in key):
        raise RuntimeError("sudo returned an invalid VM disk key")
    fd, key_file = tempfile.mkstemp(prefix="terminal9-vm-key-", dir="/dev/shm")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as output:
            output.write(key)
            output.flush()
            os.fsync(output.fileno())
    except BaseException:
        try:
            os.unlink(key_file)
        except OSError:
            pass
        raise
    return key_file


def clear_vm_key(key_file):
    try:
        os.unlink(key_file)
    except OSError:
        pass


def stop_qemu_cleanly(process, qmp_socket):
    if process.poll() is not None:
        return process.returncode
    try:
        request_guest_powerdown(qmp_socket)
    except (OSError, RuntimeError, ValueError) as exc:
        vm_message(f"Terminal9 VM: graceful shutdown request failed: {exc}")
    try:
        return process.wait(timeout=45)
    except subprocess.TimeoutExpired:
        vm_message("Terminal9 VM: guest did not power off; stopping QEMU.")
        process.terminate()
        try:
            return process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            return process.wait()


def run_vm_with_key(key_file):
    for tool in ("qemu-img", "qemu-system-x86_64"):
        require_tool(tool)
    target_dir = vm_data_dir()
    prepared = prepare_base(target_dir)
    workspace = os.environ.get("TERMINAL9_VM_DIR")
    if not workspace:
        raise RuntimeError("VM workspace is missing; start this session with 9vm")
    workspace = os.path.realpath(workspace)
    vm_root = os.path.realpath(os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"),
        "terminal9", "vms",
    ))
    if os.path.commonpath((workspace, vm_root)) != vm_root:
        raise RuntimeError("refusing a VM workspace outside Terminal9's VM data directory")
    disk = create_overlay(prepared, workspace, key_file)
    pause_request = os.path.join(workspace, PAUSE_REQUEST)
    suspended_state = read_suspended_state(workspace)
    suspended = suspended_state is not None
    accel_mode = (suspended_state["accel"] if suspended else
                  ("kvm" if os.access("/dev/kvm", os.R_OK | os.W_OK) else "tcg"))
    if os.path.exists(pause_request):
        os.unlink(pause_request)
    runtime = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    bridge_dir = tempfile.mkdtemp(prefix="t9vm-", dir=runtime)
    os.chmod(bridge_dir, 0o700)
    control_socket = os.path.join(bridge_dir, "control.sock")
    qmp_socket = os.path.join(bridge_dir, "qmp.sock")
    pane_socket = os.environ.get("TERMINAL9_PANE_SOCKET")
    if not pane_socket:
        raise RuntimeError("VM pane is missing its host-control endpoint")
    stop = threading.Event()
    bridge = threading.Thread(
        target=control_bridge, args=(control_socket, pane_socket, stop), daemon=True)
    bridge.start()
    incoming = (state_crypto_uri("decrypt", workspace, key_file)
                if suspended else None)
    command = qemu_base_args("terminal9-vm", disk, accel_mode=accel_mode,
                             key_file=key_file, incoming=incoming)
    command.extend([
        "-qmp", f"unix:{qmp_socket},server=on,wait=off",
        "-device", "virtio-serial-pci",
        "-chardev", f"socket,id=t9control,path={control_socket},server=on,wait=off",
        "-device", "virtserialport,chardev=t9control,name=org.terminal9.control",
    ])
    print("Terminal9: starting a headless Debian VM; type exit to shut it down.",
          flush=True)
    shutdown_requested = threading.Event()
    def request_shutdown(_signum, _frame):
        shutdown_requested.set()

    previous_handlers = {}
    for signum in (signal.SIGHUP, signal.SIGTERM):
        previous_handlers[signum] = signal.signal(signum, request_shutdown)
    process = None
    try:
        process = subprocess.Popen(command, start_new_session=True)
        if suspended:
            resume_suspended_vm(process, qmp_socket, workspace, suspended_state)
        pause_pending_since = None
        while process.poll() is None:
            if shutdown_requested.wait(0.25) or not os.path.exists(pane_socket):
                return stop_qemu_cleanly(process, qmp_socket)
            if os.path.isfile(pause_request):
                if pause_pending_since is None:
                    pause_pending_since = time.monotonic()
                elif time.monotonic() - pause_pending_since >= 0.5:
                    if pause_vm(process, qmp_socket, workspace, accel_mode, key_file):
                        return process.returncode
                    pause_pending_since = None
            else:
                pause_pending_since = None
        return process.returncode
    finally:
        if process is not None and process.poll() is None:
            stop_qemu_cleanly(process, qmp_socket)
        stop.set()
        bridge.join(timeout=2)
        shutil.rmtree(bridge_dir, ignore_errors=True)
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)


def run_vm():
    key_file = unlock_vm_key()
    try:
        return run_vm_with_key(key_file)
    finally:
        clear_vm_key(key_file)


def main():
    try:
        if sys.argv[1:] == ["--prefetch-image"]:
            ensure_cloud_image(vm_data_dir())
            print("Debian VM cloud image is ready.", flush=True)
            return
        if len(sys.argv) != 1:
            raise RuntimeError("usage: vm-session.py [--prefetch-image]")
        raise SystemExit(run_vm())
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        print(f"Terminal9 VM: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
