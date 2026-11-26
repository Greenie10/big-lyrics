#!/usr/bin/env python3
"""Enlarge and darken Alto lyrics in text/vector choir PDFs; see README.md."""

import argparse
import math
from dataclasses import dataclass
from pathlib import Path

import pymupdf


@dataclass(frozen=True)
class LyricRegion:
    page_number: int
    clip: pymupdf.Rect
    word_clips: tuple[pymupdf.Rect, ...] = ()

    def destination(self, height: float) -> pymupdf.Rect:
        # Keep the top fixed so enlarged letters do not grow into the notes above.
        return pymupdf.Rect(
            self.clip.x0, self.clip.y0,
            self.clip.x1, self.clip.y0 + self.clip.height * height,
        )


@dataclass(frozen=True)
class NumericAnnotation:
    page_number: int
    kind: str
    text: str
    span: pymupdf.Rect


def parse_color(value: str | tuple[float, float, float] | list[float]) -> tuple[float, float, float]:
    if isinstance(value, str):
        match = value.strip().lower()
        named = {
            "pink": (1.0, 0.5, 0.8),
            "magenta": (1.0, 0.0, 1.0),
            "red": (1.0, 0.0, 0.0),
            "yellow": (1.0, 1.0, 0.0),
            "blue": (0.0, 0.0, 1.0),
            "green": (0.0, 0.6, 0.0),
            "black": (0.0, 0.0, 0.0),
            "white": (1.0, 1.0, 1.0),
        }
        if match in named:
            return named[match]
        if match.startswith("#"):
            hex_value = match[1:]
            if len(hex_value) == 3:
                hex_value = "".join(ch * 2 for ch in hex_value)
            if len(hex_value) == 6:
                return tuple(int(hex_value[index:index + 2], 16) / 255 for index in (0, 2, 4))
        if "," in match:
            parts = tuple(float(part.strip()) for part in match.split(","))
            if len(parts) == 3:
                return parts
        raise ValueError(f"Unsupported color: {value!r}")
    if isinstance(value, (tuple, list)) and len(value) == 3:
        return tuple(float(component) for component in value)
    raise ValueError(f"Unsupported color: {value!r}")


def find_numeric_annotations(document: pymupdf.Document) -> list[NumericAnnotation]:
    annotations: list[NumericAnnotation] = []
    seen: set[tuple[int, str, str, int, int]] = set()
    for page_number, page in enumerate(document):
        spans = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
        ]
        for span in spans:
            text = span["text"].strip()
            if not text or not text.isdigit() or len(text) > 3:
                continue
            if any(
                name in span["font"].casefold()
                for name in ("opus", "music", "bravura", "maestro", "helsinki")
            ):
                continue
            origin_x, origin_y = span["origin"]
            width = page.rect.width
            height = page.rect.height
            if origin_x > width * 0.72 and origin_y < height * 0.18:
                kind = "page"
            elif origin_x < width * 0.25 and origin_y > 20 and origin_y < height * 0.9:
                # Check if this is actually a page number at the top left
                # Page numbers appear very near top (y < 95) and are single digit
                if len(text) == 1 and origin_y < 95:
                    kind = "page"
                else:
                    kind = "bar"
            else:
                continue
            key = (page_number, kind, text, round(origin_x), round(origin_y))
            if key in seen:
                continue
            seen.add(key)
            annotations.append(NumericAnnotation(
                page_number=page_number,
                kind=kind,
                text=text,
                span=pymupdf.Rect(span["bbox"]),
            ))
    return annotations


def find_lyric_regions(
    document: pymupdf.Document, labels: set[str],
    lyric_offsets: tuple[float, float] = (18, 40),
) -> list[LyricRegion]:
    minimum, maximum = lyric_offsets
    if not all(math.isfinite(value) for value in lyric_offsets) or not (
        0 <= minimum <= maximum
    ):
        raise ValueError("Lyric offsets must be finite, nonnegative, and increasing.")
    regions = []
    for page_number, page in enumerate(document):
        if page.rotation:
            raise ValueError(f"Page {page_number + 1} is rotated; normalize it first.")
        spans = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
        ]
        staff_labels = [
            span for span in spans
            if span["text"].strip().casefold() in labels
            and span["origin"][0] < page.rect.width * 0.18
        ]
        for label in staff_labels:
            label_x, label_y = label["origin"]
            lyrics = [
                span for span in spans
                if span["text"].strip()
                and span["origin"][0] > label_x + 25
                and minimum <= span["origin"][1] - label_y <= maximum
                and not any(
                    name in span["font"].casefold()
                    for name in ("opus", "music", "bravura", "maestro", "helsinki")
                )
            ]
            if not lyrics:
                continue
            baselines = [span["origin"][1] for span in lyrics]
            if max(baselines) - min(baselines) > 1.5:
                raise ValueError(
                    f"Page {page_number + 1}, staff at y={label_y:.1f}: "
                    "could not identify exactly one lyric line. "
                    "This PDF needs its layout checked manually."
                )
            clip = pymupdf.Rect(lyrics[0]["bbox"])
            for span in lyrics[1:]:
                clip.include_rect(pymupdf.Rect(span["bbox"]))
            clip = clip + (-0.3, -0.3, 0.3, 0.3)
            words = sorted(
                (word for word in page.get_text("words")
                 if clip.contains(pymupdf.Point(
                     (word[0] + word[2]) / 2, (word[1] + word[3]) / 2,
                 ))),
                key=lambda word: word[0],
            )
            word_clips = tuple(
                pymupdf.Rect(word[0], clip.y0, word[2], clip.y1)
                for word in words
            )
            regions.append(LyricRegion(page_number, clip, word_clips))
    if not regions:
        raise ValueError(
            "No labelled Alto lyric lines found. Scanned PDFs and scores without "
            "repeated Alto/A. staff labels are not supported automatically."
        )
    return regions


def enlarge(
    input_path: Path,
    output_path: Path,
    *,
    height: float = 1.5,
    width: float = 1,
    weight: float = 0.22,
    labels: set[str] | None = None,
    expected_lines: int | None = None,
    highlight: bool = False,
    lyric_offsets: tuple[float, float] = (18, 40),
    page_number_size: float = 32.0,
    bar_number_size: float = 32.0,
    bar_number_color: str | tuple[float, float, float] | list[float] = "pink",
    page_number_color: str | tuple[float, float, float] | list[float] = "green",
) -> list[LyricRegion]:
    if input_path.resolve() == output_path.resolve():
        raise ValueError("The output must not overwrite the input.")
    if output_path.exists():
        raise FileExistsError(f"Output already exists: {output_path}")
    if not math.isfinite(height) or not 1 <= height <= 2:
        raise ValueError("Height must be between 1 and 2.")
    if not math.isfinite(width) or not 1 <= width <= 1.25:
        raise ValueError("Width must be between 1 and 1.25.")
    if not math.isfinite(weight) or not 0 <= weight <= 0.5:
        raise ValueError("Weight must be between 0 and 0.5 points.")
    selected_labels = (
        {"alto", "a."} if labels is None
        else {label.strip().casefold() for label in labels}
    )
    with pymupdf.open(input_path) as source:
        if source.needs_pass:
            raise ValueError("Unlock the password-protected PDF first.")
        regions = find_lyric_regions(source, selected_labels, lyric_offsets)
        if expected_lines is not None and len(regions) != expected_lines:
            raise ValueError(
                f"Expected {expected_lines} lyric lines, found {len(regions)}."
            )
        opaque_pages = set()
        for page_number in sorted({region.page_number for region in regions}):
            page = source[page_number]
            clips = [r.clip for r in regions if r.page_number == page_number]
            backgrounds = [
                drawing["rect"] for drawing in page.get_drawings()
                if drawing["fill"] == (1, 1, 1)
            ]
            backgrounds.extend(
                pymupdf.Rect(image["bbox"]) for image in page.get_image_info()
            )
            if any(rect.intersects(clip) for rect in backgrounds for clip in clips):
                opaque_pages.add(page_number)
        with pymupdf.open(input_path) as output:
            for region in regions:
                page = output[region.page_number]
                destination = region.destination(height)
                if not page.rect.contains(destination):
                    raise ValueError(
                        f"Enlarged lyrics would leave page {region.page_number + 1}."
                    )
                page.draw_rect(region.clip, color=None, fill=(1, 1, 1))
                if highlight:
                    # Create a highlight band that spans the full width of the page
                    band = pymupdf.Rect(
                        0,  # Start from left edge
                        destination.y0 - 0.5,
                        page.rect.width,  # Extend to right edge
                        destination.y1 + 0.5
                    )
                    band.intersect(page.rect)
                    page.draw_rect(band, color=None, fill=(1, 1, 0.6))
                clips = (region.clip,) if width == 1 else region.word_clips
                if not clips:
                    raise ValueError(
                        f"Could not identify lyric words on page {region.page_number + 1}."
                    )
                # Widen individual words without moving their centers or baselines.
                for clip in clips:
                    extra = clip.width * (width - 1) / 2
                    target = pymupdf.Rect(
                        clip.x0 - extra, destination.y0,
                        clip.x1 + extra, destination.y1,
                    )
                    if not page.rect.contains(target + (-weight, 0, weight, 0)):
                        raise ValueError(
                            f"Enlarged lyrics would leave page {region.page_number + 1}."
                        )
                    for shift in (-weight, 0, weight):
                        source_xref = page.show_pdf_page(
                            target + (shift, 0, shift, 0),
                            source, region.page_number,
                            clip=clip, keep_proportion=False, overlay=True,
                        )
                        if region.page_number in opaque_pages:
                            # White must not erase the band or earlier boldening copies.
                            output.xref_set_key(
                                source_xref, "Group",
                                "<< /S /Transparency /I true /K false >>",
                            )
                            wrapper_xref = max(
                                form[0] for form in page.get_xobjects()
                                if form[2] == 0
                            )
                            output.xref_set_key(
                                wrapper_xref, "Resources/ExtGState",
                                "<< /LyricsMultiply << /BM /Multiply >> >>",
                            )
                            output.update_stream(
                                wrapper_xref,
                                b"q /LyricsMultiply gs /fullpage Do Q",
                            )
            for annotation in find_numeric_annotations(output):
                if annotation.kind == "page":
                    continue  # Skip page numbers entirely
                if annotation.kind == "bar":
                    if bar_number_size <= 0:
                        continue
                    # Check if this bar number is unusually large (already processed)
                    if annotation.span.width > 50 or annotation.span.height > 50:
                        continue
                    pad_left = 10
                    pad_top = 20
                    pad_right = 20
                    pad_bottom = 8
                    highlight_rect = annotation.span + (-pad_left, -pad_top, pad_right, pad_bottom)
                    highlight_rect.intersect(output[annotation.page_number].rect)
                    output[annotation.page_number].draw_rect(
                        highlight_rect,
                        color=None,
                        fill=parse_color(bar_number_color),
                    )
                    output[annotation.page_number].insert_text(
                        (annotation.span.x0 - 2, annotation.span.y1),
                        annotation.text,
                        fontsize=bar_number_size,
                        color=(0, 0, 0),
                    )
            
            # Add large green page numbers to all pages on the top right with white background
            if page_number_size > 0:
                for page_idx in range(len(output)):
                    page = output[page_idx]
                    page_num_text = str(page_idx + 1)
                    right_x = page.rect.width - 50
                    top_y = 40
                    
                    # Draw white background rectangle behind the page number
                    # Extend only 1/3 of the way down to obscure any original page numbers
                    bg_rect = pymupdf.Rect(
                        right_x - 10,
                        top_y - 5,
                        page.rect.width - 5,
                        top_y + 20
                    )
                    page.draw_rect(bg_rect, color=None, fill=(1, 1, 1))
                    
                    # Draw the green page number on top
                    page.insert_text(
                        (right_x, top_y),
                        page_num_text,
                        fontsize=page_number_size,
                        color=parse_color(page_number_color),
                    )
            output.save(output_path, garbage=4, deflate=True)
    with pymupdf.open(output_path) as result:
        for page in result:
            if not page.get_text().strip():
                raise RuntimeError(f"Output page {page.number + 1} has no text.")
    return regions


def initial_capitals(text: str) -> str:
    """Capitalise the first letter of each space-separated word, keeping the rest."""
    return " ".join(word[:1].upper() + word[1:] for word in text.split(" "))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Original, unmodified PDF")
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument(
        "--height", type=float, default=1.5,
        help="Letter height relative to original (1 to 2; default: 1.5)",
    )
    parser.add_argument(
        "--width", type=float, default=1,
        help="Word width relative to original (1 to 1.25; default: 1)",
    )
    parser.add_argument(
        "--weight", type=float, default=0.22,
        help="Horizontal boldening in points (0 to 0.5; default: 0.22)",
    )
    parser.add_argument(
        "--label", action="append",
        help="Repeated staff label to match; repeat for abbreviations (default: Alto, A.)",
    )
    parser.add_argument("--expected-lines", type=int, help="Fail if line count differs")
    parser.add_argument(
        "--lyric-offsets", type=float, nargs=2, default=(18, 40),
        metavar=("MIN", "MAX"),
        help="Lyric baseline distance below staff labels in PDF points (default: 18 40)",
    )
    parser.add_argument(
        "--highlight", action="store_true",
        help="Add a continuous pale bright-yellow band behind each lyric line",
    )
    parser.add_argument(
        "--page-number-size", type=float, default=32.0,
        help="Point size for page numbers; set 0 to leave them unchanged",
    )
    parser.add_argument(
        "--bar-number-size", type=float, default=32.0,
        help="Point size for bar numbers; set 0 to leave them unchanged",
    )
    parser.add_argument(
        "--bar-number-color", default="pink",
        help="Colour for bar numbers (for example: pink, #ff80c0, 1,0.5,0.8)",
    )
    parser.add_argument(
        "--page-number-color", default="green",
        help="Colour for page numbers (for example: green, #00aa00, 0,0.6,0)",
    )
    args = parser.parse_args()
    output_path = args.output or args.input.with_name(
        f"{initial_capitals(args.input.stem)} - Alto Lyrics Extra Large"
        f"{' Highlighted' if args.highlight else ''}.pdf"
    )
    try:
        regions = enlarge(
            args.input, output_path, height=args.height, width=args.width,
            weight=args.weight,
            labels=set(args.label) if args.label else None,
            expected_lines=args.expected_lines,
            highlight=args.highlight,
            lyric_offsets=(args.lyric_offsets[0], args.lyric_offsets[1]),
            page_number_size=args.page_number_size,
            bar_number_size=args.bar_number_size,
            bar_number_color=args.bar_number_color,
        page_number_color=args.page_number_color,
        )
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Saved: {output_path}")
    for page_number in sorted({region.page_number for region in regions}):
        count = sum(region.page_number == page_number for region in regions)
        print(f"  Page {page_number + 1}: {count} lyric lines")
    print("Visually check every page before printing, especially tightly spaced systems.")


if __name__ == "__main__":
    main()
