# SPDX-License-Identifier: AGPL-3.0-only
import argparse
import json
import math
import sys
from contextlib import closing, contextmanager
from pathlib import Path

import pypdfium2 as pdfium
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError


def page_numbers(spec, count):
    numbers = []
    for part in spec.split(","):
        ends = part.strip().split("-")
        if len(ends) > 2 or not all(s.isascii() and s.isdecimal() for s in ends):
            raise ValueError("use a comma-separated page list such as 3,1-2")
        first, last = int(ends[0]), int(ends[-1])
        if not 1 <= first <= last <= count:
            raise ValueError(f"page selection {part!r} is outside 1..{count} or descends")
        numbers.extend(range(first, last + 1))
    return numbers


@contextmanager
def new_output(path):
    with path.open("xb") as target:
        try:
            yield target
            target.flush()
        except BaseException:
            target.close()
            path.unlink()
            raise


def inspect_pdf(reader):
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        unit = float(page.user_unit)
        pages.append({
            "page": number,
            "width_pt": float(page.mediabox.width) * unit,
            "height_pt": float(page.mediabox.height) * unit,
            "rotation": page.rotation % 360,
        })
    info = reader.metadata
    return {"page_count": len(pages), "title": str(info.title) if info and info.title else None, "pages": pages}


def preview_pdf(source, reader, args):
    if not 1 <= args.page <= len(reader.pages):
        raise ValueError(f"page must be in 1..{len(reader.pages)}")
    if not 16 <= args.max_size <= 2048:
        raise ValueError("--max-size must be between 16 and 2048 pixels")
    source.seek(0)
    with closing(pdfium.PdfDocument(source)) as doc, closing(doc[args.page - 1]) as page:
        width, height = page.get_size()
        if not all(math.isfinite(v) and v > 0 for v in (width, height)):
            raise ValueError("page dimensions must be positive and finite")
        scale = math.nextafter(args.max_size / max(width, height), 0)
        with closing(page.render(scale=scale)) as bitmap, closing(bitmap.to_pil()) as image:
            if max(image.size) > args.max_size:
                raise ValueError("renderer exceeded the requested pixel limit")
            with new_output(args.output) as out:
                image.save(out, format="PNG")


def extract_pdf(reader, args):
    if args.rotate not in (0, 90, 180, 270):
        raise ValueError("--rotate must be 0, 90, 180 or 270 clockwise degrees")
    numbers = page_numbers(args.pages, len(reader.pages))
    with PdfWriter() as writer:
        for n in numbers:
            result = writer.add_page(reader.pages[n - 1])
            if args.rotate:
                result.rotate(args.rotate)
        with new_output(args.output) as out:
            writer.write(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Inspect, preview or extract pages from a local, unencrypted PDF.")
    sub = parser.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("inspect", help="print page metadata as JSON")
    preview = sub.add_parser("preview", help="render one page to a new PNG")
    extract = sub.add_parser("extract", help="copy selected pages to a new PDF")
    for command in (inspect, preview, extract):
        command.add_argument("input", type=Path, metavar="INPUT.pdf")
    for command in (preview, extract):
        command.add_argument("--output", type=Path, required=True, help="new file in an existing directory")
    preview.add_argument("--page", type=int, required=True, help="one-based page number")
    preview.add_argument("--max-size", type=int, default=1200, help="longest side in pixels (16..2048, default 1200)")
    extract.add_argument("--pages", required=True, help="ordered, one-based list such as 3,1-2")
    extract.add_argument("--rotate", type=int, default=0, help="additional clockwise rotation (0, 90, 180 or 270)")
    args = parser.parse_args(argv)
    try:
        with args.input.open("rb") as source:
            reader = PdfReader(source)
            if reader.is_encrypted:
                raise ValueError("encrypted PDFs are not supported")
            if args.command == "inspect":
                print(json.dumps(inspect_pdf(reader), ensure_ascii=True, allow_nan=False))
            elif args.command == "preview":
                preview_pdf(source, reader, args)
            else:
                extract_pdf(reader, args)
    except FileExistsError:
        print("error: output already exists", file=sys.stderr)
        return 1
    except (OSError, ValueError, PyPdfError, pdfium.PdfiumError, OverflowError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
