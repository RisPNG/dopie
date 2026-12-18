from __future__ import annotations

from dopie.models import CatalogSlice
from dopie.paths import AppPaths
from dopie.security.vault import VaultStore
from dopie.slices.discovery import SliceDiscovery
from dopie.slices.installer import SliceInstaller
from dopie.storage import DEFAULT_SHARED_SETTINGS, SettingsStore, SourceStore
from dopie.updates.service import ApplicationUpdateService


class ApplicationContext:
    def __init__(self, paths: AppPaths):
        self.paths = paths
        self.settings = SettingsStore(paths.settings)
        self.shared_settings = SettingsStore(paths.shared_settings, DEFAULT_SHARED_SETTINGS)
        self.sources = SourceStore(paths.sources)
        self.vault = VaultStore(paths.vault, paths.vault_key)
        self.discovery = SliceDiscovery(paths.bundled_slices, paths.installed_slices)
        self.installer = SliceInstaller(paths.installed_slices)
        self.available: list[CatalogSlice] = []
        self.updates = None if paths.read_only else ApplicationUpdateService(
            paths.updates, paths.project / "application" / "current.json", paths.active_project
        )
