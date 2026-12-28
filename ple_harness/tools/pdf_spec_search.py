# Copyright 2026 PhysEng-Harness Contributors
# Licensed under the Apache License, Version 2.0

"""Engineering specification and building-code PDF clause & table search."""

from __future__ import annotations

import io
import pathlib
import re
from typing import Any

_HEADING_RE = re.compile(
    r"^(?:SECTION\s+\d{2}\s+\d{2}\s+\d{2}[^\n]*|"
    r"PART\s+[123]\s*[-–—]\s*[^\n]+|"
    r"(?:TABLE|FIGURE|CLAUSE|ARTICLE|CHAPTER)\s+[A-Z0-9.\-]+[^\n]*|"
    r"\d+(?:\.\d+){1,4}\s+[A-Z][^\n]{2,90})$",
    re.M,
)

_NUMERIC_ROW_RE = re.compile(r"(?:\b\d+(?:\.\d+)?\b.*){2,}")


def extract_pdf_pages_from_bytes(data: bytes) -> list[tuple[int, str]]:
  """Use PDFium first and pypdf as an independent text fallback."""
  try:
    from .pdf_engine import read_pages

    return read_pages(data)
  except Exception:  # pylint: disable=broad-exception-caught
    pass

  try:
    import pypdf  # pylint: disable=import-outside-toplevel

    reader = pypdf.PdfReader(io.BytesIO(data))
    pages = []
    for idx, page in enumerate(reader.pages, start=1):
      pages.append((idx, page.extract_text() or ""))
    return pages
  except Exception as exc:  # pylint: disable=broad-exception-caught
    raise RuntimeError(f"Unable to extract PDF text: {exc}") from exc


def extract_document_pages(path: str | pathlib.Path) -> list[tuple[int, str]]:
  """Extracts page-indexed text from a PDF or plain-text spec document."""
  p = pathlib.Path(path)
  if not p.exists():
    raise FileNotFoundError(f"document not found: {p}")
  if p.suffix.lower() == ".pdf":
    return extract_pdf_pages_from_bytes(p.read_bytes())
  text = p.read_bytes().decode("utf-8", errors="replace")
  lines = text.splitlines()
  pages = []
  chunk = 80
  for i in range(0, max(1, len(lines)), chunk):
    pages.append((i // chunk + 1, "\n".join(lines[i : i + chunk])))
  return pages


def _nearest_heading(lines: list[str], line_idx: int) -> str:
  for i in range(line_idx, -1, -1):
    candidate = lines[i].strip()
    if _HEADING_RE.match(candidate):
      return candidate[:140]
  return ""


def search_pages(
    pages: list[tuple[int, str]],
    query: str,
    regex: bool = False,
    tables_only: bool = False,
    context_lines: int = 3,
    max_hits: int = 12,
) -> dict[str, Any]:
  """Searches page-indexed engineering text and returns ranked cited snippets."""
  query_clean = (query or "").strip()
  if not query_clean:
    return {"ok": False, "error": "empty search query"}

  terms = [t for t in re.split(r"[^A-Za-z0-9.\-/]+", query_clean.lower()) if t]
  pattern = re.compile(query_clean, re.I) if regex else None

  scored_hits: list[tuple[float, dict[str, Any]]] = []
  headings_found: list[dict[str, Any]] = []

  for page_num, text in pages:
    lines = text.splitlines()
    for idx, line in enumerate(lines):
      stripped = line.strip()
      if _HEADING_RE.match(stripped) and len(headings_found) < 40:
        headings_found.append({"page": page_num, "heading": stripped[:140]})

      if tables_only and not _NUMERIC_ROW_RE.search(stripped):
        continue

      score = 0.0
      if pattern is not None:
        if pattern.search(line):
          score = 10.0
      else:
        low = line.lower()
        if query_clean.lower() in low:
          score += 12.0
        matched_terms = sum(1 for t in terms if t in low)
        if matched_terms > 0:
          score += matched_terms * 2.5
          if matched_terms == len(terms):
            score += 4.0
        if _NUMERIC_ROW_RE.search(stripped):
          score += 0.5

      if score > 0:
        lo = max(0, idx - context_lines)
        hi = min(len(lines), idx + context_lines + 1)
        snippet = "\n".join(lines[lo:hi]).strip()
        scored_hits.append((
            score,
            {
                "page": page_num,
                "line": idx + 1,
                "section": _nearest_heading(lines, idx),
                "score": round(score, 2),
                "snippet": snippet[:1200],
            },
        ))

  scored_hits.sort(key=lambda item: (-item[0], item[1]["page"], item[1]["line"]))
  unique_hits: list[dict[str, Any]] = []
  seen_locs: set[tuple[int, int]] = set()
  for _, hit in scored_hits:
    bucket = (hit["page"], hit["line"] // max(1, context_lines + 1))
    if bucket in seen_locs:
      continue
    seen_locs.add(bucket)
    unique_hits.append(hit)
    if len(unique_hits) >= max_hits:
      break

  return {
      "ok": True,
      "total_pages": len(pages),
      "query": query_clean,
      "hit_count": len(unique_hits),
      "hits": unique_hits,
      "document_outline_sample": headings_found[:20],
  }


def search_pdf_file(
    path: str | pathlib.Path,
    query: str,
    regex: bool = False,
    tables_only: bool = False,
    context_lines: int = 3,
    max_hits: int = 12,
) -> dict[str, Any]:
  """Searches a PDF or text engineering specification on disk."""
  try:
    pages = extract_document_pages(path)
  except Exception as exc:  # pylint: disable=broad-exception-caught
    return {"ok": False, "error": str(exc)}
  res = search_pages(
      pages,
      query=query,
      regex=regex,
      tables_only=tables_only,
      context_lines=context_lines,
      max_hits=max_hits,
  )
  res["path"] = str(path)
  return res
