"""Tests install.sh, update.sh and uninstall.sh on a Mac: python3 tests/macos/test_scripts.py

Everything happens in a temporary home folder with a pretended game, another mod and a save; uv and curl are stand-ins, so nothing is
downloaded. The real game, its saves and the real ~/Library are not touched.
"""
import hashlib, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REAL_PYTHON = sys.executable

UV = f"""#!/bin/bash
# "uv venv ... <folder>" makes an environment whose python rejects a model that says "bad"; "uv pip" does nothing.
[ "$1" = venv ] || exit 0
for venv; do :; done
mkdir -p "$venv/bin"
cat > "$venv/bin/python" <<'P'
#!/bin/bash
case "${{2:-}}" in *coach_engine*) ! grep -q bad "$4"; exit ;; esac
exec "{REAL_PYTHON}" "$@"
P
chmod +x "$venv/bin/python"
"""
CURL = """#!/bin/bash
# Answers from $NET: model_source.json (missing: no network), info.json, model.pt
for url; do :; done
while [ $# -gt 0 ]; do [ "$1" != -o ] || out="$2"; shift; done
echo "$url" >> "$NET/requests"
exec cp "$NET/$(basename "$url")" "$out"
"""


def tree(folder: Path) -> dict[str, str]:
    return {str(f.relative_to(folder)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(folder.rglob("*")) if f.is_file()}


@unittest.skipUnless(sys.platform == "darwin", "for macOS")
class Scripts(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="coach test ")).resolve()   # (with a space, as in "Application Support")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home, self.net, self.release = self.tmp / "home", self.tmp / "net", self.tmp / "release folder"
        support = self.home / "Library/Application Support"
        self.data, self.saves, self.steam = support / "Sts2Coach", support / "SlayTheSpire2", support / "Steam"
        self.runtime = self.data / "runtime"
        self.game = self.make_game(self.steam)
        self.saves.mkdir(parents=True); (self.saves / "progress.save").write_text("my progress")
        for f in ("install.sh", "update.sh", "uninstall.sh", "model_source.json", "scripts/requirements.txt", "scripts/macos/common.sh", "scripts/macos/fetch_model.sh"):
            (self.release / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy(ROOT / f, self.release / f)
        for f in ("server/coach_server.py", "vocab/vocab.json", "dist/Sts2Coach/Sts2Coach.dll", "dist/Sts2Coach/Sts2Coach.json"):
            (self.release / f).parent.mkdir(parents=True, exist_ok=True); (self.release / f).write_text(f)
        (self.release / "dist/Sts2Coach/Sts2Coach.json").write_text(json.dumps(dict(min_game_version="0.115.0")))
        bin_ = self.tmp / "bin"; bin_.mkdir(); self.net.mkdir()
        for name, text in (("uv", UV), ("curl", CURL)): (bin_ / name).write_text(text); (bin_ / name).chmod(0o755)
        (self.net / "model_source.json").write_text(json.dumps(dict(info="https://x/info.json", model="https://x/model.pt")))
        self.offer(1, "model one")
        self.env = dict(HOME=str(self.home), PATH=f"{bin_}:/usr/bin:/bin:/usr/sbin:/sbin", NET=str(self.net))

    def make_game(self, library: Path, version="v0.115.0") -> Path:
        app = library / "steamapps/common/Slay the Spire 2/SlayTheSpire2.app"
        (app / "Contents/MacOS/mods/OtherMod").mkdir(parents=True); (app / "Contents/Resources").mkdir()
        (app / "Contents/MacOS/Slay the Spire 2").write_text("the game"); (app / "Contents/MacOS/mods/OtherMod/other.dll").write_text("another mod")
        (app / "Contents/Resources/release_info.json").write_text(json.dumps(dict(version=version)))
        return app

    def offer(self, updates: int, model: str, size: int | None = None):
        (self.net / "model.pt").write_text(model)
        (self.net / "info.json").write_text(json.dumps(dict(updates=updates, bytes=len(model) if size is None else size)))

    def run_script(self, name: str, *args, ok=True) -> str:
        p = subprocess.run(["/bin/bash", str(self.release / name), *map(str, args)], env=self.env, capture_output=True, text=True, cwd="/")
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def model(self) -> str: return (self.runtime / "models/coach-latest-ema.pt").read_text()

    def mod(self, app=None) -> Path: return (app or self.game) / "Contents/MacOS/mods/Sts2Coach"

    def test_install_again_and_uninstall_touch_nothing_else(self):
        game, saves = tree(self.game), tree(self.saves)
        self.run_script("install.sh")
        self.assertEqual((self.mod() / "server_dir.txt").read_text(), str(self.runtime))
        self.assertTrue((self.runtime / "server/coach_server.py").exists()); self.assertEqual(self.model(), "model one")
        (self.mod() / "stale").write_text(""); (self.runtime / "server/stale.py").write_text(""); (self.data / "coach.log").write_text("log")
        self.assertIn("already the newest", self.run_script("install.sh"))
        self.assertFalse((self.mod() / "stale").exists()); self.assertFalse((self.runtime / "server/stale.py").exists())
        self.assertEqual({k: v for k, v in tree(self.game).items() if "/Sts2Coach/" not in k}, game)
        self.run_script("uninstall.sh")
        self.assertEqual(tree(self.game), game); self.assertEqual(tree(self.saves), saves)
        self.assertFalse(self.runtime.exists()); self.assertEqual((self.data / "coach.log").read_text(), "log")

    def test_purge(self):
        self.run_script("install.sh"); self.run_script("uninstall.sh", "--purge")
        self.assertFalse(self.data.exists()); self.assertTrue(self.saves.exists())

    def test_uninstall_removes_an_empty_mods_folder(self):
        shutil.rmtree(self.game / "Contents/MacOS/mods")
        self.run_script("install.sh"); self.run_script("uninstall.sh")
        self.assertFalse((self.game / "Contents/MacOS/mods").exists())

    def test_language_keeps_the_other_settings(self):
        self.data.mkdir(); config = self.data / "Sts2Coach.config.json"; config.write_text('{"hud_scale": 1.5}')
        self.run_script("install.sh", "--language", "jpn")
        self.assertEqual(json.loads(config.read_text()), dict(hud_scale=1.5, language="jpn"))
        self.assertIn("unknown language", self.run_script("install.sh", "--language", "xx", ok=False))

    def test_update(self):
        self.run_script("install.sh"); self.offer(2, "model two"); self.run_script("update.sh")
        self.assertEqual(self.model(), "model two")

    def test_a_bad_model_leaves_the_old_one(self):
        self.run_script("install.sh")
        self.offer(2, "bad model"); self.assertIn("does not fit", self.run_script("update.sh", ok=False)); self.assertEqual(self.model(), "model one")
        self.offer(3, "short", size=99); self.assertIn("incomplete", self.run_script("update.sh", ok=False)); self.assertEqual(self.model(), "model one")
        (self.net / "model.pt").unlink(); self.assertIn("download of the model failed", self.run_script("update.sh", ok=False)); self.assertEqual(self.model(), "model one")
        self.offer(4, "model four"); self.run_script("update.sh"); self.assertEqual(self.model(), "model four")

    def test_the_links_in_the_folder_when_github_does_not_answer(self):
        (self.net / "model_source.json").unlink()
        self.assertIn("GitHub did not answer", self.run_script("install.sh", ok=False))   # (the stand-in for curl knows no other address)
        self.assertIn(json.loads((ROOT / "model_source.json").read_text())["info"], (self.net / "requests").read_text())

    def test_a_failed_install_leaves_the_installed_mod(self):
        self.run_script("install.sh"); before = tree(self.mod())
        self.offer(2, "bad model"); self.run_script("install.sh", ok=False)
        self.assertEqual(tree(self.mod()), before)

    def test_another_library_and_another_version(self):
        shutil.rmtree(self.game); other = self.make_game(self.tmp / "Other Disk", "v0.116.0")
        (self.steam / "steamapps").mkdir(exist_ok=True)
        (self.steam / "steamapps/libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n\t"1"\n\t{{\n\t\t"path"\t\t"{self.tmp / "Other Disk"}"\n\t}}\n}}\n')
        self.assertIn("warning: the AI and the mod are made for v0.115.0", self.run_script("install.sh")); self.assertTrue(self.mod(other).exists())

    def test_the_game_given_by_hand_or_not_found(self):
        shutil.rmtree(self.game); self.assertIn("was not found", self.run_script("install.sh", ok=False)); self.assertFalse(self.data.exists())
        other = self.make_game(self.tmp / "else")
        for folder in (other, other.parent):
            self.run_script("install.sh", "--game", folder); self.assertTrue(self.mod(other).exists()); self.run_script("uninstall.sh", "--game", folder); self.assertFalse(self.mod(other).exists())

    def test_the_game_must_be_closed(self):
        game = subprocess.Popen([self.game / "Contents/MacOS/Slay the Spire 2", "60"], executable="/bin/sleep")   # (macOS does not run a copy of its own sleep)
        try:
            for script in ("install.sh", "uninstall.sh"): self.assertIn("Close the game first", self.run_script(script, ok=False))
        finally: game.kill(); game.wait()
        self.assertFalse(self.data.exists())


if __name__ == "__main__": unittest.main()
