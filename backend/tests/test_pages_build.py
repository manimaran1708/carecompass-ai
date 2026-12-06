"""Static GitHub Pages build: isolation, labels, and parity of the static emergency check with the server's.

Needs Node.js for the parity test (skipped if node isn't installed). No server, no AI calls.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import build_pages  # noqa: E402

from backend.app import pipeline  # noqa: E402
from backend.app.safety import check  # noqa: E402
from backend.tests.test_safety import CAUTION, INFORMATIONAL, NEGATED, NON_URGENT, URGENT  # noqa: E402

EXTRA = ["My son is unconscious", "I'm having a heart attack, which of them is closest?",
         "Compare these doctors", "Does my plan cover dental cleaning?", "someone here has collapsed",
         "What counts as an emergency?", "I think I'm having an allergic reaction, my throat is swelling"]
PHRASES = URGENT + INFORMATIONAL + NEGATED + NON_URGENT + CAUTION + EXTRA


class StaticBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_pages.build()
        cls.out = build_pages.OUT

    def test_only_public_files_are_published(self):
        files = sorted(str(p.relative_to(self.out)).replace("\\", "/") for p in self.out.rglob("*") if p.is_file())
        self.assertEqual(files, sorted(build_pages.FILES + ["scripts/static-safety.js", ".nojekyll"]))
        for f in files:
            self.assertFalse(f.endswith((".py", ".env", ".log", ".bundle", ".zip")), f)

    def test_pages_are_marked_static_and_mention_112(self):
        results = (self.out / "results.html").read_text(encoding="utf-8")
        index = (self.out / "index.html").read_text(encoding="utf-8")
        for page in (results, index):
            self.assertIn('content="static-demo"', page)
        self.assertIn("In a medical emergency, call 112.", results)
        self.assertIn("In a medical emergency, call 112.", index)
        self.assertNotIn("Ask a follow-up", results + index)
        self.assertLess(results.index('<script src="scripts/static-safety.js"'),
                        results.index('<script src="scripts/results.js"'))

    def test_static_emergency_response_matches_the_server(self):
        rules = build_pages.safety_rules()
        live = pipeline.emergency_response("x", check("I have chest pain right now"))["response"]
        self.assertEqual(rules["response"]["summary"]["text"], live["summary"]["text"])
        self.assertIn("call 112", rules["response"]["summary"]["text"])
        self.assertEqual(rules["response"]["providerIds"], [])
        self.assertEqual(rules["response"]["followUps"], [])
        self.assertEqual(rules["response"]["safety"], live["safety"])

    @unittest.skipIf(shutil.which("node") is None, "Node.js not installed")
    def test_static_check_agrees_with_the_server_check(self):
        script = f"""
          require({json.dumps(str(self.out / "scripts" / "static-safety.js"))});
          const phrases = {json.dumps(PHRASES)};
          console.log(JSON.stringify(phrases.map((p) => globalThis.CareCompassStaticSafety.check(p).level)));"""
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(script)
        try:
            levels = json.loads(subprocess.run(["node", f.name], capture_output=True, text=True, check=True).stdout)
        finally:
            Path(f.name).unlink()
        for phrase, level in zip(PHRASES, levels):
            self.assertEqual(level, check(phrase).level, phrase)


if __name__ == "__main__":
    unittest.main()
