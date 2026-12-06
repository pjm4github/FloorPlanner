"""The running-code identity badge (floorplanner/version.py)."""

from pathlib import Path

import pytest

from floorplanner import version

pytestmark = pytest.mark.io


def test_code_fingerprint_is_stable_and_short():
    a = version.code_fingerprint()
    b = version.code_fingerprint()
    assert a == b and len(a) == 6


def test_code_fingerprint_changes_when_a_source_changes(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    first = version.code_fingerprint(tmp_path)
    (tmp_path / "a.py").write_text("x = 2\n", encoding="utf-8")
    assert version.code_fingerprint(tmp_path) != first


def test_version_label_is_ascii_and_nonempty():
    label = version.version_label()
    assert label
    label.encode("ascii")                 # cp1252 console safety


def test_version_info_degrades_gracefully_off_a_repo(tmp_path):
    # not a git repo: branch/commit are None, dirty False, no raise
    info = version.version_info(root=tmp_path, pkg_dir=tmp_path)
    assert info["branch"] is None and info["commit"] is None
    assert info["dirty"] is False


def test_version_label_has_no_blank_fields_when_git_missing(tmp_path):
    (tmp_path / "m.py").write_text("y = 0\n", encoding="utf-8")
    label = version.version_label(root=tmp_path, pkg_dir=tmp_path)
    # branch unknown -> '?', but the fingerprint is always present
    assert label.startswith("?")
    assert "code:" in label
    assert Path(version.__file__).name == "version.py"
