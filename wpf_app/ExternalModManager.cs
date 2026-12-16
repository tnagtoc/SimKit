using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;

namespace SimKitPanel
{
    public enum ExternalConfigFormat
    {
        Json,
        Ini
    }

    public class ExternalSettingItem
    {
        public string Section;       // Top-level group / INI section / JSON prefix group
        public string KeyPath;       // Full dotted path for JSON, or Section::Key for INI
        public string DisplayName;   // Readable key name
        public string ValueType;     // "bool", "int", "float", "string", "list"
        public string RawValue;      // String representation
        public bool BoolValue;
        public bool IniNumericBool;  // True when INI stores bool as 1/0 instead of true/false
        public string Description;   // Extracted comment if available
        public int IniLineIndex;     // 0-based line index for in-place INI updates
        public string IniKey;
    }

    public class ExternalConfigFile
    {
        public string FullPath;
        public string RelativePath;
        public string FileName;
        public ExternalConfigFormat Format;
        public List<ExternalSettingItem> Items = new List<ExternalSettingItem>();
        public Dictionary<string, object> JsonRoot;
        public string[] IniLines;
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
        public List<ExternalConfigFile> ConfigFiles = new List<ExternalConfigFile>();

        public int TotalSettingCount
        {
            get { return ConfigFiles.Sum(c => c.Items.Count); }
        }

        public bool CanImportToPanel
        {
            get { return ConfigFiles.Count > 0 && TotalSettingCount > 0; }
        }
    }

    public static class ExternalModManager
    {
        private static readonly HashSet<string> ConfigExts = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            ".cfg", ".json", ".ini", ".settings", ".toml"
        };

        private static readonly HashSet<string> SkipConfigNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "resource.cfg", "package.json", "manifest.json", "module.json", "catalog.json",
            "simkit_hub.json", "simkit_installed.json", "simkit_live.json"
        };

        private static readonly HashSet<string> BoolKeyHints = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "enabled", "enable", "disabled", "disable", "active", "debug", "logging", "log",
            "usedays", "usepreteendays", "allow", "autonomy", "notify", "notifications"
        };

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

        /// <summary>Resolve parent The Sims 4\Mods directory from SimKit's modDir (Mods\SimKit).</summary>
        public static string GetModsRoot(string simKitModDir)
        {
            try
            {
                if (!string.IsNullOrEmpty(simKitModDir))
                {
                    string trimmed = simKitModDir.TrimEnd('\\', '/');
                    string leaf = Path.GetFileName(trimmed);
                    if (string.Equals(leaf, "SimKit", StringComparison.OrdinalIgnoreCase))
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

        public static string MakeModId(string name)
        {
            return "ext:" + (name ?? "").Trim().ToLowerInvariant();
        }

        /// <summary>Scan The Sims 4\Mods for third-party local mods (strictly excluding SimKit & Resource.cfg).</summary>
        public static List<LocalModInfo> ScanLocalMods(string simKitModDir)
        {
            var result = new List<LocalModInfo>();
            string modsRoot = GetModsRoot(simKitModDir);
            if (string.IsNullOrEmpty(modsRoot) || !Directory.Exists(modsRoot))
                return result;

            // 1. Top-level directories (excluding SimKit and hidden/backup dirs)
            try
            {
                foreach (string dir in Directory.GetDirectories(modsRoot))
                {
                    string name = Path.GetFileName(dir);
                    if (string.IsNullOrEmpty(name)) continue;
                    if (string.Equals(name, "SimKit", StringComparison.OrdinalIgnoreCase)) continue;
                    if (name.StartsWith(".") || name.StartsWith("_pending")) continue;

                    var info = InspectDirectoryMod(dir, name);
                    if (info != null) result.Add(info);
                }
            }
            catch { }

            // 2. Loose top-level .package / .ts4script files directly inside Mods\
            try
            {
                foreach (string file in Directory.GetFiles(modsRoot))
                {
                    string name = Path.GetFileName(file);
                    string ext = Path.GetExtension(file);
                    if (string.IsNullOrEmpty(name)) continue;
                    if (string.Equals(name, "Resource.cfg", StringComparison.OrdinalIgnoreCase)) continue;
                    if (!string.Equals(ext, ".package", StringComparison.OrdinalIgnoreCase) &&
                        !string.Equals(ext, ".ts4script", StringComparison.OrdinalIgnoreCase))
                        continue;

                    long sz = 0;
                    try { sz = new FileInfo(file).Length; } catch { }
                    result.Add(new LocalModInfo
                    {
                        Id = MakeModId(name),
                        Name = Path.GetFileNameWithoutExtension(name),
                        FullPath = file,
                        IsDirectory = false,
                        PackageCount = string.Equals(ext, ".package", StringComparison.OrdinalIgnoreCase) ? 1 : 0,
                        ScriptCount = string.Equals(ext, ".ts4script", StringComparison.OrdinalIgnoreCase) ? 1 : 0,
                        TotalSizeBytes = sz
                    });
                }
            }
            catch { }

            // Sort: configurable mods first, then script mods, then alphabetical
            return result
                .OrderByDescending(m => m.CanImportToPanel)
                .ThenByDescending(m => m.ScriptCount > 0)
                .ThenBy(m => m.Name, StringComparer.CurrentCultureIgnoreCase)
                .ToList();
        }

        public static LocalModInfo InspectPath(string fullPath)
        {
            if (string.IsNullOrEmpty(fullPath)) return null;
            if (Directory.Exists(fullPath))
                return InspectDirectoryMod(fullPath, Path.GetFileName(fullPath.TrimEnd('\\', '/')));
            if (File.Exists(fullPath))
            {
                string name = Path.GetFileName(fullPath);
                string ext = Path.GetExtension(fullPath);
                long sz = 0;
                try { sz = new FileInfo(fullPath).Length; } catch { }
                return new LocalModInfo
                {
                    Id = MakeModId(name),
                    Name = Path.GetFileNameWithoutExtension(name),
                    FullPath = fullPath,
                    IsDirectory = false,
                    PackageCount = string.Equals(ext, ".package", StringComparison.OrdinalIgnoreCase) ? 1 : 0,
                    ScriptCount = string.Equals(ext, ".ts4script", StringComparison.OrdinalIgnoreCase) ? 1 : 0,
                    TotalSizeBytes = sz
                };
            }
            return null;
        }

        private static LocalModInfo InspectDirectoryMod(string dir, string name)
        {
            var info = new LocalModInfo
            {
                Id = MakeModId(name),
                Name = name,
                FullPath = dir,
                IsDirectory = true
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
                        string fn = Path.GetFileName(f);
                        string ext = Path.GetExtension(f);
                        try { info.TotalSizeBytes += new FileInfo(f).Length; } catch { }

                        if (string.Equals(ext, ".package", StringComparison.OrdinalIgnoreCase))
                            info.PackageCount++;
                        else if (string.Equals(ext, ".ts4script", StringComparison.OrdinalIgnoreCase))
                            info.ScriptCount++;
                        else if (ConfigExts.Contains(ext) && !SkipConfigNames.Contains(fn) && !fn.EndsWith(".simkit_bak", StringComparison.OrdinalIgnoreCase))
                        {
                            // Limit config file scan size to 4 MB to avoid parsing giant non-config data dumps
                            long fsz = 0;
                            try { fsz = new FileInfo(f).Length; } catch { }
                            if (fsz > 0 && fsz <= 4 * 1024 * 1024)
                            {
                                var parsed = ParseConfigFile(f, dir);
                                if (parsed != null && parsed.Items.Count > 0)
                                    info.ConfigFiles.Add(parsed);
                            }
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

            if (info.PackageCount == 0 && info.ScriptCount == 0 && info.ConfigFiles.Count == 0)
                return null;
            info.ConfigFiles = info.ConfigFiles.OrderBy(c => c.RelativePath, StringComparer.OrdinalIgnoreCase).ToList();
            return info;
        }

        public static ExternalConfigFile ParseConfigFile(string filePath, string modRoot)
        {
            string raw;
            try
            {
                raw = File.ReadAllText(filePath, Encoding.UTF8);
            }
            catch
            {
                return null;
            }
            if (string.IsNullOrWhiteSpace(raw)) return null;

            string trimmed = raw.TrimStart('\uFEFF', ' ', '\t', '\r', '\n');
            string rel = filePath;
            if (!string.IsNullOrEmpty(modRoot) && filePath.StartsWith(modRoot, StringComparison.OrdinalIgnoreCase))
                rel = filePath.Substring(modRoot.Length).TrimStart('\\', '/');

            if (trimmed.StartsWith("{"))
            {
                var cf = TryParseJsonConfig(filePath, rel, trimmed);
                if (cf != null) return cf;
            }
            return TryParseIniConfig(filePath, rel, raw);
        }

        private static ExternalConfigFile TryParseJsonConfig(string filePath, string rel, string jsonText)
        {
            Dictionary<string, object> root;
            try
            {
                root = JsonHelper.ParseDict(jsonText);
            }
            catch
            {
                return null;
            }
            if (root == null || root.Count == 0) return null;

            var cf = new ExternalConfigFile
            {
                FullPath = filePath,
                RelativePath = rel,
                FileName = Path.GetFileName(filePath),
                Format = ExternalConfigFormat.Json,
                JsonRoot = root
            };

            FlattenJson(root, "", "", cf.Items, 0);
            return cf.Items.Count > 0 ? cf : null;
        }

        private static string GuessJsonGroup(string key)
        {
            if (string.IsNullOrEmpty(key)) return "常规设置";
            int us = key.IndexOf('_');
            if (us > 1 && us <= 18)
                return key.Substring(0, us);
            // CamelCase prefix (e.g. AgeSpanCatLong -> AgeSpan)
            var m = Regex.Match(key, @"^([A-Z][a-z]+)");
            if (m.Success && m.Groups[1].Value.Length >= 3)
                return m.Groups[1].Value;
            return "常规设置";
        }

        private static void FlattenJson(Dictionary<string, object> dict, string prefix, string sectionHint, List<ExternalSettingItem> items, int depth)
        {
            if (depth > 3) return;
            foreach (var kv in dict.OrderBy(k => k.Key, StringComparer.OrdinalIgnoreCase))
            {
                string key = kv.Key;
                string path = string.IsNullOrEmpty(prefix) ? key : (prefix + "." + key);
                object val = kv.Value;

                var subDict = val as Dictionary<string, object>;
                if (subDict != null)
                {
                    if (subDict.Count > 0 && depth < 2)
                        FlattenJson(subDict, path, string.IsNullOrEmpty(sectionHint) ? key : sectionHint, items, depth + 1);
                    continue;
                }

                string sec = !string.IsNullOrEmpty(sectionHint) ? sectionHint : GuessJsonGroup(key);
                string disp = string.IsNullOrEmpty(prefix) ? key : (prefix.Replace(".", " › ") + " › " + key);

                if (val is bool)
                {
                    bool bv = (bool)val;
                    items.Add(new ExternalSettingItem
                    {
                        Section = sec, KeyPath = path, DisplayName = disp,
                        ValueType = "bool", BoolValue = bv, RawValue = bv ? "true" : "false"
                    });
                }
                else if (val is int || val is long || val is short || val is byte)
                {
                    string sv = Convert.ToInt64(val, CultureInfo.InvariantCulture).ToString(CultureInfo.InvariantCulture);
                    items.Add(new ExternalSettingItem
                    {
                        Section = sec, KeyPath = path, DisplayName = disp,
                        ValueType = "int", RawValue = sv
                    });
                }
                else if (val is double || val is float || val is decimal)
                {
                    string sv = Convert.ToDouble(val, CultureInfo.InvariantCulture).ToString(CultureInfo.InvariantCulture);
                    items.Add(new ExternalSettingItem
                    {
                        Section = sec, KeyPath = path, DisplayName = disp,
                        ValueType = "float", RawValue = sv
                    });
                }
                else if (val is string)
                {
                    items.Add(new ExternalSettingItem
                    {
                        Section = sec, KeyPath = path, DisplayName = disp,
                        ValueType = "string", RawValue = (string)val
                    });
                }
                else if (val is object[] || val is System.Collections.IList)
                {
                    var lst = new List<string>();
                    bool simple = true;
                    foreach (var el in (System.Collections.IEnumerable)val)
                    {
                        if (el == null || el is string || el is int || el is long || el is double || el is bool)
                            lst.Add(el == null ? "" : Convert.ToString(el, CultureInfo.InvariantCulture));
                        else { simple = false; break; }
                    }
                    if (simple)
                    {
                        items.Add(new ExternalSettingItem
                        {
                            Section = sec, KeyPath = path, DisplayName = disp,
                            ValueType = "list", RawValue = string.Join(", ", lst)
                        });
                    }
                }
            }
        }

        private static ExternalConfigFile TryParseIniConfig(string filePath, string rel, string rawText)
        {
            string[] lines = rawText.Replace("\r\n", "\n").Split('\n');
            var cf = new ExternalConfigFile
            {
                FullPath = filePath,
                RelativePath = rel,
                FileName = Path.GetFileName(filePath),
                Format = ExternalConfigFormat.Ini,
                IniLines = lines
            };

            // Extract optional comment hints (like "# * enabled: ...")
            var commentsByKey = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 0; i < lines.Length; i++)
            {
                string t = lines[i].Trim();
                if (!t.StartsWith("#") && !t.StartsWith(";")) continue;
                var cm = Regex.Match(t, @"^[#;\s\*]+([A-Za-z0-9_\-\.]+)\s*:\s*(.+)$");
                if (cm.Success)
                {
                    string ck = cm.Groups[1].Value.Trim();
                    string desc = cm.Groups[2].Value.Trim();
                    if (!commentsByKey.ContainsKey(ck) && desc.Length > 0)
                        commentsByKey[ck] = desc;
                }
            }

            string curSec = "常规设置";
            for (int i = 0; i < lines.Length; i++)
            {
                string line = lines[i].Trim();
                if (string.IsNullOrEmpty(line) || line.StartsWith("#") || line.StartsWith(";") || line.StartsWith("//"))
                    continue;
                if (line.StartsWith("[") && line.EndsWith("]") && line.Length > 2)
                {
                    curSec = line.Substring(1, line.Length - 2).Trim();
                    continue;
                }
                int eq = line.IndexOf('=');
                if (eq <= 0) continue;
                string key = line.Substring(0, eq).Trim();
                string val = line.Substring(eq + 1).Trim();
                if (string.IsNullOrEmpty(key) || key.Contains(" ")) continue;

                // Strip inline comment if present outside quotes
                if (!val.StartsWith("\"") && !val.StartsWith("'"))
                {
                    int hashIdx = val.IndexOf(" #", StringComparison.Ordinal);
                    if (hashIdx > 0) val = val.Substring(0, hashIdx).Trim();
                }

                string desc;
                commentsByKey.TryGetValue(key, out desc);

                var item = new ExternalSettingItem
                {
                    Section = curSec,
                    KeyPath = curSec + "::" + key,
                    DisplayName = key,
                    RawValue = val,
                    Description = desc ?? "",
                    IniLineIndex = i,
                    IniKey = key
                };

                string lowVal = val.ToLowerInvariant();
                if (lowVal == "true" || lowVal == "false")
                {
                    item.ValueType = "bool";
                    item.BoolValue = lowVal == "true";
                }
                else if ((val == "0" || val == "1") && LooksLikeBoolKey(key, desc))
                {
                    item.ValueType = "bool";
                    item.BoolValue = val == "1";
                    item.IniNumericBool = true;
                }
                else
                {
                    long iv;
                    double dv;
                    if (long.TryParse(val, NumberStyles.Integer, CultureInfo.InvariantCulture, out iv))
                        item.ValueType = "int";
                    else if (double.TryParse(val, NumberStyles.Float, CultureInfo.InvariantCulture, out dv))
                        item.ValueType = "float";
                    else
                        item.ValueType = "string";
                }
                cf.Items.Add(item);
            }

            return cf.Items.Count > 0 ? cf : null;
        }

        private static bool LooksLikeBoolKey(string key, string desc)
        {
            string k = (key ?? "").ToLowerInvariant();
            if (BoolKeyHints.Contains(k)) return true;
            if (k.StartsWith("is_") || k.StartsWith("use") || k.StartsWith("enable") || k.StartsWith("disable") ||
                k.StartsWith("allow") || k.StartsWith("show") || k.StartsWith("auto") || k.EndsWith("_enabled"))
                return true;
            string d = (desc ?? "").ToLowerInvariant();
            if (d.Contains("0 to disable") || d.Contains("1 to enable") || d.Contains("true") || d.Contains("false"))
                return true;
            return false;
        }

        public static void EnsureBackup(string filePath)
        {
            try
            {
                string bak = filePath + ".simkit_bak";
                if (!File.Exists(bak) && File.Exists(filePath))
                    File.Copy(filePath, bak, false);
            }
            catch { }
        }

        public static bool HasBackup(string filePath)
        {
            return !string.IsNullOrEmpty(filePath) && File.Exists(filePath + ".simkit_bak");
        }

        public static bool RestoreBackup(string filePath)
        {
            string bak = filePath + ".simkit_bak";
            if (!File.Exists(bak)) return false;
            File.Copy(bak, filePath, true);
            return true;
        }

        public static void ApplyAndSave(ExternalConfigFile cf, ExternalSettingItem item, string newRawValue, bool? newBool = null)
        {
            EnsureBackup(cf.FullPath);

            if (cf.Format == ExternalConfigFormat.Json)
            {
                object parsedVal = newRawValue;
                if (item.ValueType == "bool")
                {
                    bool bv = newBool ?? string.Equals(newRawValue, "true", StringComparison.OrdinalIgnoreCase);
                    item.BoolValue = bv;
                    item.RawValue = bv ? "true" : "false";
                    parsedVal = bv;
                }
                else if (item.ValueType == "int")
                {
                    long iv;
                    if (!long.TryParse((newRawValue ?? "").Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out iv))
                        throw new ArgumentException("请输入有效的整数");
                    item.RawValue = iv.ToString(CultureInfo.InvariantCulture);
                    parsedVal = iv;
                }
                else if (item.ValueType == "float")
                {
                    double dv;
                    if (!double.TryParse((newRawValue ?? "").Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out dv))
                        throw new ArgumentException("请输入有效的数字");
                    item.RawValue = dv.ToString(CultureInfo.InvariantCulture);
                    parsedVal = dv;
                }
                else if (item.ValueType == "list")
                {
                    var parts = (newRawValue ?? "").Split(new[] { ',', '，' }, StringSplitOptions.RemoveEmptyEntries)
                        .Select(s => s.Trim()).Where(s => s.Length > 0).ToList();
                    var typed = new List<object>();
                    foreach (string p in parts)
                    {
                        long lv;
                        if (long.TryParse(p, NumberStyles.Integer, CultureInfo.InvariantCulture, out lv)) typed.Add(lv);
                        else typed.Add(p);
                    }
                    item.RawValue = string.Join(", ", parts);
                    parsedVal = typed;
                }
                else
                {
                    item.RawValue = newRawValue ?? "";
                    parsedVal = item.RawValue;
                }

                SetJsonPath(cf.JsonRoot, item.KeyPath, parsedVal);
                JsonHelper.SaveAtomic(cf.FullPath, cf.JsonRoot);
            }
            else
            {
                string writeVal;
                if (item.ValueType == "bool")
                {
                    bool bv = newBool ?? string.Equals(newRawValue, "true", StringComparison.OrdinalIgnoreCase);
                    item.BoolValue = bv;
                    writeVal = item.IniNumericBool ? (bv ? "1" : "0") : (bv ? "true" : "false");
                    item.RawValue = writeVal;
                }
                else if (item.ValueType == "int")
                {
                    long iv;
                    if (!long.TryParse((newRawValue ?? "").Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out iv))
                        throw new ArgumentException("请输入有效的整数");
                    writeVal = iv.ToString(CultureInfo.InvariantCulture);
                    item.RawValue = writeVal;
                }
                else if (item.ValueType == "float")
                {
                    double dv;
                    if (!double.TryParse((newRawValue ?? "").Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out dv))
                        throw new ArgumentException("请输入有效的数字");
                    writeVal = dv.ToString(CultureInfo.InvariantCulture);
                    item.RawValue = writeVal;
                }
                else
                {
                    writeVal = newRawValue ?? "";
                    item.RawValue = writeVal;
                }

                if (cf.IniLines != null && item.IniLineIndex >= 0 && item.IniLineIndex < cf.IniLines.Length)
                {
                    string orig = cf.IniLines[item.IniLineIndex];
                    int eq = orig.IndexOf('=');
                    if (eq > 0)
                    {
                        // Preserve spacing around '=' and any inline trailing comment
                        string lhs = orig.Substring(0, eq + 1);
                        string rhs = orig.Substring(eq + 1);
                        string leadSpace = rhs.Length > 0 && rhs[0] == ' ' ? " " : "";
                        string trailingComment = "";
                        int hashIdx = rhs.IndexOf(" #", StringComparison.Ordinal);
                        if (hashIdx > 0) trailingComment = rhs.Substring(hashIdx);
                        cf.IniLines[item.IniLineIndex] = lhs + leadSpace + writeVal + trailingComment;
                    }
                    else
                    {
                        cf.IniLines[item.IniLineIndex] = item.IniKey + "=" + writeVal;
                    }
                    string tmp = cf.FullPath + ".tmp";
                    File.WriteAllText(tmp, string.Join(Environment.NewLine, cf.IniLines), new UTF8Encoding(false));
                    if (File.Exists(cf.FullPath)) File.Replace(tmp, cf.FullPath, null);
                    else File.Move(tmp, cf.FullPath);
                }
            }
        }

        private static void SetJsonPath(Dictionary<string, object> root, string keyPath, object val)
        {
            string[] segs = keyPath.Split('.');
            Dictionary<string, object> cur = root;
            for (int i = 0; i < segs.Length - 1; i++)
            {
                object next;
                if (!cur.TryGetValue(segs[i], out next) || !(next is Dictionary<string, object>))
                {
                    var nd = new Dictionary<string, object>();
                    cur[segs[i]] = nd;
                    cur = nd;
                }
                else
                {
                    cur = (Dictionary<string, object>)next;
                }
            }
            cur[segs[segs.Length - 1]] = val;
        }

        /// <summary>Safely delete a local mod by moving it to the Windows Recycle Bin.</summary>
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
