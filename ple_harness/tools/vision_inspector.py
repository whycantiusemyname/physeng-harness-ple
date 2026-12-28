# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""Multimodal visual inspection utilities for engineering drawings, plots, and PDFs.

79.3% (23/29) of PLE dev tasks require visually inspecting PNG/JPG images or
rendered PDF engineering drawings. Caps raster dimensions before rendering ARCH
D/E sheets so large drawings never OOM the 4 GB serve container.
"""

from __future__ import annotations

import base64
import io
from typing import Any

MAX_IMAGE_BYTES = 350 * 1024
MAX_IMAGE_EDGE = 1600


def detect_image_mime(data: bytes) -> str | None:
  """Detects image MIME type strictly from magic bytes."""
  if len(data) < 12:
    return None
  if data.startswith(b"\x89PNG\r\n\x1a\n"):
    return "image/png"
  if data.startswith(b"\xff\xd8\xff"):
    return "image/jpeg"
  if data.startswith((b"GIF87a", b"GIF89a")):
    return "image/gif"
  if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
    return "image/webp"
  return None


def prepare_image_payload(
    data: bytes,
    max_edge: int = MAX_IMAGE_EDGE,
    max_bytes: int = MAX_IMAGE_BYTES,
    crop_box: list[float] | None = None,
) -> dict[str, Any]:
  """Validates, optionally crops/downscales, and encodes an image as data URL."""
  mime = detect_image_mime(data)
  if not mime:
    return {"ok": False, "error": "file is not a supported image (PNG/JPEG/GIF/WEBP)"}

  width = None
  height = None
  out_bytes = data
  out_mime = mime

  try:
    from PIL import Image  # pylint: disable=import-outside-toplevel

    with Image.open(io.BytesIO(data)) as img:
      w0, h0 = img.size
      work = img
      did_crop = False
      if crop_box and len(crop_box) == 4:
        x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in crop_box]
        if x1 > x0 and y1 > y0:
          px0 = max(0, min(w0 - 1, int(x0 * w0)))
          py0 = max(0, min(h0 - 1, int(y0 * h0)))
          px1 = max(px0 + 1, min(w0, int(x1 * w0)))
          py1 = max(py0 + 1, min(h0, int(y1 * h0)))
          work = work.crop((px0, py0, px1, py1))
          did_crop = True
      w, h = work.size
      if max(w, h) > max_edge or len(out_bytes) > max_bytes or did_crop:
        scale = min(1.0, max_edge / float(max(w, h, 1)))
        if scale < 1.0:
          work = work.resize((max(1, int(w * scale)), max(1, int(h * scale))))
        buf = io.BytesIO()
        if work.mode in ("RGBA", "LA", "P"):
          work.save(buf, format="PNG", optimize=True)
          out_mime = "image/png"
          rgb_fallback: Any = None
          if buf.tell() > max_bytes:
            bg = Image.new("RGB", work.size, (255, 255, 255))
            rgba = work.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[-1])
            rgb_fallback = bg
        else:
          rgb = work.convert("RGB")
          rgb.save(buf, format="PNG", optimize=True)
          out_mime = "image/png"
          rgb_fallback = rgb if buf.tell() > max_bytes else None

        if rgb_fallback is not None:
          cur = rgb_fallback
          for quality, shrink in ((85, 1.0), (74, 1.0), (68, 0.78), (60, 0.60)):
            if shrink < 1.0:
              cur = rgb_fallback.resize(
                  (max(1, int(rgb_fallback.width * shrink)), max(1, int(rgb_fallback.height * shrink)))
              )
            buf = io.BytesIO()
            cur.save(buf, format="JPEG", quality=quality, optimize=True)
            out_mime = "image/jpeg"
            if buf.tell() <= max_bytes:
              work = cur
              break
        out_bytes = buf.getvalue()
      width, height = work.size
  except ImportError:
    if len(out_bytes) > max_bytes:
      return {
          "ok": False,
          "error": (
              f"image is {len(out_bytes)} bytes (>{max_bytes}) and Pillow is unavailable; "
              "downscale inside the task container with python3 PIL/pdftoppm first"
          ),
      }
  except Exception as exc:  # pylint: disable=broad-exception-caught
    return {"ok": False, "error": f"image processing failed: {exc}"}

  if len(out_bytes) > max_bytes:
    return {
        "ok": False,
        "error": f"processed image still exceeds {max_bytes} bytes ({len(out_bytes)} bytes)",
    }

  b64 = base64.b64encode(out_bytes).decode("ascii")
  return {
      "ok": True,
      "mime_type": out_mime,
      "width": width,
      "height": height,
      "size_bytes": len(out_bytes),
      "data_url": f"data:{out_mime};base64,{b64}",
  }


def render_pdf_page_to_png(
    pdf_bytes: bytes,
    page: int = 1,
    dpi: int = 150,
    crop_box: list[float] | None = None,
) -> dict[str, Any]:
  """Render a page into a bounded, validated image payload."""
  try:
    from .pdf_engine import render_page

    png, count, effective = render_page(pdf_bytes, page, dpi, crop_box, MAX_IMAGE_EDGE)
    payload = prepare_image_payload(png)
    if payload.get("ok"):
      payload.update(page=page, total_pages=count, effective_dpi=effective)
    return payload
  except ImportError:
    return {"ok": False, "error": "PDFium unavailable. Use the task's pdftoppm fallback."}
  except Exception as exc:  # pylint: disable=broad-exception-caught
    return {"ok": False, "error": f"PDF render error: {exc}"}
