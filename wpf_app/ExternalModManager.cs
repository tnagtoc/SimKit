using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;

namespace SimKitPanel
{
    public class ModMenuItem
    {
        public long Guid64;
        public string Label;
        public string Category;      // Resolved breadcrumb in game's current language
        public string RootCategory;  // Top-level in-game menu category
        public string TargetKind;    // "sim", "computer", "mailbox", "auto"
        public bool IsImmediate;
        public bool SettingsLike;
        public string Available;
        public string ClassName;
    }

    public class LocalModInfo
    {
        public string Id;
        public string Name;
        public string FullPath;
        public bool IsDirectory;
        public int PackageCount;
        public int ScriptCount;
        public long TotalSizeBytes;
        public List<ModMenuItem> Menus = new List<ModMenuItem>();

        public int MenuCount { get { return Menus.Count; } }
        public bool CanImportToPanel { get { return Menus.Count > 0; } }
    }

    public class LocalModScanSnapshot
    {
        public long ScannedAtUnix;
        public string ScannedAtText;
        public string GameLocale;
        public List<LocalModInfo> Mods = new List<LocalModInfo>();
    }

    /// <summary>
    /// Universal, manual-only local Mod manager:
    /// - NEVER auto-scans on startup or tab switch; first scan requires The Sims 4 open in Live Mode.
    /// - Triggers SimKit_Core live menu scan via SimKit_cmd.json, resolves every STBL hash directly from
    ///   each mod's own .package files in ANY language, and attributes menus universally by script/STBL ownership.
    /// - Supports safe Recycle Bin deletion and one-click invoking any mod menu back inside The Sims 4.
    /// </summary>
    public static class ExternalModManager
    {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct SHFILEOPSTRUCT
        {
            public IntPtr hwnd;
            public uint wFunc;
            public string pFrom;
            public string pTo;
            public ushort fFlags;
            public bool fAnyOperationsAborted;
            public IntPtr hNameMappings;
            public string lpszProgressTitle;
        }

        [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
        private static extern int SHFileOperation(ref SHFILEOPSTRUCT lpFileOp);

        private const uint FO_DELETE = 3;
        private const ushort FOF_SILENT = 0x0004;
        private const ushort FOF_NOCONFIRMATION = 0x0010;
        private const ushort FOF_ALLOWUNDO = 0x0040;
        private const ushort FOF_NOERRORUI = 0x0400;

        public static string GetModsRoot(string simKitModDir)
        {
            try
            {
                if (!string.IsNullOrEmpty(simKitModDir))
                {
                    string trimmed = simKitModDir.TrimEnd('\\', '/');
                    if (string.Equals(Path.GetFileName(trimmed), "SimKit", StringComparison.OrdinalIgnoreCase))
                    {
                        string parent = Path.GetDirectoryName(trimmed);
                        if (!string.IsNullOrEmpty(parent) && Directory.Exists(parent))
                            return parent;
                    }
                }
            }
            catch { }
            string docs = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
            string def = Path.Combine(docs, "Electronic Arts", "The Sims 4", "Mods");
            return Directory.Exists(def) ? def : simKitModDir;
        }

        public static string CachePath(string simKitModDir)
        {
            return Path.Combine(simKitModDir, "SimKit_local_mods_cache.json");
        }

        public static string CmdPath(string simKitModDir)
        {
            return Path.Combine(simKitModDir, "SimKit_cmd.json");
        }

        public static string RawMenusPath(string simKitModDir)
        {
            return Path.Combine(simKitModDir, "SimKit_mod_menus.json");
        }

        public static string MakeModId(string name)
        {
            return "ext:" + (name ?? "").Trim().ToLowerInvariant();
        }

        /// <summary>Load previously completed manual scan snapshot, or null if the user has never scanned yet.</summary>
        public static LocalModScanSnapshot LoadSavedScan(string simKitModDir)
        {
            string p = CachePath(simKitModDir);
            if (!File.Exists(p)) return null;
            try
            {
                var d = JsonHelper.LoadDict(p);
                var snap = new LocalModScanSnapshot
                {
                    ScannedAtUnix = JsonHelper.GetLongNullable(d, "scanned_at") ?? 0,
                    ScannedAtText = JsonHelper.GetStr(d, "scanned_at_text"),
                    GameLocale = JsonHelper.GetStr(d, "game_locale")
                };
                foreach (var o in JsonHelper.EnsureList(d, "mods"))
                {
                    var md = o as Dictionary<string, object>;
                    if (md == null) continue;
                    string path = JsonHelper.GetStr(md, "path");
                    // Skip mods that no longer exist on disk (unless virtual grouped menu)
                    if (!string.IsNullOrEmpty(path) && !Directory.Exists(path) && !File.Exists(path))
                        continue;
                    var info = new LocalModInfo
                    {
                        Id = JsonHelper.GetStr(md, "id"),
                        Name = JsonHelper.GetStr(md, "name"),
                        FullPath = path,
                        IsDirectory = JsonHelper.GetBool(md, "is_dir"),
                        PackageCount = JsonHelper.GetInt(md, "pkg_count"),
                        ScriptCount = JsonHelper.GetInt(md, "script_count"),
                        TotalSizeBytes = JsonHelper.GetLongNullable(md, "size") ?? 0
                    };
                    foreach (var mo in JsonHelper.EnsureList(md, "menus"))
                    {
                        var mmd = mo as Dictionary<string, object>;
                        if (mmd == null) continue;
                        info.Menus.Add(new ModMenuItem
                        {
                            Guid64 = JsonHelper.GetLongNullable(mmd, "guid64") ?? 0,
                            Label = JsonHelper.GetStr(mmd, "label"),
                            Category = JsonHelper.GetStr(mmd, "category"),
                            RootCategory = JsonHelper.GetStr(mmd, "root_category"),
                            TargetKind = JsonHelper.GetStr(mmd, "target_kind", "auto"),
                            IsImmediate = JsonHelper.GetBool(mmd, "is_immediate"),
                            SettingsLike = JsonHelper.GetBool(mmd, "settings_like"),
                            Available = JsonHelper.GetStr(mmd, "available", "unknown"),
                            ClassName = JsonHelper.GetStr(mmd, "class_name")
                        });
                    }
                    snap.Mods.Add(info);
                }
                return snap;
            }
            catch
            {
                return null;
            }
        }

        public static void SaveScanSnapshot(string simKitModDir, LocalModScanSnapshot snap)
        {
            if (snap == null) return;
            var modsOut = new List<object>();
            foreach (var m in snap.Mods)
            {
                var menusOut = new List<object>();
                foreach (var mi in m.Menus)
                {
                    menusOut.Add(new Dictionary<string, object>
                    {
                        { "guid64", mi.Guid64 },
                        { "label", mi.Label },
                        { "category", mi.Category },
                        { "root_category", mi.RootCategory },
                        { "target_kind", mi.TargetKind },
                        { "is_immediate", mi.IsImmediate },
                        { "settings_like", mi.SettingsLike },
                        { "available", mi.Available ?? "unknown" },
                        { "class_name", mi.ClassName }
                    });
                }
                modsOut.Add(new Dictionary<string, object>
                {
                    { "id", m.Id },
                    { "name", m.Name },
                    { "path", m.FullPath },
                    { "is_dir", m.IsDirectory },
                    { "pkg_count", m.PackageCount },
                    { "script_count", m.ScriptCount },
                    { "size", m.TotalSizeBytes },
                    { "menus", menusOut }
                });
            }
            var data = new Dictionary<string, object>
            {
                { "scanned_at", snap.ScannedAtUnix },
                { "scanned_at_text", snap.ScannedAtText },
                { "game_locale", snap.GameLocale },
                { "mods", modsOut }
            };
            JsonHelper.SaveAtomic(CachePath(simKitModDir), data);
        }

        public static void ClearSavedScan(string simKitModDir)
        {
            try
            {
                string p = CachePath(simKitModDir);
                if (File.Exists(p)) File.Delete(p);
            }
            catch { }
        }

        public static void RemoveModFromSavedScan(string simKitModDir, string modId)
        {
            var snap = LoadSavedScan(simKitModDir);
            if (snap == null) return;
            snap.Mods.RemoveAll(m => string.Equals(m.Id, modId, StringComparison.OrdinalIgnoreCase));
            SaveScanSnapshot(simKitModDir, snap);
        }

        /// <summary>
        /// Execute a user-initiated live scan while The Sims 4 is in Live Mode:
        /// 1) Sends scan_mods command to SimKit_Core via SimKit_cmd.json
        /// 2) Waits for SimKit_Core to write SimKit_mod_menus.json
        /// 3) Scans local Mods\ folders & parses each mod's .package STBLs in the active language
        /// 4) Matches real in-game menus to their owning local mod folders and saves the snapshot.
        /// </summary>
        public static Task<LocalModScanSnapshot> RunLiveManualScanAsync(string simKitModDir, string panelLang)
        {
            return Task.Run(async () =>
            {
                string scanId = Guid.NewGuid().ToString("N").Substring(0, 12);
                JsonHelper.SaveAtomic(CmdPath(simKitModDir), new Dictionary<string, object>
                {
                    { "id", scanId },
                    { "action", "scan_mods" }
                });

                // Poll up to 10 seconds for SimKit_Core to complete live in-game scan
                string rawPath = RawMenusPath(simKitModDir);
                Dictionary<string, object> rawMenus = null;
                for (int i = 0; i < 40; i++)
                {
                    await Task.Delay(250);
                    if (!File.Exists(rawPath)) continue;
                    try
                    {
                        var d = JsonHelper.LoadDict(rawPath);
                        if (string.Equals(JsonHelper.GetStr(d, "scan_id"), scanId, StringComparison.Ordinal))
                        {
                            rawMenus = d;
                            break;
                        }
                    }
                    catch { }
                }

                if (rawMenus == null)
                    throw new TimeoutException("未收到游戏内扫描响应。请确认《模拟人生 4》已进入生活模式，且已重启游戏加载最新版 SimKit_Core。");

                string gameLocale = JsonHelper.GetStr(rawMenus, "game_locale");
                var langPriority = StblReader.BuildLangPriority(gameLocale, panelLang);
                var snap = BuildSnapshotFromLiveMenus(simKitModDir, rawMenus, langPriority);
                SaveScanSnapshot(simKitModDir, snap);
                return snap;
            });
        }

        private class ScannedFolder
        {
            public LocalModInfo Info;
            public HashSet<string> ScriptNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            public HashSet<uint> OwnedHashes = new HashSet<uint>();
        }

        public static LocalModScanSnapshot BuildSnapshotFromLiveMenus(string simKitModDir, Dictionary<string, object> rawMenus, List<byte> langPriority)
        {
            string modsRoot = GetModsRoot(simKitModDir);
            var globalStbl = new Dictionary<uint, string>();
            var globalRank = new Dictionary<uint, int>();
            var folders = new List<ScannedFolder>();
            var byScript = new Dictionary<string, ScannedFolder>(StringComparer.OrdinalIgnoreCase);
            var byHash = new Dictionary<uint, ScannedFolder>();

            if (!string.IsNullOrEmpty(modsRoot) && Directory.Exists(modsRoot))
            {
                // Top-level directories (excluding SimKit)
                foreach (string dir in Directory.GetDirectories(modsRoot))
                {
                    string name = Path.GetFileName(dir);
                    if (string.IsNullOrEmpty(name)) continue;
                    if (string.Equals(name, "SimKit", StringComparison.OrdinalIgnoreCase)) continue;
                    if (name.StartsWith(".") || name.StartsWith("_pending")) continue;

                    var sf = ScanFolderAndStbls(dir, name, langPriority, globalStbl, globalRank);
                    if (sf == null) continue;
                    folders.Add(sf);
                    foreach (string sn in sf.ScriptNames)
                        if (!byScript.ContainsKey(sn)) byScript[sn] = sf;
                    foreach (uint h in sf.OwnedHashes)
                    {
                        ScannedFolder prev;
                        if (!byHash.TryGetValue(h, out prev) || (sf.Info.ScriptCount > 0 && prev.Info.ScriptCount == 0))
                            byHash[h] = sf;
                    }
                }

                // Loose top-level .package / .ts4script files
                foreach (string file in Directory.GetFiles(modsRoot))
                {
                    string fn = Path.GetFileName(file);
                    string ext = Path.GetExtension(file);
                    if (string.IsNullOrEmpty(fn) || string.Equals(fn, "Resource.cfg", StringComparison.OrdinalIgnoreCase))
                        continue;
                    bool isPkg = string.Equals(ext, ".package", StringComparison.OrdinalIgnoreCase);
                    bool isScr = string.Equals(ext, ".ts4script", StringComparison.OrdinalIgnoreCase);
                    if (!isPkg && !isScr) continue;

                    long sz = 0;
                    try { sz = new FileInfo(file).Length; } catch { }
                    var sf = new ScannedFolder
                    {
                        Info = new LocalModInfo
                        {
                            Id = MakeModId(fn),
                            Name = Path.GetFileNameWithoutExtension(fn),
                            FullPath = file,
                            IsDirectory = false,
                            PackageCount = isPkg ? 1 : 0,
                            ScriptCount = isScr ? 1 : 0,
                            TotalSizeBytes = sz
                        }
                    };
                    if (isScr)
                    {
                        sf.ScriptNames.Add(fn);
                        if (!byScript.ContainsKey(fn)) byScript[fn] = sf;
                    }
                    if (isPkg)
                    {
                        StblReader.ReadPackageStbls(file, langPriority, globalStbl, globalRank, sf.OwnedHashes);
                        foreach (uint h in sf.OwnedHashes)
                        {
                            ScannedFolder prev;
                            if (!byHash.TryGetValue(h, out prev) || (sf.Info.ScriptCount > 0 && prev.Info.ScriptCount == 0))
                                byHash[h] = sf;
                        }
                    }
                    folders.Add(sf);
                }
            }

            // Resolve every live interaction using STBL (in the user's/game's exact language!) and assign to its owning mod
            var unattributedGroups = new Dictionary<string, LocalModInfo>(StringComparer.OrdinalIgnoreCase);
            var seenPerMod = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);

            foreach (var o in JsonHelper.EnsureList(rawMenus, "interactions"))
            {
                var d = o as Dictionary<string, object>;
                if (d == null) continue;

                long gid = JsonHelper.GetLongNullable(d, "guid64") ?? 0;
                if (gid <= 0) continue;

                uint nameHash = (uint)(JsonHelper.GetLongNullable(d, "name_hash") ?? 0);
                string nameRaw = JsonHelper.GetStr(d, "name_raw");
                string clsName = JsonHelper.GetStr(d, "class_name");
                string scriptFile = JsonHelper.GetStr(d, "script_file");
                string targetKind = JsonHelper.GetStr(d, "target_kind", "auto");
                bool isImm = JsonHelper.GetBool(d, "is_immediate");
                bool settingsLike = JsonHelper.GetBool(d, "settings_like");
                string available = JsonHelper.GetStr(d, "available", "unknown");

                string resolvedLabel = ResolveHash(nameHash, nameRaw, globalStbl);
                if (string.IsNullOrEmpty(resolvedLabel))
                    continue; // Skip unreadable entries without localized text

                var catNames = new List<string>();
                var catHashes = new List<uint>();
                foreach (var co in JsonHelper.EnsureList(d, "cat_chain"))
                {
                    var cd = co as Dictionary<string, object>;
                    if (cd == null) continue;
                    uint ch = (uint)(JsonHelper.GetLongNullable(cd, "hash") ?? 0);
                    if (ch != 0) catHashes.Add(ch);
                    string craw = JsonHelper.GetStr(cd, "raw");
                    string cLabel = ResolveHash(ch, craw, globalStbl);
                    if (!string.IsNullOrEmpty(cLabel))
                        catNames.Add(CleanMenuText(cLabel));
                }

                string cleanLabel = CleanMenuText(resolvedLabel);
                if (string.IsNullOrEmpty(cleanLabel)) continue;

                string rootCat = catNames.Count > 0 ? catNames[0] : "主菜单";
                string fullCat = catNames.Count > 0 ? string.Join(" › ", catNames) : "主菜单";

                // Attribute to owning local Mod folder (100% dynamic, zero hardcoding!)
                ScannedFolder owner = null;
                if (!string.IsNullOrEmpty(scriptFile))
                    byScript.TryGetValue(scriptFile, out owner);
                if (owner == null && nameHash != 0)
                    byHash.TryGetValue(nameHash, out owner);
                if (owner == null)
                {
                    foreach (uint ch in catHashes)
                    {
                        if (byHash.TryGetValue(ch, out owner)) break;
                    }
                }
                if (owner == null && !string.IsNullOrEmpty(clsName))
                {
                    string normCls = Regex.Replace(clsName.ToLowerInvariant(), @"[^a-z0-9]", "");
                    if (normCls.Length >= 5)
                    {
                        foreach (var kv in byScript)
                        {
                            string stem = Regex.Replace(Path.GetFileNameWithoutExtension(kv.Key).ToLowerInvariant(), @"[^a-z0-9]", "");
                            if (stem.Length >= 5 && normCls.Contains(stem))
                            {
                                owner = kv.Value;
                                break;
                            }
                        }
                    }
                }

                LocalModInfo targetMod;
                if (owner != null)
                {
                    targetMod = owner.Info;
                }
                else
                {
                    string gk = "virtual:" + rootCat.ToLowerInvariant();
                    if (!unattributedGroups.TryGetValue(gk, out targetMod))
                    {
                        targetMod = new LocalModInfo
                        {
                            Id = gk,
                            Name = rootCat,
                            FullPath = "",
                            IsDirectory = false
                        };
                        unattributedGroups[gk] = targetMod;
                    }
                }

                HashSet<string> dedup;
                if (!seenPerMod.TryGetValue(targetMod.Id, out dedup))
                {
                    dedup = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    seenPerMod[targetMod.Id] = dedup;
                }
                string dkey = fullCat + "|" + cleanLabel;
                if (!dedup.Add(dkey)) continue;

                targetMod.Menus.Add(new ModMenuItem
                {
                    Guid64 = gid,
                    Label = cleanLabel,
                    Category = fullCat,
                    RootCategory = rootCat,
                    TargetKind = targetKind,
                    IsImmediate = isImm,
                    SettingsLike = settingsLike,
                    Available = available,
                    ClassName = clsName
                });
            }

            var allMods = folders.Select(f => f.Info).Concat(unattributedGroups.Values).ToList();
            foreach (var m in allMods)
            {
                m.Menus = m.Menus
                    .OrderByDescending(x => x.SettingsLike)
                    .ThenBy(x => x.Category, StringComparer.CurrentCultureIgnoreCase)
                    .ThenBy(x => x.Label, StringComparer.CurrentCultureIgnoreCase)
                    .ToList();
            }

            allMods = allMods
                .OrderByDescending(m => m.CanImportToPanel)
                .ThenByDescending(m => m.MenuCount)
                .ThenByDescending(m => m.ScriptCount > 0)
                .ThenBy(m => m.Name, StringComparer.CurrentCultureIgnoreCase)
                .ToList();

            return new LocalModScanSnapshot
            {
                ScannedAtUnix = DateTimeOffset.UtcNow.ToUnixTimeSeconds(),
                ScannedAtText = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture),
                GameLocale = JsonHelper.GetStr(rawMenus, "game_locale"),
                Mods = allMods
            };
        }

        private static ScannedFolder ScanFolderAndStbls(string dir, string name, List<byte> langPriority,
            Dictionary<uint, string> globalStbl, Dictionary<uint, int> globalRank)
        {
            var sf = new ScannedFolder
            {
                Info = new LocalModInfo
                {
                    Id = MakeModId(name),
                    Name = name,
                    FullPath = dir,
                    IsDirectory = true
                }
            };

            var stack = new Stack<Tuple<string, int>>();
            stack.Push(Tuple.Create(dir, 0));
            while (stack.Count > 0)
            {
                var cur = stack.Pop();
                string d = cur.Item1;
                int depth = cur.Item2;
                try
                {
                    foreach (string f in Directory.GetFiles(d))
                    {
                        string ext = Path.GetExtension(f);
                        try { sf.Info.TotalSizeBytes += new FileInfo(f).Length; } catch { }
                        if (string.Equals(ext, ".package", StringComparison.OrdinalIgnoreCase))
                        {
                            sf.Info.PackageCount++;
                            StblReader.ReadPackageStbls(f, langPriority, globalStbl, globalRank, sf.OwnedHashes);
                        }
                        else if (string.Equals(ext, ".ts4script", StringComparison.OrdinalIgnoreCase))
                        {
                            sf.Info.ScriptCount++;
                            sf.ScriptNames.Add(Path.GetFileName(f));
                        }
                    }
                    if (depth < 4)
                    {
                        foreach (string sub in Directory.GetDirectories(d))
                            stack.Push(Tuple.Create(sub, depth + 1));
                    }
                }
                catch { }
            }

            if (sf.Info.PackageCount == 0 && sf.Info.ScriptCount == 0)
                return null;
            return sf;
        }

        private static string ResolveHash(uint hash, string rawFallback, Dictionary<uint, string> stbl)
        {
            string val;
            if (hash != 0 && stbl.TryGetValue(hash, out val) && !string.IsNullOrEmpty(val))
                return val;
            return rawFallback ?? "";
        }

        private static string CleanMenuText(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            // Strip Sims 4 formatting placeholders like {0.SimFirstName} or HTML tags if present
            string c = Regex.Replace(s, @"<[^>]+>", "");
            c = Regex.Replace(c, @"\{[^}]+\}", "").Trim();
            c = Regex.Replace(c, @"\s+", " ").Trim();
            return c;
        }

        public static void SendInvokeCommand(string simKitModDir, ModMenuItem item)
        {
            if (item == null) return;
            JsonHelper.SaveAtomic(CmdPath(simKitModDir), new Dictionary<string, object>
            {
                { "id", Guid.NewGuid().ToString("N").Substring(0, 12) },
                { "action", "invoke_interaction" },
                { "guid64", item.Guid64 },
                { "target_kind", item.TargetKind ?? "auto" }
            });
            Program.FocusSims4();
        }

        public static void DeleteToRecycleBin(string fullPath)
        {
            if (string.IsNullOrEmpty(fullPath)) return;
            if (!File.Exists(fullPath) && !Directory.Exists(fullPath)) return;
            var op = new SHFILEOPSTRUCT
            {
                wFunc = FO_DELETE,
                pFrom = fullPath + "\0\0",
                fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
            };
            int rc = SHFileOperation(ref op);
            if (rc != 0 || File.Exists(fullPath) || Directory.Exists(fullPath))
                throw new IOException("无法删除该 Mod（请确认《模拟人生 4》已关闭，未被占用）。错误码：" + rc);
        }

        public static string FormatBytes(long bytes)
        {
            if (bytes >= 1024L * 1024L * 1024L)
                return string.Format(CultureInfo.InvariantCulture, "{0:0.00} GB", bytes / (1024.0 * 1024.0 * 1024.0));
            if (bytes >= 1024L * 1024L)
                return string.Format(CultureInfo.InvariantCulture, "{0:0.0} MB", bytes / (1024.0 * 1024.0));
            if (bytes >= 1024L)
                return string.Format(CultureInfo.InvariantCulture, "{0:0.0} KB", bytes / 1024.0);
            return bytes + " B";
        }
    }
}
