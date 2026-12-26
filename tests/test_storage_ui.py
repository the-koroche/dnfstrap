from __future__ import annotations

import json

from dnfstrap import storage_ui


def test_physical_disk_scan_uses_logged_command_runner(monkeypatch):
    commands = []

    def fake_run(command, **kwargs):
        commands.append(command)
        return type("Result", (), {
            "stdout": json.dumps({
                "blockdevices": [{
                    "name": "sda",
                    "path": "/dev/sda",
                    "type": "disk",
                    "size": 1000,
                    "model": "Test disk",
                    "tran": "sata",
                    "rm": False,
                    "ro": False,
                }]
            })
        })()

    monkeypatch.setattr(storage_ui, "run_command", fake_run)

    disks = storage_ui.scan_physical_disks()

    assert commands and commands[0][0] == "lsblk"
    assert disks[0][1] == "/dev/sda"


def test_disk_layout_keeps_raw_byte_size(monkeypatch):
    payload = {
        "blockdevices": [{
            "name": "sda",
            "path": "/dev/sda",
            "type": "disk",
            "size": 1000,
            "log-sec": 4096,
            "children": [{
                "name": "sda1",
                "path": "/dev/sda1",
                "type": "part",
                "size": 400,
                "fstype": "ext4",
                "mountpoints": ["/"],
            }],
        }]
    }

    def fake_run(command, **kwargs):
        assert command[0] == "lsblk"
        return type("Result", (), {"stdout": json.dumps(payload)})()

    monkeypatch.setattr(storage_ui, "run_command", fake_run)

    layout = storage_ui.scan_disk_layout("/dev/sda")

    assert layout[0]["size_bytes"] == 1000
    assert layout[0]["sector_size"] == 4096
    assert layout[1]["size_bytes"] == 400
    assert layout[1]["parent"] == "/dev/sda"
