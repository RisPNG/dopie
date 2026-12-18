# Slice contract

Every Slice occupies one folder and contains exactly one `slice.toml`. Catalogue discovery reads that manifest without importing executable Slice code. With write access, each person's downloaded versions live under `data/users/<login>/slices/sources/<source-id>/<id>/versions/<version>` and `current.json` selects the active version. Local Slices without a Source live under `data/users/<login>/slices/local/<id>`. Existing installations move into these folders automatically, retaining their rollback versions.

With read-only access, DoPie keeps the same `slices` layout under the user's local profile. A Slice should use the paths DoPie supplies because its installation and assets can be on a different drive from the application.

A downloaded Slice is identified by its Source ID and Slice ID together. Different Sources can publish the same Slice ID without sharing installations, updates, rollback versions, favourites, or recent items. Source IDs remain local to the DoPie folder. Editing a Source ID moves the corresponding installed Slices and preferences for every user of that folder.

```text
slices/
└── text_counter/
    ├── slice.toml
    ├── backend.py
    ├── requirements.lock
    └── assets/
```

## Standard interface

Downloaded Slices must use the standard interface. The Pie generates the form and runs the backend in a separate Python process that sees the Slice's own dependencies before anything else, so a Slice must declare every package it imports in its `requirements.lock`.

```toml
id = "text-counter"
name = "Text Counter"
version = "1.0.0"
description = "Count words, characters, and lines."
interface = "standard"
operation = "backend:run"
category = "Text"
author = "DoPie"
license = "MIT"
api-version = 1
python = ">=3.11"
platforms = ["linux", "win32"]
architectures = ["x86_64", "AMD64"]

[[inputs]]
id = "text"
label = "Text"
type = "multiline"
required = true

[[assets]]
id = "model.bin"
url = "https://example.test/model.bin"
sha256 = "sha256:replace-with-asset-digest"
```

Supported input types are `text`, `multiline`, `password`, `integer`, `choice`, `boolean`, `file`, `files`, and `directory`. A `files` input passes the operation a list of the chosen file paths in the order they were added, without repeats; the list is empty when no file was chosen, and `required = true` asks for at least one. `_assets` is reserved by the Pie.

A `file` input can include `template = "assets/example.xlsx"` to show **Download template** below **Browse**. The path is relative to the Slice folder and must point to a regular file in the package. The save dialog suggests the template's filename and keeps the template's extension. If the chosen name ends in a different extension, DoPie asks the user to confirm a corrected filename. The user can save a copy before supplying any inputs, then select the completed file with **Browse**.

The operation receives `inputs`, `progress`, and `log`:

```python
def run(inputs, progress, log):
    progress(50, "Working")
    log("Processed input")
    return {"result": inputs["text"]}
```

DoPie verifies downloaded assets before use and passes their file paths in `inputs["_assets"]`. The `slice-assets` folder is under `data` for users with write access and in the local profile for read-only users. It holds `sources/<source-id>/<id>/<version>` for downloaded Slices and `local/<id>/<version>` for Slices without a Source. A `requirements.lock` is optional; when present it must contain hashes accepted by `pip --require-hashes`. Dependencies are installed once per computer for each lock, in that computer's DoPie cache, and are shared by every Slice with the same lock, so a Slice must never write into them.

## Bundled custom interface

A bundled Slice may use `interface = "custom"` and an `entrypoint = "frontend:SliceWidget"`. Its entrypoint must inherit `QWidget`. Custom interfaces are restricted to code shipped with DoPie because they execute inside the Pie process.

Frontend and backend files remain separate within a Slice folder. Slice code must not control the Pie window, navigation, Sources, preferences, or installation state.

## Installation integrity

The Source index publishes the package URL and SHA-256 digest. DoPie verifies the archive, requires exactly one manifest, validates its ID and version against the catalogue, rejects unsafe ZIP paths, and activates the new version atomically while retaining previous versions for rollback.
