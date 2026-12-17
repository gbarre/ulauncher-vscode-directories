import logging
import os
import pathlib
import subprocess
import time

from ulauncher.api.client.EventListener import EventListener
from ulauncher.api.client.Extension import Extension
from ulauncher.api.shared.action.ExtensionCustomAction import (
    ExtensionCustomAction,
)
from ulauncher.api.shared.action.HideWindowAction import HideWindowAction
from ulauncher.api.shared.action.RenderResultListAction import (
    RenderResultListAction,
)
from ulauncher.api.shared.action.SetUserQueryAction import SetUserQueryAction
from ulauncher.api.shared.event import (
    ItemEnterEvent,
    KeywordQueryEvent,
    PreferencesEvent,
    PreferencesUpdateEvent,
)
from ulauncher.api.shared.item.ExtensionResultItem import ExtensionResultItem

import folders

VERSION = "1.2.0"
# Ulauncher has no scrollbar, and Alt+1..9 gives direct access to 9 results
MAX_RESULTS = 9
PROJECTS_TTL = 10
logger = logging.getLogger(__name__)
LOG_FILE = "/tmp/ulauncher_vscode_debug.log"


def log_to_file(message):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{VERSION}] {message}\n")


class Utils:
    @staticmethod
    def get_path(filename, from_home=False):
        if from_home:
            base_dir = pathlib.Path.home()
        else:
            base_dir = pathlib.Path(__file__).parent.absolute()
        return os.path.join(base_dir, filename)


class Code:
    path_dirs = ("/usr/bin", "/bin", "/snap/bin", "/run/current-system/sw/bin")
    variants = ("Code", "VSCodium")

    def __init__(self):
        self.installed_path = None
        log_to_file("--- INITIALIZATION ---")
        for path_dir in Code.path_dirs:
            path = pathlib.Path(path_dir)
            for variant in Code.variants:
                installed_path = path / variant.lower()
                if installed_path.exists():
                    self.installed_path = installed_path
                    log_to_file(f"Found binary: {self.installed_path}")
                    return

    def is_installed(self):
        return bool(self.installed_path)

    def scan_directories_for_projects(self, scan_dirs_str):
        log_to_file("--- SCANNING CUSTOM DIRECTORIES ---")
        if not scan_dirs_str:
            log_to_file("No directories specified in settings.")
            return []

        discovered_projects = []
        # Split commas and clean whitespaces
        paths_to_scan = [p.strip() for p in scan_dirs_str.split(",")]

        for path_str in paths_to_scan:
            base_path = pathlib.Path(path_str).expanduser()
            if not base_path.exists() or not base_path.is_dir():
                log_to_file(f"Skipping invalid directory: {path_str}")
                continue

            log_to_file(f"Scanning base directory: {base_path}")
            try:
                # Scan level 1 and level 2 subdirectories maximum for speed
                for entry in base_path.iterdir():
                    if entry.is_dir() and not entry.name.startswith("."):
                        if self.is_project_folder(entry):
                            discovered_projects.append(
                                folders.make_folder(
                                    str(entry), str(base_path), True
                                )
                            )
                        else:
                            # Level 2 check
                            try:
                                for sub_entry in entry.iterdir():
                                    if (
                                        sub_entry.is_dir()
                                        and self.is_project_folder(sub_entry)
                                    ):
                                        discovered_projects.append(
                                            folders.make_folder(
                                                str(sub_entry),
                                                str(base_path),
                                                True,
                                            )
                                        )
                            except PermissionError:
                                pass
            except Exception as e:
                log_to_file(f"Error scanning {path_str}: {e}")

        log_to_file(f"Discovered {len(discovered_projects)} project folders.")
        return discovered_projects

    @staticmethod
    def is_project_folder(path):
        return folders.is_project(path)

    def open_vscode(self, path, excluded_env_vars):
        if not self.is_installed():
            return
        current_env = os.environ.copy()
        if excluded_env_vars:
            for env_var in excluded_env_vars.split(","):
                env_to_exclude = env_var.strip()
                if env_to_exclude in current_env:
                    del current_env[env_to_exclude]

        # Use path directory structure directly instead of uri scheme wrapper
        subprocess.run(
            [self.installed_path, path],
            env=current_env,
        )


class CodeExtension(Extension):
    keyword = None
    excluded_env_vars = None
    scan_directories = None
    code = None

    def __init__(self):
        super().__init__()
        self.subscribe(KeywordQueryEvent, KeywordQueryEventListener())
        self.subscribe(ItemEnterEvent, ItemEnterEventListener())
        self.subscribe(PreferencesEvent, PreferencesEventListener())
        self.subscribe(
            PreferencesUpdateEvent, PreferencesUpdateEventListener()
        )
        self.code = Code()
        self.index = folders.FolderIndex()
        self._projects = []
        self._projects_key = None
        self._projects_expiry = 0.0

    def configure_index(self):
        self.index.configure(
            folders.split_setting(self.index_directories),
            folders.split_setting(self.excluded_directories),
        )

    def get_projects(self):
        # This is called on every key stroke: avoid scanning each time
        now = time.monotonic()
        key = self.scan_directories
        if key != self._projects_key or now > self._projects_expiry:
            self._projects = self.code.scan_directories_for_projects(key)
            self._projects_key = key
            self._projects_expiry = now + PROJECTS_TTL
        return self._projects

    def find_folders(self, query):
        query = query.strip()
        if folders.is_path_query(query):
            return folders.browse(query, MAX_RESULTS)

        self.index.refresh_if_stale()
        projects = self.get_projects()
        if not query:
            return projects[:MAX_RESULTS]

        # The index can also contain the projects: keep each path only once
        known = {project.path for project in projects}
        candidates = projects + [
            folder for folder in self.index.folders if folder.path not in known
        ]
        return folders.search(candidates, query, MAX_RESULTS)

    def get_ext_result_items(self, query, keyword):
        items = []
        for folder in self.find_folders(query):
            path = folders.display_path(folder.path)
            icon = "workspace" if folder.is_project else "folder"
            items.append(
                ExtensionResultItem(
                    icon=Utils.get_path(f"images/{icon}.svg"),
                    name=folder.name,
                    description=path,
                    on_enter=ExtensionCustomAction(folder.path),
                    on_alt_enter=SetUserQueryAction(
                        f"{keyword} {path.rstrip('/')}/"
                    ),
                )
            )
        return items


class KeywordQueryEventListener(EventListener):
    def on_event(self, event, extension):
        items = []
        if not extension.code.is_installed():
            items.append(
                ExtensionResultItem(
                    icon=Utils.get_path("images/icon.svg"),
                    name="No VS Code?",
                    description="Can't find VS Code on your system :(",
                    highlightable=False,
                    on_enter=HideWindowAction(),
                )
            )
            return RenderResultListAction(items)

        argument = event.get_argument() or ""
        items.extend(
            extension.get_ext_result_items(argument, event.get_keyword())
        )
        return RenderResultListAction(items)


class ItemEnterEventListener(EventListener):
    def on_event(self, event, extension):
        path = event.get_data()
        extension.code.open_vscode(path, extension.excluded_env_vars)


class PreferencesEventListener(EventListener):
    def on_event(self, event, extension):
        extension.keyword = event.preferences["code_kw"]
        extension.excluded_env_vars = event.preferences["excluded_env_vars"]
        extension.scan_directories = event.preferences.get(
            "scan_directories", ""
        )
        extension.index_directories = event.preferences.get(
            "index_directories", ""
        )
        extension.excluded_directories = event.preferences.get(
            "excluded_directories", ""
        )
        extension.configure_index()


class PreferencesUpdateEventListener(EventListener):
    def on_event(self, event, extension):
        if event.id == "code_kw":
            extension.keyword = event.new_value
        if event.id == "excluded_env_vars":
            extension.excluded_env_vars = event.new_value
        if event.id == "scan_directories":
            extension.scan_directories = event.new_value
        if event.id == "index_directories":
            extension.index_directories = event.new_value
            extension.configure_index()
        if event.id == "excluded_directories":
            extension.excluded_directories = event.new_value
            extension.configure_index()


if __name__ == "__main__":
    CodeExtension().run()
