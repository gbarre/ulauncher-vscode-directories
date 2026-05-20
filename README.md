# Ulauncher VS Code Project Finder

An Ulauncher extension that quickly finds and opens your VS Code or VSCodium
projects from directories defined in your settings.

This approach is fully independent from VS Code configuration files and
internal databases, which keeps it compatible across IDE updates.

## Features

- **Fully independent**: No longer depends on SQLite databases
  (`state.vscdb`) or VS Code internal JSON files.
- **Smart scan**: Automatically discovers project folders that contain
  `.git` or `.vscode` directories.
- **Optimized performance**: Search depth is limited to 2 levels to avoid
  slowdowns.
- **Fuzzy search**: Uses `fuzzywuzzy` scoring to find projects even with
  partial or approximate input.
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
4. Type your project name and press `Enter` to open it directly in VS Code.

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
