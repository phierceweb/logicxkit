"""Every save and write the manifests name is a whole project file: the check that refuses a damaged one refuses
none of them."""

import unittest
from pathlib import Path

import _goldens
from logicxkit.logic.services.stream.validate import whole_problem


def project_files(path: Path) -> list[Path]:
    """The ProjectData files a key's path holds; a bare one is its own."""
    if path.is_file():
        return [path] if path.name.startswith("ProjectData") else []
    return sorted(path.rglob("Alternatives/*/ProjectData"))


class WholeFilesTest(unittest.TestCase):
    def test_every_file_the_manifests_name_is_whole(self):
        read = 0
        for key in sorted(k for k, e in _goldens.manifest().items() if isinstance(e, dict) and "path" in e):
            path = _goldens.path(key)
            for data_file in project_files(path) if path else []:
                with self.subTest(key, file=str(data_file.relative_to(path.parent))):
                    self.assertIsNone(whole_problem(data_file.read_bytes()))
                read += 1
            if path and path.is_dir() and not project_files(path):
                with self.subTest(key):
                    self.assertEqual(sorted(path.rglob("ProjectData*")), [], "a project file this test does not read")
        self.assertGreater(read, 0)


if __name__ == "__main__":
    unittest.main()
