#!/usr/bin/python3
"""Keep the rootless RAM broker exception narrow."""
import os
import struct
import sys
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from network.launch import trusted_broker_peer
from network import launch
from network.policy import Gate


def main():
    assert trusted_broker_peer(123, 0)

    with open("/proc/sys/kernel/overflowuid", encoding="ascii") as handle:
        overflow_uid = int(handle.read())
    with patch("network.launch.trusted_systemd_socket_peer", return_value=True):
        assert trusted_broker_peer(1, overflow_uid)
        assert not trusted_broker_peer(2, overflow_uid)
        assert not trusted_broker_peer(1, overflow_uid + 1)
    with patch("network.launch.trusted_systemd_socket_peer", return_value=False):
        assert not trusted_broker_peer(1, overflow_uid)

    assert launch.cgroup_payload(42, ram_mode=False) == b"L" + struct.pack("<Q", 42)
    assert launch.cgroup_payload(42, ram_mode=True) == b"R" + struct.pack("<Q", 42)
    assert launch.vm_payload(42) == b"V" + struct.pack("<Q", 42)
    assert Gate(Mock()).enabled
    ram_gate = Gate(Mock(), enabled=False)
    assert not ram_gate.enabled
    packet = Mock()
    ram_gate.packet(packet)
    packet.accept.assert_called_once()
    packet.drop.assert_not_called()
    vm_gate = Gate(Mock(), enabled=False)
    assert not vm_gate.enabled
    packet = Mock()
    vm_gate.packet(packet)
    packet.accept.assert_called_once()
    packet.drop.assert_not_called()

    print("PASS: only root or a verified systemd socket peer in RAM userns is trusted")
    print("PASS: RAM and VM panes request broker-scoped network-on mode without approval prompts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
