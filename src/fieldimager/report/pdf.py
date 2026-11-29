"""A small text-only PDF writer (SDD 17.2).

The daemon runs without a display, so the report is not drawn with Qt: this
writer lays out lines of text with the PDF base fonts (Helvetica, Courier),
which every viewer has. Text is encoded as WinAnsi (Latin-1 range); other
characters are replaced by ``?``. No dependency, deterministic output.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field

A4 = (595.28, 841.89)
MARGIN = 50.0
FONTS = {"regular": "F1", "bold": "F2", "mono": "F3"}
BASE_FONTS = {"F1": "Helvetica", "F2": "Helvetica-Bold", "F3": "Courier"}
# Average glyph widths (em fractions) for wrapping; Courier is exact.
WIDTH = {"regular": 0.52, "bold": 0.56, "mono": 0.6}


def _escape(text: str) -> bytes:
    raw = text.encode("cp1252", "replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


@dataclass
class Line:
    text: str
    style: str = "regular"
    size: float = 10.0
    gap: float = 3.0  # extra space after the line


@dataclass
class Document:
    title: str
    footer: str = ""
    lines: list[Line] = field(default_factory=list)

    def heading(self, text: str) -> None:
        self.lines.append(Line("", size=4))
        self.lines.append(Line(text, "bold", 13, 5))

    def text(self, text: str, style: str = "regular", size: float = 10.0) -> None:
        for chunk in wrap(text, style, size, A4[0] - 2 * MARGIN):
            self.lines.append(Line(chunk, style, size))

    def field(self, label: str, value: object, mono: bool = False) -> None:
        value_text = "" if value is None else str(value)
        style = "mono" if mono else "regular"
        width = A4[0] - 2 * MARGIN - 150
        chunks = wrap(value_text, style, 9.5 if mono else 10, width) or [""]
        self.lines.append(Line(f"\t{label}\t{chunks[0]}", style, 9.5 if mono else 10))
        for chunk in chunks[1:]:
            self.lines.append(Line(f"\t\t{chunk}", style, 9.5 if mono else 10))

    def render(self) -> bytes:
        pages = self._paginate()
        objects: list[bytes] = []

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        catalog = add(b"")  # placeholders, filled once page ids are known
        pages_id = add(b"")
        font_ids = {
            name: add(
                (
                    f"<< /Type /Font /Subtype /Type1 /BaseFont /{base} "
                    "/Encoding /WinAnsiEncoding >>"
                ).encode()
            )
            for name, base in BASE_FONTS.items()
        }
        fonts = " ".join(f"/{name} {oid} 0 R" for name, oid in font_ids.items())
        page_ids = []
        for number, page in enumerate(pages, start=1):
            stream = zlib.compress(self._content(page, number, len(pages)))
            content = add(
                b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream)
                + stream
                + b"\nendstream"
            )
            page_ids.append(
                add(
                    (
                        f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {A4[0]} {A4[1]}] "
                        f"/Resources << /Font << {fonts} >> >> /Contents {content} 0 R >>"
                    ).encode()
                )
            )
        kids = " ".join(f"{p} 0 R" for p in page_ids)
        objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()
        objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
        info = add(b"<< /Title (" + _escape(self.title) + b") /Producer (FieldImager) >>")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for oid, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % oid + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        for offset in offsets:
            out += b"%010d 00000 n \n" % offset
        out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
            len(objects) + 1,
            catalog,
            info,
            xref,
        )
        return bytes(out)

    def _paginate(self) -> list[list[Line]]:
        usable = A4[1] - 2 * MARGIN - 30
        pages: list[list[Line]] = [[]]
        used = 0.0
        for line in self.lines:
            height = line.size * 1.2 + line.gap
            if used + height > usable and pages[-1]:
                pages.append([])
                used = 0.0
            pages[-1].append(line)
            used += height
        return pages

    def _content(self, lines: list[Line], number: int, total: int) -> bytes:
        out = bytearray()
        y = A4[1] - MARGIN
        for line in lines:
            y -= line.size * 1.2
            columns = line.text.split("\t")
            x_positions = [MARGIN, MARGIN, MARGIN + 150] if len(columns) == 3 else [MARGIN]
            for idx, column in enumerate(columns):
                if not column:
                    continue
                style = line.style
                if len(columns) == 3 and idx == 1:
                    style = "bold"
                font = FONTS[style]
                size = line.size if not (len(columns) == 3 and idx == 1) else 9.5
                x = x_positions[min(idx, len(x_positions) - 1)]
                out += b"BT /%s %.1f Tf %.2f %.2f Td (" % (font.encode(), size, x, y)
                out += _escape(column) + b") Tj ET\n"
            y -= line.gap
        footer = f"{self.footer}    Page {number} of {total}".strip()
        out += b"BT /F1 7.5 Tf %.2f %.2f Td (" % (MARGIN, MARGIN - 20)
        out += _escape(footer) + b") Tj ET\n"
        return bytes(out)


def wrap(text: str, style: str, size: float, width: float) -> list[str]:
    """Greedy word wrap; long words (hashes) are cut."""
    limit = max(8, int(width / (size * WIDTH[style])))
    lines: list[str] = []
    for paragraph in str(text).splitlines() or [""]:
        current = ""
        for word in paragraph.split(" "):
            while len(word) > limit:
                if current:
                    lines.append(current)
                    current = ""
                lines.append(word[:limit])
                word = word[limit:]
            candidate = f"{current} {word}" if current else word
            if len(candidate) <= limit:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines
