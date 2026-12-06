#!/usr/bin/python3
"""Unit checks for the headless VM image configuration and QEMU command."""
import importlib.util
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
from contextlib import redirect_stdout
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "terminal9_vm_session", ROOT / "network" / "vm-session.py")
vm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vm)

config = vm.cloud_config().lower()
assert "terminal9" in config and "nopasswd" in config
assert "serial-getty@ttys0" in config and "agetty --autologin terminal9" in config
assert "org.terminal9.control" in config and "terminal9-vm-control" in config
assert "xfce" not in config and "lightdm" not in config
assert "terminal9_vm_ready" in config
assert "package_update: true" in config
assert "9vmpause" in config
assert "preserve_sources_list: true" in config
assert "http://deb.debian.org/debian" in config
assert "http://security.debian.org/debian-security" in config
assert "suites: trixie trixie-updates" in config
assert "suites: trixie-security" in config
assert "home: %s" in config and "ps1='\\u@\\h:$pwd\\$ '" in config
assert all(name in config for name in ("documents", "downloads", "projects", "workspace"))
assert "sudo apt update" in config and "sudo apt install package" in config
net_config = vm.network_config().lower()
assert "renderer: networkd" in net_config
assert 'name: "en*"' in net_config and "dhcp4: true" in net_config
assert vm.PREPARED_NAME.endswith("-v3.qcow2")
assert vm.INSTANCE_ID == "terminal9-headless-v3"
assert vm.CONTROL_CODES["vm-pause"] == b"U"
assert vm.PAUSE_TAG == "terminal9-migration-v2"

test_key = "/dev/shm/terminal9-test-key"
with patch.object(vm, "require_tool", side_effect=lambda name: f"/usr/bin/{name}"), \
     patch.object(vm.os, "access", return_value=False):
    command = vm.qemu_base_args(
        "test-vm", "/tmp/terminal9-test.qcow2", key_file=test_key)

assert "-display" in command and command[command.index("-display") + 1] == "none"
assert "-nographic" not in command
assert "stdio,id=serial0,signal=off" in command
assert "chardev:serial0" in command
assert command.count("/usr/bin/qemu-system-x86_64") == 1
assert command.count("-machine") == 1
assert "-serial" in command and "chardev:serial0" in command
assert "-nic" in command and "user,model=virtio-net-pci,restrict=off" in command
assert any("format=qcow2" in arg for arg in command)
assert "-object" in command and f"secret,id={vm.SECRET_ID},file={test_key}" in command
assert any(f"encrypt.key-secret={vm.SECRET_ID}" in arg for arg in command)
assert "gtk" not in command
assert "virtio-vga" not in command and "-vga" not in command
assert "encrypted" in vm.DISK_NAME
print("PASS: VM has path-aware Debian guest setup, DHCP/APT, signal-safe serial, and encrypted disks")

with patch.object(vm, "_root_owned_key_helper", return_value="/usr/libexec/vm-key-helper"), \
     patch.object(vm.subprocess, "run", side_effect=[
         Mock(returncode=1),
         Mock(returncode=0, stdout=b"a" * 64, stderr=b""),
         Mock(returncode=0),
     ]) as run:
    key_file = vm.unlock_vm_key()
    assert Path(key_file).read_bytes() == b"a" * 64
    assert run.call_args_list[0].args[0][-2:] == ["--", "/usr/bin/true"]
    unlock_call = run.call_args_list[1]
    assert unlock_call.args[0][-2:] == ["/usr/libexec/vm-key-helper", "export-key"]
    assert unlock_call.args[0][1:3] == ["-A", "-k"]
    assert unlock_call.kwargs["env"]["SUDO_ASKPASS"].endswith("askpass.py")
    assert run.call_args_list[2].args[0] == ["/usr/bin/sudo", "-k"]
    vm.clear_vm_key(key_file)
print("PASS: VM key unlock uses askpass, rejects passwordless sudo, and clears the ticket")

with patch.object(vm, "_root_owned_key_helper", return_value="/usr/libexec/vm-key-helper"), \
     patch.object(vm.subprocess, "run",
                  side_effect=[Mock(returncode=0), Mock(returncode=0)]) as run:
    try:
        vm.unlock_vm_key()
        raise AssertionError("passwordless sudo must not unlock VM disks")
    except RuntimeError as exc:
        assert "does not require a password" in str(exc)
    assert run.call_count == 2

with tempfile.TemporaryDirectory() as directory:
    monitor_path = str(Path(directory) / "qmp.sock")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(monitor_path)
    server.listen(1)
    commands = []

    def qmp_server():
        connection, _ = server.accept()
        with connection, connection.makefile("rwb") as stream:
            stream.write(b'{"QMP":{"version":{},"capabilities":[]}}\r\n')
            stream.flush()
            for _ in range(2):
                commands.append(json.loads(stream.readline())["execute"])
                stream.write(b'{"return":{}}\r\n')
                stream.flush()

    worker = threading.Thread(target=qmp_server)
    worker.start()
    vm.request_guest_powerdown(monitor_path)
    worker.join(timeout=3)
    server.close()
    assert not worker.is_alive()
    assert commands == ["qmp_capabilities", "system_powerdown"]
print("PASS: VM shutdown uses the QMP guest power button")

with tempfile.TemporaryDirectory() as directory:
    (Path(directory) / vm.STATE_FILE).write_bytes(b"state")
    state_data = json.dumps({
        "version": 2, "tag": vm.PAUSE_TAG, "accel": "tcg",
    }) + "\n"
    vm.write_state_marker(directory, vm.SUSPENDED_MARKER, state_data)
    state = vm.read_suspended_state(directory)
    assert state == {"version": 2, "tag": vm.PAUSE_TAG, "accel": "tcg"}
print("PASS: VM suspend marker is written atomically")

with tempfile.TemporaryDirectory() as directory:
    request = Path(directory) / vm.PAUSE_REQUEST
    request.write_text("pause\n")
    commands = []

    class FakeQemu:
        returncode = None

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            self.returncode = 0
            return 0

    process = FakeQemu()

    def fake_qmp_call(_socket, command, arguments=None):
        commands.append(command)
        if command == "migrate":
            (Path(directory) / vm.STATE_FILE).write_bytes(b"encrypted")
        if command == "query-migrate":
            return {"status": "completed"}
        if command == "quit":
            process.returncode = 0
        return {}

    with patch.object(vm, "qmp_call", side_effect=fake_qmp_call), \
         patch.object(vm, "state_crypto_uri", return_value="exec:fake"):
        assert vm.pause_vm(process, "/tmp/qmp.sock", directory, "tcg", test_key)
    assert commands == ["stop", "migrate", "query-migrate", "quit"]
    assert not request.exists()
    assert vm.read_suspended_state(directory) == {
        "version": 2, "tag": vm.PAUSE_TAG, "accel": "tcg"
    }
print("PASS: pause migrates full VM state and exits QEMU")

qemu = shutil.which("qemu-system-x86_64")
qemu_img = shutil.which("qemu-img")
if qemu and qemu_img:
    with tempfile.TemporaryDirectory(prefix="terminal9-vm-legacy-test-") as directory:
        key_file = Path("/dev/shm") / f"terminal9-vm-legacy-key-{Path(directory).name}"
        key_file.write_text(os.urandom(32).hex())
        key_file.chmod(0o600)
        legacy = str(Path(directory) / vm.LEGACY_DISK_NAME)
        encrypted = str(Path(directory) / vm.DISK_NAME)
        subprocess.run([qemu_img, "create", "-f", "qcow2", legacy, "32M"],
                       check=True, stdout=subprocess.DEVNULL)
        before = hashlib.sha256(Path(legacy).read_bytes()).digest()
        vm._encrypt_legacy_disk(legacy, encrypted, directory, str(key_file))
        after = hashlib.sha256(Path(legacy).read_bytes()).digest()
        assert before == after and Path(encrypted).is_file()
        key_file.unlink()
    print("PASS: legacy disk encryption keeps the plaintext original as a backup")

    with tempfile.TemporaryDirectory(prefix="terminal9-vm-encryption-test-") as directory:
        key_file = Path("/dev/shm") / f"terminal9-vm-test-key-{Path(directory).name}"
        key_file.write_text(os.urandom(32).hex())
        key_file.chmod(0o600)
        base = str(Path(directory) / "base.qcow2")
        disk = str(Path(directory) / vm.DISK_NAME)
        pause_request = Path(directory) / vm.PAUSE_REQUEST
        pause_request.write_text("pause\n")
        subprocess.run([qemu_img, "create", "-f", "qcow2", base, "128M"],
                       check=True, stdout=subprocess.DEVNULL)
        disk = vm.create_overlay(base, directory, str(key_file))

        def start_qemu(label, incoming=None):
            qmp_path = str(Path(directory) / f"{label}.qmp")
            control_path = str(Path(directory) / f"{label}.control")
            command = [
                qemu, "-machine", "q35,accel=tcg", "-m", "128", "-smp", "2",
                "-object", f"secret,id={vm.SECRET_ID},file={key_file}",
                "-drive", f"file={disk},if=virtio,format=qcow2,cache=none,"
                          f"encrypt.key-secret={vm.SECRET_ID}",
                "-nic", "user,model=virtio-net-pci,restrict=off",
                "-display", "none", "-chardev", "stdio,id=serial0,signal=off",
                "-serial", "chardev:serial0", "-monitor", "none", "-no-reboot",
                "-device", "virtio-serial-pci", "-chardev",
                f"socket,id=t9control,path={control_path},server=on,wait=off",
                "-device", "virtserialport,chardev=t9control,name=org.terminal9.control",
                "-qmp", f"unix:{qmp_path},server=on,wait=off",
            ]
            if incoming:
                command.extend(["-incoming", incoming])
            process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True)
            return process, qmp_path

        process, monitor_path = start_qemu("save")
        try:
            assert vm.pause_vm(process, monitor_path, directory, "tcg", str(key_file))
            process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)

        process, monitor_path = start_qemu(
            "resume", vm.state_crypto_uri("decrypt", directory, str(key_file)))
        try:
            state = vm.read_suspended_state(directory)
            vm.resume_suspended_vm(process, monitor_path, directory, state)
            assert not (Path(directory) / vm.SUSPENDED_MARKER).exists()
            assert not (Path(directory) / vm.STATE_FILE).exists()
            assert vm.qmp_call(monitor_path, "query-status").get("running")
            vm.qmp_call(monitor_path, "quit")
            process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
        subprocess.run([
            qemu_img, "check", "--object",
            f"secret,id={vm.SECRET_ID},file={key_file}", "--image-opts",
            f"driver=qcow2,file.filename={disk},encrypt.key-secret={vm.SECRET_ID}",
        ], check=True,
                       stdout=subprocess.DEVNULL)
        key_file.unlink()
    print("PASS: encrypted QEMU disk and authenticated migration state resume")
else:
    print("SKIP: QEMU snapshot smoke test (QEMU tools unavailable)")

with tempfile.TemporaryDirectory() as directory:
    cached = Path(directory) / vm.IMAGE_NAME
    with cached.open("wb") as image:
        image.truncate(101 * 1024 * 1024)
    with patch.object(vm, "download_verified_image",
                      side_effect=AssertionError("cached image should not download")):
        assert vm.ensure_cloud_image(directory) == str(cached)

with tempfile.TemporaryDirectory() as directory:
    with patch.object(vm, "download_verified_image",
                      return_value=str(Path(directory) / vm.IMAGE_NAME)) as download:
        assert vm.ensure_cloud_image(directory).endswith(vm.IMAGE_NAME)
        download.assert_called_once_with(directory)

output = io.StringIO()
with patch.object(vm, "vm_data_dir", return_value="/tmp/vm-cache"), \
     patch.object(vm, "ensure_cloud_image") as ensure, \
     patch.object(vm.sys, "argv", ["vm-session.py", "--prefetch-image"]), \
     redirect_stdout(output):
    vm.main()
ensure.assert_called_once_with("/tmp/vm-cache")
assert "ready" in output.getvalue().lower()
print("PASS: startup prefetch reuses an existing image and downloads only when absent")
