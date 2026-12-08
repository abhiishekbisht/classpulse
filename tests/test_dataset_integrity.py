"""Small synthetic fixtures for the optional deep dataset audit."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
import yaml

from ml.audit_dataset import _parse_label, audit_integrity, write_audit_plots


class DatasetIntegrityTests(unittest.TestCase):
    def _dataset(self, root):
        (root / "data.yaml").write_text(yaml.safe_dump({"names": {0: "teacher"}}))
        for split in ("train", "val"):
            (root / "images" / split).mkdir(parents=True)
            (root / "labels" / split).mkdir(parents=True)

    def test_exact_hash_duplicate_annotations_and_unknown_negative(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._dataset(root)
            image = Image.new("RGB", (24, 24), "white")
            image.save(root / "images/train/a.png")
            image.save(root / "images/val/b.png")
            (root / "labels/train/a.txt").write_text("0 0.5 0.5 0.5 0.5\n0 0.5 0.5 0.5 0.5\n")
            (root / "labels/val/b.txt").write_text("\n")
            result = audit_integrity(root)
            self.assertEqual(result["splits"]["train"]["counts"]["exact_duplicate_rows"], 1)
            self.assertEqual(result["splits"]["train"]["counts"]["teacher_boxes"], 2)
            self.assertEqual(result["duplicate_annotations"][0]["line"], 2)
            self.assertEqual(result["splits"]["val"]["counts"]["human_verified_teacher_negatives"], 0)
            self.assertEqual(result["splits"]["val"]["counts"]["unknown_teacher_negative_candidates"], 1)
            self.assertEqual(result["audit_summary"]["confirmed_exact_cross_split_pairs"], 1)
            self.assertEqual(result["audit_summary"]["confirmed_decoded_pixel_cross_split_groups"], 1)
            self.assertTrue(result["findings"])
            for finding in result["findings"]:
                self.assertTrue({"description", "evidence", "severity", "affected_splits",
                                 "potential_evaluation_impact", "recommended_correction",
                                 "additional_training_required"}.issubset(finding))
            plots = write_audit_plots(result, root / "plots")
            self.assertEqual(len(plots), 4)
            self.assertTrue(all(Path(plot).is_file() for plot in plots))

    def test_malformed_boxes_and_orphan_labels_are_reported(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._dataset(root)
            Image.new("RGB", (32, 16), "gray").save(root / "images/train/a.png")
            (root / "labels/train/a.txt").write_text(
                "0 0.5 0.5 0.2 0.2\n0 0.5 0.5 0 0.2\n1 0.5 0.5 0.2 0.2\n0 nan 0.5 0.2 0.2\n")
            (root / "labels/val/orphan.txt").write_text("")
            result = audit_integrity(root)
            train = result["splits"]["train"]["counts"]
            self.assertEqual(train["invalid_annotations"], 3)
            self.assertEqual(train["teacher_boxes"], 1)
            self.assertEqual(result["splits"]["val"]["counts"]["orphan_labels"], 1)
            self.assertEqual(result["files"][0]["width"], 32)
            self.assertEqual(result["files"][0]["height"], 16)

    def test_parser_rejects_nonfinite_and_bad_class_ids(self):
        rows, issues = _parse_label("0 0.5 0.5 0.2 0.2\n1 nan 0.5 0.2 0.2\n", {0: "teacher"})
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(issues), 1)
        self.assertIn("not configured", issues[0]["reason"])

    def test_missing_labels_and_corrupted_images_are_not_negatives(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._dataset(root)
            (root / "images/train/broken.png").write_bytes(b"not an image")
            result = audit_integrity(root)
            counts = result["splits"]["train"]["counts"]
            self.assertEqual(counts["missing_labels"], 1)
            self.assertEqual(counts["corrupted_images"], 1)
            self.assertEqual(counts["unknown_teacher_negative_candidates"], 1)
            self.assertEqual(counts["human_verified_teacher_negatives"], 0)


if __name__ == "__main__":
    unittest.main()
