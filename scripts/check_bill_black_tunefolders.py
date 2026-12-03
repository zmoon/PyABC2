"""Crawl Bill Black's tunefolders directory and compare with pyabc2 definitions."""

from __future__ import annotations

import argparse
import re
from urllib.parse import urljoin

import requests

from pyabc2.sources.bill_black import _get_session
from pyabc2.sources.bill_black_tunefolders import COLLECTIONS, ITTL, get_collection

BASE_URL = f"{ITTL}tunefolders/"
_ABC_FILE_RE = re.compile(r"-ABC\.(?:rtf|txt|abc)$", flags=re.IGNORECASE)


def _list_dir(session: requests.Session, url: str) -> tuple[list[str], list[str]]:
    r = session.get(url, timeout=10)
    r.raise_for_status()
    dirs: list[str] = []
    files: list[str] = []
    for href in re.findall(r'href=["\']([^"\']+)["\']', r.text, flags=re.IGNORECASE):
        if href.startswith(("?", "/", "http")) or href in {"./", "../"}:
            continue
        if href.endswith("/"):
            dirs.append(href)
        else:
            files.append(href)
    return dirs, files


def crawl_abc_urls(
    session: requests.Session,
    url: str,
    *,
    max_depth: int = 3,
) -> tuple[list[str], list[str]]:
    """Return ``(abc_urls, all_file_urls)`` found recursively under ``url``."""
    abc_urls: list[str] = []
    all_files: list[str] = []

    def _walk(curr: str, depth: int) -> None:
        dirs, files = _list_dir(session, curr)
        for fn in files:
            full = urljoin(curr, fn)
            all_files.append(full)
            if _ABC_FILE_RE.search(fn):
                abc_urls.append(full)
        if depth < max_depth:
            for d in dirs:
                _walk(urljoin(curr, d), depth + 1)

    _walk(url, 0)
    return abc_urls, all_files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "keys",
        nargs="*",
        help="Collection keys to check (default: all tracked collections).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Also crawl untracked folders under tunefolders/.",
    )
    args = parser.parse_args(argv)

    session = _get_session()
    collections = [get_collection(k) for k in args.keys] if args.keys else COLLECTIONS
    mismatches = 0

    for c in collections:
        folder_url = f"{BASE_URL}{c.folder}/"
        try:
            found, all_files = crawl_abc_urls(session, folder_url)
        except requests.RequestException as exc:
            mismatches += 1
            print(f"ERROR    {c.key:6s} ({c.folder}/): {exc}")
            continue
        if sorted(found) == sorted(c.abc_urls):
            print(f"OK       {c.key:6s} ({c.folder}/): {len(found)} file(s)")
        else:
            mismatches += 1
            print(f"MISMATCH {c.key:6s} ({c.folder}/):")
            print("  configured:")
            for u in c.abc_urls:
                print(f"    {u}")
            print("  found (-ABC.*):")
            for u in found or ["(none)"]:
                print(f"    {u}")
            if not found:
                print("  all files:")
                for u in all_files:
                    print(f"    {u}")

    if args.all:
        tracked = {f"{c.folder}/" for c in COLLECTIONS}
        top_dirs, _ = _list_dir(session, BASE_URL)
        print("\nUntracked folders:")
        for d in top_dirs:
            if d in tracked:
                continue
            try:
                found, all_files = crawl_abc_urls(session, urljoin(BASE_URL, d))
            except requests.RequestException as exc:
                print(f"  {d}: ERROR ({exc})")
                continue
            shown = found or all_files
            print(f"  {d}: {len(shown)} file(s)")
            for u in shown:
                print(f"    {u.removeprefix(BASE_URL)}")

    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
