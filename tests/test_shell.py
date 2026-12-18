from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
from PySide6.QtCore import QPoint, Qt, QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton

from dopie import __version__
from dopie.components.frontend import IconCheckBox
from dopie.context import ApplicationContext
from dopie.models import CatalogSlice, SourceDefinition
from dopie.paths import resolve_app_paths
from dopie.preferences.backend import PreferencesBackend
from dopie.preferences.frontend import PreferencesDialog
from dopie.shell.frontend import MainWindow
from dopie.slice_manager.backend import CatalogRefresh
from dopie.slice_manager.frontend import DeselectableTreeWidget
from dopie.sources.profile import PortableProfileService
from dopie.theme import ThemeController
from dopie.updates.service import ApplicationUpdateService


def test_shell_builds_all_primary_pages_offscreen(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("DOPIE_ROOT", str(tmp_path))
    bundled = tmp_path / "slices" / "local"
    bundled.mkdir(parents=True)
    bundled.joinpath("slice.toml").write_text(
        'id="local"\nname="Local"\nversion="1.0.0"\ndescription="Local"\ninterface="standard"\noperation="backend:run"',
        encoding="utf-8",
    )
    bundled.joinpath("backend.py").write_text(
        "def run(inputs, progress, log): return inputs\n",
        encoding="utf-8",
    )
    assets = tmp_path / "assets"
    assets.mkdir()
    shutil.copy2(
        Path(__file__).parents[1] / "application" / "base" / "assets" / "dopie.png",
        assets / "dopie.png",
    )
    (tmp_path / "changelog").mkdir()
    paths = resolve_app_paths()
    context = ApplicationContext(paths)
    context.settings.save({"theme": "system", "last_seen_version": __version__, "check_updates_on_launch": False})
    paths.catalog_cache.joinpath("community.json").write_text("[]", encoding="utf-8")
    context.sources.save(
        [SourceDefinition("community", "Community", "https://github.com/example/community")]
    )
    application = QApplication.instance() or QApplication([])

    window = MainWindow(context, ThemeController(application, "system"))

    assert window.navigation.count() == 3
    assert window.pages.count() == 3
    assert window.pages.indexOf(window.changelog) == -1
    assert window.library.grid.selectionMode() == QAbstractItemView.NoSelection
    for table in (window.manager.installed, window.manager.available, window.manager.sources):
        assert table.selectionBehavior() == QAbstractItemView.SelectRows
        assert table.header().sectionResizeMode(0) == QHeaderView.Interactive
        assert table.header().stretchLastSection()
    source_enabled = window.manager.sources.itemWidget(window.manager.sources.topLevelItem(0), 0)
    assert isinstance(window.manager.sources, DeselectableTreeWidget)
    assert isinstance(source_enabled, IconCheckBox)
    assert source_enabled.text() == "Community"
    assert source_enabled.isChecked()
    assert not source_enabled.icon().isNull()
    assert source_enabled.focusPolicy() == Qt.NoFocus
    assert window.manager.sources.columnWidth(0) >= source_enabled.sizeHint().width()
    source_width = window.manager.sources.columnWidth(0) + 40
    window.manager.sources.setColumnWidth(0, source_width)
    assert window.manager.sources.columnWidth(0) == source_width
    source_enabled.click()
    assert not context.sources.load()[0].enabled
    assert window.manager.available.topLevelItemCount() == 0
    window.manager.backend.set_source_enabled("community", True)
    window.manager.refresh_sources()
    window.manager.catalog_refreshed(
        CatalogRefresh(
            (
                CatalogSlice(
                    "local",
                    "Local",
                    "1.0.0",
                    "Local",
                    "Other",
                    "Test",
                    "MIT",
                    "https://example.test/local.zip",
                    "0" * 64,
                    "community",
                ),
            ),
            (),
        )
    )
    available_row = window.manager.available.topLevelItem(0)
    assert available_row.text(4) == "Available"
    assert not available_row.isDisabled()
    window.manager.available.setCurrentItem(available_row)
    requested = []
    monkeypatch.setattr(window.manager, "install_slice", requested.append)
    window.manager.install_selected()
    assert [item.key for item in requested] == ["community/local"]
    assert window.manager.active_tasks == []
    assert window.topbar.parent() is not None
    assert not window.findChild(QLabel, "brandIcon").pixmap().isNull()
    assert window.menu_button.parent() is window.topbar
    assert window.menu_button.text() == "☰"
    assert window.menu_button.menu() is not None
    about_message = []
    monkeypatch.setattr(
        QMessageBox,
        "about",
        lambda parent, title, message: about_message.append((parent, title, message)),
    )
    window.show_about()
    assert about_message[0][1] == "About DoPie"
    assert "MIT License" in about_message[0][2]
    assert "Copyright © 2026 Ris" in about_message[0][2]
    window.show()
    application.processEvents()
    window.manager.tabs.setCurrentWidget(window.manager.sources_tab)
    source_row = window.manager.sources.topLevelItem(0)
    window.manager.sources.setCurrentItem(source_row)
    QTest.mouseClick(
        window.manager.sources.viewport(),
        Qt.LeftButton,
        pos=QPoint(5, window.manager.sources.viewport().height() - 5),
    )
    assert window.manager.sources.currentItem() is None
    window.menu_button.click()
    application.processEvents()
    assert (
        window.menu_button.menu().geometry().right()
        <= window.menu_button.mapToGlobal(QPoint(window.menu_button.width(), 0)).x()
    )
    window.menu_button.menu().hide()
    preferences = PreferencesDialog(PreferencesBackend(context), window)
    assert isinstance(preferences.include_available, IconCheckBox)
    assert isinstance(preferences.check_updates, IconCheckBox)
    assert not hasattr(preferences, "public_key")
    assert not hasattr(preferences, "vault_password")
    assert not hasattr(preferences, "confirm_vault_password")
    preferences.close()
    checked = []
    monkeypatch.setattr(
        ApplicationUpdateService,
        "check_for_update",
        lambda self, source, token=None: checked.append(source.repository_url),
    )
    PreferencesBackend(context).configure_application_updates(
        SourceDefinition("dopie-application", "DoPie Application", "https://git.example.test/team/dopie"), None
    )
    window.check_for_updates(False)
    QThreadPool.globalInstance().waitForDone()
    assert checked == ["https://git.example.test/team/dopie"]
    profile = tmp_path / "public.dopie-profile"
    PortableProfileService(paths).export_portable_profile(profile)
    PreferencesBackend(context).configure_application_updates(
        SourceDefinition("dopie-application", "DoPie Application", "https://git.example.test/team/private"),
        "private-update-token",
    )
    read = Event()
    attempted = Event()
    shared_load = context.shared_settings.load
    imported = []
    snapshots = []
    monkeypatch.setattr(
        ApplicationUpdateService,
        "check_for_update",
        lambda self, source, token=None: snapshots.append((source.repository_url, token)),
    )

    def replace_with_public_profile():
        assert read.wait(5)
        attempted.set()
        PortableProfileService(paths).import_portable_profile(profile)

    with ThreadPoolExecutor(max_workers=1) as executor:
        def read_while_profile_is_imported():
            configured = shared_load()
            read.set()
            imported.append(executor.submit(replace_with_public_profile))
            assert attempted.wait(5)
            with pytest.raises(TimeoutError):
                imported[-1].result(timeout=0.1)
            return configured

        monkeypatch.setattr(context.shared_settings, "load", read_while_profile_is_imported)
        window.check_for_updates(False)
        imported[-1].result(timeout=5)
    QThreadPool.globalInstance().waitForDone()
    assert snapshots == [("https://git.example.test/team/private", "private-update-token")]
    assert not paths.vault.exists()
    window.open_slice(window.library.backend.build_library()[0])
    workspace = window.pages.currentWidget()
    workspace.close_requested.emit()
    assert window.pages.currentWidget() is window.library
    assert window.navigation.currentRow() == 0
    window.close()


def test_read_only_users_can_save_personal_preferences_but_cannot_change_shared_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("DOPIE_ROOT", str(tmp_path / "shared"))
    owner = ApplicationContext(resolve_app_paths())
    source = SourceDefinition("team", "Team", "https://github.com/example/team")
    owner.sources.save([source])
    for key in ("LOCALAPPDATA", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
        monkeypatch.setenv(key, str(tmp_path / "local"))
    monkeypatch.setenv("DOPIE_READ_ONLY", "1")
    reader = ApplicationContext(resolve_app_paths())
    reader.settings.save({"last_seen_version": __version__})
    reader.paths.catalog_cache.joinpath("team.json").write_text("[]", encoding="utf-8")
    application = QApplication.instance() or QApplication([])
    window = MainWindow(reader, ThemeController(application, "system"))
    manager = window.manager
    preferences = PreferencesDialog(PreferencesBackend(reader), window)
    try:
        application.processEvents()
        update = next(action for action in window.menu_button.menu().actions() if action.text() == "Check for updates")
        assert not update.isEnabled()
        window.check_for_updates(False)
        assert not window.active_tasks
        assert not preferences.findChildren(QLineEdit)
        preferences.theme.setCurrentIndex(preferences.theme.findData("dark"))
        preferences.save()
        assert reader.settings.load()["theme"] == "dark"
        assert owner.settings.load()["theme"] == "system"
        toggle = manager.sources.itemWidget(manager.sources.topLevelItem(0), 0)
        assert toggle.isChecked() and not toggle.isEnabled()
        assert not manager.sources_tab.findChildren(QPushButton)
        assert manager.refresh_button.isEnabled()
        with pytest.raises(PermissionError):
            manager.backend.set_source_enabled(source.id, False)
        with pytest.raises(PermissionError):
            manager.backend.remove_source(source.id)
        with pytest.raises(PermissionError):
            PreferencesBackend(reader).configure_application_updates(source, "unauthorized-token")
        assert owner.sources.load() == [source]
        assert not owner.paths.vault.exists()
    finally:
        preferences.close()
        window.close()
