# SPDX-License-Identifier: AGPL-3.0-only
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject, NumberObject

from folio_rescue import main, new_output


class FolioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.src = self.folder / "sample.pdf"
        with PdfWriter() as writer:
            writer.add_metadata({"/Title": "Sample inventory"})
            page = writer.add_blank_page(width=100, height=50)
            ink = DecodedStreamObject()
            ink.set_data(b"0 0 0 rg 10 5 40 20 re f")
            page[NameObject("/Contents")] = writer._add_object(ink)
            writer.add_blank_page(width=80, height=120).rotate(90)
            third = writer.add_blank_page(width=60, height=70)
            third[NameObject("/UserUnit")] = NumberObject(2)
            with self.src.open("wb") as out:
                writer.write(out)
        self.original = self.src.read_bytes()

    def tearDown(self):
        self.assertEqual(self.src.read_bytes(), self.original)

    def call(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(list(map(str, args)))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_inspect_summary_and_point_units(self):
        code, result, error = self.call("inspect", self.src)
        self.assertEqual((code, error), (0, ""))
        data = json.loads(result)
        self.assertEqual((data["title"], data["page_count"]), ("Sample inventory", 3))
        self.assertEqual(data["pages"][1]["rotation"], 90)
        self.assertEqual(data["pages"][2]["width_pt"], 120)

    def test_preview_writes_bounded_nonblank_png(self):
        path = self.folder / "page.png"
        code, _, error = self.call("preview", self.src, "--page", 1, "--max-size", 320, "--output", path)
        self.assertEqual(code, 0, error)
        with Image.open(path) as image:
            self.assertEqual((image.format, image.size), ("PNG", (320, 160)))
            self.assertEqual(image.convert("L").getextrema(), (0, 255))

    def test_extract_order_rotation_and_duplicates(self):
        out = self.folder / "selected.pdf"
        self.assertEqual(self.call("extract", self.src, "--pages", "3,1-2,2", "--rotate", 90, "--output", out)[0], 0)
        copied = PdfReader(out)
        self.assertEqual([int(p.mediabox.width) for p in copied.pages], [60, 100, 80, 80])
        self.assertEqual([p.rotation % 360 for p in copied.pages], [90, 90, 180, 180])

    def test_invalid_inputs_never_create_output(self):
        output = self.folder / "new"
        cases = [("extract", "--pages", spec) for spec in ("0", "4", "3-1", "1,,2", "x", "")]
        cases.extend([("extract", "--pages", "1", "--rotate", "45"), ("preview", "--page", "4"),
                      ("preview", "--page", "1", "--max-size", "2049")])
        for cmd, *options in cases:
            with self.subTest(args=options):
                self.assertEqual(self.call(cmd, self.src, *options, "--output", output)[0], 1)
                self.assertFalse(output.exists())

    def test_no_overwrite_or_partial_output(self):
        output = self.folder / "existing"
        output.write_bytes(b"keep")
        for cmd, options in (("preview", ["--page", 1]), ("extract", ["--pages", "1"])):
            for target in (self.src, output):
                self.assertEqual(self.call(cmd, self.src, *options, "--output", target)[0], 1)
        self.assertEqual(output.read_bytes(), b"keep")
        failed = self.folder / "failed"
        with self.assertRaises(OSError):
            with new_output(failed) as stream:
                stream.write(b"partial")
                raise OSError("synthetic write failure")
        self.assertFalse(failed.exists())

    def test_encrypted_and_malformed_documents(self):
        locked = self.folder / "locked.pdf"
        with PdfWriter() as writer:
            writer.add_blank_page(width=50, height=50)
            writer.encrypt("test-only")
            with locked.open("wb") as target:
                writer.write(target)
        output = self.folder / "new"
        for cmd, options in (("inspect", []), ("extract", ["--pages", 1, "--output", output]),
                             ("preview", ["--page", 1, "--output", output])):
            code, _, error = self.call(cmd, locked, *options)
            self.assertEqual(code, 1)
            self.assertIn("encrypted", error)
            self.assertFalse(output.exists())
        bad = self.folder / "bad.pdf"
        bad.write_bytes(b"plain text")
        self.assertEqual(self.call("inspect", bad)[0], 1)

    def test_real_cli_entry_point_and_help(self):
        cli = str(Path(__file__).with_name("folio_rescue.py"))
        for args, expected in ((["--help"], 0), (["inspect", str(self.src)], 0), (["preview"], 2)):
            run = subprocess.run([sys.executable, "-B", cli, *args], capture_output=True, text=True)
            self.assertEqual(run.returncode, expected, run.stderr)
            if args[0] == "inspect":
                self.assertEqual(json.loads(run.stdout)["page_count"], 3)


if __name__ == "__main__":
    unittest.main()
