# TigerTag reference database

This directory contains the reference registry for the TigerTag protocol: the canonical
identifiers for materials, brands, aspects, types, diameters, measurement units, and tag
format versions, plus the public keys used to verify TigerTag+ signatures offline.

## Licence

**The contents of `database/*.json` are released into the public domain under
[CC0 1.0 Universal](../LICENSES/CC0-1.0.txt) (`SPDX-License-Identifier: CC0-1.0`).**

No attribution is required. No notice needs to be carried into your binary. Embed these
files directly in a slicer, a printer firmware, a reader, or a mobile app, commercial or
otherwise, without asking and without crediting anyone.

CC0 is used deliberately rather than CC-BY. In the European Union, a compiled dataset can
attract the *sui generis* database right independently of copyright, which would otherwise
require an explicit grant before anyone could lawfully extract and re-use a substantial part
of it. CC0 waives that right along with copyright. Maximum adoption is the goal; a registry
that manufacturers hesitate to embed is a registry that fails.

We would still enjoy a credit and a link to <https://tigersystem.io>. You do not owe us one.

**Brand logos are not CC0.** `id_brand.json` may give a brand's `logo_url`, the address of its logo on the TigerTag
CDN. The address is data like any other, but the logo it points to is its owner's trademark and is not released under
CC0 (or any licence) by this repository: show it only to name that brand, as on a label for its product, and follow its
owner's rules for anything else.

`database/db_update.py` is **source code**, not data, and is licensed under
[Apache-2.0](../LICENSES/Apache-2.0.txt). See [`../LICENSING.md`](../LICENSING.md).

## These files are generated — do not edit them

`database/*.json` is generated from the TigerTag catalogue and synchronised into this
repository automatically by [`.github/workflows/sync-database.yml`](../.github/workflows/sync-database.yml).

**Pull requests adding or modifying entries will be reverted on the next sync.** To have a
brand, material, aspect, or type added, open an issue or contact
[tigertag@tigertag.io](mailto:tigertag@tigertag.io).

Fixes to `db_update.py` and the sync tooling are welcome as pull requests.

## Live API

The same data is available, always current, with no key and no login:

<https://api.tigertag.io/api:tigertag>

## Files

| File | Contents |
|---|---|
| `id_version.json` | Tag format versions and their ECDSA-P256 **public keys**. See [`../VERSIONING.md`](../VERSIONING.md) |
| `id_material.json` | Material identifiers (PLA, PETG, ABS, resin, …) |
| `id_brand.json` | Brand identifiers: `id`, `name`, `type_ids`, and `logo_url` (the brand's logo on the TigerTag CDN, versioned; `null` without one — the logo is a trademark, [not CC0](#licence)) |
| `id_aspect.json` | Surface aspect / finish identifiers |
| `id_type.json` | Product type identifiers |
| `id_diameter.json` | Filament diameter identifiers |
| `id_measure_unit.json` | Measurement unit identifiers |
| `id_container.json` | Container models — the empty spools and bottles apps subtract as tare: `id` (the key a spool stores as `container_id`), brand, `label` and `labels` per language, `type` (masterspool, plastic, cardboard, customizable, refill), `product_type`, `container_weight` in grams, `img` (CDN picture, versioned), `active` |
| `id_catalog.json` | **The full TigerTag+ product catalogue** — named like its `id_*.json` neighbours because that is what it is: the ids — every referenced product with its brand, series, name, material, aspects, colour, SKU, barcode, capacity, image, chip fields (`RFID_Data`), flags and last change date |
| `last_update.json` | Sync timestamps, as served by the API's `all/last_update` |
| `manifest.json` | Every table above, and each printer brand's profiles file, with its sha256, size, entry count and last change date. See [The manifest](#the-manifest) |
| `brands/` | The catalogue split into one file per brand (`brands/id_rosa3d.json`, `brands/id_bambu_lab.json`, …) with `brands/index.json`. See [One catalogue per brand](#one-catalogue-per-brand) |
| `printer_profiles/` | The filament profiles each printer brand knows, one file per printer brand (`printer_profiles/bambu_lab.json`, `printer_profiles/creality.json`, `printer_profiles/snapmaker.json`) with `printer_profiles/index.json`. See [Printer profiles](#printer-profiles) |
| `db_update.py` | Sync tooling for everything above — tables and catalogue (Apache-2.0) |
| `split_catalog.py` | Writes `brands/` from `id_catalog.json` (Apache-2.0) |

### The product catalogue

The tables above name the *vocabulary* — what a material or a brand id means.
`id_catalog.json` is the **catalogue itself**: 20 000+ real products, each with the
`id` a chip carries in `id_product`. Resolving a scanned chip to an actual
product needs nothing more than this file.

It is mirrored here so an integration can ship the catalogue with it — no API
call, no key, no pagination, no rebuilding anything, and it works offline. Same
deal as the reference tables.

```jsonc
{
  "id": 75550790,              // matches the chip's id_product
  "product_type": "Filament",
  "brand": "3DXTech",
  "series": "CarbonX",
  "name": "Black",
  "title": "CarbonX - Black",  // series + name, pre-joined
  "material": "PEKK",
  "aspect1": "Carbon",
  "aspect2": null,
  "color": "#000000FF",
  "color_info": { "type": "mono", "colors": ["#000000FF"] },
  "measure": "500 g",
  "sku": "PK06010500BK0",
  "barcode": "84765591",
  "img_src": "https://cdn.tigertag.io/img?id=75550790&v=3",
  "info1": false,
  "info2": false,
  "info3": false,
  "updated_at": 1788478691958, // epoch ms, null if never modified
  "RFID_Data": {               // what a chip for this product carries
    "id_type": 142, "id_brand": 39652, "id_material": 53970,
    "id_aspect1": 238, "id_aspect2": null, "id_unit": 21, "measure": 500,
    "color_r": 0, "color_g": 0, "color_b": 0, "color_a": 255,
    "data1": 56, "data2": 370, "data3": 410, "data4": 150,
    "data5": 4, "data6": 120, "data7": 150
  }
}
```

Read `series` and `name` from their own fields — do **not** split `title` on the
last `" - "`. A colour name may contain one: *"PLA Basic - CMYK - Magenta"* is
series `PLA Basic` + name `CMYK - Magenta`, and splitting gets it backwards.

Every product carries every key above. Some values may be `null` or empty:

| Field | Filled in |
|---|---|
| `id`, `product_type`, `brand`, `series`, `name`, `title`, `material`, `aspect1`, `color`, `color_info`, `measure`, `info1`–`info3` | always |
| `RFID_Data` | for every product a chip can be written for: the ids of `id_*.json` (`id_type`, `id_brand`, `id_material`, `id_aspect1`, `id_aspect2`, `id_unit`), the capacity, the colour as RGBA and the `data1`–`data7` slots. `null` for a handful of products with no chip data (three in November 2026) |
| `aspect2` | only when the product has a second aspect |
| `sku`, `barcode` | when the brand supplied one |
| `updated_at` | epoch ms of the product's last change, **`null` for a product never modified since it was created** (about 1 200 in November 2026) |

`info1`, `info2` and `info3` are booleans: three generic per-product attributes
carried from the Manager (TigerTag-Project/TigerTag-Manager#35).

**Packs.** A pack (a lot of several spools of one product) carries two more keys:
`link_id_product`, the `id` of its unit product, and `pack_quantity`, how many
units it holds. A chip always carries the unit product, so a pack's `RFID_Data`,
`material`, `aspect1`, `aspect2`, `color`, `color_info`, `measure` and
`info1`–`info3` are its unit's; its own `id`, `name`, `title`, `sku`, `barcode`
and `img_src` stay its own. Look up a pack's SKU or barcode, then burn or read
`RFID_Data` (or follow `link_id_product`). A pack whose unit product is not in
the catalogue has `RFID_Data: null`. Other products do not carry these two keys
(TigerTag-Project/TigerTag-Manager, Xano change 51).

`brands/` is cut by `RFID_Data.id_brand`, so a product whose `RFID_Data` is
`null` is in `id_catalog.json` but in no brand file; `brands/index.json` counts
them.

**Do not use `updated_at` alone for an incremental sync.** A product never
modified since it was created has `updated_at: null`, so "everything newer than
my last sync" misses it (TigerTag-Project/TigerTag-Manager#58). Compare the whole
file instead: the `sha256` in [`manifest.json`](#the-manifest) says whether
anything changed.

Refreshed by `python db_update.py`, in the same run as the tables above — there
is no separate catalogue command. It walks every page, sorts by `id` and sorts
each product's keys, so an unchanged catalogue yields a byte-identical file and
no commit. `--check` writes nothing and exits non-zero when any file has fallen
behind — handy in CI.

Unlike the tables, the catalogue has no key in `all/last_update`, so there is no
server timestamp to compare and every run downloads it in full (20 000+ products,
five pages, ~18 MB in November 2026). That is why the byte-comparison above matters:
the download is unconditional, the *write* is not. `last_update.json` is the
API's own payload plus a `products` key: the newest `updated_at` of the products
(epoch ms), so it means the same thing as its neighbours. Because products never
modified have no `updated_at`, that date can miss a new product; the catalogue's
`sha256` and change date in `manifest.json` do not.

### The manifest

`manifest.json` is written by `db_update.py` at the end of every run, after the
tables, with the same atomic write. It lets a client check for updates and verify
every download from any source, without the GitHub API:

```json
{
  "format": 1,
  "generatedAt": "2026-10-31T16:44:10Z",
  "files": {
    "id_catalog.json": {
      "sha256": "1a37a1b90766c96dd1bb299a269daa7ec7454a27f112e3b4143e37cede95c39d",
      "bytes": 17268794,
      "entries": 19205,
      "updatedAt": "2026-10-31T16:44:10Z"
    }
  }
}
```

- `files` lists every JSON file of this folder except the manifest itself, and the
  printer brands' files by their path from this folder
  (`printer_profiles/bambu_lab.json`). `brands/` has its own index.
- `sha256` (hex) and `bytes` describe the exact bytes of the file as published.
- `entries` is the length of the top-level array, or `null` for an object
  (`last_update.json`).
- `updatedAt` is the last time this file's content changed; unchanged files keep
  their date.
- `generatedAt` is the last time any file changed. A run that changes nothing
  leaves the manifest byte-identical, so it causes no commit.

A client fetches `manifest.json` from the first source that answers, downloads only
the files whose `sha256` differs from its own copy, checks `bytes`, `sha256` and
`entries`, and replaces its tables in one step, keeping the current ones on any
error. Since every file is checked against the manifest, a mirror needs no more
trust than GitHub: a stale or altered file is refused.

`python db_update.py --manifest` rebuilds the manifest from the files on disk
without touching the network (`--manifest --check` only reports).

### One catalogue per brand

`brands/` holds the same catalogue cut by brand: one file per brand, with exactly
the products, order and format of `id_catalog.json`. A reader, a scale, or a
brand's own tool can embed only the brand it needs — a few hundred kilobytes
instead of the whole catalogue.

- Products are grouped by `RFID_Data.id_brand`, the id the chip carries.
- The file name comes from the brand's name: lower case, ASCII, `_` between
  words (`Rosa3D` → `brands/id_rosa3d.json`, `Bambu Lab` → `brands/id_bambu_lab.json`,
  `3DKordo (Everfil)` → `brands/id_3dkordo_everfil.json`). Two names that would give
  the same file name get the brand id appended.
- `brands/index.json` lists every brand: `id_brand`, `brand`, `file`,
  `entries`, `bytes` and `sha256`, plus the sha256 of the catalogue it was cut
  from and the number of products without a brand (left out of `brands/`).
  Look a brand up by `id_brand` there rather than guessing its file name: a
  brand renamed in the catalogue gets a new file name, never a new id.

`split_catalog.py` runs right after `db_update.py` in the sync workflow, with no
network. It rewrites only the brands whose products changed and removes the
file of a brand that left the catalogue. `python split_catalog.py --check`
reports what would change and writes nothing.

### Printer profiles

A multi-material unit is told which filament it holds by an id of its own maker:
`GFA00` is Bambu Lab's *Bambu PLA Basic*, `07001` Creality's *CR-ABS*.
`printer_profiles/` lists those ids, one file per printer brand, so an app can
offer the printer's own list and stay up to date without the maker's slicer.

```json
{
  "id": 99443,
  "label": "Bambu PLA Tough+",
  "printer_brand_id": 35123,
  "printer_brand": "Bambu Lab",
  "brand_id": 35123,
  "brand": "Bambu Lab",
  "material_id": 38219,
  "material": "PLA",
  "material_type": "PLA",
  "nozzle_temp_min": 220,
  "nozzle_temp_max": 250,
  "own_temps": true,
  "value": "GFA10",
  "value2": "PLA",
  "pressure_advance": null
}
```

- `value` is what the printer is told, and `value2` what goes with it, `null`
  when there is nothing:

  | Printer brand | `value` | `value2` |
  |---|---|---|
  | Bambu Lab | the filament id (`tray_info_idx`) | the type (`tray_type`), e.g. `PLA`, `PLA-S` for a PLA support |
  | Creality | the material id | — |
  | Snapmaker | the filament type | the sub-type, e.g. `Silk`, `HF` |

- `brand_id` and `material_id` are the ids of `id_brand.json` and
  `id_material.json`: the filament's brand, not the printer's.
- `nozzle_temp_min` / `nozzle_temp_max` (°C) are the profile's own when
  `own_temps` is `true`, else its material's. They are a fallback: send the
  temperatures of the user's own filament first.
- `printer_profiles/index.json` lists every file with its `printer_brand_id`,
  `printer_brand`, `entries`, `bytes` and `sha256`: look a printer up there
  rather than guessing its file name, and download a file only when its `sha256`
  changed.

`db_update.py` writes them in the same run as the tables, from
`metaprinter/get/all`, and rewrites only the files whose content changed.

## A note on the public keys

`id_version.json` contains **public** keys only, in PEM form, one per signed tag format
version. They are meant to be embedded in readers so that TigerTag+ verification works with
no network access.

The corresponding private key is held solely by TigerSystem. If you ever find a private
key in this repository, treat it as a critical vulnerability and report it privately —
see [`../SECURITY.md`](../SECURITY.md).
