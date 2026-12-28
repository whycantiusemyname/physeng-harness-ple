# Copyright 2026 PhysEng-Harness Contributors
# SPDX-License-Identifier: Apache-2.0
"""Small PDFium adapter for page-indexed search and bounded drawing crops."""

from __future__ import annotations

from contextlib import closing
from io import BytesIO
import math
from threading import RLock


# PDFium does not allow concurrent calls, even for separate documents.
_PDF_LOCK = RLock()


def read_pages(data: bytes) -> list[tuple[int, str]]:
  """Extract text in display order. Normalize PDFium's CRLF for clause matching."""
  with _PDF_LOCK:
    import pypdfium2 as pdfium

    pages = []
    with closing(pdfium.PdfDocument(data)) as doc:
      for i in range(len(doc)):
        with closing(doc[i]) as page, closing(page.get_textpage()) as text:
          pages.append((i + 1, text.get_text_bounded().replace("\r\n", "\n")))
    return pages


def render_page(
    data: bytes,
    number: int,
    dpi: int,
    box: list[float] | None,
    edge: int,
) -> tuple[bytes, int, float]:
  """Apply normalized top-left coordinates before allocating the output bitmap."""
  with _PDF_LOCK:
    import pypdfium2 as pdfium

    with closing(pdfium.PdfDocument(data)) as doc:
      count = len(doc)
      if not 1 <= number <= count:
        raise ValueError(f"page {number} out of range (PDF has {count} pages)")
      with closing(doc[number - 1]) as page:
        width, height = page.get_size()
        if not all(math.isfinite(x) and 0 < x <= 1_000_000 for x in (width, height)):
          raise ValueError("invalid PDF page size")
        crop = (0.0, 0.0, 0.0, 0.0)
        w, h = width, height
        if box and len(box) == 4:
          left, top, right, bottom = [max(0.0, min(1.0, float(v))) for v in box]
          cw, ch = width * (right - left), height * (bottom - top)
          if min(cw, ch) > 1:
            # Backend takes margins to remove in left, bottom, right, top order.
            crop = (width * left, height * (1 - bottom), width * (1 - right), height * top)
            w, h = cw, ch
        # Leave one pixel for rounding a partial page. Bound both dimensions before render.
        zoom = min(max(72, min(300, int(dpi))) / 72.0, (edge - 1) / max(1.0, w, h))
        if min(w, h) * zoom < 2 and any(crop):
          raise ValueError("crop too narrow to render at the pixel limit")
        with closing(page.render(scale=zoom, crop=crop)) as bitmap:
          with bitmap.to_pil() as image:
            if max(image.size) > edge:
              raise ValueError("renderer exceeded the requested pixel limit")
            buf = BytesIO()
            image.save(buf, format="PNG")
            return buf.getvalue(), count, round(zoom * 72, 1)
