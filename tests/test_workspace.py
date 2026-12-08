from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLineEdit, QListWidget, QMessageBox, QPushButton

from dopie.models import SliceManifest
from dopie.workspace.frontend import StandardSliceWidget


def test_standard_slice_masks_and_requires_password_input(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    manifest = SliceManifest(
        id="secure-slice",
        name="Secure Slice",
        version="1.0.0",
        description="Secure Slice",
        interface="standard",
        entrypoint=None,
        operation="backend:run",
        inputs=(
            {
                "id": "password",
                "label": "Password",
                "type": "password",
                "required": True,
                "placeholder": "Enter password",
            },
        ),
        assets=(),
        category="Testing",
        author="Testing",
        license="MIT",
        path=Path(tmp_path),
    )
    widget = StandardSliceWidget(manifest, tmp_path / "environments", tmp_path / "assets", tmp_path / "worker.py")

    password = widget.fields["password"]
    assert isinstance(password, QLineEdit)
    assert password.echoMode() == QLineEdit.Password
    assert password.placeholderText() == "Enter password"

    widget.start_execution()

    assert widget.status.text() == "Password is required."
    assert widget.phase == "idle"
    widget.close()
    assert application is not None


def test_standard_slice_prefills_masked_password_default(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    manifest = SliceManifest(
        id="default-password-slice",
        name="Default Password Slice",
        version="1.0.0",
        description="Default Password Slice",
        interface="standard",
        entrypoint=None,
        operation="backend:run",
        inputs=(
            {
                "id": "password",
                "label": "Password",
                "type": "password",
                "required": True,
                "default": "placeholder-password",
            },
        ),
        assets=(),
        category="Testing",
        author="Testing",
        license="MIT",
        path=Path(tmp_path),
    )
    widget = StandardSliceWidget(manifest, tmp_path / "environments", tmp_path / "assets", tmp_path / "worker.py")

    password = widget.fields["password"]
    assert isinstance(password, QLineEdit)
    assert password.echoMode() == QLineEdit.Password
    assert password.text() == "placeholder-password"

    widget.close()
    assert application is not None


def test_standard_slice_collects_browsed_files_as_a_list(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    manifest = SliceManifest(
        id="files-slice",
        name="Files Slice",
        version="1.0.0",
        description="Files Slice",
        interface="standard",
        entrypoint=None,
        operation="backend:run",
        inputs=({"id": "documents", "label": "Documents", "type": "files", "required": True},),
        assets=(),
        category="Testing",
        author="Testing",
        license="MIT",
        path=Path(tmp_path),
    )
    widget = StandardSliceWidget(manifest, tmp_path / "environments", tmp_path / "assets", tmp_path / "worker.py")
    monkeypatch.setattr(widget, "start_next_process", lambda: None)
    selections = iter(
        [
            (["/august/summary.xlsx", "/august/notes.pdf"], ""),
            ([], ""),
            (["/september/summary.xlsx", "/august/notes.pdf"], ""),
        ]
    )
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *arguments: next(selections))

    documents = widget.fields["documents"]
    assert isinstance(documents, QListWidget)
    browse = next(button for button in documents.parentWidget().findChildren(QPushButton) if button.text() == "Browse")
    for _ in range(3):
        browse.click()
    widget.start_execution()

    assert widget.inputs["documents"] == ["/august/summary.xlsx", "/august/notes.pdf", "/september/summary.xlsx"]
    assert widget.phase == "preparing"
    widget.close()
    assert application is not None


def test_standard_slice_removes_only_selected_files(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    manifest = SliceManifest(
        id="files-slice",
        name="Files Slice",
        version="1.0.0",
        description="Files Slice",
        interface="standard",
        entrypoint=None,
        operation="backend:run",
        inputs=({"id": "documents", "label": "Documents", "type": "files"},),
        assets=(),
        category="Testing",
        author="Testing",
        license="MIT",
        path=Path(tmp_path),
    )
    widget = StandardSliceWidget(manifest, tmp_path / "environments", tmp_path / "assets", tmp_path / "worker.py")
    documents = widget.fields["documents"]
    documents.addItems(["/first.pdf", "/second.pdf", "/third.pdf"])
    remove = next(
        button for button in documents.parentWidget().findChildren(QPushButton) if button.text() == "Remove selected"
    )

    remove.click()
    assert documents.count() == 3

    documents.item(0).setSelected(True)
    documents.item(2).setSelected(True)
    remove.click()

    assert [documents.item(index).text() for index in range(documents.count())] == ["/second.pdf"]
    widget.close()
    assert application is not None


def test_standard_slice_requires_at_least_one_file_and_passes_unpicked_files_as_empty(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    manifest = SliceManifest(
        id="files-slice",
        name="Files Slice",
        version="1.0.0",
        description="Files Slice",
        interface="standard",
        entrypoint=None,
        operation="backend:run",
        inputs=(
            {"id": "attachments", "label": "Attachments", "type": "files"},
            {"id": "documents", "label": "Documents", "type": "files", "required": True},
        ),
        assets=(),
        category="Testing",
        author="Testing",
        license="MIT",
        path=Path(tmp_path),
    )
    widget = StandardSliceWidget(manifest, tmp_path / "environments", tmp_path / "assets", tmp_path / "worker.py")
    monkeypatch.setattr(widget, "start_next_process", lambda: None)

    widget.start_execution()

    assert widget.status.text() == "Documents is required."
    assert widget.phase == "idle"

    widget.fields["documents"].addItem("/report.xlsx")
    widget.start_execution()

    assert widget.inputs["attachments"] == []
    assert widget.inputs["documents"] == ["/report.xlsx"]
    assert widget.phase == "preparing"
    widget.close()
    assert application is not None


def test_standard_slice_accepts_zero_and_unchecked_required_values(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    manifest = SliceManifest(
        id="values-slice",
        name="Values Slice",
        version="1.0.0",
        description="Values Slice",
        interface="standard",
        entrypoint=None,
        operation="backend:run",
        inputs=(
            {"id": "count", "label": "Count", "type": "integer", "required": True},
            {"id": "overwrite", "label": "Overwrite", "type": "boolean", "required": True},
        ),
        assets=(),
        category="Testing",
        author="Testing",
        license="MIT",
        path=Path(tmp_path),
    )
    widget = StandardSliceWidget(manifest, tmp_path / "environments", tmp_path / "assets", tmp_path / "worker.py")
    monkeypatch.setattr(widget, "start_next_process", lambda: None)

    widget.start_execution()

    assert widget.inputs["count"] == 0
    assert widget.inputs["overwrite"] is False
    assert widget.phase == "preparing"
    widget.close()
    assert application is not None


def test_standard_slice_file_and_directory_browse_fill_their_line_edits(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    manifest = SliceManifest(
        id="paths-slice",
        name="Paths Slice",
        version="1.0.0",
        description="Paths Slice",
        interface="standard",
        entrypoint=None,
        operation="backend:run",
        inputs=(
            {"id": "workbook", "label": "Workbook", "type": "file"},
            {"id": "output", "label": "Output", "type": "directory"},
        ),
        assets=(),
        category="Testing",
        author="Testing",
        license="MIT",
        path=Path(tmp_path),
    )
    widget = StandardSliceWidget(manifest, tmp_path / "environments", tmp_path / "assets", tmp_path / "worker.py")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *arguments: ("/august/summary.xlsx", ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *arguments: "/august")

    for field_id in ("workbook", "output"):
        field = widget.fields[field_id]
        assert isinstance(field, QLineEdit)
        buttons = field.parentWidget().findChildren(QPushButton)
        assert [button.text() for button in buttons] == ["Browse"]
        buttons[0].click()

    assert widget.fields["workbook"].text() == "/august/summary.xlsx"
    assert widget.fields["output"].text() == "/august"
    widget.close()
    assert application is not None


@pytest.fixture
def template_workspace(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    package = tmp_path / "package"
    package.mkdir()

    def open_workspace(template):
        manifest = SliceManifest(
            id="template-slice",
            name="Template Slice",
            version="1.0.0",
            description="Template Slice",
            interface="standard",
            entrypoint=None,
            operation="backend:run",
            inputs=({"id": "workbook", "label": "Workbook", "type": "file", "required": True, "template": template},),
            assets=(),
            category="Testing",
            author="Testing",
            license="MIT",
            path=package,
        )
        widget = StandardSliceWidget(manifest, tmp_path / "environments", tmp_path / "assets", tmp_path / "worker.py")
        download = next(
            button
            for button in widget.fields["workbook"].parentWidget().findChildren(QPushButton)
            if button.text() == "Download template"
        )
        return widget, download

    yield package, open_workspace
    assert application is not None


def test_file_input_template_can_be_saved_before_selecting_workbook(monkeypatch, tmp_path, template_workspace):
    package, open_workspace = template_workspace
    relative_template = "assets/Master Report Template.xlsx"
    source = package / relative_template
    source.parent.mkdir()
    original = b"Workbook template\x00"
    source.write_bytes(original)
    widget, download = open_workspace(relative_template)
    destination = tmp_path / "My workbook.xlsx"
    destination.write_bytes(b"Existing workbook")
    uppercase_extension = tmp_path / "My alternate workbook.XLSX"
    requests = []
    selections = iter([None, destination.with_suffix(""), uppercase_extension])

    def save_dialog(dialog):
        requests.append(Path(dialog.selectedFiles()[0]).name)
        assert dialog.acceptMode() == QFileDialog.AcceptMode.AcceptSave
        assert dialog.defaultSuffix() == "xlsx"
        assert not dialog.testOption(QFileDialog.Option.DontConfirmOverwrite)
        selected = next(selections)
        if selected is None:
            return QDialog.DialogCode.Rejected
        dialog.selectFile(str(selected))
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QFileDialog, "exec", save_dialog)
    monkeypatch.setattr(widget, "start_next_process", lambda: None)

    download.click()
    assert destination.read_bytes() == b"Existing workbook"

    download.click()
    assert destination.read_bytes() == source.read_bytes() == original
    download.click()
    assert uppercase_extension.read_bytes() == original
    assert requests == [source.name] * 3
    assert widget.fields["workbook"].text() == ""
    assert widget.phase == "idle"
    assert widget.plan is None

    widget.run_button.click()
    assert widget.status.text() == "Workbook is required."
    assert widget.phase == "idle"

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(destination), ""))
    browse = next(button for button in download.parentWidget().findChildren(QPushButton) if button.text() == "Browse")
    browse.click()
    widget.run_button.click()
    assert widget.inputs == {"workbook": str(destination)}
    assert widget.phase == "preparing"
    widget.close()


@pytest.mark.parametrize(
    ("name", "corrected_name", "confirm"),
    [
        ("November.2026", "November.2026.xlsx", True),
        ("November.xls", "November.xls.xlsx", False),
        ("November.", "November.xlsx", True),
    ],
)
def test_file_input_template_requires_confirmation_for_corrected_extension(
    monkeypatch, tmp_path, template_workspace, name, corrected_name, confirm
):
    package, open_workspace = template_workspace
    source = package / "Template.xlsx"
    source.write_bytes(b"Workbook template")
    destination = tmp_path / name
    corrected = tmp_path / corrected_name
    corrected.write_bytes(b"Existing workbook")
    widget, download = open_workspace(source.name)
    dialogs = []
    warnings = []
    correction_requests = []

    def save_dialog(dialog):
        dialogs.append(dialog)
        if len(dialogs) == 1:
            dialog.selectFile(str(destination))
            return QDialog.DialogCode.Accepted
        correction_requests.append(
            (
                [Path(path) for path in dialog.selectedFiles()],
                dialog.testOption(QFileDialog.Option.DontConfirmOverwrite),
                corrected.read_bytes(),
            )
        )
        return QDialog.DialogCode.Accepted if confirm else QDialog.DialogCode.Rejected

    monkeypatch.setattr(QFileDialog, "exec", save_dialog)
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: warnings.append(message))

    download.click()

    assert len(dialogs) == 2 and dialogs[0] is dialogs[1]
    assert correction_requests == [([corrected], False, b"Existing workbook")]
    assert warnings == ["Choose a filename with the .xlsx extension."]
    assert not destination.exists()
    assert corrected.read_bytes() == (source.read_bytes() if confirm else b"Existing workbook")
    assert widget.fields["workbook"].text() == ""
    widget.close()


@pytest.mark.parametrize("path_kind", ["missing", "absolute", "escape", "symlink", "linked directory"])
def test_file_input_rejects_invalid_template_at_download(monkeypatch, tmp_path, template_workspace, path_kind):
    package, open_workspace = template_workspace
    outside = tmp_path / "Outside.xlsx"
    outside.write_bytes(b"Outside the package")
    inside = package / "Inside.xlsx"
    inside.write_bytes(b"Inside the package")
    relative_template = {
        "missing": "Missing.xlsx",
        "absolute": str(inside),
        "escape": "../Outside.xlsx",
        "symlink": "Linked.xlsx",
        "linked directory": "Linked/Inside.xlsx",
    }[path_kind]
    widget, download = open_workspace(relative_template)
    if path_kind == "symlink":
        try:
            (package / "Linked.xlsx").symlink_to(outside)
        except OSError as error:
            pytest.skip(f"File symlinks are unavailable: {error}")
    elif path_kind == "linked directory":
        try:
            (package / "Linked").symlink_to(package, target_is_directory=True)
        except OSError as error:
            pytest.skip(f"Directory symlinks are unavailable: {error}")
    errors = []
    opened_dialogs = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: errors.append((title, message)))
    monkeypatch.setattr(
        QFileDialog, "exec", lambda dialog: opened_dialogs.append(dialog) or QDialog.DialogCode.Rejected
    )

    download.click()

    assert not opened_dialogs
    title, message = errors[0]
    assert title == "Could not download template"
    assert "Slice" in message
    assert widget.fields["workbook"].text() == ""
    assert widget.phase == "idle"
    widget.close()


def test_file_input_reports_template_save_failure(monkeypatch, tmp_path, template_workspace):
    package, open_workspace = template_workspace
    source = package / "Template.xlsx"
    source.write_bytes(b"Workbook template")
    destination = tmp_path / "missing folder" / "Template.xlsx"
    widget, download = open_workspace(source.name)
    errors = []

    def save_dialog(dialog):
        dialog.selectFile(str(destination))
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, message: errors.append((title, message)))
    monkeypatch.setattr(QFileDialog, "exec", save_dialog)

    download.click()

    assert len(errors) == 1
    assert errors[0][0] == "Could not download template"
    assert not destination.exists()
    assert widget.fields["workbook"].text() == ""
    widget.close()
