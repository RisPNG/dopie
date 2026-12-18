from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabBar,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dopie.components.frontend import IconCheckBox
from dopie.components.tasks import BackgroundTask
from dopie.models import CatalogSlice, SourceDefinition
from dopie.slice_manager.backend import CatalogRefresh, SliceManagerBackend
from dopie.slices.compatibility import evaluate_slice_compatibility
from dopie.sources.profile import PortableProfileService


class DeselectableTreeWidget(QTreeWidget):
    def mousePressEvent(self, event) -> None:
        if self.itemAt(event.position().toPoint()) is None:
            self.clearSelection()
            self.setCurrentItem(None)
        super().mousePressEvent(event)


class SourceDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, source: SourceDefinition | None = None):
        super().__init__(parent)
        self.existing = source
        self.setWindowTitle("Edit Source" if source else "Add Source")
        self.resize(560, 340)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("Uses the repository name when empty")
        self.name.setToolTip("Optional display name. When empty, DoPie uses the repository name.")
        self.repository_url = QLineEdit()
        self.repository_url.setPlaceholderText("https://github.com/owner/repository")
        self.repository_url.setToolTip("The full GitHub or Forgejo repository URL containing the Slice catalogue.")
        self.reference = QLineEdit("main")
        self.reference.setToolTip("The repository branch containing the catalogue and Slice packages.")
        self.index = QLineEdit("index.json")
        self.index.setToolTip(
            "The catalogue file DoPie reads to discover available Slices. "
            "Keep index.json unless the Source stores it elsewhere."
        )
        form.addRow("Name", self.name)
        form.addRow("Repository URL", self.repository_url)
        form.addRow("Branch", self.reference)
        self.advanced_button = QToolButton()
        self.advanced_button.setText("Advanced")
        self.advanced_button.setCheckable(True)
        self.advanced_button.setArrowType(Qt.RightArrow)
        self.advanced_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.advanced = QWidget()
        self.advanced.setVisible(False)
        advanced_form = QFormLayout(self.advanced)
        advanced_form.setContentsMargins(0, 0, 0, 0)
        self.source_id = QLineEdit()
        self.source_id.setPlaceholderText("Generated from the repository name")
        self.source_id.setToolTip("Optional stable local identifier using lowercase letters, numbers, and hyphens.")
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setPlaceholderText(
            "Leave blank to keep the saved token"
            if source and source.credential
            else "Optional for private repositories"
        )
        self.token.setToolTip("A repository-scoped personal access token, encrypted inside this DoPie folder.")
        self.remove_token = QCheckBox("Remove saved access token")
        self.remove_token.setVisible(bool(source and source.credential))
        self.remove_token.toggled.connect(self.token.setDisabled)
        advanced_form.addRow("Source ID", self.source_id)
        advanced_form.addRow("Index", self.index)
        advanced_form.addRow("Access token", self.token)
        advanced_form.addRow(self.remove_token)
        self.advanced_button.toggled.connect(self.advanced.setVisible)
        self.advanced_button.toggled.connect(
            lambda expanded: self.advanced_button.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        )
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel | QDialogButtonBox.Save)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addLayout(form)
        layout.addWidget(self.advanced_button, 0, Qt.AlignLeft)
        layout.addWidget(self.advanced)
        layout.addStretch()
        layout.addWidget(buttons)
        if source:
            self.name.setText(source.name)
            self.repository_url.setText(source.repository_url)
            self.reference.setText(source.reference)
            self.source_id.setText(source.id)
            self.index.setText(source.index)

    def source_definition(self) -> SourceDefinition:
        token = self.token.text().strip()
        repository_url = self.repository_url.text().strip()
        repository_name = urlparse(repository_url).path.strip("/").rsplit("/", 1)[-1].removesuffix(".git")
        source_id = self.source_id.text().strip() or re.sub(
            r"[^a-z0-9]+", "-", (repository_name or "source").casefold()
        ).strip("-")
        if self.remove_token.isChecked():
            credential = None
        elif self.existing and self.existing.credential:
            credential = self.existing.credential
        else:
            credential = f"source:{source_id}" if token else None
        return SourceDefinition(
            id=source_id,
            name=self.name.text().strip() or repository_name or "Source",
            repository_url=repository_url,
            reference=self.reference.text().strip() or "main",
            index=self.index.text().strip() or "index.json",
            credential=credential,
            enabled=self.existing.enabled if self.existing else True,
        )


class SliceManagerPage(QWidget):
    library_changed = Signal()
    slice_installation_started = Signal(str)
    slice_installation_progress = Signal(str, int)

    def __init__(self, backend: SliceManagerBackend):
        super().__init__()
        self.backend = backend
        self.available_items: dict[str, CatalogSlice] = {}
        self.catalog_errors: tuple[str, ...] = ()
        self.thread_pool = QThreadPool.globalInstance()
        self.active_tasks: list[BackgroundTask] = []
        self.catalog_refresh_task: BackgroundTask | None = None
        self.catalog_refresh_pending = False
        self.pending_catalog_source_ids: set[str] | None = set()
        self.setObjectName("page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        subtitle = QLabel(
            "This DoPie folder is read-only. Slices you install are saved on this computer."
            if backend.context.paths.read_only
            else "Install Slices and manage the Sources you trust."
        )
        subtitle.setObjectName("subtitle")
        self.tabs = QTabWidget()
        self.installed_tab = QWidget()
        self.available_tab = QWidget()
        self.sources_tab = QWidget()
        self.tabs.addTab(self.installed_tab, "Installed")
        self.tabs.addTab(self.available_tab, "Available")
        self.tabs.addTab(self.sources_tab, "Sources")
        layout.addWidget(subtitle)
        layout.addWidget(self.tabs, 1)
        self._build_installed_tab()
        self._build_available_tab()
        self._build_sources_tab()
        self.refresh_installed()
        self.refresh_sources()
        self.catalog_refreshed(CatalogRefresh(tuple(self.backend.context.available), ()))
        self.tabs.currentChanged.connect(self.tab_changed)

    def _build_installed_tab(self) -> None:
        layout = QVBoxLayout(self.installed_tab)
        self.installed_sources = QTabBar()
        self.installed_sources.setExpanding(False)
        self.installed_sources.setAccessibleName("Installed Slice Sources")
        self.installed_sources.currentChanged.connect(self.refresh_installed)
        self.installed = DeselectableTreeWidget()
        self.installed.setHeaderLabels(["Slice", "Version", "Category", "Source"])
        self.installed.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.installed.header().setSectionResizeMode(QHeaderView.Interactive)
        self.installed.header().setStretchLastSection(True)
        remove = QPushButton("Uninstall selected")
        remove.setObjectName("danger")
        remove.clicked.connect(self.uninstall_selected)
        rollback = QPushButton("Roll back selected")
        rollback.clicked.connect(self.rollback_selected)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(rollback)
        actions.addWidget(remove)
        layout.addWidget(self.installed_sources)
        layout.addWidget(self.installed)
        layout.addLayout(actions)

    def _build_available_tab(self) -> None:
        layout = QVBoxLayout(self.available_tab)
        toolbar = QHBoxLayout()
        self.refresh_button = QPushButton("Refresh Sources")
        self.refresh_button.clicked.connect(lambda: self.refresh_available())
        install = QPushButton("Install selected")
        install.setObjectName("primary")
        install.clicked.connect(self.install_selected)
        toolbar.addWidget(self.refresh_button)
        toolbar.addStretch()
        toolbar.addWidget(install)
        self.available_sources = QTabBar()
        self.available_sources.setExpanding(False)
        self.available_sources.setAccessibleName("Available Slice Sources")
        self.available_sources.currentChanged.connect(self.refresh_available_list)
        self.catalog_status = QLabel("")
        self.catalog_status.setObjectName("subtitle")
        self.available = DeselectableTreeWidget()
        self.available.setHeaderLabels(["Slice", "Version", "Category", "Source", "Status"])
        self.available.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.available.header().setSectionResizeMode(QHeaderView.Interactive)
        self.available.header().setStretchLastSection(True)
        layout.addLayout(toolbar)
        layout.addWidget(self.available_sources)
        layout.addWidget(self.catalog_status)
        layout.addWidget(self.available)

    def _build_sources_tab(self) -> None:
        layout = QVBoxLayout(self.sources_tab)
        if not self.backend.context.paths.read_only:
            toolbar = QHBoxLayout()
            add = QPushButton("Add Source")
            add.setObjectName("primary")
            add.clicked.connect(self.add_source)
            remove = QPushButton("Remove selected")
            remove.setObjectName("danger")
            remove.clicked.connect(self.remove_source)
            edit = QPushButton("Edit selected")
            edit.clicked.connect(self.edit_source)
            export_copy = QPushButton("Export Portable Copy")
            export_copy.clicked.connect(self.export_portable_copy)
            import_profile = QPushButton("Import Profile")
            import_profile.clicked.connect(self.import_profile)
            toolbar.addWidget(add)
            toolbar.addWidget(edit)
            toolbar.addWidget(remove)
            toolbar.addWidget(export_copy)
            toolbar.addWidget(import_profile)
            toolbar.addStretch()
            layout.addLayout(toolbar)
        shared = QLabel("Sources and their access tokens are shared by everyone using this DoPie folder.")
        shared.setObjectName("subtitle")
        shared.setWordWrap(True)
        self.sources = DeselectableTreeWidget()
        self.sources.setHeaderLabels(["Source", "Repository URL", "Branch", "Access"])
        self.sources.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sources.header().setSectionResizeMode(QHeaderView.Interactive)
        self.sources.header().setStretchLastSection(True)
        layout.addWidget(shared)
        layout.addWidget(self.sources)

    def refresh_installed(self) -> None:
        self.refresh_source_tabs()
        selected_source = self.installed_sources.tabData(self.installed_sources.currentIndex())
        sources = {source.id: source.name for source in self.backend.context.sources.load()}
        self.installed.clear()
        for manifest in self.backend.installed_slices():
            source_id = manifest.source_id or ("@bundled" if manifest.origin == "bundled" else "@local")
            if selected_source is not None and source_id != selected_source:
                continue
            source_name = (
                sources.get(manifest.source_id, manifest.source_id)
                if manifest.source_id
                else ("Bundled" if manifest.origin == "bundled" else "Local")
            )
            row = QTreeWidgetItem([manifest.name, manifest.version, manifest.category, source_name])
            row.setData(0, Qt.UserRole, manifest)
            self.installed.addTopLevelItem(row)
        for column in range(self.installed.columnCount()):
            self.installed.resizeColumnToContents(column)

    def refresh_source_tabs(self) -> None:
        sources = [source for source in self.backend.context.sources.load() if source.enabled]
        installed = self.backend.installed_slices()
        for selector in (self.installed_sources, self.available_sources):
            selected = selector.tabData(selector.currentIndex())
            options: list[tuple[str, str | None]] = [("All", None)]
            if selector is self.installed_sources:
                if any(manifest.origin == "bundled" for manifest in installed):
                    options.append(("Bundled", "@bundled"))
                if any(manifest.origin == "installed" and manifest.source_id is None for manifest in installed):
                    options.append(("Local", "@local"))
            options.extend((source.name, source.id) for source in sources)
            blocked = selector.blockSignals(True)
            while selector.count():
                selector.removeTab(0)
            current_index = 0
            for name, source_id in options:
                index = selector.addTab(name)
                selector.setTabData(index, source_id)
                if selected == source_id:
                    current_index = index
            selector.setCurrentIndex(current_index)
            selector.blockSignals(blocked)

    def tab_changed(self, index: int) -> None:
        if self.tabs.widget(index) is self.available_tab:
            self.refresh_available_if_stale(120)
        elif self.tabs.widget(index) is self.installed_tab:
            self.refresh_installed()
        elif self.tabs.widget(index) is self.sources_tab:
            self.refresh_sources()

    def refresh_available_if_stale(self, max_age_seconds: int) -> None:
        self.refresh_installed()
        self.refresh_available_list()
        if self.backend.source_catalogs_are_stale(max_age_seconds):
            self.refresh_available()
            return
        available = tuple(self.backend.context.available)
        cached = self.backend.load_cached_catalogs()
        if cached != available:
            self.catalog_refreshed(CatalogRefresh(cached, ()))

    def refresh_available(self, source_ids: set[str] | None = None) -> None:
        if self.catalog_refresh_task is not None:
            self.catalog_refresh_pending = True
            if source_ids is None:
                self.pending_catalog_source_ids = None
            elif self.pending_catalog_source_ids is not None:
                self.pending_catalog_source_ids.update(source_ids)
            return
        self.refresh_button.setEnabled(False)
        self.catalog_status.setText("Refreshing Sources…")
        task = BackgroundTask(lambda: self.backend.refresh_source_catalogs(source_ids))
        self.catalog_refresh_task = task
        task.signals.completed.connect(self.catalog_refreshed)
        task.signals.failed.connect(lambda message: QMessageBox.critical(self, "Source refresh failed", message))
        task.signals.finished.connect(lambda: self.refresh_button.setEnabled(True))
        task.signals.finished.connect(lambda: self.catalog_refresh_finished(task))
        self.active_tasks.append(task)
        self.thread_pool.start(task)

    def catalog_refresh_finished(self, task: BackgroundTask) -> None:
        self.catalog_refresh_task = None
        if task in self.active_tasks:
            self.active_tasks.remove(task)
        if not self.catalog_refresh_pending:
            return
        source_ids = self.pending_catalog_source_ids
        self.catalog_refresh_pending = False
        self.pending_catalog_source_ids = set()
        self.refresh_available(source_ids)

    def catalog_refreshed(self, refresh: CatalogRefresh) -> None:
        self.available_items = {item.key: item for item in refresh.items}
        self.catalog_errors = refresh.errors
        self.refresh_installed()
        self.refresh_available_list()
        self.library_changed.emit()

    def refresh_available_list(self) -> None:
        selected_source = self.available_sources.tabData(self.available_sources.currentIndex())
        sources = {source.id: source.name for source in self.backend.context.sources.load() if source.enabled}
        items = [
            item
            for item in self.available_items.values()
            if item.source_id in sources and (selected_source is None or item.source_id == selected_source)
        ]
        self.available.clear()
        installed = {item.key: item for item in self.backend.installed_slices()}
        for item in items:
            compatibility = evaluate_slice_compatibility(item)
            if item.key not in installed:
                status = "Available"
            elif item.is_update_for(installed[item.key]):
                status = "Update available"
            else:
                status = "Installed"
            if not compatibility.compatible:
                status = compatibility.reason
            row = QTreeWidgetItem([item.name, item.version, item.category, sources[item.source_id], status])
            row.setData(0, Qt.UserRole, item.key)
            if not compatibility.compatible:
                row.setDisabled(True)
            self.available.addTopLevelItem(row)
        if self.catalog_errors:
            self.catalog_status.setText("Using cached data where needed: " + " | ".join(self.catalog_errors))
        else:
            self.catalog_status.setText(f"{len(items)} Slices available")
        for column in range(self.available.columnCount()):
            self.available.resizeColumnToContents(column)

    def refresh_sources(self) -> None:
        self.sources.clear()
        for source in self.backend.context.sources.load():
            access = "Private" if source.credential else "Public"
            row = QTreeWidgetItem(["", source.repository_url, source.reference, access])
            row.setData(0, Qt.UserRole, source.id)
            self.sources.addTopLevelItem(row)
            enabled = IconCheckBox(source.name, source.enabled)
            enabled.setAccessibleName(f"Enable {source.name}")
            enabled.setEnabled(not self.backend.context.paths.read_only)
            enabled.clicked.connect(lambda checked, item=row: self.sources.setCurrentItem(item))
            enabled.clicked.connect(
                lambda checked, source_id=source.id: self.source_enabled_changed(source_id, checked)
            )
            row.setSizeHint(0, enabled.sizeHint())
            self.sources.setItemWidget(row, 0, enabled)
        for column in range(self.sources.columnCount()):
            self.sources.resizeColumnToContents(column)
        self.refresh_installed()
        self.refresh_available_list()

    def install_selected(self) -> None:
        selected = self.available.currentItem()
        if selected is None or selected.isDisabled():
            return
        if selected.text(4) == "Installed":
            return
        item = self.available_items[str(selected.data(0, Qt.UserRole))]
        self.install_slice(item)

    def install_slice(self, item: CatalogSlice) -> None:
        self.catalog_status.setText(f"Installing {item.name}…")
        self.slice_installation_started.emit(item.key)
        task = BackgroundTask(lambda: self.backend.install_catalog_slice(item, task.signals.progress.emit))
        task.signals.progress.connect(
            lambda percent: (
                self.catalog_status.setText(f"Installing {item.name}… {percent}%"),
                self.slice_installation_progress.emit(item.key, percent),
            )
        )
        task.signals.completed.connect(lambda _: self.installation_completed(item))
        task.signals.failed.connect(lambda _: self.library_changed.emit())
        task.signals.failed.connect(lambda message: QMessageBox.critical(self, "Installation failed", message))
        task.signals.finished.connect(lambda: self.active_tasks.remove(task) if task in self.active_tasks else None)
        self.active_tasks.append(task)
        self.thread_pool.start(task)

    def installation_completed(self, item: CatalogSlice) -> None:
        self.refresh_installed()
        self.catalog_refreshed(CatalogRefresh(tuple(self.backend.context.available), ()))
        self.catalog_status.setText(f"Installed {item.name} {item.version}")

    def uninstall_selected(self) -> None:
        selected = self.installed.currentItem()
        if selected is None:
            return
        manifest = selected.data(0, Qt.UserRole)
        try:
            self.backend.uninstall_managed_slice(manifest)
        except ValueError as error:
            QMessageBox.information(self, "Bundled Slice", str(error))
            return
        self.refresh_installed()
        self.catalog_refreshed(CatalogRefresh(tuple(self.backend.context.available), ()))

    def rollback_selected(self) -> None:
        selected = self.installed.currentItem()
        if selected is None:
            return
        manifest = selected.data(0, Qt.UserRole)
        alternatives = [
            version
            for version in self.backend.context.installer.installed_versions(manifest.id, manifest.source_id)
            if version != manifest.version
        ]
        if not alternatives:
            QMessageBox.information(self, "Slice rollback", "No previous installed version is available.")
            return
        version, accepted = QInputDialog.getItem(self, "Slice rollback", "Version", alternatives, editable=False)
        if not accepted:
            return
        try:
            self.backend.rollback_slice(manifest, version)
        except ValueError as error:
            QMessageBox.warning(self, "Slice rollback", str(error))
            return
        self.refresh_installed()
        self.catalog_refreshed(CatalogRefresh(tuple(self.backend.context.available), ()))

    def source_enabled_changed(self, source_id: str, enabled: bool) -> None:
        self.backend.set_source_enabled(source_id, enabled)
        self.catalog_refreshed(CatalogRefresh(self.backend.load_cached_catalogs(), ()))
        if enabled:
            self.refresh_available({source_id})

    def add_source(self) -> None:
        dialog = SourceDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            source = dialog.source_definition()
        except ValueError as error:
            QMessageBox.warning(self, "Invalid Source", str(error))
            return
        token = dialog.token.text().strip() or None
        try:
            self.backend.add_source(source, token)
        except Exception as error:
            QMessageBox.critical(self, "Could not add Source", str(error))
            return
        self.refresh_sources()
        self.refresh_available({source.id})

    def remove_source(self) -> None:
        selected = self.sources.currentItem()
        if selected is None:
            return
        source_id = str(selected.data(0, Qt.UserRole))
        try:
            self.backend.remove_source(source_id)
        except Exception as error:
            QMessageBox.critical(self, "Could not remove Source", str(error))
            self.refresh_sources()
            return
        self.refresh_sources()
        self.catalog_refreshed(CatalogRefresh(tuple(self.backend.context.available), ()))

    def edit_source(self) -> None:
        selected = self.sources.currentItem()
        if selected is None:
            return
        source_id = str(selected.data(0, Qt.UserRole))
        source = next((source for source in self.backend.context.sources.load() if source.id == source_id), None)
        if source is None:
            QMessageBox.critical(self, "Could not update Source", f"Source no longer exists: {source_id}")
            self.refresh_sources()
            return
        dialog = SourceDialog(self, source)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            updated = dialog.source_definition()
            self.backend.update_source(source_id, updated, dialog.token.text().strip() or None)
        except Exception as error:
            QMessageBox.critical(self, "Could not update Source", str(error))
            self.refresh_sources()
            return
        for selector in (self.installed_sources, self.available_sources):
            if selector.tabData(selector.currentIndex()) == source_id:
                selector.setTabData(selector.currentIndex(), updated.id)
        self.refresh_sources()
        self.refresh_available({updated.id})

    def export_portable_copy(self) -> None:
        exported_at = time.time_ns() // 1_000_000
        destination, _ = QFileDialog.getSaveFileName(
            self,
            "Export Portable Copy",
            f"DoPie-portable-{exported_at}.zip",
            "ZIP archive (*.zip)",
        )
        if not destination:
            return
        destination_path = Path(destination)
        if not destination_path.stem.endswith(f"-{exported_at}"):
            destination_path = destination_path.with_name(
                f"{destination_path.stem}-{exported_at}{destination_path.suffix or '.zip'}"
            )
        target_platform, accepted = QInputDialog.getItem(
            self,
            "Export Portable Copy",
            "Export launch scripts for",
            ("Linux", "Windows", "Both"),
            0,
            False,
        )
        if not accepted:
            return
        password = None
        if self.backend.context.paths.vault.exists():
            password, accepted = QInputDialog.getText(
                self,
                "Protect Private Sources",
                "Transfer password",
                QLineEdit.Password,
            )
            if not accepted:
                return
            if password:
                confirmation, confirmed = QInputDialog.getText(
                    self,
                    "Protect Private Sources",
                    "Confirm transfer password",
                    QLineEdit.Password,
                )
                if not confirmed:
                    return
                if password != confirmation:
                    QMessageBox.warning(self, "Protect Private Sources", "Transfer passwords do not match.")
                    return
        try:
            PortableProfileService(self.backend.context.paths).export_portable_copy(
                destination_path,
                target_platform.lower(),
                password,
            )
        except Exception as error:
            QMessageBox.critical(self, "Portable copy export failed", str(error))
            return
        QMessageBox.information(self, "Portable Copy", "The transferable DoPie ZIP was exported.")

    def import_profile(self) -> None:
        source, _ = QFileDialog.getOpenFileName(
            self,
            "Import Portable Profile",
            "",
            "DoPie Profile (*.dopie-profile)",
        )
        if not source:
            return
        answer = QMessageBox.question(
            self,
            "Import Portable Profile",
            "Replace the Sources, update repository, and access tokens used by everyone in this DoPie folder?",
        )
        if answer != QMessageBox.Yes:
            return
        profile = PortableProfileService(self.backend.context.paths)
        password = None
        if profile.profile_requires_password(Path(source)):
            password, accepted = QInputDialog.getText(
                self,
                "Authorize Private Sources",
                "Transfer password",
                QLineEdit.Password,
            )
            if not accepted or not password:
                return
        try:
            profile.import_portable_profile(Path(source), password)
        except Exception as error:
            QMessageBox.critical(self, "Profile import failed", str(error))
            return
        self.refresh_sources()
        self.refresh_installed()
        self.refresh_available()
        self.library_changed.emit()
