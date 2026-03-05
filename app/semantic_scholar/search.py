from __future__ import annotations

import os
import time
import re
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import islice
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, Optional

import requests


BASE_URL = "https://api.semanticscholar.org"
RETRYABLE_HTTP_STATUS = {429, 502, 503, 504}


def batched(iterable: Iterable[Any], n: int) -> Iterator[list[Any]]:
    """Batch iterable into lists of length n (last batch may be shorter)."""
    if n < 1:
        raise ValueError("n must be at least 1")
    it = iter(iterable)
    while True:
        batch = list(islice(it, n))
        if not batch:
            break
        yield batch


def safe_filename(value: str, max_len: int = 120) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", value).strip()
    if not cleaned:
        return "paper"
    return cleaned[:max_len]


def _sleep(seconds: float, reason: str, verbose: bool) -> None:
    if seconds <= 0:
        return
    if verbose:
        print(f"[SemanticScholar] sleep={seconds:.2f}s ({reason})")
    time.sleep(seconds)


def _retry_wait_seconds(
    response: requests.Response,
    attempt: int,
    *,
    backoff_base: float,
    backoff_max: float,
    jitter_ratio: float = 0.15,
) -> float:
    retry_after = response.headers.get("Retry-After")
    if retry_after:
        try:
            base_wait = float(retry_after)
        except ValueError:
            base_wait = backoff_base ** (attempt - 1)
    else:
        base_wait = backoff_base ** (attempt - 1)

    base_wait = min(backoff_max, base_wait)
    jitter = random.uniform(0.0, base_wait * jitter_ratio)
    return min(backoff_max, base_wait + jitter)


def _request_with_retries(
    session: requests.Session,
    method: str,
    url: str,
    *,
    max_retries: int,
    backoff_base: float,
    backoff_max: float,
    verbose: bool,
    timeout: int,
    **kwargs: Any,
) -> requests.Response:
    attempt = 0
    while True:
        attempt += 1
        response = session.request(method, url, timeout=timeout, **kwargs)
        if response.status_code < 400:
            return response

        retryable = response.status_code in RETRYABLE_HTTP_STATUS
        if (not retryable) or attempt > max_retries:
            try:
                body = response.text
            except Exception:
                body = "<no body>"
            err = requests.HTTPError(
                f"HTTP {response.status_code} for {response.url}\nBody: {body[:500]}",
                response=response,
            )
            response.close()
            raise err

        wait = _retry_wait_seconds(
            response,
            attempt,
            backoff_base=backoff_base,
            backoff_max=backoff_max,
        )
        response.close()
        _sleep(wait, f"retry status={response.status_code}", verbose)


def bulk_search(
    query: str,
    *,
    api_key: Optional[str] = None,
    max_results: int = 1000,
    batch_size: int = 1000,
    fields: str = "paperId,title,year,isOpenAccess,openAccessPdf,url,publicationDate,publicationTypes,citationCount",
    open_access_pdf_only: bool = True,
    sort: Optional[str] = None,
    year: Optional[str] = None,
    publication_types: Optional[str] = None,
    timeout: int = 30,
    user_agent: str = "SemanticScholarClient/1.0",
    verify_ssl: bool = True,
    verbose: bool = False,
    # --- new: rate limit + retries
    min_interval: float = 1.1,   # seconds between requests (safe default for 1 req/s)
    max_retries: int = 8,        # retries per request on 429/5xx
    backoff_base: float = 1.5,   # exponential backoff multiplier
    backoff_max: float = 60.0,   # cap sleep time
) -> Iterator[Dict[str, Any]]:
    """
    Bulk search com paginação por token.
    Inclui rate-limit (min_interval) + retries com backoff para 429/5xx.
    """

    api_key = api_key or os.getenv("S2_API_KEY")

    headers = {"User-Agent": user_agent, "Accept": "application/json"}
    if api_key:
        headers["x-api-key"] = api_key

    remaining = max(0, int(max_results))
    total_yielded = 0
    token: Optional[str] = None
    batch_index = 0

    last_request_ts = 0.0

    if verbose:
        print(f"[SemanticScholar] query='{query}' max_results={max_results} min_interval={min_interval}s")

    with requests.Session() as session:
        while remaining > 0:
            batch_index += 1

            params: Dict[str, Any] = {
                "query": query,
                "fields": fields,
                "limit": max(1, min(int(batch_size), 1000, remaining)),
            }
            if token:
                params["token"] = token
            if sort:
                params["sort"] = sort
            if year:
                params["year"] = year
            if publication_types:
                params["publicationTypes"] = publication_types

            # ---- throttle (ensure >= min_interval between requests)
            now = time.time()
            elapsed = now - last_request_ts
            if elapsed < min_interval:
                _sleep(min_interval - elapsed, "throttle", verbose)

            if verbose:
                tok = "yes" if token else "no"
                print(f"[SemanticScholar] batch={batch_index} request token={tok} limit={params['limit']}")

            resp = _request_with_retries(
                session,
                "GET",
                f"{BASE_URL}/graph/v1/paper/search/bulk",
                params=params,
                headers=headers,
                verify=verify_ssl,
                max_retries=max_retries,
                backoff_base=backoff_base,
                backoff_max=backoff_max,
                verbose=verbose,
                timeout=timeout,
            )
            last_request_ts = time.time()

            payload = resp.json() or {}
            raw_batch = payload.get("data") or []

            if verbose:
                print(f"[SemanticScholar] batch={batch_index} received={len(raw_batch)}")

            batch = raw_batch
            if open_access_pdf_only:
                batch = [
                    p for p in raw_batch
                    if p.get("isOpenAccess") and (p.get("openAccessPdf") or {}).get("url")
                ]
                if verbose:
                    print(f"[SemanticScholar] batch={batch_index} after_filter={len(batch)}")

            if not batch:
                token = payload.get("token")
                if verbose:
                    print(f"[SemanticScholar] batch={batch_index} empty_batch next_token={bool(token)}")
                if not token:
                    break
                continue

            for paper in batch:
                yield paper
                remaining -= 1
                total_yielded += 1
                if verbose and total_yielded % 50 == 0:
                    print(f"[SemanticScholar] progress={total_yielded}/{max_results}")
                if remaining <= 0:
                    break

            token = payload.get("token")
            if verbose:
                print(f"[SemanticScholar] batch={batch_index} yielded={total_yielded} remaining={remaining} next_token={bool(token)}")

            if not token:
                if verbose:
                    print("[SemanticScholar] no more tokens")
                break

    if verbose:
        print(f"[SemanticScholar] finished total={total_yielded}")

def download_pdf(
    pdf_url: str,
    output_path: Path,
    *,
    overwrite: bool = False,
    timeout: int = 30,
    user_agent: str = "SemanticScholarClient/1.0",
    verify_ssl: bool = True,
    max_retries: int = 8,
    backoff_base: float = 1.5,
    backoff_max: float = 60.0,
    verbose: bool = False,
) -> Path:
    """
    Baixa um PDF a partir de uma URL (streaming) e salva em output_path.
    Valida content-type para conter 'pdf'.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if output_path.exists() and not overwrite:
        return output_path

    tmp_path = output_path.with_suffix(f"{output_path.suffix}.part")
    with requests.Session() as session:
        with _request_with_retries(
            session,
            "GET",
            pdf_url,
            headers={"User-Agent": user_agent},
            stream=True,
            verify=verify_ssl,
            max_retries=max_retries,
            backoff_base=backoff_base,
            backoff_max=backoff_max,
            verbose=verbose,
            timeout=timeout,
        ) as resp:
            ctype = (resp.headers.get("content-type") or "").lower()
            if "pdf" not in ctype:
                raise ValueError(f"URL nao retornou PDF (content-type={ctype}): {pdf_url}")

            try:
                with tmp_path.open("wb") as f:
                    for chunk in resp.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                tmp_path.replace(output_path)
            finally:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)

    return output_path



