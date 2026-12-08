"""Managed training ownership and registered-loader regression tests."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from classpulse.detectors import Frame, LocalDetector, ModelError, ModelSpec
from classpulse.fusion import Fusion
from ml.managed_train import experiment_lock


class ManagedTrainingTests(unittest.TestCase):
    def test_exclusive_lock_and_metadata(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "exp"
            with experiment_lock(path, "E-test"):
                owner = json.loads((path / ".classpulse-training.lock/owner.json").read_text())
                self.assertEqual(owner["experiment_id"], "E-test")
                self.assertEqual(owner["pid"], __import__("os").getpid())
                self.assertIn("created_at", owner)

    def test_second_writer_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "exp"
            with experiment_lock(path, "one"):
                with self.assertRaisesRegex(RuntimeError, "locked"):
                    with experiment_lock(path, "two"):
                        pass

    def test_separate_experiments_are_independent(self):
        with TemporaryDirectory() as tmp:
            with experiment_lock(Path(tmp) / "a", "a"), experiment_lock(Path(tmp) / "b", "b"):
                self.assertTrue((Path(tmp) / "a/.classpulse-training.lock").is_dir())
                self.assertTrue((Path(tmp) / "b/.classpulse-training.lock").is_dir())

    def test_lock_released_after_success_and_finalized(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "exp"
            with experiment_lock(path, "done"):
                pass
            self.assertFalse((path / ".classpulse-training.lock").exists())
            self.assertTrue((path / ".classpulse-finalized.json").exists())
            with self.assertRaisesRegex(RuntimeError, "finalized"):
                with experiment_lock(path, "accidental"):
                    pass

    def test_lock_released_after_handled_exception(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "exp"
            with self.assertRaisesRegex(ValueError, "fixture"):
                with experiment_lock(path, "failed"):
                    raise ValueError("fixture")
            self.assertFalse((path / ".classpulse-training.lock").exists())
            self.assertFalse((path / ".classpulse-finalized.json").exists())
            self.assertIn('"outcome": "exception"', (path / "provenance.jsonl").read_text())

    def test_ambiguous_old_lock_is_never_reclaimed_automatically(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "exp"
            lock = path / ".classpulse-training.lock"
            lock.mkdir(parents=True)
            (lock / "owner.json").write_text(json.dumps({"pid": 99999999, "host": "unknown-host"}))
            with self.assertRaisesRegex(RuntimeError, "Do not remove the lock based on age"):
                with experiment_lock(path, "next"):
                    pass
            self.assertTrue(lock.exists())

    def test_explicit_resume_requires_in_directory_checkpoint(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "exp"
            path.mkdir()
            checkpoint = path / "weights/last.pt"
            checkpoint.parent.mkdir()
            checkpoint.write_bytes(b"synthetic")
            with self.assertRaisesRegex(RuntimeError, "use --resume"):
                with experiment_lock(path, "resume"):
                    pass
            with experiment_lock(path, "resume", resume=True, checkpoint=checkpoint):
                pass
            rows = [json.loads(row) for row in (path / "provenance.jsonl").read_text().splitlines()]
            self.assertEqual(rows[0]["operation"], "resume")
            self.assertEqual(rows[0]["checkpoint"], str(checkpoint.resolve()))

    def test_selected_model_resolution_and_checkpoint_checksum(self):
        root = Path(__file__).resolve().parents[1]
        config = json.loads((root / "configs/selected-model.json").read_text())
        spec = ModelSpec.from_config(config, root)
        self.assertEqual(spec.version, "teacher_yolo11n_E02_recovered_v1")
        with spec.checkpoint.open("rb") as stream:
            self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(), spec.sha256)
        loader = Mock()
        loader.return_value.names = {0: "teacher"}
        detector = LocalDetector(spec, .6, "cpu", loader)
        detector._load()
        self.assertEqual(detector.class_id, 0)
        self.assertEqual(detector.device, "cpu")

    def test_bad_checksum_missing_checkpoint_and_invalid_selection(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            weight = root / "model.pt"
            weight.write_bytes(b"fixture")
            config = dict(identifier="fixture", version="1", backend="ultralytics", checkpoint="model.pt", label="teacher", sha256="0" * 64)
            loader = Mock()
            with self.assertRaisesRegex(ModelError, "checksum"):
                LocalDetector(ModelSpec.from_config(config, root), .6, "cpu", loader)._load()
            self.assertFalse(loader.called)
            config.pop("sha256")
            config["checkpoint"] = "missing.pt"
            with self.assertRaisesRegex(ModelError, "existing trusted"):
                LocalDetector(ModelSpec.from_config(config, root), .6, "cpu", loader)._load()
            with self.assertRaises((KeyError, ValueError)):
                ModelSpec.from_config({"identifier": "x", "version": "1", "backend": "ultralytics", "checkpoint": "../escape.pt", "label": "teacher"}, root)

    def test_class_map_validation_and_no_simulated_fallback(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            weight = root / "model.pt"
            weight.write_bytes(b"fixture")
            spec = ModelSpec("fixture", "1", "ultralytics", weight, "teacher")
            loader = Mock()
            loader.return_value.names = {0: "person"}
            detector = LocalDetector(spec, .6, "mps", loader)
            with self.assertRaisesRegex(ModelError, "exactly one 'teacher'"):
                detector.predict(Frame(0, 0, None))
            self.assertEqual(detector.device, "mps")
            broken = Fusion(LocalDetector(spec, .6, "cpu", lambda _: (_ for _ in ()).throw(RuntimeError("load failed"))))
            with self.assertRaises(ModelError):
                broken.predict(Frame(0, 0, None))


if __name__ == "__main__":
    unittest.main()
