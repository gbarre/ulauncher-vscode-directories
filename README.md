# Ulauncher VS Code Project Finder

An Ulauncher extension that quickly finds and opens your projects, or any
other folder of your machine, in VS Code or VSCodium.

This approach is fully independent from VS Code configuration files and
internal databases, which keeps it compatible across IDE updates.

## Features

- **Fully independent**: No longer depends on SQLite databases
  (`state.vscdb`) or VS Code internal JSON files.
- **Smart scan**: Automatically discovers project folders that contain
  `.git` or `.vscode` directories.
- **Any folder**: Every visible folder under your home directory (or any
  other location) is indexed in background, so it can be found too.
- **Smart search**: Type one or more words in any order. They can match the
  name or the path, without caring about case, accents, missing letters or
  small typos. Projects come first.
- **Path browsing**: Type a path starting with `/` or `~/` to complete it
  folder by folder, hidden folders included.
- **Multi-IDE support**: Natively supports `Code` (VS Code) and `VSCodium`.

## Manifest Setup (`manifest.json`)

To let the extension read your target directories, add the
`scan_directories` setting to the `preferences` section of your
`manifest.json` file:

```json
{
  "name": "scan_directories",
  "type": "text",
  "label": "Directories to scan (comma separated)",
  "default_value": "",
  "required": false
}
```

## Usage

1. Open the extension preferences in Ulauncher.
2. Fill in the Directories to scan field with the absolute paths of your
   work folders, separated by commas. Example:
   `/home/username/Projects\, /home/username/Workspace`
3. Start Ulauncher and enter your configured keyword, for example `code`.
4. Type your search and press `Enter` to open the selected folder in VS Code,
   or `Alt+Enter` to browse its subfolders.

| Query                   | Result                                         |
| ----------------------- | ---------------------------------------------- |
| `code`                  | Projects from the directories to scan          |
| `code ulauncher`        | Folders with `ulauncher` in their name         |
| `code git roles`        | Folders matching both words, in name or path   |
| `code vscdir`           | `ulauncher-vscode-directories`                 |
| `code ~/git/`           | Content of `~/git`, and `~/git` itself         |
| `code ~/.conf`          | `~/.config`                                    |

## Folder index

Two settings control which folders can be found by a search:

- **Search any folder under these directories**: `~` by default. Use `/` to
  index the whole machine.
- **Folders to ignore**: names, patterns (`*.bak`) or full paths.

Hidden folders, Python virtual environments and symbolic links are always
ignored. The index is limited to 200,000 folders, kept in memory, and rebuilt
when it is used after 5 minutes. Path browsing does not use the index: it works
everywhere, and shows new folders immediately.

## Detected Project Structure

A folder is considered a valid project if its root contains either:

- A `.git/` version control directory
- A `.vscode/` configuration directory

The script scans the configured folders directly at level 1, as well as
their direct subfolders at level 2.

## Inspired from

This project was heavily inspired by
[teplibither8/ulauncher-vscode-recentxt](https://github.com/plibither8/ulauncher-vscode-recent).

## License

This project is licensed under the GNU General Public License v3.0 or later.
See the [LICENSE](LICENSE) file for more details.
