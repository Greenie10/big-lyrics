import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

from enlarge_alto_lyrics import (
    enlarge,
    find_lyric_regions,
    find_numeric_annotations,
)


class EnlargeLyricsTests(unittest.TestCase):
    def test_launcher_uses_selected_score_and_handles_cancel_and_errors(self) -> None:
        launcher = Path(__file__).parent / "enlarge-lyrics.command"
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            commands = folder / "bin"
            commands.mkdir()
            scripts = {
                "osascript": (
                    '#!/bin/bash\nscript=$(cat)\n'
                    'if [[ "$script" == *"display alert"* ]]; then\n'
                    '    printf "%s\\n" "$script" > "$ALERT_LOG"\n'
                    '    exit 0\nfi\n'
                    'if [[ "$PICKER_STATUS" != 0 ]]; then\n'
                    '    echo "Picker failed" >&2\n'
                    '    exit "$PICKER_STATUS"\nfi\n'
                    'printf "%s\\n" "$SELECTED_SCORE"\n'
                ),
                "open": '#!/bin/bash\nprintf "%s\\n" "$@" >> "$OPEN_LOG"\n',
                "date": '#!/bin/bash\nprintf "test-timestamp\\n"\n',
            }
            for name, script in scripts.items():
                command = commands / name
                command.write_text(script)
                command.chmod(0o755)
            source = folder / "Another choir's score.pdf"
            self.make_score(source)
            original_bytes = source.read_bytes()
            log = folder / "open.log"
            environment = {
                **os.environ,
                "PATH": f"{commands}{os.pathsep}{os.environ['PATH']}",
                "SELECTED_SCORE": str(source),
                "PICKER_STATUS": "0",
                "OPEN_LOG": str(log),
                "ALERT_LOG": str(folder / "alert.log"),
                "PYTHONDONTWRITEBYTECODE": "1",
            }
            output_stem = "Another Choir's Score" + (
                " - Alto Lyrics Extra Large Highlighted - test-timestamp"
            )
            for suffix in ("", " (2)"):
                result = subprocess.run(
                    [str(launcher)], cwd=folder, env=environment,
                    capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                output = folder / f"{output_stem}{suffix}.pdf"
                self.assertTrue(output.exists())
                self.assertEqual(log.read_text().splitlines(), [
                    "-a", "Preview", str(output),
                    "-R", str(output),
                ])
                log.unlink()
                with pymupdf.open(output) as document:
                    self.assertIn("Test lyrics", document[0].get_text())
            self.assertEqual(source.read_bytes(), original_bytes)
            for selected, status in (("", "0"), (str(source), "1")):
                result = subprocess.run(
                    [str(launcher)], cwd=folder,
                    env={**environment, "SELECTED_SCORE": selected,
                         "PICKER_STATUS": status},
                    capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, int(status))
                self.assertFalse(log.exists())
                self.assertEqual(len(list(folder.glob("*.pdf"))), 3)
                if status != "0":
                    self.assertIn("Picker failed", result.stderr)
                    self.assertTrue((folder / "alert.log").exists())
            unsupported = folder / "unsupported.pdf"
            self.make_score(unsupported, "Soprano")
            result = subprocess.run(
                [str(launcher)], cwd=folder,
                env={**environment, "SELECTED_SCORE": str(unsupported)},
                capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("No labelled Alto", result.stderr)
            self.assertFalse(log.exists())
            self.assertFalse(list(folder.glob("unsupported - *.pdf")))

    def make_score(self, path: Path, label: str = "Alto") -> None:
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((40, 100), label, fontsize=12)
            page.insert_text((100, 126), "Test lyrics", fontsize=11)
            page.insert_text((100, 200), "Other voice unchanged", fontsize=11)
            document.save(path)

    def test_enlargement_preserves_other_content_and_input(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "original.pdf"
            target = Path(directory) / "larger.pdf"
            self.make_score(source)
            original_bytes = source.read_bytes()
            regions = enlarge(source, target, height=1.5, expected_lines=1)
            self.assertEqual(source.read_bytes(), original_bytes)
            self.assertEqual(len(regions), 1)
            region = regions[0]
            self.assertAlmostEqual(region.destination(1.5).height / region.clip.height, 1.5)
            self.assertEqual(region.destination(1.5).width, region.clip.width)
            with pymupdf.open(source) as before, pymupdf.open(target) as after:
                self.assertEqual(len(before), len(after))
                other_voice = pymupdf.Rect(80, 175, 300, 210)
                self.assertEqual(
                    before[0].get_pixmap(clip=other_voice).samples,
                    after[0].get_pixmap(clip=other_voice).samples,
                )
                crop = region.destination(1.5) + (-1, -1, 1, 1)
                self.assertNotEqual(
                    before[0].get_pixmap(clip=crop).samples,
                    after[0].get_pixmap(clip=crop).samples,
                )
                ink_heights = []
                for page in (before[0], after[0]):
                    pixmap = page.get_pixmap(
                        clip=crop, matrix=pymupdf.Matrix(4, 4),
                        colorspace=pymupdf.csGRAY,
                    )
                    samples = pixmap.samples
                    ink_rows = [
                        row for row in range(pixmap.height)
                        if min(samples[row * pixmap.stride:
                                       row * pixmap.stride + pixmap.width]) < 128
                    ]
                    ink_heights.append(ink_rows[-1] - ink_rows[0] + 1)
                self.assertAlmostEqual(ink_heights[1] / ink_heights[0], 1.5, delta=0.1)

    def test_abbreviated_label(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "score.pdf"
            self.make_score(source, "A.")
            with pymupdf.open(source) as document:
                self.assertEqual(len(find_lyric_regions(document, {"a."})), 1)

    def test_skips_labeled_staves_without_lyrics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "score.pdf"
            target = Path(directory) / "larger.pdf"
            with pymupdf.open() as document:
                page = document.new_page()
                page.insert_text((40, 100), "Alto", fontsize=12)
                page.insert_text((40, 200), "Alto", fontsize=12)
                page.insert_text((40, 300), "Alto", fontsize=12)
                page.insert_text((100, 326), "Later lyrics", fontsize=11)
                document.save(source)

            regions = enlarge(source, target, expected_lines=1)
            self.assertEqual(len(regions), 1)
            self.assertGreater(regions[0].clip.y0, 300)

    def test_no_lyrics_for_any_labeled_staff_reports_error(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((40, 100), "Alto", fontsize=12)
            page.insert_text((40, 200), "Alto", fontsize=12)
            with self.assertRaisesRegex(ValueError, "No labelled Alto"):
                find_lyric_regions(document, {"alto"})

    def test_numeric_annotations_find_page_and_bar_numbers(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((40, 100), "Alto", fontsize=12)
            page.insert_text((100, 125), "Test lyrics", fontsize=11)
            page.insert_text((20, 80), "12", fontsize=10)
            page.insert_text((20, 200), "99", fontsize=10)
            page.insert_text((460, 75), "4", fontsize=10)
            annotations = find_numeric_annotations(document)
        self.assertEqual({annotation.kind for annotation in annotations}, {"bar", "page"})
        self.assertEqual({annotation.text for annotation in annotations}, {"12", "99", "4"})
        self.assertEqual(sum(annotation.kind == "bar" for annotation in annotations), 2)

    def test_helsinki_notes_are_not_mistaken_for_lyrics(self) -> None:
        for font in ("HelsinkiStd", "ABCDEF+HelsinkiStd"):
            with self.subTest(font=font), pymupdf.open() as document:
                page = document.new_page()
                page.insert_text((40, 100), "Alto", fontsize=12)
                page.insert_text((100, 126), "Test lyrics", fontsize=11)
                page.insert_text((300, 118), "Note", fontsize=11)
                page.insert_text((40, 200), "A.", fontsize=12)
                page.insert_text((300, 226), "Note", fontsize=11)
                text = page.get_text("dict")
                words = page.get_text("words")
                lyric_clip = None
                for block in text["blocks"]:
                    for line in block.get("lines", []):
                        for span in line["spans"]:
                            if span["text"] == "Note":
                                span["font"] = font
                            elif span["text"] == "Test lyrics":
                                lyric_clip = pymupdf.Rect(span["bbox"])
                self.assertIsNotNone(lyric_clip)
                with patch.object(
                    pymupdf.Page, "get_text", side_effect=[text, words],
                ):
                    regions = find_lyric_regions(document, {"alto", "a."})
                self.assertEqual(len(regions), 1)
                assert lyric_clip is not None
                self.assertEqual(
                    regions[0].clip, lyric_clip + (-0.3, -0.3, 0.3, 0.3),
                )
                self.assertEqual(len(regions[0].word_clips), 2)

    def test_width_scales_words_without_changing_height_or_centers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "score.pdf"
            target = Path(directory) / "wider.pdf"
            self.make_score(source)
            regions = enlarge(source, target, width=1.05, weight=0)
            region = regions[0]
            self.assertEqual(len(region.word_clips), 2)
            with pymupdf.open(target) as document:
                forms = document[0].get_xobjects()
                overlays = [pymupdf.Rect(form[3]) for form in forms if form[2] == 0]
                self.assertEqual(len(overlays), 6)
                for clip, overlay in zip(region.word_clips, overlays[::3]):
                    self.assertAlmostEqual(overlay.width / clip.width, 1.05, places=4)
                    self.assertAlmostEqual(
                        (overlay.x0 + overlay.x1) / 2,
                        (clip.x0 + clip.x1) / 2, places=3,
                    )
                    self.assertAlmostEqual(
                        overlay.height, region.destination(1.5).height, places=3,
                    )

    def test_original_width_matches_preferred_score(self) -> None:
        folder = Path(__file__).parent
        source = folder / "Santa Claus is Coming to Town.pdf"
        preferred = folder / (
            "Santa Claus is Coming to Town - Alto Lyrics Extra Large Highlighted.pdf"
        )
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "baseline.pdf"
            enlarge(
                source, target, highlight=True, expected_lines=15,
                page_number_size=0, bar_number_size=0,
            )
            with pymupdf.open(target) as actual, pymupdf.open(preferred) as expected:
                self.assertEqual(len(actual), len(expected))
                for a, b in zip(actual, expected):
                    self.assertEqual(
                        a.get_pixmap().samples, b.get_pixmap().samples,
                        f"Page {a.number + 1} differs from the preferred PDF",
                    )

    def test_highlight_is_behind_text_and_spans_word_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "score.pdf"
            plain = Path(directory) / "plain.pdf"
            highlighted = Path(directory) / "highlighted.pdf"
            self.make_score(source)
            enlarge(source, plain)
            regions = enlarge(source, highlighted, highlight=True)
            region = regions[0]
            with pymupdf.open(plain) as before, pymupdf.open(highlighted) as after:
                crop = region.destination(1.5)
                a = before[0].get_pixmap(clip=crop, matrix=pymupdf.Matrix(3, 3))
                b = after[0].get_pixmap(clip=crop, matrix=pymupdf.Matrix(3, 3))
                plain_pixels = list(zip(*[iter(a.samples)] * 3))
                highlighted_pixels = list(zip(*[iter(b.samples)] * 3))
                yellow_pixels = 0
                black_pixels = 0
                for original, changed in zip(plain_pixels, highlighted_pixels):
                    if original == (255, 255, 255):
                        self.assertEqual(changed[:2], (255, 255))
                        self.assertLessEqual(changed[2], 154)
                        yellow_pixels += 1
                    elif original == (0, 0, 0):
                        self.assertEqual(original, changed)
                        black_pixels += 1
                self.assertGreater(yellow_pixels, 100)
                self.assertGreater(black_pixels, 20)
                other_voice = pymupdf.Rect(80, 175, 300, 210)
                self.assertEqual(
                    before[0].get_pixmap(clip=other_voice).samples,
                    after[0].get_pixmap(clip=other_voice).samples,
                )
                self.assertEqual(len(list(after[0].annots())), 0)

    def test_opaque_score_background_preserves_highlight_and_boldening(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder / "opaque.pdf"
            self.make_score(source)
            with pymupdf.open(source) as document:
                page = document[0]
                page.draw_rect(
                    page.rect, color=None, fill=(1, 1, 1), overlay=False,
                )
                document.save(folder / "backed.pdf")
            source = folder / "backed.pdf"
            for width in (1, 1.05):
                with self.subTest(width=width):
                    plain = folder / f"plain-{width}.pdf"
                    bold = folder / f"bold-{width}.pdf"
                    regions = enlarge(
                        source, plain, width=width, weight=0, highlight=True,
                    )
                    enlarge(source, bold, width=width, weight=0.22, highlight=True)
                    crop = regions[0].destination(1.5)
                    ink = []
                    for target in (plain, bold):
                        with pymupdf.open(target) as document:
                            pixmap = document[0].get_pixmap(
                                clip=crop, matrix=pymupdf.Matrix(4, 4),
                            )
                            pixels = list(zip(*[iter(pixmap.samples)] * 3))
                            white = sum(min(pixel) > 245 for pixel in pixels)
                            self.assertEqual(white, 0)
                            ink.append(sum(max(pixel) < 128 for pixel in pixels))
                    self.assertGreater(ink[1], ink[0] * 1.15)

    def test_missing_label_reports_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "score.pdf"
            self.make_score(source, "Soprano")
            with pymupdf.open(source) as document:
                with self.assertRaisesRegex(ValueError, "No labelled Alto"):
                    find_lyric_regions(document, {"alto", "a."})

    def test_ambiguous_row_reports_error(self) -> None:
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((40, 100), "Alto", fontsize=12)
            page.insert_text((100, 122), "First lyric line", fontsize=11)
            page.insert_text((100, 136), "Second lyric line", fontsize=11)
            with self.assertRaisesRegex(ValueError, "exactly one lyric line"):
                find_lyric_regions(document, {"alto"})

    def test_custom_lyric_offsets_exclude_directions_not_lyric_fragments(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "score.pdf"
            target = Path(directory) / "larger.pdf"
            with pymupdf.open() as document:
                page = document.new_page()
                page.insert_text((40, 100), "Alto", fontsize=12)
                page.insert_text((100, 119), "(Drums)", fontsize=11)
                page.insert_text((300, 124), "you'll freeze", fontsize=11)
                document.save(source)
                with self.assertRaisesRegex(ValueError, "exactly one lyric line"):
                    find_lyric_regions(document, {"alto"})
            regions = enlarge(
                source, target, lyric_offsets=(22, 32), expected_lines=1,
                width=1.05, highlight=True,
            )
            with pymupdf.open(source) as before, pymupdf.open(target) as after:
                direction = pymupdf.Rect(95, 105, 160, 123)
                self.assertEqual(
                    before[0].get_pixmap(clip=direction).samples,
                    after[0].get_pixmap(clip=direction).samples,
                )
                self.assertIn("you'll freeze", before[0].get_text(clip=regions[0].clip))
            with pymupdf.open() as document:
                page = document.new_page()
                page.insert_text((40, 100), "Alto", fontsize=12)
                page.insert_text((100, 124), "you", fontsize=11)
                page.insert_text((200, 130), "'ll", fontsize=11)
                with self.assertRaisesRegex(ValueError, "exactly one lyric line"):
                    find_lyric_regions(document, {"alto"}, (22, 32))

    def test_invalid_lyric_offsets_report_error(self) -> None:
        for offsets in ((32, 22), (-1, 32), (float("nan"), 32), (22, float("inf"))):
            with self.subTest(offsets=offsets), pymupdf.open() as document:
                with self.assertRaisesRegex(ValueError, "Lyric offsets"):
                    find_lyric_regions(document, {"alto"}, offsets)

    def test_safety_checks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "score.pdf"
            self.make_score(source)
            with self.assertRaisesRegex(ValueError, "overwrite"):
                enlarge(source, source)
            target = Path(directory) / "output.pdf"
            for height in (0, 3, float("nan")):
                with self.subTest(height=height), self.assertRaises(ValueError):
                    enlarge(source, target, height=height)
            for width in (0.9, 1.3, float("nan")):
                with self.subTest(width=width), self.assertRaises(ValueError):
                    enlarge(source, target, width=width)
            with self.assertRaisesRegex(ValueError, "Expected 2"):
                enlarge(source, target, expected_lines=2)
            self.assertFalse(target.exists())
            target.write_bytes(b"existing file")
            with self.assertRaises(FileExistsError):
                enlarge(source, target)
            self.assertEqual(target.read_bytes(), b"existing file")


if __name__ == "__main__":
    unittest.main()
