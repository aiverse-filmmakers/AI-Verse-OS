"""Read-only setup evidence checks for the optional Codex package."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TEST_DIR = Path(__file__).resolve().parent
PACKAGE = TEST_DIR.parents[1] / "packages" / "ai-verse-codex-learning"
sys.path.insert(0, str(PACKAGE))
from install import FILES, ID, SOURCE, VERSION, setup


class SetupTests(unittest.TestCase):
    def fixture(self, root: Path):
        root.mkdir()
        (root / "AI-VERSE.yaml").write_text('architecture: unified-workspace\n', encoding="utf-8")
        extension = root / ".aiverse/extensions" / ID
        extension.mkdir(parents=True)
        for name in FILES:
            (extension / name).write_bytes((SOURCE / name).read_bytes())
        files = {
            name: hashlib.sha256((extension / name).read_bytes()).hexdigest()
            for name in FILES
        }
        (extension / "install-receipt.json").write_text(json.dumps({"version": VERSION, "files": files}), encoding="utf-8")
        registry = {
            "schema_version": "1.0",
            "extensions": {ID: {"id": ID, "supported": True, "installed": True, "enabled": True,
                                 "version": VERSION}},
        }
        (root / ".aiverse/extensions/registry.json").write_text(json.dumps(registry), encoding="utf-8")
        return extension

    def observed_hooks(self, root: Path):
        bridge = (root / ".aiverse/extensions" / ID / "bridge.py").as_posix()
        hooks = [
            {
                "sourcePath": str(root / ".codex/hooks.json"),
                "command": f"python {bridge} hook",
                "enabled": True,
                "trustStatus": "trusted",
            }
            for _ in range(6)
        ]
        return {"hooks": {"result": {"data": [{"hooks": hooks}]}}}

    def test_setup_check_does_not_create_runtime_or_claim_ready_without_review(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "AI-Verse"
            self.fixture(root)
            root = root.resolve()
            runtime = root / "runtime/codex-learning"
            build = hashlib.sha256((PACKAGE / "bridge.py").read_bytes()).hexdigest()
            with patch("install.shutil.which", return_value=None):
                result = setup(root)
            self.assertEqual(result["state"], "setup-required")
            self.assertNotIn("[your AI-Verse project]", result["guidance"])
            self.assertIn("AI-Verse project", result["guidance"])
            self.assertFalse(result["execution_observed"])
            self.assertFalse(result["review_observed"])
            self.assertFalse(runtime.exists())

            events = runtime / "events.jsonl"
            events.parent.mkdir(parents=True)
            events.write_text("\n".join([
                json.dumps({"build": build, "event": "UserPromptSubmit", "turn": "turn-1"}),
                json.dumps({"build": build, "event": "review", "turn": "turn-1", "state": "interrupted"}),
            ]) + "\n", encoding="utf-8")
            before = events.read_bytes()
            with patch("install.shutil.which", return_value="codex"), patch(
                "inspect_runtime.inspect", return_value=self.observed_hooks(root)
            ):
                result = setup(root)
            self.assertEqual(result["state"], "setup-required")
            self.assertTrue(result["execution_observed"])
            self.assertFalse(result["review_observed"])
            self.assertEqual(events.read_bytes(), before)

    def test_setup_ready_requires_reviewed_original_turn_and_all_host_checks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "AI-Verse"
            self.fixture(root)
            root = root.resolve()
            runtime = root / "runtime/codex-learning"
            runtime.mkdir(parents=True)
            build = hashlib.sha256((PACKAGE / "bridge.py").read_bytes()).hexdigest()
            events = runtime / "events.jsonl"
            events.write_text("\n".join([
                json.dumps({"build": build, "event": "UserPromptSubmit", "turn": "turn-1"}),
                json.dumps({"build": build, "event": "review", "turn": "turn-1", "state": "reviewed"}),
            ]) + "\n", encoding="utf-8")
            before = events.read_bytes()
            with patch("install.shutil.which", return_value="codex"), patch(
                "inspect_runtime.inspect", return_value=self.observed_hooks(root)
            ):
                result = setup(root)
            self.assertEqual(result["state"], "ready", result)
            self.assertTrue(result["package_files_verified"])
            self.assertTrue(result["enabled"])
            self.assertEqual(result["hooks_discovered"], 6)
            self.assertTrue(result["handlers_enabled"])
            self.assertFalse(result["approval_required"])
            self.assertTrue(result["execution_observed"])
            self.assertTrue(result["review_observed"])
            self.assertEqual(events.read_bytes(), before)

            (root / ".aiverse/extensions" / ID / "maintenance.py").write_text("tampered\n", encoding="utf-8")
            with patch("install.shutil.which", return_value="codex"), patch(
                "inspect_runtime.inspect", return_value=self.observed_hooks(root)
            ):
                result = setup(root)
            self.assertEqual(result["state"], "setup-required")
            self.assertFalse(result["package_files_verified"])

    def test_disabled_extension_is_installed_but_never_ready(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "AI-Verse"
            extension = self.fixture(root)
            root = root.resolve()
            registry_path = root / ".aiverse/extensions/registry.json"
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
            registry["extensions"][ID]["enabled"] = False
            registry_path.write_text(json.dumps(registry), encoding="utf-8")
            runtime = root / "runtime/codex-learning"
            runtime.mkdir(parents=True)
            build = hashlib.sha256((extension / "bridge.py").read_bytes()).hexdigest()
            (runtime / "events.jsonl").write_text("\n".join([
                json.dumps({"build": build, "event": "UserPromptSubmit", "turn": "turn-1"}),
                json.dumps({"build": build, "event": "review", "turn": "turn-1", "state": "reviewed"}),
            ]) + "\n", encoding="utf-8")
            with patch("install.shutil.which", return_value="codex"), patch(
                "inspect_runtime.inspect", return_value=self.observed_hooks(root)
            ):
                result = setup(root)
            self.assertTrue(result["installed"])
            self.assertFalse(result["enabled"])
            self.assertTrue(result["package_files_verified"])
            self.assertTrue(result["handlers_enabled"])
            self.assertFalse(result["approval_required"])
            self.assertTrue(result["execution_observed"])
            self.assertTrue(result["review_observed"])
            self.assertEqual(result["state"], "setup-required")


    def test_a_python_without_brain_is_named_with_the_next_step(self):
        import os
        import install
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary).resolve()
            root = parent / "os"
            root.mkdir()
            bin_folder = parent / "venv"
            bin_folder.mkdir()
            python = bin_folder / ("python.exe" if os.name == "nt" else "python")
            python.write_bytes(b"")
            record = parent / ".ai-verse-tools" / "one" / "project.json"
            record.parent.mkdir(parents=True)
            record.write_text(json.dumps({"schema_version": 1, "project": str(root), "checks": {"doctor": {"components": {
                "ai-verse-brain": {"argv": [str(bin_folder / "ai-verse-brain")]}}}}}), encoding="utf-8")
            missing = type("Done", (), {"returncode": 1, "stdout": b"", "stderr": b"ModuleNotFoundError: No module named 'aiverse_brain'"})
            with patch.object(install.subprocess, "run", return_value=missing):
                with self.assertRaisesRegex(ValueError, "Brain is missing from its own Python.*Run the AI-Verse installer again"):
                    install.discover(root, {})
            sys.path.insert(0, str(TEST_DIR.parents[3] / "scripts"))
            from ai_verse_host_adapter import AIverseOSHost
            host = AIverseOSHost.__new__(AIverseOSHost)
            host.root = root
            gone = ModuleNotFoundError("No module named 'aiverse_brain'", name="aiverse_brain")
            self.assertIn(f"Run the same command with Brain's own Python: {python}", host._brain_import_words(gone))
            record.unlink()
            self.assertIn("Run the AI-Verse installer again", host._brain_import_words(gone))
            self.assertEqual(host._brain_import_words(ValueError("other")), "other")

    def test_setup_guidance_decodes_utf8_on_every_platform(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "AI-Verse"
            self.fixture(root)
            root = root.resolve()
            expected = (SOURCE / "SETUP.md").read_text(encoding="utf-8").replace(
                "[your AI-Verse project]", root.name
            )
            with patch("install.shutil.which", return_value=None):
                result = setup(root)
            self.assertEqual(result["guidance"], expected)


if __name__ == "__main__":
    unittest.main()
