using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32;

namespace SimKitPanel
{
    /// <summary>
    /// Resolves localized-string hashes coming from mirrored Mod dialogs, in the game's language:
    /// 1) every .package under Mods (any Mod, any folder, cross-folder translation packs included);
    /// 2) the game's own Data\Client\Strings_XXX.package (EA strings such as OK / Cancel), loaded lazily.
    /// </summary>
    public static class ModStringCatalog
    {
        private static readonly object Lock = new object();
        private static Dictionary<uint, string> _mod;
        private static byte[] _base;
        private static Dictionary<uint, int> _baseIdx;
        private static Task _loadTask;
        private static string _loadedKey;

        public static bool IsLoaded { get { return _mod != null; } }

        public static Task EnsureLoadedAsync(string simKitModDir, List<byte> langPriority)
        {
            string key = simKitModDir + "|" + string.Join(",", langPriority);
            lock (Lock)
            {
                if (_loadTask != null && _loadedKey == key) return _loadTask;
                _loadedKey = key;
                _loadTask = Task.Run(() => LoadAll(simKitModDir, langPriority));
                return _loadTask;
            }
        }

        private static void LoadAll(string simKitModDir, List<byte> langPriority)
        {
            var dict = new Dictionary<uint, string>();
            var rank = new Dictionary<uint, int>();
            try
            {
                string root = ExternalModManager.GetModsRoot(simKitModDir);
                if (!string.IsNullOrEmpty(root) && Directory.Exists(root))
                {
                    var stack = new Stack<Tuple<string, int>>();
                    stack.Push(Tuple.Create(root, 0));
                    while (stack.Count > 0)
                    {
                        var cur = stack.Pop();
                        try
                        {
                            foreach (string f in Directory.GetFiles(cur.Item1, "*.package"))
                                StblReader.ReadPackageStbls(f, langPriority, dict, rank);
                            if (cur.Item2 < 5)
                            {
                                foreach (string sub in Directory.GetDirectories(cur.Item1))
                                {
                                    string n = Path.GetFileName(sub);
                                    if (cur.Item2 == 0 && string.Equals(n, "SimKit", StringComparison.OrdinalIgnoreCase)) continue;
                                    stack.Push(Tuple.Create(sub, cur.Item2 + 1));
                                }
                            }
                        }
                        catch { }
                    }
                }
            }
            catch { }
            _mod = dict;

            try
            {
                string install = FindGameInstallDir();
                if (!string.IsNullOrEmpty(install))
                {
                    foreach (byte lang in langPriority)
                    {
                        string code = StblReader.LangFileCode(lang);
                        if (code == null) continue;
                        string pkg = Path.Combine(install, "Data", "Client", "Strings_" + code + ".package");
                        if (!File.Exists(pkg)) continue;
                        byte[] data = StblReader.ReadRawStbl(pkg, lang);
                        if (data == null) continue;
                        _baseIdx = StblReader.IndexStbl(data);
                        _base = data;
                        break;
                    }
                }
            }
            catch { }
        }

        public static string Lookup(uint hash)
        {
            if (hash == 0) return null;
            string s;
            var m = _mod;
            if (m != null && m.TryGetValue(hash, out s) && !string.IsNullOrEmpty(s)) return s;
            var bi = _baseIdx;
            int lenPos;
            if (bi != null && _base != null && bi.TryGetValue(hash, out lenPos))
            {
                try { return StblReader.ReadIndexed(_base, lenPos); } catch { }
            }
            return null;
        }

        // ------------------------------------------------------------------ formatting

        private static readonly Regex GenderRx = new Regex(@"\{([MF])(\d+)\.([^}]*)\}", RegexOptions.Compiled);
        private static readonly Regex TokenRx = new Regex(@"\{(\d+)\.([A-Za-z]+)[^}]*\}", RegexOptions.Compiled);
        private static readonly Regex LeftoverRx = new Regex(@"\{[^}]*\}", RegexOptions.Compiled);
        private static readonly Regex TagRx = new Regex(@"<[^>]+>", RegexOptions.Compiled);

        /// <summary>Format a serialized LocalizedString {'h': hash, 't': tokens}. Returns "" if nothing readable.</summary>
        public static string Format(object locObj, int depth = 0)
        {
            var d = locObj as Dictionary<string, object>;
            if (d == null || depth > 6) return "";
            uint h = (uint)(JsonHelper.GetLongNullable(d, "h") ?? 0);
            var toks = JsonHelper.EnsureList(d, "t").OfType<Dictionary<string, object>>().ToList();
            string pattern = Lookup(h);
            if (pattern == null)
            {
                var parts = toks.Select(t => TokenText(t, "String", depth)).Where(x => !string.IsNullOrWhiteSpace(x));
                return Clean(string.Join(" ", parts));
            }

            string s = GenderRx.Replace(pattern, mt =>
            {
                int i;
                if (!int.TryParse(mt.Groups[2].Value, out i)) return "";
                bool fem = i < toks.Count && JsonHelper.GetBool(toks[i], "fem");
                bool wantF = mt.Groups[1].Value == "F";
                return wantF == fem ? mt.Groups[3].Value : "";
            });
            s = TokenRx.Replace(s, mt =>
            {
                int i;
                if (!int.TryParse(mt.Groups[1].Value, out i) || i >= toks.Count) return "";
                return TokenText(toks[i], mt.Groups[2].Value, depth);
            });
            return Clean(s);
        }

        private static string Clean(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            s = LeftoverRx.Replace(s, "");
            s = TagRx.Replace(s, "");
            s = s.Replace("\\n", "\n");
            return s.Trim();
        }

        private static string FormatNumber(double n)
        {
            if (Math.Abs(n - Math.Round(n)) < 1e-9) return ((long)Math.Round(n)).ToString(CultureInfo.InvariantCulture);
            return n.ToString("0.##", CultureInfo.InvariantCulture);
        }

        private static string TokenText(Dictionary<string, object> t, string kind, int depth)
        {
            string raw = JsonHelper.GetStr(t, "raw");
            object sub;
            string subText = t.TryGetValue("sub", out sub) ? Format(sub, depth + 1) : "";
            bool hasNum = t.ContainsKey("num");
            double num = JsonHelper.GetDouble(t, "num");
            string fn = JsonHelper.GetStr(t, "fn"), ln = JsonHelper.GetStr(t, "ln");
            string k = (kind ?? "").ToLowerInvariant();

            if (k == "number" && hasNum) return FormatNumber(num);
            if (k == "money" && hasNum) return "§" + ((long)Math.Round(num)).ToString("N0", CultureInfo.InvariantCulture);
            if (k == "simfirstname" && fn.Length > 0) return fn;
            if (k == "simlastname" && ln.Length > 0) return ln;
            if ((k == "simname" || k == "simfullname" || k.StartsWith("sim")) && (fn.Length > 0 || ln.Length > 0))
                return (fn + " " + ln).Trim();

            if (!string.IsNullOrEmpty(raw)) return raw;
            if (!string.IsNullOrEmpty(subText)) return subText;
            if (fn.Length > 0 || ln.Length > 0) return (fn + " " + ln).Trim();
            if (hasNum) return FormatNumber(num);
            return "";
        }

        // ------------------------------------------------------------------ game install lookup

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
        [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern bool QueryFullProcessImageName(IntPtr h, int flags, StringBuilder name, ref int size);
        [DllImport("kernel32.dll")]
        private static extern bool CloseHandle(IntPtr h);

        public static string FindGameInstallDir()
        {
            // 1) The running game (works for Steam / EA app / any custom folder)
            try
            {
                foreach (string pn in new[] { "TS4_x64", "TS4_DX9_x64", "TS4" })
                {
                    foreach (var p in Process.GetProcessesByName(pn))
                    {
                        IntPtr h = OpenProcess(0x1000, false, p.Id);
                        if (h == IntPtr.Zero) continue;
                        try
                        {
                            var sb = new StringBuilder(1024);
                            int sz = sb.Capacity;
                            if (QueryFullProcessImageName(h, 0, sb, ref sz))
                            {
                                // ...\The Sims 4\Game\Bin\TS4_x64.exe
                                string bin = Path.GetDirectoryName(sb.ToString());
                                string root = Path.GetDirectoryName(Path.GetDirectoryName(bin));
                                if (!string.IsNullOrEmpty(root) && Directory.Exists(Path.Combine(root, "Data", "Client")))
                                    return root;
                            }
                        }
                        finally { CloseHandle(h); }
                    }
                }
            }
            catch { }
            // 2) Registry written by the installer
            foreach (var view in new[] { RegistryView.Registry32, RegistryView.Registry64 })
            {
                try
                {
                    using (var hk = RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, view))
                    using (var k = hk.OpenSubKey(@"SOFTWARE\Maxis\The Sims 4"))
                    {
                        string dir = k != null ? k.GetValue("Install Dir") as string : null;
                        if (!string.IsNullOrEmpty(dir) && Directory.Exists(Path.Combine(dir, "Data", "Client")))
                            return dir.TrimEnd('\\');
                    }
                }
                catch { }
            }
            return null;
        }
    }

    /// <summary>IPC with SimKit_Core for mirrored third-party Mod dialogs.</summary>
    public static class ModDialogBridge
    {
        public static string DialogPath(string dir) { return Path.Combine(dir, "SimKit_dialog.json"); }
        public static string MenuStatePath(string dir) { return Path.Combine(dir, "SimKit_menu_state.json"); }

        /// <summary>Write a command once the single command slot is free (the game consumes it within ~0.1-1s).</summary>
        public static Task<bool> SendCommandAsync(string dir, Dictionary<string, object> cmd, int waitMs = 3000)
        {
            return Task.Run(async () =>
            {
                string p = ExternalModManager.CmdPath(dir);
                var sw = Stopwatch.StartNew();
                while (File.Exists(p) && sw.ElapsedMilliseconds < waitMs)
                    await Task.Delay(50);
                if (!cmd.ContainsKey("id")) cmd["id"] = Guid.NewGuid().ToString("N").Substring(0, 12);
                try
                {
                    JsonHelper.SaveAtomic(p, cmd);
                    return true;
                }
                catch
                {
                    return false;
                }
            });
        }

        public static Dictionary<string, object> ReadDialogState(string dir)
        {
            for (int attempt = 0; attempt < 2; attempt++)
            {
                try
                {
                    string p = DialogPath(dir);
                    if (!File.Exists(p)) return null;
                    return JsonHelper.LoadDict(p);
                }
                catch { Thread.Sleep(20); }
            }
            return null;
        }

        public static Dictionary<string, object> ReadMenuState(string dir)
        {
            try
            {
                string p = MenuStatePath(dir);
                if (!File.Exists(p)) return null;
                return JsonHelper.LoadDict(p);
            }
            catch { return null; }
        }
    }
}
