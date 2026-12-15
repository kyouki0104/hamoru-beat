"""リリースノート：今の版のファイルがあり、GitHub の Release の題名に使う行があるか（DEVLOG #83）。"""
import re
from pathlib import Path

from hamoru import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_release_notes_have_title():
    f = ROOT / "docs" / "releases" / f"v{__version__}.md"
    assert f.exists(), f"{f.name} がない（タグを push すると本文が空の Release になる）"
    text = f.read_text(encoding="utf-8")
    m = re.search(r"^- \*\*題名\*\*：(.+)$", text, flags=re.M)
    assert m and m.group(1).strip().startswith(f"v{__version__}")


def test_workflow_reads_release_notes():
    wf = (ROOT / ".github" / "workflows" / "installer.yml").read_text(encoding="utf-8")
    assert "body_path: docs/releases/${{ github.ref_name }}.md" in wf
    assert "name: ${{ env.RELEASE_TITLE }}" in wf
