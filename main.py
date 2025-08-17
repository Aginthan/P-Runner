#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IT Troubleshooter App
---------------------
A Windows-focused desktop app for running PowerShell troubleshooting scripts.

Layout: Split view — script console on the left, terminal/output on the right.
Features:
- Add/register PowerShell scripts (.ps1) with name, description, default args
- Search & select scripts, run with arguments
- Live streaming stdout/stderr, stop button, save/copy log
- Optional interactive PowerShell tab (send commands, view output)
- JSON-backed script catalog under %USERPROFILE%/.it_troubleshooter
- Logs saved per run in ~/.it_troubleshooter/logs
- Detects PowerShell 7 (pwsh) if available, otherwise uses Windows PowerShell
- Executes with -ExecutionPolicy Bypass (does not change machine policy)
- Option to restart the app elevated (UAC prompt) for scripts requiring admin
- Basic light/dark theme toggle

Tested with Python 3.10+ and PyQt6.
"""

from __future__ import annotations
import json
import os
import sys
import uuid
import time
import shutil
import ctypes
import platform
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional

from PyQt6.QtGui import QFont
from PyQt6.QtCore import Qt, QProcess, QTimer
from PyQt6.QtGui import QAction, QIcon, QTextCursor
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QSplitter,
    QVBoxLayout,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QLineEdit,
    QPushButton,
    QLabel,
    QFileDialog,
    QPlainTextEdit,
    QFormLayout,
    QDialog,
    QDialogButtonBox,
    QMessageBox,
    QTabWidget,
    QCheckBox,
    QSpinBox,
)

APP_NAME = "IT Troubleshooter"
APP_ID = "com.example.ittroubleshooter"
APP_DIR = Path.home() / ".it_troubleshooter"
DATA_DIR = APP_DIR / "data"
LOGS_DIR = APP_DIR / "logs"
CATALOG_PATH = DATA_DIR / "scripts.json"

# ----------------------------- Utilities ----------------------------------

def ensure_dirs():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


def is_windows() -> bool:
    return os.name == "nt"


def is_admin() -> bool:
    if not is_windows():
        return False
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def restart_elevated():
    """Relaunch the current Python executable with admin privileges (UAC)."""
    if not is_windows():
        QMessageBox.warning(None, "Elevation not supported", "Elevation is only supported on Windows.")
        return
    params = " ".join([f'"{arg}"' if " " in arg else arg for arg in sys.argv])
    try:
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
        sys.exit(0)
    except Exception as e:
        QMessageBox.critical(None, "Elevation failed", str(e))


def find_powershell() -> str:
    """Return the preferred PowerShell executable: pwsh (7+) or powershell (5.1)."""
    # Prefer pwsh if available
    for exe in ("pwsh.exe", "pwsh", "powershell.exe", "powershell"):
        path = shutil.which(exe)
        if path:
            return path
    # Fallback
    return "powershell.exe" if is_windows() else "pwsh"


# ----------------------------- Data Model ---------------------------------

@dataclass
class ScriptEntry:
    id: str
    name: str
    path: str
    description: str = ""
    default_args: str = ""


class ScriptCatalog:
    def __init__(self, catalog_path: Path):
        self.path = catalog_path
        self.scripts: List[ScriptEntry] = []
        self.load()

    def load(self):
        ensure_dirs()
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self.scripts = [ScriptEntry(**item) for item in data]
            except Exception:
                self.scripts = []
        else:
            self.scripts = []
            self.save()

    def save(self):
        ensure_dirs()
        data = [asdict(s) for s in self.scripts]
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def add(self, entry: ScriptEntry):
        self.scripts.append(entry)
        self.save()

    def remove(self, script_id: str):
        self.scripts = [s for s in self.scripts if s.id != script_id]
        self.save()

    def update(self, entry: ScriptEntry):
        for i, s in enumerate(self.scripts):
            if s.id == entry.id:
                self.scripts[i] = entry
                break
        self.save()


# ----------------------------- Dialogs ------------------------------------

class ScriptDialog(QDialog):
    def __init__(self, parent=None, entry: Optional[ScriptEntry] = None):
        super().__init__(parent)
        self.setWindowTitle("Add/Edit PowerShell Script")
        self.setModal(True)

        self.name_edit = QLineEdit()
        self.path_edit = QLineEdit()
        self.desc_edit = QLineEdit()
        self.args_edit = QLineEdit()
        browse_btn = QPushButton("Browse…")

        form = QFormLayout()
        form.addRow("Name:", self.name_edit)
        path_row = QHBoxLayout()
        path_row.addWidget(self.path_edit)
        path_row.addWidget(browse_btn)
        form.addRow(".ps1 Path:", self._wrap(path_row))
        form.addRow("Description:", self.desc_edit)
        form.addRow("Default Args:", self.args_edit)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.buttons)

        browse_btn.clicked.connect(self.browse)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        if entry:
            self.name_edit.setText(entry.name)
            self.path_edit.setText(entry.path)
            self.desc_edit.setText(entry.description)
            self.args_edit.setText(entry.default_args)

    def _wrap(self, layout: QHBoxLayout) -> QWidget:
        w = QWidget()
        w.setLayout(layout)
        return w

    def browse(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Select PowerShell Script", str(Path.home()), "PowerShell (*.ps1)")
        if fn:
            self.path_edit.setText(fn)

    def get_entry(self, existing_id: Optional[str] = None) -> Optional[ScriptEntry]:
        name = self.name_edit.text().strip()
        path = self.path_edit.text().strip()
        if not name or not path:
            QMessageBox.warning(self, "Missing fields", "Please provide both name and script path.")
            return None
        return ScriptEntry(id=existing_id or str(uuid.uuid4()), name=name, path=path, description=self.desc_edit.text().strip(), default_args=self.args_edit.text().strip())


# ----------------------------- Widgets ------------------------------------

class TerminalOutput(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        font = QFont("Consolas" if is_windows() else "Monospace")
        self.document().setDefaultFont(font)


    def append_text(self, text: str):
        self.moveCursor(QTextCursor.MoveOperation.End)
        self.insertPlainText(text)
        self.moveCursor(QTextCursor.MoveOperation.End)

    def clear_and_focus(self):
        self.clear()
        self.setFocus()


class InteractivePowershell(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.process: Optional[QProcess] = None

        self.output = TerminalOutput()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Type a PowerShell command and press Enter…")
        send_btn = QPushButton("Send")
        start_btn = QPushButton("Start Session")
        stop_btn = QPushButton("Stop Session")

        btn_row = QHBoxLayout()
        btn_row.addWidget(start_btn)
        btn_row.addWidget(stop_btn)
        btn_row.addStretch(1)

        input_row = QHBoxLayout()
        input_row.addWidget(self.input)
        input_row.addWidget(send_btn)

        layout = QVBoxLayout(self)
        layout.addLayout(btn_row)
        layout.addWidget(self.output)
        layout.addLayout(input_row)

        start_btn.clicked.connect(self.start)
        stop_btn.clicked.connect(self.stop)
        send_btn.clicked.connect(self.send)
        self.input.returnPressed.connect(self.send)

    def start(self):
        if self.process and self.process.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, "Already running", "Interactive session is already running.")
            return
        self.output.clear_and_focus()
        self.process = QProcess(self)
        exe = find_powershell()
        args = ["-NoLogo"]
        if "powershell" in exe.lower():
            args = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-NoLogo"]
        self.process.setProgram(exe)
        self.process.setArguments(args)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.on_ready_read)
        self.process.started.connect(lambda: self.output.append_text("[Interactive PowerShell started]\n"))
        self.process.errorOccurred.connect(lambda e: self.output.append_text(f"\n[Error: {e.name}]\n"))
        self.process.finished.connect(lambda c, s: self.output.append_text(f"\n[Exited with code {c}]\n"))
        self.process.start()

    def stop(self):
        if self.process:
            self.process.terminate()
            QTimer.singleShot(1500, lambda: self.process.kill() if self.process and self.process.state() != QProcess.ProcessState.NotRunning else None)

    def send(self):
        if not self.process or self.process.state() == QProcess.ProcessState.NotRunning:
            QMessageBox.warning(self, "Not running", "Start the interactive session first.")
            return
        cmd = self.input.text().rstrip()
        if not cmd:
            return
        self.process.write((cmd + "\r\n").encode("utf-8"))
        self.input.clear()

    def on_ready_read(self):
        if self.process:
            data = self.process.readAllStandardOutput().data().decode(errors="ignore")
            if data:
                self.output.append_text(data)


class ScriptRunner(QWidget):
    def __init__(self, catalog: ScriptCatalog, parent=None):
        super().__init__(parent)
        self.catalog = catalog
        self.current_process: Optional[QProcess] = None
        self.current_log_path: Optional[Path] = None

        # Left panel (script console)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search scripts by name/description…")
        self.script_list = QListWidget()
        self.script_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.add_btn = QPushButton("Add Script")
        self.edit_btn = QPushButton("Edit")
        self.remove_btn = QPushButton("Remove")
        self.run_btn = QPushButton("Run Selected")
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setEnabled(False)
        self.args_edit = QLineEdit()
        self.args_edit.setPlaceholderText("Override args (optional) — space-separated")
        self.as_admin = QCheckBox("Restart app as Admin (UAC)")
        self.keep_open_spin = QSpinBox()
        self.keep_open_spin.setRange(0, 60)
        self.keep_open_spin.setValue(0)
        self.keep_open_spin.setSuffix(" s keep-open")

        left_layout = QVBoxLayout()
        left_layout.addWidget(QLabel("Scripts"))
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.script_list)

        btn_row1 = QHBoxLayout()
        for b in (self.add_btn, self.edit_btn, self.remove_btn):
            btn_row1.addWidget(b)
        left_layout.addLayout(btn_row1)
        left_layout.addWidget(QLabel("Args / Options"))
        left_layout.addWidget(self.args_edit)

        btn_row2 = QHBoxLayout()
        btn_row2.addWidget(self.run_btn)
        btn_row2.addWidget(self.stop_btn)
        left_layout.addLayout(btn_row2)

        left_layout.addWidget(self.as_admin)
        left_layout.addWidget(self.keep_open_spin)
        left_layout.addStretch(1)

        left = QWidget()
        left.setLayout(left_layout)

        # Right panel (terminal & interactive tabs)
        self.tabs = QTabWidget()
        # Tab 1: Script Output
        self.output = TerminalOutput()
        output_tab = QWidget()
        out_layout = QVBoxLayout(output_tab)
        out_layout.addWidget(self.output)

        out_btns = QHBoxLayout()
        self.copy_btn = QPushButton("Copy All")
        self.save_btn = QPushButton("Save Log As…")
        out_btns.addWidget(self.copy_btn)
        out_btns.addWidget(self.save_btn)
        out_btns.addStretch(1)
        out_layout.addLayout(out_btns)

        self.tabs.addTab(output_tab, "Script Output")
        # Tab 2: Interactive PS
        self.interactive = InteractivePowershell()
        self.tabs.addTab(self.interactive, "Interactive PowerShell")

        # Splitter
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(left)
        split.addWidget(self.tabs)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)

        layout = QVBoxLayout(self)
        layout.addWidget(split)

        # Wire up
        self.refresh_list()
        self.search.textChanged.connect(self.refresh_list)
        self.add_btn.clicked.connect(self.add_script)
        self.edit_btn.clicked.connect(self.edit_script)
        self.remove_btn.clicked.connect(self.remove_script)
        self.run_btn.clicked.connect(self.run_selected)
        self.stop_btn.clicked.connect(self.stop_running)
        self.copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(self.output.toPlainText()))
        self.save_btn.clicked.connect(self.save_log_as)
        self.as_admin.stateChanged.connect(self.handle_admin)

    # -------------------- Script list management -------------------------

    def refresh_list(self):
        query = self.search.text().lower().strip()
        self.script_list.clear()
        for s in self.catalog.scripts:
            if query and (query not in s.name.lower() and query not in s.description.lower()):
                continue
            item = QListWidgetItem(f"{s.name}")
            item.setToolTip(f"{s.description}\n{s.path}")
            item.setData(Qt.ItemDataRole.UserRole, s.id)
            self.script_list.addItem(item)

    def selected_script(self) -> Optional[ScriptEntry]:
        items = self.script_list.selectedItems()
        if not items:
            return None
        sid = items[0].data(Qt.ItemDataRole.UserRole)
        for s in self.catalog.scripts:
            if s.id == sid:
                return s
        return None

    def add_script(self):
        dlg = ScriptDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            entry = dlg.get_entry()
            if entry:
                self.catalog.add(entry)
                self.refresh_list()

    def edit_script(self):
        s = self.selected_script()
        if not s:
            QMessageBox.information(self, "No selection", "Select a script to edit.")
            return
        dlg = ScriptDialog(self, s)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_entry = dlg.get_entry(existing_id=s.id)
            if new_entry:
                self.catalog.update(new_entry)
                self.refresh_list()

    def remove_script(self):
        s = self.selected_script()
        if not s:
            QMessageBox.information(self, "No selection", "Select a script to remove.")
            return
        if QMessageBox.question(self, "Confirm", f"Remove '{s.name}' from catalog? This does not delete the file.") == QMessageBox.StandardButton.Yes:
            self.catalog.remove(s.id)
            self.refresh_list()

    # ----------------------- Running scripts -----------------------------

    def handle_admin(self, state: int):
        if state == Qt.CheckState.Checked.value and not is_admin():
            # Ask user to elevate immediately
            if QMessageBox.question(self, "Restart required", "The app must restart elevated to run Admin tasks. Restart now?") == QMessageBox.StandardButton.Yes:
                restart_elevated()
            else:
                self.as_admin.setChecked(False)

    def run_selected(self):
        if self.current_process and self.current_process.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.warning(self, "Busy", "A script is already running. Stop it before running another.")
            return
        s = self.selected_script()
        if not s:
            QMessageBox.information(self, "No selection", "Select a script from the list.")
            return
        path = Path(s.path)
        if not path.exists():
            QMessageBox.critical(self, "Missing file", f"Script not found:\n{path}")
            return

        args_override = self.args_edit.text().strip()
        run_args = args_override if args_override else s.default_args
        arg_list = [a for a in run_args.split(" ") if a]

        exe = find_powershell()
        ps_args = []
        if "powershell" in exe.lower():
            ps_args = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-NoLogo", "-NonInteractive", "-File", str(path)] + arg_list
        else:
            ps_args = ["-NoLogo", "-NonInteractive", "-File", str(path)] + arg_list

        self.output.clear_and_focus()
        self.current_process = QProcess(self)
        self.current_process.setProgram(exe)
        self.current_process.setArguments(ps_args)
        self.current_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.current_process.readyReadStandardOutput.connect(self.on_ready_read)
        self.current_process.readyReadStandardError.connect(self.on_ready_read)
        self.current_process.errorOccurred.connect(self.on_error)
        self.current_process.finished.connect(self.on_finished)

        # Prepare log file
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        safe_name = "".join(c for c in s.name if c.isalnum() or c in ("-","_"))
        self.current_log_path = LOGS_DIR / f"{safe_name}_{timestamp}.log"
        try:
            self.current_log_path.write_text("", encoding="utf-8")
        except Exception:
            pass

        self.append_output(f"$ Running: {exe} {' '.join(ps_args)}\n\n")
        self.run_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.current_process.start()

    def on_ready_read(self):
        if not self.current_process:
            return
        data = bytes(self.current_process.readAllStandardOutput()).decode(errors="ignore")
        if data:
            self.append_output(data)

    def on_error(self, error):
        self.append_output(f"\n[Process error: {error.name}]\n")

    def on_finished(self, code, status):
        keep = self.keep_open_spin.value()
        self.append_output(f"\n$ Exit code: {code} (status: {status.name})\n")
        if keep > 0:
            self.append_output(f"(Keeping window open for {keep}s)\n")
        self.run_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        if keep > 0:
            QTimer.singleShot(keep * 1000, lambda: None)

    def stop_running(self):
        if self.current_process:
            self.current_process.terminate()
            QTimer.singleShot(2000, lambda: self.current_process.kill() if self.current_process and self.current_process.state() != QProcess.ProcessState.NotRunning else None)

    def append_output(self, text: str):
        self.output.append_text(text)
        # Append to log
        try:
            if self.current_log_path:
                with self.current_log_path.open("a", encoding="utf-8") as f:
                    f.write(text)
        except Exception:
            pass

    def save_log_as(self):
        if not self.output.toPlainText().strip():
            QMessageBox.information(self, "No log", "There is no output to save.")
            return
        fn, _ = QFileDialog.getSaveFileName(self, "Save Log", str(LOGS_DIR / "run.log"), "Log Files (*.log);;Text Files (*.txt)")
        if fn:
            try:
                Path(fn).write_text(self.output.toPlainText(), encoding="utf-8")
            except Exception as e:
                QMessageBox.critical(self, "Save failed", str(e))


# ----------------------------- Main Window --------------------------------

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        ensure_dirs()
        self.setWindowTitle(APP_NAME)
        self.resize(1200, 700)

        self.catalog = ScriptCatalog(CATALOG_PATH)
        self.runner = ScriptRunner(self.catalog)
        self.setCentralWidget(self.runner)

        self._create_menu()
        self._apply_fusion_theme(dark=True)

    def _create_menu(self):
        menubar = self.menuBar()

        # File
        file_menu = menubar.addMenu("&File")
        export_logs = QAction("Open Logs Folder", self)
        export_logs.triggered.connect(lambda: os.startfile(LOGS_DIR) if is_windows() else None)
        file_menu.addAction(export_logs)

        file_menu.addSeparator()
        quit_act = QAction("Exit", self)
        quit_act.triggered.connect(self.close)
        file_menu.addAction(quit_act)

        # Admin
        admin_menu = menubar.addMenu("&Admin")
        elevate_act = QAction("Restart as Administrator…", self)
        elevate_act.triggered.connect(restart_elevated)
        admin_menu.addAction(elevate_act)

        # View
        view_menu = menubar.addMenu("&View")
        self.dark_act = QAction("Dark Theme", self, checkable=True, checked=True)
        self.light_act = QAction("Light Theme", self, checkable=True)
        self.dark_act.triggered.connect(lambda: self._apply_fusion_theme(dark=True))
        self.light_act.triggered.connect(lambda: self._apply_fusion_theme(dark=False))
        view_menu.addAction(self.dark_act)
        view_menu.addAction(self.light_act)

        # Help
        help_menu = menubar.addMenu("&Help")
        about_act = QAction("About", self)
        about_act.triggered.connect(self._about)
        help_menu.addAction(about_act)

    def _apply_fusion_theme(self, dark: bool = True):
        QApplication.setStyle("Fusion")
        pal = QApplication.palette()
        if dark:
            pal.setColor(pal.ColorRole.Window, pal.color(pal.ColorGroup.Disabled, pal.ColorRole.Base))
            pal.setColor(pal.ColorRole.Base, pal.color(pal.ColorGroup.Disabled, pal.ColorRole.Window))
            pal.setColor(pal.ColorRole.Text, pal.color(pal.ColorGroup.Active, pal.ColorRole.WindowText))
            # Quick tweak for darkish look
            pal.setColor(pal.ColorRole.WindowText, pal.color(pal.ColorGroup.Active, pal.ColorRole.ButtonText))
        QApplication.setPalette(pal)
        self.dark_act.setChecked(dark)
        self.light_act.setChecked(not dark)

    def _about(self):
        QMessageBox.information(self, "About",
            f"{APP_NAME}\n\n"
            "A Python/PyQt6 application for running PowerShell troubleshooting scripts.\n"
            "Scripts are stored in a JSON catalog under %USERPROFILE%/.it_troubleshooter.\n"
            "Logs are saved under the 'logs' folder in the same location.")


# ----------------------------- Entrypoint ---------------------------------

def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    if not is_windows():
        print("Warning: This app is designed for Windows. Some features may not work on other OSes.")
    main()
