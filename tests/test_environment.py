from __future__ import annotations

import subprocess

from dnfstrap.environment import check_environment


def write_os_release(tmp_path, content):
    path = tmp_path / "os-release"
    path.write_text(content, encoding="utf-8")
    return path


def successful_dnf(command, **kwargs):
    assert command == ["/usr/bin/dnf", "--version"]
    assert kwargs["timeout"] == 5
    return subprocess.CompletedProcess(command, 0, stdout="dnf5 5.2.0", stderr="")


def test_accepts_fedora_with_working_dnf(tmp_path):
    path = write_os_release(
        tmp_path,
        'NAME="Fedora Linux"\nID=fedora\nPRETTY_NAME="Fedora Linux 45"\n',
    )

    report = check_environment(
        path,
        which=lambda name: "/usr/bin/dnf" if name == "dnf" else None,
        run=successful_dnf,
    )

    assert report.ok
    assert report.os_id == "fedora"
    assert report.os_name == "Fedora Linux 45"
    assert report.dnf_path == "/usr/bin/dnf"


def test_accepts_rhel_compatible_distribution_from_id_like(tmp_path):
    path = write_os_release(
        tmp_path,
        'NAME="Rocky Linux"\nID=rocky\nID_LIKE="rhel centos fedora"\n',
    )

    report = check_environment(
        path,
        which=lambda _: "/usr/bin/dnf",
        run=successful_dnf,
    )

    assert report.ok


def test_rejects_unsupported_distribution_even_when_dnf_exists(tmp_path):
    path = write_os_release(tmp_path, 'NAME="Ubuntu"\nID=ubuntu\n')

    report = check_environment(
        path,
        which=lambda _: "/usr/bin/dnf",
        run=successful_dnf,
    )

    assert not report.ok
    assert any("Unsupported operating system" in error for error in report.errors)


def test_reports_missing_dnf(tmp_path):
    path = write_os_release(tmp_path, "ID=fedora\n")

    report = check_environment(path, which=lambda _: None)

    assert not report.ok
    assert any("not found in PATH" in error for error in report.errors)


def test_reports_dnf_execution_failure(tmp_path):
    path = write_os_release(tmp_path, "ID=fedora\n")

    def failed_dnf(command, **kwargs):
        return subprocess.CompletedProcess(command, 127, stdout="", stderr="command failed")

    report = check_environment(
        path,
        which=lambda _: "/usr/bin/dnf",
        run=failed_dnf,
    )

    assert not report.ok
    assert any("status 127" in error for error in report.errors)


def test_reports_unreadable_os_release_and_still_checks_dnf(tmp_path):
    missing_path = tmp_path / "missing-os-release"

    report = check_environment(
        missing_path,
        which=lambda _: "/usr/bin/dnf",
        run=successful_dnf,
    )

    assert not report.ok
    assert any("Unable to read" in error for error in report.errors)


def test_rejects_empty_os_release_file(tmp_path):
    path = write_os_release(tmp_path, "")

    report = check_environment(
        path,
        which=lambda _: "/usr/bin/dnf",
        run=successful_dnf,
    )

    assert not report.ok
    assert any("Unsupported operating system" in error for error in report.errors)
