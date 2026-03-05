# Semantic Scholar Search Toolkit

Simple Python toolkit for searching papers and downloading open-access PDFs from Semantic Scholar.

## Project Structure

```text
app/
  search.py                    # runnable search example
  download.py                  # runnable search + PDF download example
  semantic_scholar/
    search.py                  # core library (bulk search + downloads)
requirements.txt
README.md
```

## Requirements

- Python 3.10+
- Install dependencies:

```bash
pip install -r requirements.txt
```

Current dependency list:

- `requests`

## Configuration

Set your Semantic Scholar API key (optional but recommended):

```powershell
$env:S2_API_KEY="your_api_key"
```

`bulk_search()` reads `S2_API_KEY` automatically when `api_key` is not passed.

## Quick Start

Run paper search example:

```bash
python app/search.py
```

Run search + PDF download example:

```bash
python app/download.py
```

By default, PDFs are saved to the `pdfs/` folder.

## Core API (`app/semantic_scholar/search.py`)

### `bulk_search(...)`

Token-paginated bulk search iterator with retry and rate-limit controls.

Key parameters:

- `query`: search string
- `max_results`: max total returned papers
- `batch_size`: API batch size per request (effective max: 1000)
- `fields`: returned paper fields
- `open_access_pdf_only`: keep only records with open-access PDF URL
- `sort`: sort field (for example `citationCount`, `publicationDate`)
- `year`: single year or range (for example `"2023"`, `"2020-"`, `"2018-2022"`)
- `publication_types`: publication type filter
- `min_interval`: minimum delay between requests
- `max_retries`, `backoff_base`, `backoff_max`: retry/backoff policy
- `verbose`: enables progress logs

### `download_pdf(...)`

Downloads a single PDF with:

- streaming download
- content-type validation (`pdf`)
- retry/backoff for transient errors
- atomic write (`.part` then rename)

## Python Usage Example

```python
from pathlib import Path
from app.semantic_scholar.search import bulk_search, download_pdf

output_dir = Path("papers_bulk")
output_dir.mkdir(parents=True, exist_ok=True)

papers = bulk_search(
    "deep learning",
    max_results=20,
    open_access_pdf_only=True,
    min_interval=1.2,
)

for paper in papers:
    paper_id = paper.get("paperId", "unknown")
    pdf_url = (paper.get("openAccessPdf") or {}).get("url")

    if not pdf_url:
        print(f"SKIP {paper_id}: no open-access PDF")
        continue

    try:
        path = download_pdf(pdf_url, output_dir / f"{paper_id}.pdf")
        print(f"OK {paper_id}: {path}")
    except Exception as error:
        print(f"FAIL {paper_id}: {error}")
```

## Reliability and Performance Notes

- Handles retries for `429`, `502`, `503`, and `504`
- Supports `Retry-After` header
- Uses exponential backoff with jitter
- Uses throttling (`min_interval`) to reduce rate-limit hits

## Common Issues

- `HTTP 429`: increase `min_interval` and/or reduce `workers`
- `HTTP 5xx`: increase `max_retries`
- `ValueError (non-PDF response)`: URL is not returning a valid PDF
- missing `S2_API_KEY`: set env var or pass `api_key`
