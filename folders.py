"""Folder discovery and search, independent from the Ulauncher API."""

import fnmatch
import os
import re
import threading
import time
import unicodedata
from collections import deque
from typing import NamedTuple

from fuzzywuzzy import fuzz

PROJECT_MARKERS = (".git", ".vscode")
# Virtual filesystems: never worth indexing when "/" is a search root
SKIPPED_PATHS = ("/proc", "/sys", "/dev", "/run")
INDEX_TTL = 300
MAX_FOLDERS = 200_000
MIN_FUZZY_LENGTH = 3
MIN_TYPO_SCORE = 75


class Folder(NamedTuple):
    path: str
    name: str
    # Normalized name and path (relative to the search root), for matching
    key: str
    path_key: str
    depth: int
    is_project: bool
    in_project: bool


def normalize(text):
    """Return text without accents and case, for comparisons."""
    if not text.isascii():
        decomposed = unicodedata.normalize("NFKD", text)
        text = "".join(c for c in decomposed if not unicodedata.combining(c))
    return text.casefold()


def split_setting(value):
    """Split a comma separated setting, ignoring empty parts."""
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def expand(path):
    """Return an absolute path, with ~ expanded."""
    return os.path.abspath(os.path.expanduser(path))


def display_path(path):
    """Return the path with the home directory shortened to ~."""
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        return "~" + path[len(home) :]
    return path


def is_project(path):
    """A folder is a project if it contains a git or vscode trace."""
    return any(
        os.path.exists(os.path.join(path, marker))
        for marker in PROJECT_MARKERS
    )


def make_folder(path, root, project=False, in_project=False):
    """Build a Folder found under the given search root."""
    name = os.path.basename(path) or path
    relative = os.path.relpath(path, root)
    depth = 0 if relative == "." else relative.count(os.sep) + 1
    key = normalize(name)
    path_key = key if depth == 0 else normalize(relative)
    return Folder(path, name, key, path_key, depth, project, in_project)


def walk(roots, excluded, should_stop=lambda: False):
    """Yield every visible folder under roots, shallowest first.

    Symbolic links are not followed, to avoid loops.
    """
    names = [e for e in excluded if os.sep not in e]
    excluded_re = re.compile(
        "|".join(fnmatch.translate(name) for name in names) or r"(?!)"
    )
    seen = set(SKIPPED_PATHS)
    seen.update(expand(e) for e in excluded if os.sep in e)
    queue = deque((expand(root), expand(root), False) for root in roots)

    while queue and not should_stop():
        path, root, in_project = queue.popleft()
        if path in seen:
            continue
        seen.add(path)

        children = []
        markers = set()
        try:
            path.encode()
            with os.scandir(path) as entries:
                for entry in entries:
                    name = entry.name
                    if name in PROJECT_MARKERS or name == "pyvenv.cfg":
                        markers.add(name)
                    if (
                        not name.startswith(".")
                        and entry.is_dir(follow_symlinks=False)
                        and not excluded_re.match(name)
                    ):
                        children.append(entry.path)
        except (OSError, UnicodeEncodeError):
            # Unreadable folder, or name which cannot be displayed
            continue

        if "pyvenv.cfg" in markers:
            continue
        project = bool(markers)
        yield make_folder(path, root, project, in_project)
        queue.extend(
            (child, root, in_project or project) for child in children
        )


class FolderIndex:
    """In-memory list of folders, rebuilt in a background thread."""

    def __init__(self):
        self.folders = []
        self._roots = []
        self._excluded = []
        self._generation = 0
        self._building = False
        self._built_at = 0.0
        self._lock = threading.Lock()

    def configure(self, roots, excluded):
        """Set what to index, and rebuild if something changed."""
        with self._lock:
            if (roots, excluded) == (self._roots, self._excluded):
                return
            self._roots, self._excluded = roots, excluded
            self._start()

    def refresh_if_stale(self):
        """Rebuild the index in background if it is too old."""
        with self._lock:
            age = time.monotonic() - self._built_at
            if self._roots and not self._building and age > INDEX_TTL:
                self._start()

    def _start(self):
        # Must be called with the lock held
        self._generation += 1
        self._building = True
        threading.Thread(
            target=self._build,
            args=(self._generation, self._roots, self._excluded),
            daemon=True,
        ).start()

    def _build(self, generation, roots, excluded):
        folders = []
        try:
            for folder in walk(
                roots, excluded, lambda: generation != self._generation
            ):
                folders.append(folder)
                if len(folders) >= MAX_FOLDERS:
                    break
        finally:
            with self._lock:
                # A newer build may have replaced this one
                if generation == self._generation:
                    self.folders = folders
                    self._building = False
                    self._built_at = time.monotonic()


def _strict_scorer(token):
    """Return a function giving (score, found in the name) for a folder."""
    word_start = re.compile(r"(?:^|[\W_])" + re.escape(token))

    def score(folder):
        if token not in folder.path_key:
            return None
        if token not in folder.key:
            return (35 if word_start.search(folder.path_key) else 25), False
        if folder.key == token:
            return 100, True
        if folder.key.startswith(token):
            return 80, True
        return (70 if word_start.search(folder.key) else 55), True

    return score


def _loose_scorer(token):
    """Same as _strict_scorer, but letters may be missing: "vscdir"."""
    strict = _strict_scorer(token)
    letters = re.compile(".*?".join(re.escape(char) for char in token))

    def score(folder):
        result = strict(folder)
        if result is not None or len(token) < MIN_FUZZY_LENGTH:
            return result
        match = letters.search(folder.key)
        if not match:
            return None
        return 50 * len(token) / (match.end() - match.start()), True

    return score


def _rank(folders, tokens, make_scorer):
    scorers = [make_scorer(token) for token in tokens]
    length = sum(len(token) for token in tokens)
    ranked = []
    for folder in folders:
        results = []
        for scorer in scorers:
            result = scorer(folder)
            if result is None:
                break
            results.append(result)
        # At least one word must be in the name itself, otherwise every
        # child of a matching folder would match too
        if len(results) < len(scorers) or not any(r[1] for r in results):
            continue
        total = sum(r[0] for r in results) / len(results)
        total += 15 * min(1, length / len(folder.key))
        total += 15 * folder.is_project - 20 * folder.in_project
        total -= 2 * min(folder.depth, 10)
        ranked.append((-total, folder.path, folder))
    return [folder for _, _, folder in sorted(ranked)]


def _rank_typos(folders, query):
    ranked = []
    for folder in folders:
        # This comparison is slow: only check the most likely folders
        if folder.is_project or folder.depth <= 2:
            score = fuzz.ratio(query, folder.key)
            if len(folder.key) >= len(query):
                score = max(score, fuzz.partial_ratio(query, folder.key))
            if score >= MIN_TYPO_SCORE:
                ranked.append((-score, folder.path, folder))
    return [folder for _, _, folder in sorted(ranked)]


def search(folders, query, limit):
    """Return the folders matching the query, best first.

    Every word must match the name or the path of the folder. Approximate
    matching is only used when nothing matches exactly.
    """
    tokens = normalize(query).replace(os.sep, " ").split()
    if not tokens:
        return []
    results = (
        _rank(folders, tokens, _strict_scorer)
        or _rank(folders, tokens, _loose_scorer)
        or _rank_typos(folders, " ".join(tokens))
    )
    return results[:limit]


def is_path_query(query):
    """Tell if the query is a path to browse rather than words to search."""
    return query == "~" or query.startswith(("/", "~/"))


def browse(query, limit):
    """Return the folders completing a typed path, hidden ones included."""
    if query == "~":
        query = "~/"
    parent, _, prefix = query.rpartition("/")
    parent = expand(parent + "/")
    prefix = normalize(prefix)
    try:
        with os.scandir(parent) as entries:
            names = [entry.name for entry in entries if entry.is_dir()]
    except OSError:
        return []

    matches = []
    for name in names:
        key = normalize(name)
        if prefix in key and (
            prefix.startswith(".") or not name.startswith(".")
        ):
            rank = (key != prefix, not key.startswith(prefix), key)
            matches.append((rank, name))
    paths = [os.path.join(parent, name) for _, name in sorted(matches)]
    if not prefix:
        paths.insert(0, parent)
    return [
        make_folder(path, parent, is_project(path)) for path in paths[:limit]
    ]
