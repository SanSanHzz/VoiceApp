import os
import sys


def resolve_shortcut(lnk_path):
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortCut(lnk_path)
        target = shortcut.Targetpath
        if target and os.path.isfile(target):
            return target
    except Exception:
        pass
    return None


def scan_executables():
    exe_map = {}
    scanned_dirs = set()
    dirs_to_scan = set()

    sm_user = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
    sm_common = os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
    for d in [sm_user, sm_common]:
        if d and os.path.isdir(d):
            dirs_to_scan.add(os.path.normpath(d))

    for pf_key in ["ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"]:
        val = os.environ.get(pf_key, "")
        if val and os.path.isdir(val):
            dirs_to_scan.add(os.path.normpath(val))

    riot_dir = r"C:\Riot Games"
    if os.path.isdir(riot_dir):
        dirs_to_scan.add(os.path.normpath(riot_dir))

    local_appdata = os.environ.get("LOCALAPPDATA", "")
    if local_appdata:
        dirs_to_scan.add(os.path.normpath(os.path.join(local_appdata, "Programs")))
        dirs_to_scan.add(os.path.normpath(os.path.join(local_appdata, "Microsoft", "WindowsApps")))

    appdata = os.environ.get("APPDATA", "")
    if appdata:
        dirs_to_scan.add(os.path.normpath(appdata))

    path_dirs = os.environ.get("PATH", "").split(";")
    for d in path_dirs:
        d = d.strip()
        if d and os.path.isdir(d):
            dirs_to_scan.add(os.path.normpath(d))

    def scan_dir_recursive(directory, depth=0):
        if depth > 2:
            return
        norm_dir = os.path.normpath(directory).lower()
        if norm_dir in scanned_dirs:
            return
        scanned_dirs.add(norm_dir)
        try:
            for entry in os.scandir(directory):
                try:
                    if entry.is_dir(follow_symlinks=False):
                        scan_dir_recursive(entry.path, depth + 1)
                    elif entry.is_file(follow_symlinks=False):
                        ext = os.path.splitext(entry.name)[1].lower()
                        fpath = entry.path
                        if ext == ".exe":
                            name = os.path.splitext(entry.name)[0].lower()
                            if name not in exe_map:
                                exe_map[name] = fpath
                        elif ext == ".lnk":
                            target = resolve_shortcut(fpath)
                            if target and os.path.isfile(target):
                                tname = os.path.splitext(os.path.basename(target))[0].lower()
                                if tname not in exe_map:
                                    exe_map[tname] = target
                except (PermissionError, OSError):
                    continue
        except (PermissionError, OSError):
            pass

    for d in dirs_to_scan:
        scan_dir_recursive(d)

    known_paths = {
        "whatsapp": [
            os.path.join(local_appdata, "WhatsApp", "WhatsApp.exe") if local_appdata else "",
            os.path.join(local_appdata, "Programs", "WhatsApp", "WhatsApp.exe") if local_appdata else "",
            os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Local", "WhatsApp", "WhatsApp.exe"),
        ],
        "telegram": [
            os.path.join(local_appdata, "Telegram Desktop", "Telegram.exe") if local_appdata else "",
            os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Roaming", "Telegram Desktop", "Telegram.exe"),
        ],
        "discord": [
            os.path.join(local_appdata, "Discord", "Update.exe") if local_appdata else "",
        ],
        "slack": [
            os.path.join(local_appdata, "slack", "slack.exe") if local_appdata else "",
        ],
        "spotify": [
            os.path.join(local_appdata, "Spotify", "Spotify.exe") if local_appdata else "",
        ],
        "obsidian": [
            os.path.join(local_appdata, "Obsidian", "Obsidian.exe") if local_appdata else "",
        ],
        "notion": [
            os.path.join(local_appdata, "Notion", "Notion.exe") if local_appdata else "",
            os.path.join(local_appdata, "Programs", "Notion", "Notion.exe") if local_appdata else "",
        ],
        "leagueclient": [
            r"C:\Riot Games\League of Legends\LeagueClient.exe",
        ],
        "valorant": [
            r"C:\Riot Games\VALORANT\live\VALORANT.exe",
        ],
    }
    for name, paths in known_paths.items():
        for p in paths:
            if p and os.path.isfile(p):
                key = name.lower()
                if key not in exe_map:
                    exe_map[key] = p

    print(f"[DEBUG] Escaneados {len(exe_map)} ejecutables", file=sys.stderr)
    return exe_map
