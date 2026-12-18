from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from typing import Literal, NamedTuple


class ApplicationLaunch(NamedTuple):
    application: Path
    activated: bool = False
    read_only: bool = False


@contextmanager
def folder_lock(path: Path, *, mode: Literal["read", "write", "auto"] = "write") -> Iterator[bool]:
    read_only = mode == "read"
    if not read_only:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            stream = path.open("a+b")
        except OSError as error:
            if mode != "auto" or error.errno not in (errno.EACCES, errno.EPERM, errno.EROFS):
                raise
            read_only = True
    if read_only:
        try:
            stream = path.open("rb")
        except FileNotFoundError:
            yield True
            return
    with stream:
        if os.name == "nt":
            import msvcrt

            stream.seek(0)
            while True:
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    time.sleep(0.05)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_SH if read_only else fcntl.LOCK_EX)
        try:
            yield read_only
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def recorded_application(root: Path, recorded: str) -> Path:
    base = root / "application" / "base"
    name = PureWindowsPath(recorded).name
    application = base if name == "base" else root / "application" / "versions" / name
    return application if (application / "requirements.lock").exists() else base


def activate_prepared_update(root: Path, prepare_only: bool = False) -> ApplicationLaunch:
    application = root / "application"
    base = application / "base"
    current_path = application / "current.json"
    pending_path = root / "data" / "updates" / "pending.json"
    with folder_lock(application / ".updates.lock", mode="auto") as read_only:
        current = json.loads(current_path.read_text(encoding="utf-8")) if current_path.exists() else None
        pending = None
        if not prepare_only and not read_only:
            try:
                pending = json.loads(pending_path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                pass
        if pending is not None:
            destination = application / "versions" / f"{pending['version']}-{pending['revision'][:8]}"
            prepared = root / "data" / "updates" / PureWindowsPath(pending["path"]).name
            destination.parent.mkdir(parents=True, exist_ok=True)
            try:
                prepared.rename(destination)
            except OSError:
                if not destination.exists():
                    raise
                shutil.rmtree(prepared, ignore_errors=True)
            activated = current is None or recorded_application(root, current["path"]) != destination
            if activated:
                if current is None:
                    previous_path = base if base.exists() else root
                    project_file = previous_path / "pyproject.toml"
                    if project_file.exists():
                        with project_file.open("rb") as stream:
                            previous_version = str(tomllib.load(stream)["project"]["version"])
                    else:
                        previous_version = "unknown"
                    current = {"version": previous_version, "revision": None, "path": str(previous_path)}
                state = {
                    "version": pending["version"],
                    "revision": pending["revision"],
                    "path": str(destination),
                    "previous": current,
                }
                temporary = current_path.with_suffix(f".{uuid.uuid4().hex}.tmp")
                try:
                    temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
                    temporary.replace(current_path)
                finally:
                    temporary.unlink(missing_ok=True)
            pending_path.unlink(missing_ok=True)
            return ApplicationLaunch(destination, activated)
        if current is not None:
            return ApplicationLaunch(recorded_application(root, current["path"]), read_only=read_only)
        return ApplicationLaunch(base if base.exists() else root, read_only=read_only)


def prepare_application_environment(cache: Path, application: Path) -> Path:
    lock = application / "requirements.lock"
    fingerprint = hashlib.sha256(
        f"{sys.version_info.major}.{sys.version_info.minor}\n".encode("ascii") + lock.read_bytes()
    ).hexdigest()[:16]
    environment = cache / "environments" / fingerprint
    if not environment.exists():
        environment.parent.mkdir(parents=True, exist_ok=True)
        staging = environment.with_name(f".{fingerprint}-{uuid.uuid4().hex[:8]}")
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "--no-cache-dir",
                    "--require-hashes",
                    "--target",
                    str(staging),
                    "-r",
                    str(lock),
                ],
                check=True,
            )
            staging.rename(environment)
        except OSError:
            if not environment.exists():
                raise
        finally:
            shutil.rmtree(staging, ignore_errors=True)
    return environment


def launch_application(root: Path, application: Path, packages: Path, *, read_only: bool = False) -> tuple[int, bool]:
    marker = Path(tempfile.gettempdir()) / f"dopie-{uuid.uuid4().hex}.healthy"
    environment = os.environ.copy()
    if read_only:
        environment["DOPIE_READ_ONLY"] = "1"
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["DOPIE_ROOT"] = str(root)
    environment["DOPIE_ACTIVE_ROOT"] = str(application)
    environment["DOPIE_STARTUP_MARKER"] = str(marker)
    environment["PYTHONPATH"] = os.pathsep.join((str(application / "src"), str(packages)))
    returncode = subprocess.run([sys.executable, "-s", "-P", "-m", "dopie.application"], env=environment).returncode
    healthy = marker.exists()
    marker.unlink(missing_ok=True)
    return returncode, healthy


def restore_previous_application(root: Path, failed: Path) -> Path | None:
    current_path = root / "application" / "current.json"
    with folder_lock(current_path.parent / ".updates.lock"):
        current = json.loads(current_path.read_text(encoding="utf-8"))
        previous = current.get("previous")
        if not previous or recorded_application(root, current["path"]) != failed:
            return None
        temporary = current_path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_text(json.dumps(previous, indent=2), encoding="utf-8")
            temporary.replace(current_path)
        finally:
            temporary.unlink(missing_ok=True)
        return recorded_application(root, previous["path"])


def main(root: Path | None = None, prepare_only: bool = False) -> int:
    root = root or Path(__file__).resolve().parent.parent
    cache = (
        Path(os.environ["LOCALAPPDATA"]) / "DoPie"
        if sys.platform == "win32"
        else Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "dopie"
    )
    launch = activate_prepared_update(root, prepare_only=prepare_only)
    try:
        packages = prepare_application_environment(cache, launch.application)
        if prepare_only:
            return 0
        returncode, healthy = launch_application(root, launch.application, packages, read_only=launch.read_only)
    except Exception:
        previous = restore_previous_application(root, launch.application) if launch.activated else None
        if previous is None:
            raise
        packages = prepare_application_environment(cache, previous)
        return launch_application(root, previous, packages)[0]
    if returncode == 0 or healthy or not launch.activated:
        return returncode
    previous = restore_previous_application(root, launch.application)
    if previous is None:
        return returncode
    packages = prepare_application_environment(cache, previous)
    return launch_application(root, previous, packages)[0]


if __name__ == "__main__":
    raise SystemExit(main(prepare_only="--prepare-only" in sys.argv[1:]))
