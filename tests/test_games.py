"""Bağdaştırıcıların uçtan uca testleri: sentetik oyunlar, sahte çevirmen, ağ yok."""

import hashlib
import io
import json
import pickle
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lpa import auto
from lpa.games import GameError, inspect_game, unity
from lpa.games.base import Install
from lpa.games.renpy import SafeUnpickler
from lpa.games.rpgmaker import wrap_dialogue
from lpa.games.unreal import PATCH_NAME, build_patch, full_path, rewrite_locres
from lpa.locres import LOCRES_MAGIC, encode_unreal_string, parse_locres
from lpa.mt import Translator, protect, restore
from lpa.pak import PyUePakAdapter


class FakeBackend:
    name = "fake"
    max_chars, max_items, workers = 3000, 50, 2

    def __init__(self, lang="ja"):
        self.lang = lang
        self.calls = 0

    def detect(self, sample):
        return self.lang

    def translate(self, texts, lang):
        self.calls += 1
        return ["TR " + text for text in texts]


def make_locres(entries, table):
    """v3 locres: entries = [(namespace, [(key, index)])], table = [text]."""
    body = struct.pack("<ii", sum(len(rows) for _, rows in entries), len(entries))
    for namespace, rows in entries:
        body += struct.pack("<I", 1) + encode_unreal_string(namespace) + struct.pack("<i", len(rows))
        for key, index in rows:
            body += struct.pack("<I", 2) + encode_unreal_string(key) + struct.pack("<Ii", 77, index)
    refs = [sum(i == n for _, rows in entries for _, i in rows) for n in range(len(table))]
    strings = struct.pack("<i", len(table))
    for text, count in zip(table, refs):
        strings += encode_unreal_string(text) + struct.pack("<i", count)
    head = LOCRES_MAGIC + b"\x03"
    return head + struct.pack("<q", len(head) + 8 + len(body)) + body + strings


def snapshot(root):
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*") if path.is_file()
    }


class GameTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.events = []

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def run_game(self, lang="ja", **kwargs):
        translator = Translator(backend=FakeBackend(lang), **kwargs)
        return auto.translate_game(self.root, translator, lambda kind, **data: self.events.append((kind, data)))

    def assert_restores(self, before):
        self.assertNotEqual(snapshot(self.root), before)
        Install(self.root).restore()
        self.assertEqual(snapshot(self.root), before)

    def test_unreal(self):
        english = make_locres(
            [("Menu", [("a", 0), ("b", 1)]), ("ProfanityFilterList", [("x", 2)]), ("Subs", [("s1", 1)])],
            ["Play", "Hello {Name}, <b>run</>!\nNow", "darn"],
        )
        # Ana dil Japonca; iki anahtar aynı satırı paylaşıyor ama İngilizceleri farklı.
        japanese = make_locres([("Menu", [("a", 0), ("b", 0)]), ("Extra", [("z", 1)])], ["遊ぶ", "追加"])
        meta = LOCRES_MAGIC + b"\x01" + encode_unreal_string("ja") + encode_unreal_string("ja/Game.locres")
        base = "MyGame/Content/Localization/Game/"
        self.put("MyGame/Content/Paks/MyGame-Windows.pak", build_patch(
            {base + "en/Game.locres": english, base + "ja/Game.locres": japanese, base + "Game.locmeta": meta}, None,
        ))
        self.put("MyGame/Content/Paks/broken.pak", b"x" * 300)
        before = snapshot(self.root)
        self.assertEqual(self.run_game("en"), 6)
        pak = PyUePakAdapter(str(self.root / "MyGame/Content/Paks/~mods" / PATCH_NAME))

        def texts(locale):
            data = pak.read_file(f"{base}{locale}/Game.locres")
            return {(ns.name_text, e.key_text): text for ns, e, text in parse_locres(data).iter_entries()}

        hello = "TR Hello {Name}, <b>run</>!\nNow"
        self.assertEqual(texts("en"), {
            ("Menu", "a"): "Oyna", ("Menu", "b"): hello, ("Subs", "s1"): hello, ("ProfanityFilterList", "x"): "darn",
        })
        self.assertEqual(texts("ja"), {("Menu", "a"): "Oyna", ("Menu", "b"): hello, ("Extra", "z"): "TR 追加"})
        self.assert_restores(before)

    def test_unreal_paths_and_unsharing(self):
        self.assertEqual(full_path("../../../G/Content/", "L/en/Game.locres"), "G/Content/L/en/Game.locres")
        data = make_locres([("N", [("a", 0), ("b", 0), ("c", 0)])], ["Same"])
        output, changed = rewrite_locres(data, lambda ns, key, text: {"a": "Aynı", "b": "Bir", "c": "Bir"}[key])
        result = parse_locres(output)
        self.assertEqual([(i.text.value, i.ref_count) for i in result.string_table], [("Aynı", 1), ("Bir", 2)])
        self.assertEqual(changed, 3)

    def test_rpgmaker(self):
        say = lambda text: {"code": 401, "indent": 0, "parameters": [text]}
        self.put("www/js/rpg_windows.js", "this.addCommand('Always Dash', 'alwaysDash');")
        self.put("www/data/System.json", json.dumps({
            "terms": {"basic": ["Level"], "commands": ["Fight", None], "params": [], "messages": {"victory": "%1 wins!"}},
            "switches": ["", "secret"],
        }))
        self.put("www/data/Actors.json", json.dumps([None, {"id": 1, "name": "Harold", "note": "<keep>"}]))
        self.put("www/data/Map001.json", json.dumps({"displayName": "", "events": [None, {"pages": [{"list": [
            {"code": 101, "indent": 0, "parameters": ["", 0, 0, 2, "Marsha"]},
            say("\\C[2]\\N[1]\\C[0], the castle is"), say("far away from here."),
            {"code": 102, "indent": 0, "parameters": [["Go there", "Stay here"], 1]},
            {"code": 355, "indent": 0, "parameters": ["callScript('dont touch')"]},
        ]}]}]}))
        before = snapshot(self.root)
        self.run_game("en")
        page = json.loads((self.root / "www/data/Map001.json").read_text("utf-8"))["events"][1]["pages"][0]["list"]
        shown = " ".join(c["parameters"][0] for c in page if c["code"] == 401)
        self.assertEqual(shown, "TR \\C[2]\\N[1]\\C[0], the castle is far away from here.")
        self.assertEqual([c["parameters"][0] for c in page if c["code"] == 102], [["TR Go there", "TR Stay here"]])
        self.assertEqual(page[-1]["parameters"], ["callScript('dont touch')"])
        system = json.loads((self.root / "www/data/System.json").read_text("utf-8"))
        self.assertEqual(system["terms"]["commands"], ["Dövüş", None])
        self.assertEqual(system["terms"]["messages"]["victory"], "TR %1 wins!")
        self.assertEqual(system["switches"], ["", "secret"])
        self.assertIn("'Hep Koş', 'alwaysDash'", (self.root / "www/js/rpg_windows.js").read_text("utf-8"))
        # Yeniden çalıştırınca çevirinin üstüne çevrilmez.
        self.run_game("en")
        self.assertNotIn("TR TR", (self.root / "www/data/Map001.json").read_text("utf-8"))
        self.assert_restores(before)

    def test_wrap_ignores_codes(self):
        self.assertEqual(wrap_dialogue("\\C[2]aaaa\\C[0] bbbb cccc", 9), ["\\C[2]aaaa\\C[0] bbbb", "cccc"])

    def test_renpy_source_only(self):
        self.put("game/script.rpy", 'define e = Character("Eileen")\nlabel start:\n    e "Hello, [player]!"\n'
                 '    menu:\n        "Go home" if ok:\n            jump home\n    play music "a.ogg"\n')
        self.put("game/screens.rpy", 'screen x():\n    textbutton _("Say \\"hi\\"") action Return()\n')
        before = snapshot(self.root)
        self.run_game("en")
        dialogue = json.loads((self.root / "game/zzz_lpa_tr.json").read_text("utf-8"))
        self.assertEqual(dialogue, {"Go home": "TR Go home", "Hello, [player]!": "TR Hello, [player]!"})
        self.assertIn('new "TR Say \\"hi\\""', (self.root / "game/tl/lpa_tr/strings.rpy").read_text("utf-8"))
        self.assert_restores(before)

    def test_pickle_cannot_execute(self):
        class Evil:
            def __reduce__(self):
                return eval, ("__import__('os').environ.__setitem__('LPA_PWNED', '1')",)

        import os
        SafeUnpickler(io.BytesIO(pickle.dumps(Evil()))).load()
        self.assertNotIn("LPA_PWNED", os.environ)

    def test_unity(self):
        def archive(files):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as out:
                for name in files:
                    out.writestr(name, name)
            return buffer.getvalue()

        packages = {
            "mono-x64": archive(["winhttp.dll", "BepInEx/core/BepInEx.dll"]),
            "translator-mono": archive(["BepInEx/plugins/XUnity.AutoTranslator/x.dll"]),
            "fonts": archive(["arialuni_sdf_u2018", "arialuni_sdf_u2019"]),
        }
        exe = bytearray(512)
        exe[:2], exe[0x3C], exe[0x80:0x86] = b"MZ", 0x80, b"PE\0\0\x64\x86"
        self.put("Oyun.exe", bytes(exe))
        self.put("Oyun_Data/globalgamemanagers", b"\0" * 40 + b"2021.3.4f1\0")
        before = snapshot(self.root)
        with mock.patch.object(unity, "fetch", lambda name, emit: packages[name]):
            self.run_game("en")
        config = (self.root / unity.CONFIG).read_text("utf-8")
        self.assertIn("Language=tr", config)
        self.assertIn("FallbackFontTextMeshPro=arialuni_sdf_u2019", config)
        self.assertTrue((self.root / "winhttp.dll").is_file())
        # Oyunun ilk açılışta oluşturduğu dosyalar da geri alınır.
        self.put("BepInEx/cache/a.dat", b"1")
        self.put("BepInEx/LogOutput.log", b"1")
        self.assert_restores(before)

    def test_subtitles_only_english_changes(self):
        cue = "1\r\n00:00:01,000 --> 00:00:02,000\r\n<i>Who are you?</i>\r\n\r\n"
        self.put("movies/intro_en.srt", cue)
        self.put("movies/intro_fr.srt", cue)
        self.put("movies/x_en.ass", "Dialogue: 0,0:00:01.00,0:00:02.00,D,,0,0,0,,{\\an8}Run, now\\Nplease")
        before = snapshot(self.root)
        self.run_game("en")
        self.assertIn("TR <i>Who are you?</i>\r\n\r\n", (self.root / "movies/intro_en.srt").read_bytes().decode("utf-8-sig"))
        self.assertEqual((self.root / "movies/intro_fr.srt").read_bytes().decode(), cue)
        self.assertTrue((self.root / "movies/x_en.ass").read_text("utf-8-sig").endswith(",,TR {\\an8}Run, now\\Nplease"))
        self.assert_restores(before)

    def test_anticheat_and_unknown_are_refused(self):
        self.put("a.srt", "1\n00:00:01,000 --> 00:00:02,000\nHi there\n")
        self.put("EasyAntiCheat/x.dll", b"")
        self.assertFalse(inspect_game(self.root)["supported"])
        with self.assertRaises(GameError):
            self.run_game()
        self.assertFalse(Install.exists(self.root))

    def test_failure_leaves_game_untouched(self):
        self.put("game/script.rpy", 'label start:\n    "Hello there"\n')
        before = snapshot(self.root)
        with mock.patch.object(FakeBackend, "translate", side_effect=RuntimeError("ağ yok")):
            with self.assertRaises(RuntimeError):
                self.run_game()
        self.assertEqual(snapshot(self.root), before)

    def test_updated_game_file_is_not_overwritten(self):
        self.put("a_en.srt", "1\n00:00:01,000 --> 00:00:02,000\nHi there\n")
        self.run_game()
        self.put("a_en.srt", "güncellendi")
        self.assertEqual(Install(self.root).restore(), ["a_en.srt"])
        self.assertEqual((self.root / "a_en.srt").read_text("utf-8"), "güncellendi")


    def test_renpy_archive_with_compiled_script(self):
        # Ren'Py'nin sınıf adlarıyla pickle üretmek için geçici modül.
        import types

        module = types.ModuleType("renpy.ast")
        with mock.patch.dict(sys.modules, {"renpy": types.ModuleType("renpy"), "renpy.ast": module}):
            nodes = []
            for name, fields in (
                ("Say", {"what": "I am [name]."}),
                ("Menu", {"items": [("Leave", "True", None)]}),
                ("Translate", {"language": "french", "block": "gizli"}),
                ("PyCode", {"source": "x = _('Quit now')"}),
            ):
                kind = type(name, (), {"__module__": "renpy.ast"})
                setattr(module, name, kind)
                node = kind()
                node.__dict__.update(fields)
                nodes.append(node)
            tree = zlib.compress(pickle.dumps(({"version": 1}, nodes), 2))
        head = b"RENPY RPC2" + struct.pack("<IIIIII", 1, 34, len(tree), 0, 0, 0)
        script, key = head + tree, 0x42
        size = len(b"RPA-3.0 %016x %08x\n" % (0, key))
        index = {"script.rpyc": [(size ^ key, len(script) ^ key, b"")]}
        packed = zlib.compress(pickle.dumps(index, 2))
        self.put("game/a.rpa", b"RPA-3.0 %016x %08x\n" % (size + len(script), key) + script + packed)
        self.run_game("en")
        dialogue = json.loads((self.root / "game/zzz_lpa_tr.json").read_text("utf-8"))
        self.assertEqual(dialogue, {"I am [name].": "TR I am [name].", "Leave": "TR Leave"})
        self.assertIn('old "Quit now"', (self.root / "game/tl/lpa_tr/strings.rpy").read_text("utf-8"))


class TranslatorTests(unittest.TestCase):
    def test_placeholder_round_trip(self):
        for text in ("{0} x %s <b>y</b>", "\\V[1] a\\!", "100% sure", "%1 took %2", "{n}|plural(one=a,other=b) z"):
            masked, tokens = protect(text)
            self.assertEqual(restore(masked, tokens), text)
        self.assertEqual(protect("100% sure")[1], [])
        self.assertIsNone(restore("yalnız <x0/>", ["{0}", "{1}"]))

    def test_broken_marks_fall_back_to_segments(self):
        class Dropping(FakeBackend):
            def translate(self, texts, lang):
                return [text.replace("<x0/>", "").upper() for text in texts]

        self.assertEqual(Translator(backend=Dropping()).translate(["give {0} gold"]), {"give {0} gold": "GIVE {0} GOLD"})

    def test_memory_and_simplify(self):
        with tempfile.TemporaryDirectory() as folder:
            memory = Path(folder) / "m.sqlite"
            first = Translator(memory=memory, backend=FakeBackend())
            first.translate(["Işık şöyle"])
            first.close()
            backend = FakeBackend()
            second = Translator(memory=memory, backend=backend, simplify=True)
            self.assertEqual(second.translate(["Işık şöyle"]), {"Işık şöyle": "TR Isik söyle"})
            second.close()
            self.assertEqual(backend.calls, 0)


if __name__ == "__main__":
    unittest.main()
