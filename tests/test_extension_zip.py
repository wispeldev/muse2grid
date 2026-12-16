#!/usr/bin/env python3
import io
import json
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app


def main():
    source_root = Path(app.BASE_DIR) / "extension"
    source_names = {
        path.relative_to(source_root).as_posix()
        for path in source_root.rglob("*")
        if path.is_file()
    }
    response = app.extension_zip()
    assert 'filename="muse2grid-extension.zip"' in response.headers.get("Content-Disposition", "")
    expected_manifest = json.loads((source_root / "manifest.json").read_text(encoding="utf-8"))
    with zipfile.ZipFile(io.BytesIO(response.body)) as archive:
        names = archive.namelist()
        expected_names = {f"muse2grid-extension/{name}" for name in source_names}
        assert set(names) == expected_names, (
            f"extension archive mismatch: missing={sorted(expected_names - set(names))}, "
            f"extra={sorted(set(names) - expected_names)}"
        )
        assert len(names) == len(set(names)), "extension archive contains duplicate entries"
        assert all("\\" not in name for name in names), "ZIP paths must be portable"
        manifest = json.loads(archive.read("muse2grid-extension/manifest.json"))
        assert manifest["version"] == expected_manifest["version"]
        assert manifest["name"] == "__MSG_extName__"
        locales = sorted(
            p.name for p in (source_root / "_locales").iterdir() if p.is_dir()
        )
        assert "en" in locales, f"expected en locale in {locales}"
        for locale in locales:
            messages = json.loads(archive.read(
                f"muse2grid-extension/_locales/{locale}/messages.json"
            ))
            assert messages["extName"]["message"]
            assert messages["extDesc"]["message"]
    assert app.extension_files()["files"] == sorted(source_names)
    print("PASS: extension ZIP and file list exactly match the full source tree")


def test_extension_zip():
    main()


if __name__ == "__main__":
    main()
