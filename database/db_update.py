# SPDX-License-Identifier: Apache-2.0
#
# TigerTag NFC (RFID-compatible) Guide
# Copyright (c) 2025-2026 TigerSystem.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Implementing the TigerTag protocol requires no licence and no payment.
# See LICENSING.md.

"""Incremental sync for the TigerTag reference JSON files and the catalogue.

Reads the API's `all/last_update` endpoint, compares each per-dataset timestamp
against the local `last_update.json`, and only re-downloads the files whose
server-side timestamp has changed. Designed to keep the GitHub mirror nearly
identical to the live API while minimising commits and API load.

The product catalogue (`id_catalog.json`) rides along in the same run. It cannot
use the timestamp shortcut — see `sync_catalog` — so it is fetched every time and
compared byte-for-byte before anything is written.

The printer profiles (`printer_profiles/`, one file per printer brand) are fetched
and compared the same way — see `sync_printer_profiles`.

The run ends by writing `manifest.json`: every table with its sha256, size, entry
count and last change date, so a client can tell what changed and verify each
download without asking the GitHub API — see `write_manifest`.

Usage:
    python db_update.py              # sync, then refresh the manifest
    python db_update.py --check      # report what is stale, write nothing, exit 1
    python db_update.py --manifest   # refresh the manifest only, no network
"""

import collections
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone

import requests

from split_catalog import slugify

API_BASE = "https://api.tigertag.io/api:tigertag"
HTTP_TIMEOUT = 30

# The API has bad minutes: a 502 or a 503 on one call, fine again on the next.
# Without a retry one such answer fails the whole run, nothing is committed, and
# the snapshot waits six hours for the next schedule — three runs out of eight
# went that way at the end of September 2026. So a call is tried a few times
# before the run gives up. The waits are long on purpose: an overloaded backend
# is not helped by being asked again at once.
RETRY_WAITS = (5, 20, 60)               # seconds before attempts 2, 3 and 4
RETRY_STATUSES = {429, 500, 502, 503, 504}

# last_update key  ->  (API endpoint path,           local filename)
DATASETS = {
    "versions":           ("version/get/all",            "id_version.json"),
    "types":              ("type/get/all",               "id_type.json"),
    "brands":             ("brand/get/all",              "id_brand.json"),
    "filament_diameters": ("diameter/filament/get/all",  "id_diameter.json"),
    "filament_materials": ("material/get/all",           "id_material.json"),
    "aspects":            ("aspect/get/all",             "id_aspect.json"),
    "measure_units":      ("measure_unit/get/all",       "id_measure_unit.json"),
    # Container models (empty spools, bottles): tare weight, label per language, CDN picture.
    # Edited in the Manager's « Admin › Containers » (TigerTag-Manager#126).
    "containers":         ("container/get/all",          "id_container.json"),
}

TARGET_FOLDER = os.path.dirname(os.path.abspath(__file__))
LAST_UPDATE_PATH = os.path.join(TARGET_FOLDER, "last_update.json")


def load_local_last_update():
    if not os.path.exists(LAST_UPDATE_PATH):
        return {}
    try:
        with open(LAST_UPDATE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def request_with_retry(method, url, **kwargs):
    """One HTTP call, retried on what is worth retrying.

    Retried: the connection failing or timing out, and the statuses that mean
    "ask again" (429 and the 5xx in RETRY_STATUSES). NOT retried: any other 4xx,
    which means the request itself is wrong and will stay wrong.

    Returns a response that has already passed `raise_for_status()`. When every
    attempt fails, the LAST error is raised unchanged, so the caller and the log
    see exactly what the API answered.
    """
    attempts = len(RETRY_WAITS) + 1
    for attempt in range(1, attempts + 1):
        try:
            response = requests.request(method, url, **kwargs)
            if response.status_code not in RETRY_STATUSES:
                response.raise_for_status()
                return response
            problem = f"HTTP {response.status_code}"
            if attempt == attempts:
                response.raise_for_status()
        except (requests.ConnectionError, requests.Timeout) as exc:
            problem = type(exc).__name__
            if attempt == attempts:
                raise
        wait = RETRY_WAITS[attempt - 1]
        print(f"[retry] {url} — {problem}, attempt {attempt}/{attempts}, waiting {wait}s")
        time.sleep(wait)


def fetch_remote_last_update():
    response = request_with_retry("GET", f"{API_BASE}/all/last_update", timeout=HTTP_TIMEOUT)
    return response.json(), response.text


def write_atomic(path, text):
    """Write via a temp file + rename, so a good file is never half-replaced.

    `open(path, "w")` truncates BEFORE writing: a crash, a full disk or a killed
    process between those two moments leaves a truncated JSON that the app then
    fails to parse. `os.replace` is atomic on POSIX and on Windows, so the file at
    `path` is either entirely the old one or entirely the new one.
    """
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def validate_dataset(data, filename):
    """Refuse anything that would silently destroy a good reference file.

    Every dataset here is a non-empty JSON array. A 200 response is NOT proof of
    a good payload: an API can answer `[]` during a migration, `{"error": ...}`
    on a soft failure, or an HTML page from a proxy — all of which parse or fail
    in ways that would otherwise overwrite live data. The bar is deliberately
    crude and absolute: a list, and not empty.
    """
    if not isinstance(data, list):
        raise RuntimeError(
            f"{filename}: expected a JSON array, got {type(data).__name__} — refusing to overwrite"
        )
    if not data:
        raise RuntimeError(f"{filename}: the API returned an EMPTY array — refusing to overwrite")


def download_dataset(endpoint, filename):
    url = f"{API_BASE}/{endpoint}"
    response = request_with_retry("GET", url, timeout=HTTP_TIMEOUT)
    try:
        data = response.json()
    except ValueError as e:
        raise RuntimeError(f"Invalid JSON received for {filename}: {e}")
    validate_dataset(data, filename)
    path = os.path.join(TARGET_FOLDER, filename)
    write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2))
    return path


# ── The product catalogue ───────────────────────────────────────────────────
# Not in DATASETS above, because it does not behave like the reference tables:
# it is a paged POST rather than a single GET, and `all/last_update` carries no
# `products` key, so there is no server timestamp to compare before downloading.
#
# It lives here rather than in a script of its own so that "sync the database" is
# one command. A second script had to be remembered and invoked separately, and
# the workflow never did — which is how the catalogue sat frozen at whatever was
# committed by hand. The same folding was already done in TigerTag-Studio-Manager
# (`assets/db/tigertag/db_update.py`); keeping the two the same shape means a fix
# to one is a readable patch for the other.
CATALOG_FILE = "id_catalog.json"
CATALOG_KEY = "products"
# Since 2026-11-06 `product/get/all` serves at most 1 000 products a page: a larger
# `per_page` is capped by the server, and `nextPage` / `pageTotal` follow the cap.
# The endpoint reads a catalogue snapshot that Xano prepares in the background, so
# a page of 1 000 costs under a second (about 0.1 s from its response cache), while
# one request for everything held the instance for 10 s and delayed chip reads
# (TigerTag-Project/TigerTag-Manager#121). A full sync is about 21 requests.
#
# Asking for more than 1 000 still works (it is capped), but only 1 000 come back.
CATALOG_PER_PAGE = 1000
CATALOG_MAX_PAGES = 100   # runaway guard, NOT a catalogue-size limit
# The reference tables are single small GETs; a catalogue page is thousands of
# products, so it gets its own, longer budget.
CATALOG_TIMEOUT = 60

CATALOG_PATH = os.path.join(TARGET_FOLDER, CATALOG_FILE)


def fetch_catalog():
    """Walk every page of `product/get/all` and return the products as one list."""
    items, page, pages = [], 1, 0
    while page and pages < CATALOG_MAX_PAGES:
        response = request_with_retry(
            "POST",
            f"{API_BASE}/product/get/all",
            json={"page": page, "per_page": CATALOG_PER_PAGE},
            timeout=CATALOG_TIMEOUT,
        )
        payload = response.json()
        batch = payload.get("items") or []
        items.extend(batch)
        pages += 1
        page = payload.get("nextPage")
        print(f"[page] {pages}: +{len(batch)} products (total {len(items)})")
    if page:
        raise RuntimeError(
            f"stopped after {CATALOG_MAX_PAGES} pages with more to come — raise CATALOG_MAX_PAGES"
        )
    return items


def read_catalog_local():
    if not os.path.exists(CATALOG_PATH):
        return None
    try:
        with open(CATALOG_PATH, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def sync_catalog(check_only=False):
    """Rewrite `id_catalog.json` only when the catalogue actually differs.

    There is no server-side timestamp to compare first, so the whole catalogue is
    downloaded every run and the decision is made afterwards. Products sorted by
    `id` and keys sorted within each product, so an unchanged catalogue renders
    byte-identical: no rewrite, no 1.5 MB diff in everyone's clone, and the
    `git diff` that DOES appear is a real change worth reading.

    Returns (changed, newest_updated_at).
    """
    items = sorted(
        ({k: p[k] for k in sorted(p)} for p in fetch_catalog() if p and p.get("id") is not None),
        key=lambda p: p["id"],
    )
    validate_dataset(items, CATALOG_FILE)

    # `product/get/all` pages over a set with no guaranteed ordering, so rows can
    # shift between one page request and the next: the same product comes back
    # twice and another is never seen at all. The row count still matches, which
    # is why this went unnoticed — the file was the right length and quietly short
    # of real products. Fewer requests means fewer windows for it to happen, but
    # nothing about a page size makes it impossible.
    #
    # Duplicate ids are the visible symptom, so refuse on them rather than commit
    # a catalogue that is silently missing entries. A stale catalogue is a known
    # quantity; an incomplete one embedded in a reader is not.
    seen = collections.Counter(p["id"] for p in items)
    dupes = [pid for pid, n in seen.items() if n > 1]
    if dupes:
        raise RuntimeError(
            f"{CATALOG_FILE}: {len(items)} rows but {len(seen)} distinct ids — "
            f"{len(dupes)} duplicated, so roughly as many products were missed. "
            "This is unstable pagination in product/get/all, not a local fault. "
            "Re-run; if it persists, the endpoint needs a deterministic order or "
            "cursor paging. Refusing to overwrite."
        )

    fresh = json.dumps(items, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    current = read_catalog_local()

    # The catalogue's own newest `updated_at`, so the stamp means the same thing
    # as its neighbours: when the DATA last changed, not when this script ran.
    # Products without an `updated_at` are simply not candidates for the max;
    # they cannot make the stamp look newer than it is.
    newest = max(
        (p["updated_at"] for p in items if isinstance(p.get("updated_at"), int)),
        default=None,
    )

    if fresh == current:
        print(f"[ok]   {CATALOG_FILE}: up to date ({len(items)} products)")
        return False, newest

    if check_only:
        print(f"[stale] {CATALOG_FILE}: differs from the API ({len(items)} products)")
        return True, newest

    write_atomic(CATALOG_PATH, fresh)
    before = current.count('"id":') if current else 0
    print(f"[sync] {CATALOG_FILE}: {len(items)} products"
          + (f" (was {before})" if current else " (new file)"))
    return True, newest


# ── The printer profiles ────────────────────────────────────────────────────
# The filament profiles each printer brand knows (Bambu Lab's filament ids, Creality's
# material ids, Snapmaker's types), edited in the Manager's « Admin › Settings › Printer
# profiles ». One file per printer brand, so an app downloads only the brands of the
# printers it drives, and one shape for all of them: the rows of `metaprinter/get/all`.
#
# Fetched on every run and compared byte-for-byte, although `all/last_update` carries a
# `printer_profiles` date: a profile without temperatures of its own shows its material's,
# and a change to a material does not move that date.
PROFILES_KEY = "printer_profiles"
PROFILES_ENDPOINT = "metaprinter/get/all"
PROFILES_DIR = "printer_profiles"
PROFILES_FOLDER = os.path.join(TARGET_FOLDER, PROFILES_DIR)
PROFILES_INDEX = "index.json"
PROFILES_INDEX_FORMAT = 1


def split_profiles(rows):
    """Group the profiles by printer brand: {filename: (brand_id, brand, rows)}."""
    validate_dataset(rows, PROFILES_DIR)
    ids = [r.get("id") for r in rows]
    if None in ids or len(set(ids)) != len(ids):
        raise RuntimeError(f"{PROFILES_DIR}: a profile without an id, or twice the same — refusing to overwrite")
    brands = {}
    for row in rows:
        brand_id, brand = row.get("printer_brand_id"), row.get("printer_brand")
        if brand_id is None or not isinstance(brand, str) or not slugify(brand):
            raise RuntimeError(f"{PROFILES_DIR}: profile {row['id']} has no printer brand — refusing to overwrite")
        brands.setdefault(brand_id, (brand, []))[1].append(row)
    files = {}
    for brand_id, (brand, items) in brands.items():
        filename = f"{slugify(brand)}.json"
        if filename in files or filename == PROFILES_INDEX:
            filename = f"{slugify(brand)}_{brand_id}.json"
        files[filename] = (brand_id, brand, sorted(items, key=lambda r: (r.get("label") or "", r["id"])))
    return files


def sync_printer_profiles(check_only=False):
    """Rewrite the files of `printer_profiles/` whose content changed; returns their names."""
    response = request_with_retry("GET", f"{API_BASE}/{PROFILES_ENDPOINT}", timeout=HTTP_TIMEOUT)
    files = split_profiles(response.json())

    texts, entries = {}, []
    for filename in sorted(files):
        brand_id, brand, items = files[filename]
        texts[filename] = json.dumps(items, ensure_ascii=False, indent=2) + "\n"
        raw = texts[filename].encode("utf-8")
        entries.append({
            "printer_brand_id": brand_id,
            "printer_brand": brand,
            "file": filename,
            "entries": len(items),
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    texts[PROFILES_INDEX] = json.dumps(
        {"format": PROFILES_INDEX_FORMAT, "printers": entries}, ensure_ascii=False, indent=2) + "\n"

    changed = []
    for filename, text in texts.items():
        path = os.path.join(PROFILES_FOLDER, filename)
        try:
            with open(path, "r", encoding="utf-8") as f:
                current = f.read()
        except OSError:
            current = None
        if current == text:
            continue
        changed.append(f"{PROFILES_DIR}/{filename}")
        if not check_only:
            os.makedirs(PROFILES_FOLDER, exist_ok=True)
            write_atomic(path, text)

    # The file of a printer brand that has no profile left
    if os.path.isdir(PROFILES_FOLDER):
        for name in sorted(os.listdir(PROFILES_FOLDER)):
            if name.endswith(".json") and name not in texts:
                changed.append(f"{PROFILES_DIR}/{name}")
                if not check_only:
                    os.remove(os.path.join(PROFILES_FOLDER, name))

    state = "ok" if not changed else "stale" if check_only else "sync"
    print(f"[{state}] {PROFILES_DIR}/: {len(files)} printer brands, "
          f"{sum(len(f[2]) for f in files.values())} profiles"
          + (f", changed: {', '.join(changed)}" if changed else ""))
    return changed


def sync(check_only=False):
    remote_data, remote_text = fetch_remote_last_update()
    local_data = load_local_last_update()

    updated = []
    for key, (endpoint, filename) in DATASETS.items():
        remote_ts = remote_data.get(key)
        local_ts = local_data.get(key)
        local_file = os.path.join(TARGET_FOLDER, filename)

        if remote_ts is None:
            print(f"[skip] {key}: not present in API last_update payload")
            continue

        if remote_ts == local_ts and os.path.exists(local_file):
            print(f"[ok]   {filename}: up to date ({remote_ts})")
            continue

        if check_only:
            print(f"[stale] {filename}: {local_ts} -> {remote_ts}")
            updated.append(filename)
            continue

        print(f"[sync] {filename}: {local_ts} -> {remote_ts}")
        download_dataset(endpoint, filename)
        updated.append(filename)

    # Computed against the API's own payload, before the catalogue stamp below is
    # merged in — `products` is ours, and must not report itself as unknown.
    for key in sorted(set(remote_data) - set(DATASETS) - {PROFILES_KEY}):
        if key == CATALOG_KEY:
            print(f"[note] `all/last_update` now carries a `{CATALOG_KEY}` timestamp — "
                  "sync_catalog could compare it first and skip the download entirely.")
        else:
            print(f"[warn] unknown dataset key in API response: {key}")

    catalog_changed, catalog_newest = sync_catalog(check_only=check_only)
    if catalog_changed:
        updated.append(CATALOG_FILE)

    updated += sync_printer_profiles(check_only=check_only)

    # `products` is OURS, not the API's — `all/last_update` has no such key. It is
    # merged into the payload rather than written from `remote_text`, which would
    # drop it on every run.
    if catalog_newest is not None:
        remote_data = {**remote_data, CATALOG_KEY: catalog_newest}
        remote_text = json.dumps(remote_data, ensure_ascii=False)

    if check_only:
        if local_data != remote_data and "last_update.json" not in updated:
            updated.append("last_update.json")
        return updated

    if updated or local_data != remote_data:
        write_atomic(LAST_UPDATE_PATH, remote_text)
        if "last_update.json" not in updated:
            updated.append("last_update.json")

    return updated


# ── The manifest ────────────────────────────────────────────────────────────
# `manifest.json` lists every table of this folder, and the printer brands' files of
# `printer_profiles/` by their path from here, with the sha256 of its exact
# published bytes, its size, its entry count and the last time its content
# changed. A client fetches this one small file from whichever source answers
# (GitHub, jsDelivr, a mirror), downloads only the tables whose sha256 differs,
# and refuses any download that does not match. A mirror then needs no more trust
# than GitHub: a stale or altered file is simply rejected.
#
# It is rewritten only when a table changed, and `generatedAt` is that moment:
# a run that changes nothing leaves the manifest byte-identical, so the six-hourly
# workflow does not commit a new manifest every time. It is written last, with the
# same atomic write as the tables, so it never describes a file that is not there.
MANIFEST_FILE = "manifest.json"
MANIFEST_PATH = os.path.join(TARGET_FOLDER, MANIFEST_FILE)
MANIFEST_FORMAT = 1


def _utc_now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _describe_table(path):
    with open(path, "rb") as f:
        raw = f.read()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise RuntimeError(f"{os.path.basename(path)}: not valid JSON ({e}) — refusing to list it")
    return {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "entries": len(data) if isinstance(data, list) else None,
    }


def _manifest_files():
    """The JSON files of this folder, then `printer_profiles/<brand>.json` (not its index)."""
    names = [n for n in sorted(os.listdir(TARGET_FOLDER)) if n.endswith(".json") and n != MANIFEST_FILE]
    if os.path.isdir(PROFILES_FOLDER):
        names += [f"{PROFILES_DIR}/{n}" for n in sorted(os.listdir(PROFILES_FOLDER))
                  if n.endswith(".json") and n != PROFILES_INDEX]
    return names


def build_manifest(previous=None):
    """The manifest for the tables on disk now; `previous` keeps unchanged dates.

    Returns (manifest, changed) where `changed` lists the files added, removed or
    modified since `previous`.
    """
    previous = previous if isinstance(previous, dict) else {}
    old_files = previous.get("files") if isinstance(previous.get("files"), dict) else {}
    now = _utc_now_iso()
    files, changed = {}, []
    for name in _manifest_files():
        entry = _describe_table(os.path.join(TARGET_FOLDER, name))
        old = old_files.get(name) or {}
        same = old.get("sha256") == entry["sha256"] and old.get("bytes") == entry["bytes"]
        entry["updatedAt"] = old.get("updatedAt") if same and old.get("updatedAt") else now
        if not same:
            changed.append(name)
        files[name] = entry
    changed += sorted(set(old_files) - set(files))
    if not changed and previous.get("format") == MANIFEST_FORMAT and previous.get("generatedAt"):
        generated = previous["generatedAt"]
    else:
        generated = now
    return {"format": MANIFEST_FORMAT, "generatedAt": generated, "files": files}, changed


def write_manifest(check_only=False):
    """Refresh `manifest.json`; returns True when it changed (or would, with --check)."""
    previous = None
    if os.path.exists(MANIFEST_PATH):
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
                previous = json.load(f)
        except (OSError, ValueError):
            previous = None
    manifest, changed = build_manifest(previous)
    if previous is not None and not changed and previous == manifest:
        print(f"[ok]   {MANIFEST_FILE}: up to date ({len(manifest['files'])} files)")
        return False
    if check_only:
        print(f"[stale] {MANIFEST_FILE}: {', '.join(changed) or 'format'}")
        return True
    write_atomic(MANIFEST_PATH, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(f"[sync] {MANIFEST_FILE}: {len(manifest['files'])} files"
          + (f", changed: {', '.join(changed)}" if changed else ""))
    return True


if __name__ == "__main__":
    check = "--check" in sys.argv
    if "--manifest" in sys.argv:
        try:
            changed = [MANIFEST_FILE] if write_manifest(check_only=check) else []
        except (RuntimeError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            sys.exit(1)
        sys.exit(1 if (check and changed) else 0)
    try:
        changed = sync(check_only=check)
        # Last, after every table is in place: the manifest describes what is on disk.
        if write_manifest(check_only=check):
            changed.append(MANIFEST_FILE)
    except requests.RequestException as exc:
        print(f"error: API request failed: {exc}", file=sys.stderr)
        sys.exit(1)
    # A bad payload is not a network error, and it must not surface as a traceback.
    # Nothing was written when it fires — the guards run before any write.
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)

    if changed:
        verb = "stale" if check else "Updated"
        print(f"\n{verb} {len(changed)} file(s):")
        for name in changed:
            print(f"  {name}")
    else:
        print("\nAll datasets already up to date.")

    sys.exit(1 if (check and changed) else 0)
