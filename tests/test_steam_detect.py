"""Steam tespitinin oyun-agnostik testleri (sentetik dizinler, gerçek Steam'e dokunmaz)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lpa.ui import steam  # noqa: E402


class SteamDetectTests(unittest.TestCase):
    def test_vdf_unescape(self):
        self.assertEqual(
            steam.vdf_unescape(r"C:\\Program Files\\Steam"),
            r"C:\Program Files\Steam",
        )

    def test_parse_library_paths(self):
        text = (
            '"libraryfolders"\n{\n'
            '\t"0"\n\t{\n\t\t"path"\t\t"C:\\\\Program Files (x86)\\\\Steam"\n\t}\n'
            '\t"1"\n\t{\n\t\t"path"\t\t"D:\\\\SteamLibrary"\n\t}\n'
            '}\n'
        )
        self.assertEqual(
            steam.parse_library_paths(text),
            [r"C:\Program Files (x86)\Steam", r"D:\SteamLibrary"],
        )

    def test_parse_appmanifest_text(self):
        text = (
            '"AppState"\n{\n'
            '\t"appid"\t\t"123"\n'
            '\t"name"\t\t"Example Game"\n'
            '\t"installdir"\t\t"ExampleGame"\n'
            '}\n'
        )
        parsed = steam.parse_appmanifest_text(text, "123")
        self.assertEqual(parsed["name"], "Example Game")
        self.assertEqual(parsed["installdir"], "ExampleGame")

    def test_installed_games_are_not_hardcoded(self):
        with tempfile.TemporaryDirectory() as tmp:
            library = Path(tmp)
            steamapps = library / "steamapps"
            common = steamapps / "common"
            (common / "AlphaGame").mkdir(parents=True)
            (steamapps / "appmanifest_101.acf").write_text(
                '"AppState"\n{\n\t"name"\t\t"Alpha Game"\n\t"installdir"\t\t"AlphaGame"\n}\n',
                encoding="utf-8",
            )
            games = steam.installed_games([library])
            self.assertEqual([game["name"] for game in games], ["Alpha Game"])
            self.assertEqual(games[0]["appid"], "101")

    def test_pak_candidates_from_paks_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paks = root / "Content" / "Paks"
            paks.mkdir(parents=True)
            (paks / "Game-WindowsNoEditor.pak").write_bytes(b"a" * 10)
            nested = root / "Game" / "Content" / "Paks"
            nested.mkdir(parents=True)
            (nested / "Game_P.pak").write_bytes(b"b" * 5)
            candidates = steam.find_pak_candidates(root)
            self.assertEqual(len(candidates), 2)
            self.assertEqual(candidates[0]["name"], "Game-WindowsNoEditor.pak")

    def test_exe_candidates_prefer_shipping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binaries = root / "Binaries" / "Win64"
            binaries.mkdir(parents=True)
            (binaries / "Other.exe").write_bytes(b"x")
            (binaries / "Game-Win64-Shipping.exe").write_bytes(b"x")
            candidates = steam.find_exe_candidates(root)
            self.assertEqual(candidates[0]["name"], "Game-Win64-Shipping.exe")

    def test_module_source_has_no_game_specific_constants(self):
        source = (Path(steam.__file__)).read_text(encoding="utf-8")
        self.assertNotIn("EscapeTheBackrooms", source)
        self.assertNotIn("1943950", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
