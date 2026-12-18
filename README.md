# DoPie

<img src="application/base/assets/dopie.png" alt="DoPie logo" width="160">

DoPie is a Python-based UI shell for Python developers to write scripts without building a frontend from scratch.

DoPie is a source-run desktop platform for installing and running focused automation modules called Slices. It uses PySide6 on Linux and Windows and deliberately does not produce an EXE, AppImage, installer, or other compiled application package.

The Pie owns the Library, Favorites, Slice Manager, trusted Sources, private credentials, updates, preferences, progress, and presentation. Each Slice owns one operation and its domain behavior.

In **Slice Manager**, Installed and Available have tabs for each enabled Source. All shows the complete list, including installed Slices whose Source has been disabled or removed. Different Sources can publish Slices with the same ID, and their installations, updates, rollback versions, favourites, and recent items remain independent.

## Development

```bash
mise install
mise exec -- python -m pip install -e 'application/base[dev]'
mise run test
./start-dopie.sh
```

## Portable launch

Run `start-dopie.sh` on Linux or `Start DoPie.vbs` on Windows. On first use on each computer, the launcher shows a terminal while it downloads the pinned MsPy runtime, verifies its SHA-256 digest, and installs DoPie's hash-locked packages into that computer's cache: `%LOCALAPPDATA%\DoPie` on Windows and `~/.cache/dopie` on Linux. The terminal closes before DoPie opens, and later launches remain terminal-free.

When you have write access, DoPie keeps all persistent state inside its own folder. That state includes Sources, installed Slice versions, cached catalogues, Slice assets, preferences, updates, and encrypted private credentials. The runtime and the Python packages that DoPie and its Slices need are kept in each computer's cache instead, and are downloaded again on a new computer.

## Transfer a preconfigured copy

Configure the Sources on your copy, open **Slice Manager → Sources**, and select **Export Portable Copy**. Choose Linux, Windows, or both launch scripts. A copy containing private Sources offers an optional transfer password. Leave it blank to include the credentials without password protection; public-only copies do not need one. Installed Slices and the runtime are never included; the receiving computer obtains Slices from the configured Sources and downloads and verifies its own runtime on first launch.

Extract the resulting ZIP and transfer its `DoPie` folder. On that copy's first launch with write access, DoPie imports `provisioning/DoPie.dopie-profile` automatically. Password-protected profiles request the transfer password once; profiles exported without a password import automatically. DoPie creates a new encrypted vault with a fresh key inside that portable folder, records the imported profile, and deletes the one-time provisioning file. An incorrect password imports nothing and leaves the profile available for another attempt.

The Linux taskbar icon temporarily requires `dopie.desktop` in the current user's application directory. DoPie removes a stale entry on startup, recreates it while running, and removes it during normal shutdown. DoPie prepares application updates and profile imports in the DoPie folder.

## Run DoPie from a shared folder

Several people can run the same copy of DoPie from a network share on Windows and Linux. Everyone opens `Start DoPie.vbs` or `start-dopie.sh` from the share. DoPie checks access on each launch.

For a new share, use a download or **Export Portable Copy** from DoPie 1.4.0 or later. Choose **Both** if the team uses Windows and Linux. Give the people who manage DoPie permission to read, create, rename, and delete files throughout the DoPie folder. Give everyone else read and execute access. Start DoPie once with write access to import any preconfigured Sources and access tokens. Enter the transfer password if prompted.

To upgrade an existing share, open **Check for updates** with write access, prepare the update, and restart DoPie with the same access. DoPie 1.4.0 updates `bootstrap/bootstrap.py` during that restart. Read-only users can then open DoPie as usual. The Windows and Linux launch scripts must already support shared folders (1.2.1 or later). In-app updates leave those scripts in place.

### Where DoPie saves your work

With **read-only access**, you can use the shared Sources and install, update, and run your own Slices. DoPie saves your preferences, favourites, recent items, installed Slices, Slice assets, and cached catalogues under `%LOCALAPPDATA%\DoPie\profiles` on Windows or `~/.local/share/dopie/profiles` on Linux. Each login and resolved DoPie folder path has a separate local profile. Use the same path on the same computer to return to it. Changes to the shared Sources and DoPie updates require write access. If someone prepares an update, you keep using the current version until someone with write access restarts DoPie. You get the new version the next time you open DoPie.

With **write access**, your preferences and installed Slices stay in `data/users/<login>` on the share. DoPie ignores the domain and letter case in login names, so people with the same login name share that profile. The first person with write access to start an upgraded single-user copy keeps its preferences and installed Slices. The shared profile and the local profile are separate. Changing access does not transfer your Slices or preferences between them.

Everyone uses the same Sources, access tokens, and DoPie update repository. Anyone who can read the folder can decrypt the access tokens, so restrict access to the team and use read-only, repository-scoped, revocable tokens.

### Runtime and file locking

The first start on each computer, and the first start after an update that changes DoPie's dependencies or of another DoPie folder that needs different ones, downloads the runtime and DoPie's packages into that computer's cache, which takes a few minutes and about 1 GB; only the first of these shows the setup window; a Slice downloads its dependencies the first time it runs on a computer. Old folders under the cache's `environments` and `slice-environments` folders can be deleted. Because the deepest files live in the cache, the path to the DoPie folder can be up to about 140 characters on Windows without long path support.

On Linux, mount the share through the kernel with CIFS or NFS. A file manager `smb://` location does not provide the required file locking. On a share with POSIX permissions, `start-dopie.sh` keeps new files group-writable. Reserve the owning group for people who manage DoPie and grant other users read and execute access separately.

The share must support byte-range file locking. Linux clients using CIFS need kernel 5.5 or later for these locks to reach the server. DoPie coordinates configuration changes, legacy profile adoption, provisioning, and update activation through shared locks. Initial runtime setup leaves pending updates for the next launch with write access, so startup failures can still restore the previous version.

On Windows, DoPie 1.2.0 and 1.2.1 gave the Sources they imported and the updates they prepared permissions that hid them from everyone but the person who imported or prepared them, so other people see no Sources or cannot start DoPie after that update. That person repairs the folder by running `icacls "<DoPie folder>" /reset /T /C` once. An update from those versions to 1.2.2 is still prepared by the earlier version and needs the same repair once it has been applied.

See [the Slice contract](application/base/docs/SLICES.md), and [the Source format](application/base/docs/SOURCES.md).
