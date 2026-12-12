"""Any number of photos with random names (ingest PR 2): decide "is this a photo" by content, drop repeats, and give
every photo a unique, safe evidence name.

The file name is the evidence id everywhere (triage, slots, inspector, Fact Store, eval, UI), so this module makes
sure `path.name` is unique (compared case-folded), matches the UI's safe-name rule, and has a suffix that fits the
content. A name that is already fine is used in place (no copy: data/raw and the test cases are never duplicated).
Any other photo is copied byte for byte (never re-encoded, so its sha256 and every LLM cache key stay the same) to
`<stage dir>/photos/<evidence name>`, and the change is a warning.

Checks per photo: not empty; not HEIC/HEIF (refused with an export hint, detected by the `ftyp` brand); Pillow opens
and fully loads it as JPEG (or MPO, an iPhone JPEG), PNG or WebP; OpenCV decodes it (the triage decoder), so whatever
ingest accepts, triage can read. A photo inside a folder that fails is skipped with a warning; a file the user named
(or uploaded) that fails is a problem.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import unicodedata
import warnings
from dataclasses import dataclass, field
from pathlib import Path

MAX_PHOTOS = 200
"""More photos than this in one visit is refused (team decision): select the visit's photos."""
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()-]*\.(?:jpe?g|png|webp)$", re.IGNORECASE)
"""The UI's rule for photo names it serves (frontend/server.mjs)."""
QUIET_SKIP = {"thumbs.db", "desktop.ini"}
"""System files skipped without a warning (hidden files, starting with '.', are skipped quietly too)."""
FORMATS = {"JPEG": "jpeg", "MPO": "jpeg", "PNG": "png", "WEBP": "webp"}
SUFFIXES = {"jpeg": (".jpg", ".jpeg"), "png": (".png",), "webp": (".webp",)}
HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm", b"hevs", b"mif1", b"msf1"}
AVIF_BRANDS = {b"avif", b"avis"}
HEIC_HINT = "export it as JPEG (iPhone: Settings > Camera > Formats > Most Compatible)"


@dataclass
class Candidate:
    """One photo offered to the visit, from a folder, a named file or an upload."""
    label: str
    """How the user knows it (relative path in a folder, the path given, or the upload name); used in messages."""
    name: str
    """The base name it came with; the evidence name is derived from it."""
    explicit: bool
    """Named by the user (file or upload): a failure is a problem, not a skip."""
    path: Path | None = None
    data: bytes | None = None
    """Upload bytes (then `path` is None): always written to the stage folder."""


@dataclass
class PhotoIntake:
    photos: list[Path] = field(default_factory=list)
    sources: dict[str, str] = field(default_factory=dict)
    """Evidence name -> original path or upload name, only where they differ."""
    warnings: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


MAX_NAME = 110
"""Longer names are shortened (Windows path limits); the stem keeps room for `_NN` and the suffix."""


def check_bytes(data: bytes, name: str) -> tuple[str | None, str | None]:
    """(format 'jpeg' | 'png' | 'webp', None) for a usable photo, else (None, why not) with `name` in the reason."""
    from PIL import Image, UnidentifiedImageError

    if not data:
        return None, f"{name} is empty"
    if data[4:8] == b"ftyp" and data[8:12] in HEIF_BRANDS:
        return None, f"{name} is a HEIC photo; {HEIC_HINT}"
    if data[4:8] == b"ftyp" and data[8:12] in AVIF_BRANDS:
        return None, f"{name} is an AVIF image; save it as JPEG, PNG or WebP"
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)  # >89 MP: ~0.5 GB per decode later
            with Image.open(io.BytesIO(data)) as im:
                fmt = im.format or "?"
                if fmt not in FORMATS:
                    return None, f"{name} is a {fmt} image; only JPEG, PNG and WebP are supported"
                im.load()
    except UnidentifiedImageError:
        return None, f"{name} is not a photo"
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None, f"{name} is too large an image"
    except (OSError, SyntaxError, ValueError) as exc:
        why = "file is cut off" if "truncated" in str(exc).lower() else str(exc)[:80]
        return None, f"{name} is not a readable image ({why})"
    import cv2
    import numpy as np

    try:
        ok = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR) is not None
    except cv2.error:
        ok = False
    if not ok:
        return None, f"{name} is not a readable image (OpenCV cannot decode it)"
    return FORMATS[fmt], None


def check_photo(path: Path) -> tuple[str | None, str | None]:
    """`check_bytes` for a file (the reason names the file)."""
    try:
        return check_bytes(Path(path).read_bytes(), Path(path).name)
    except OSError as exc:
        return None, f"{Path(path).name} cannot be read ({exc})"


def fold_name(text: str) -> str:
    """ASCII-safe text for a file name: accents dropped, any other character outside [A-Za-z0-9 ._()-] -> '_',
    leading characters that are not a letter or digit removed."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"^[^A-Za-z0-9]+", "", re.sub(r"[^A-Za-z0-9 ._()-]", "_", ascii_text)).strip()


def _key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def evidence_names(photos: list[tuple[str, str]]) -> list[str]:
    """Unique safe names for (original base name, content format) pairs, in order. Two passes: first every name that
    is already safe, fits its content and is still free is kept (so `IMG_0001_2.jpeg` keeps its own name even when
    an earlier `IMG_0001.jpeg` collides); then the rest get a safe name, made unique with `_2`, `_3`, ..."""
    taken: set[str] = set()
    out: list[str | None] = [None] * len(photos)
    for i, (name, fmt) in enumerate(photos):
        if (SAFE_NAME.match(name) and len(name) <= MAX_NAME and Path(name).suffix.lower() in SUFFIXES[fmt]
                and _key(name) not in taken):
            out[i] = name
            taken.add(_key(name))
    for i, (name, fmt) in enumerate(photos):
        if out[i] is not None:
            continue
        p = Path(name)
        suffix = p.suffix if p.suffix.lower() in SUFFIXES[fmt] else SUFFIXES[fmt][0]
        stem = fold_name(p.stem if p.suffix else name)[:MAX_NAME - 10].rstrip(" .") or "photo"
        candidate, n = stem + suffix, 1
        while _key(candidate) in taken:
            n += 1
            candidate = f"{stem}_{n}{suffix}"
        out[i] = candidate
        taken.add(_key(candidate))
    return [n for n in out if n is not None]


def folder_files(folder: Path) -> tuple[list[tuple[Path, str]], list[str]]:
    """([(file, label)], problems): every file under `folder` (recursive), sorted by case-folded relative path.
    Hidden files and folders (leading '.') and Thumbs.db/desktop.ini are skipped quietly. The label is
    `<folder name>/<relative path>`."""
    found: list[tuple[str, Path]] = []
    problems: list[str] = []

    def failed(exc: OSError) -> None:
        problems.append(f"photo folder cannot be read: {exc.filename} ({exc.strerror})")

    visited = {_same_file_key(folder)}
    for root, dirs, files in os.walk(folder, onerror=failed):
        keep = []
        for d in dirs:
            key = _same_file_key(Path(root) / d)
            if not d.startswith(".") and key not in visited:  # a junction back up the tree is read once
                visited.add(key)
                keep.append(d)
        dirs[:] = keep
        for f in files:
            if f.startswith(".") or f.casefold() in QUIET_SKIP:
                continue
            path = Path(root) / f
            found.append((path.relative_to(folder).as_posix(), path))
    found.sort(key=lambda rp: rp[0].casefold())
    return [(path, f"{folder.name}/{rel}") for rel, path in found], problems


def candidates_from(sources: list[Path]) -> tuple[list[Candidate], list[str]]:
    """Candidates for photo sources given as files or folders (folders recursively). A missing source is a problem."""
    out: list[Candidate] = []
    problems: list[str] = []
    for src in map(Path, sources):
        if src.is_dir():
            files, found = folder_files(src)
            problems += found
            out += [Candidate(label, path.name, explicit=False, path=path) for path, label in files]
        elif src.is_file():
            out.append(Candidate(str(src), src.name, explicit=True, path=src))
        else:
            problems.append(f"photo not found: {src}")
    return out, problems


def _same_file_key(path: Path) -> str:
    return os.path.normcase(os.path.realpath(path))


def collect_photos(candidates: list[Candidate], stage_dir: Path) -> PhotoIntake:
    """Check, de-duplicate and name the candidates in order (see the module docstring). Never raises on user input."""
    intake = PhotoIntake()
    seen_paths: set[str] = set()
    seen_bytes: dict[str, str] = {}
    usable: list[tuple[Candidate, str]] = []
    for c in candidates:
        if c.path is not None:
            key = _same_file_key(c.path)
            if key in seen_paths:
                intake.warnings.append(f"{c.label} is listed twice; used once")
                continue
            seen_paths.add(key)
            try:
                data = c.path.read_bytes()
            except OSError as exc:
                (intake.problems if c.explicit else intake.warnings).append(f"{c.label} cannot be read ({exc})")
                continue
        else:
            data = c.data or b""
        fmt, why = check_bytes(data, c.label)
        if fmt is None:
            if c.explicit:
                intake.problems.append(why or f"{c.label} is not usable")
            else:
                intake.warnings.append(f"{why}; skipped")
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen_bytes:
            intake.warnings.append(f"{c.label} is an exact copy of {seen_bytes[digest]}; used once")
            continue
        seen_bytes[digest] = c.label
        usable.append((c, fmt))
        if len(usable) > MAX_PHOTOS:  # stop now: a camera-roll dump is not decoded to the end
            intake.problems.append(f"more than {MAX_PHOTOS} photos; at most {MAX_PHOTOS} per visit. Select the visit's photos")
            return intake

    names = evidence_names([(c.name, fmt) for c, fmt in usable])
    for (c, _fmt), name in zip(usable, names, strict=True):
        if c.path is not None and name == c.path.name:
            intake.photos.append(c.path)
            continue
        dest = stage_dir / "photos" / name
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if c.path is not None:
                shutil.copyfile(c.path, dest)  # byte for byte, never re-encoded
            else:
                dest.write_bytes(c.data or b"")
        except OSError as exc:
            intake.problems.append(f"cannot save {c.label} as {dest}: {exc}")
            continue
        intake.photos.append(dest)
        if name != c.name:
            intake.sources[name] = str(c.path) if c.path is not None else c.label
            intake.warnings.append(f"{c.label} is used as {name} ({_reason(c.name, name)})")
    return intake


def _reason(original: str, name: str) -> str:
    if not original:
        return "it had no name"
    if SAFE_NAME.match(original) and Path(original).suffix.lower() == Path(name).suffix.lower():
        return "name already used"
    if not SAFE_NAME.match(original):
        return "name changed to letters, digits and . _ - ( ) only"
    return "file type taken from its content"
