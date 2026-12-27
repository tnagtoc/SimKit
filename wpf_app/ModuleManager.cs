using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;

namespace SimKitPanel
{
    public class ModuleManager
    {
        public string ModDir { get; private set; }
        public string HubPath { get; private set; }
        public string InstalledPath { get; private set; }
        public string PendingDir { get; private set; }
        public string PendingJsonPath { get; private set; }

        public Dictionary<string, object> Hub { get; private set; }
        public Dictionary<string, object> Installed { get; private set; }
        public Dictionary<string, object> RemoteCatalog { get; private set; }
        public string LastCatalogError { get; private set; }
        public string LastCatalogSource { get; private set; }
        // module id -> total downloads of module_<id>.zip across all GitHub Releases (null until fetched)
        public Dictionary<string, long> ModuleDownloadCounts { get; private set; }

        public ModuleManager(string modDir)
        {
            ModDir = modDir;
            HubPath = Path.Combine(modDir, "SimKit_hub.json");
            InstalledPath = Path.Combine(modDir, "SimKit_installed.json");
            PendingDir = Path.Combine(modDir, "_pending_updates");
            PendingJsonPath = Path.Combine(PendingDir, "pending.json");
            IconStore.ModuleIconDir = Path.Combine(modDir, "SimKit_icons");

            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12 | SecurityProtocolType.Tls11 | SecurityProtocolType.Tls;

            CleanupOldSelfExe();
            LoadHub();
            LoadInstalled();
            ApplyPendingUpdatesIfSafe();
            if (HasPendingUpdates() && IsSims4Running())
                EnsureExitApplyWatcher();
        }

        public static void LaunchExitApplyWatcher(string modDir)
        {
            try
            {
                string exe = Path.Combine(modDir, "SimKit_Panel.exe");
                if (!File.Exists(exe))
                    exe = Process.GetCurrentProcess().MainModule.FileName;
                if (!File.Exists(exe)) return;
                Process.Start(new ProcessStartInfo
                {
                    FileName = exe,
                    Arguments = string.Format("--wait-apply \"{0}\"", modDir.TrimEnd('\\')),
                    WorkingDirectory = modDir,
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    WindowStyle = ProcessWindowStyle.Hidden
                });
            }
            catch { }
        }

        public void EnsureExitApplyWatcher()
        {
            LaunchExitApplyWatcher(ModDir);
        }

        public static bool IsSims4Running()
        {
            foreach (string name in new[] { "TS4_x64", "TS4_DX9_x64", "TS4" })
            {
                try
                {
                    if (Process.GetProcessesByName(name).Length > 0) return true;
                }
                catch { }
            }
            return false;
        }

        public void CleanupOldSelfExe()
        {
            try
            {
                string selfExe = Process.GetCurrentProcess().MainModule.FileName;
                foreach (string oldExe in Directory.GetFiles(Path.GetDirectoryName(selfExe), Path.GetFileName(selfExe) + ".old*"))
                {
                    // The background watcher may still be running from one of them
                    try { File.Delete(oldExe); } catch { }
                }
            }
            catch { }
        }

        public void LoadHub()
        {
            if (File.Exists(HubPath))
            {
                try { Hub = JsonHelper.LoadDict(HubPath); }
                catch { Hub = new Dictionary<string, object>(); }
            }
            else
            {
                Hub = new Dictionary<string, object>();
            }

            if (!Hub.ContainsKey("menu_hotkey")) Hub["menu_hotkey"] = "ctrl+shift+m";
            if (!Hub.ContainsKey("language")) Hub["language"] = "zh_cn";
            if (!Hub.ContainsKey("auto_update")) Hub["auto_update"] = true;
            JsonHelper.EnsureList(Hub, "disabled_modules");
            var urls = JsonHelper.EnsureList(Hub, "catalog_urls");
            if (urls.Count == 0)
            {
                foreach (var u in AppMeta.DefaultCatalogUrls) urls.Add(u);
            }
            if (!Hub.ContainsKey("download_proxy")) Hub["download_proxy"] = "";
        }

        public void SaveHub()
        {
            JsonHelper.SaveAtomic(HubPath, Hub);
        }

        public List<string> GetCatalogUrls()
        {
            return JsonHelper.EnsureList(Hub, "catalog_urls").Select(x => x.ToString()).Where(s => !string.IsNullOrWhiteSpace(s)).ToList();
        }

        public string GetDownloadProxy()
        {
            return JsonHelper.GetStr(Hub, "download_proxy", "").Trim();
        }

        public bool IsModuleEnabled(string modId)
        {
            var dis = JsonHelper.EnsureList(Hub, "disabled_modules").Select(x => x.ToString()).ToList();
            return !dis.Contains(modId);
        }

        public void SetModuleEnabled(string modId, bool enabled)
        {
            var dis = JsonHelper.EnsureList(Hub, "disabled_modules");
            dis.RemoveAll(x => string.Equals(x != null ? x.ToString() : "", modId, StringComparison.OrdinalIgnoreCase));
            if (!enabled) dis.Add(modId);
            SaveHub();
        }

        public void LoadInstalled()
        {
            if (File.Exists(InstalledPath))
            {
                try { Installed = JsonHelper.LoadDict(InstalledPath); }
                catch { Installed = new Dictionary<string, object>(); }
            }
            else
            {
                Installed = new Dictionary<string, object>();
            }
            if (!Installed.ContainsKey("core_version")) Installed["core_version"] = "1.0.0";
            Installed["panel_version"] = AppMeta.PanelVersion;
            var mods = JsonHelper.EnsureDict(Installed, "modules");

            // Auto-detect Schedules script if present on disk but not yet recorded
            string schedScript = Path.Combine(ModDir, "SimKit_Schedules.ts4script");
            if (File.Exists(schedScript) && !mods.ContainsKey("schedules"))
            {
                mods["schedules"] = new Dictionary<string, object>
                {
                    { "id", "schedules" },
                    { "name", "模拟人日程表" },
                    { "version", "1.0.0" },
                    { "icon", "menu.png" },
                    { "ui_type", "builtin_schedules" },
                    { "config_file", "SimKit_Schedules_config.json" },
                    { "description", "按 24 小时日程自动安排睡觉、吃饭、洗澡、工作与作业，支持强制执行与禁吃优格等速食。" },
                    { "files", new List<object> { "SimKit_Schedules.ts4script" } }
                };
            }

            // Auto-discover any manually dropped SimKit_*_module.json descriptors
            try
            {
                if (Directory.Exists(ModDir))
                {
                    foreach (string mf in Directory.GetFiles(ModDir, "SimKit_*_module.json"))
                    {
                        var md = JsonHelper.LoadDict(mf);
                        string id = JsonHelper.GetStr(md, "id");
                        if (!string.IsNullOrEmpty(id))
                            mods[id] = md;
                    }
                }
            }
            catch { }
            LoadActivities();
        }

        private void LoadActivities()
        {
            var mods = JsonHelper.EnsureDict(Installed, "modules");
            AppMeta.LoadActivities(mods.ContainsKey("schedules") ? mods["schedules"] as Dictionary<string, object> : null);
        }

        public void SaveInstalled()
        {
            LoadActivities();
            Installed["panel_version"] = AppMeta.PanelVersion;
            JsonHelper.SaveAtomic(InstalledPath, Installed);
        }

        public List<Dictionary<string, object>> GetInstalledModules()
        {
            var mods = JsonHelper.EnsureDict(Installed, "modules");
            var res = new List<Dictionary<string, object>>();
            foreach (var kv in mods)
            {
                var d = kv.Value as Dictionary<string, object>;
                if (d == null) continue;
                if (!d.ContainsKey("id")) d["id"] = kv.Key;
                res.Add(d);
            }
            return res.OrderBy(m => JsonHelper.GetStr(m, "id") == "schedules" ? "0" : JsonHelper.GetStr(m, "id")).ToList();
        }

        public bool HasPendingUpdates()
        {
            if (File.Exists(PendingJsonPath)) return true;
            if (Directory.Exists(PendingDir))
            {
                try
                {
                    return Directory.GetFiles(PendingDir, "*.ts4script").Length > 0 ||
                           Directory.GetFiles(PendingDir, "*.package").Length > 0;
                }
                catch { }
            }
            return false;
        }

        public string ApplyPendingUpdatesIfSafe()
        {
            if (!HasPendingUpdates() || IsSims4Running())
                return null;
            // The panel and the background watcher both wait for the game to close: one of them does it.
            using (var gate = new System.Threading.Mutex(false, "SimKit_ApplyUpdates_Mutex"))
            {
                bool mine;
                try { mine = gate.WaitOne(0); }
                catch (System.Threading.AbandonedMutexException) { mine = true; }
                if (!mine) return null;
                try { return HasPendingUpdates() ? ApplyPendingUpdates() : null; }
                finally { gate.ReleaseMutex(); }
            }
        }

        /// <summary>The files a module has planned to remove once the game closes: its entries in pending.json with a title.</summary>
        public static List<Dictionary<string, object>> PlannedByModule(string modDir, string owner)
        {
            string path = Path.Combine(modDir, "_pending_updates", "pending.json");
            if (!File.Exists(path)) return new List<Dictionary<string, object>>();
            return JsonHelper.EnsureList(JsonHelper.LoadDict(path), "actions").OfType<Dictionary<string, object>>()
                .Where(a => JsonHelper.GetStr(a, "owner") == owner && !string.IsNullOrEmpty(JsonHelper.GetStr(a, "title"))).ToList();
        }

        /// <summary>Takes one planned item of a module off the list, so nothing happens to it when the game closes.</summary>
        public static void CancelPlanned(string modDir, string owner, string item)
        {
            string dir = Path.Combine(modDir, "_pending_updates");
            string path = Path.Combine(dir, "pending.json");
            using (var gate = new System.Threading.Mutex(false, "SimKit_ApplyUpdates_Mutex"))
            {
                try { gate.WaitOne(); }
                catch (System.Threading.AbandonedMutexException) { }
                try
                {
                    if (!File.Exists(path)) return;
                    var pend = JsonHelper.LoadDict(path);
                    var actions = JsonHelper.EnsureList(pend, "actions");
                    foreach (var a in actions.OfType<Dictionary<string, object>>()
                        .Where(x => JsonHelper.GetStr(x, "owner") == owner && JsonHelper.GetStr(x, "item") == item).ToList())
                        actions.Remove(a);
                    if (actions.Count > 0) { JsonHelper.SaveAtomic(path, pend); return; }
                    File.Delete(path);
                    if (Directory.GetFileSystemEntries(dir).Length == 0) Directory.Delete(dir);
                }
                finally { gate.ReleaseMutex(); }
            }
        }

        /// <summary>Versions already downloaded and waiting for the game to close: module id (or "core") -> version.</summary>
        private Dictionary<string, string> StagedVersions()
        {
            var res = new Dictionary<string, string>();
            try
            {
                if (!File.Exists(PendingJsonPath)) return res;
                foreach (var act in JsonHelper.EnsureList(JsonHelper.LoadDict(PendingJsonPath), "actions").OfType<Dictionary<string, object>>())
                {
                    string kind = JsonHelper.GetStr(act, "kind");
                    var meta = act.ContainsKey("meta") ? act["meta"] as Dictionary<string, object> : null;
                    if (kind == "register_module" && meta != null) res[JsonHelper.GetStr(meta, "id")] = JsonHelper.GetStr(meta, "version");
                    else if (kind == "unregister_module") res.Remove(JsonHelper.GetStr(act, "id"));
                    else if (kind == "set_core_version") res["core"] = JsonHelper.GetStr(act, "version");
                }
            }
            catch { }
            return res;
        }

        private static bool AlreadyStaged(Dictionary<string, string> staged, string key, string remoteVersion)
        {
            return staged.ContainsKey(key) && !VersionHelper.IsNewer(remoteVersion, staged[key]);
        }

        private string ApplyPendingUpdates()
        {
            try
            {
                int applied = 0;
                var handledFiles = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                if (File.Exists(PendingJsonPath))
                {
                    var pend = JsonHelper.LoadDict(PendingJsonPath);
                    var actions = JsonHelper.EnsureList(pend, "actions");
                    foreach (var obj in actions)
                    {
                        var act = obj as Dictionary<string, object>;
                        if (act == null) continue;
                        string kind = JsonHelper.GetStr(act, "kind");
                        if (kind == "copy")
                        {
                            string stagedName = JsonHelper.GetStr(act, "staged");
                            string staged = Path.Combine(PendingDir, stagedName);
                            string target = Path.Combine(ModDir, JsonHelper.GetStr(act, "target"));
                            if (File.Exists(staged))
                            {
                                File.Copy(staged, target, true);
                                handledFiles.Add(stagedName);
                                applied++;
                            }
                        }
                        else if (kind == "delete")
                        {
                            string target = Path.Combine(ModDir, JsonHelper.GetStr(act, "target"));
                            if (File.Exists(target)) File.Delete(target);
                            applied++;
                        }
                        else if (kind == "register_module")
                        {
                            var meta = act.ContainsKey("meta") ? act["meta"] as Dictionary<string, object> : null;
                            if (meta != null)
                            {
                                string id = JsonHelper.GetStr(meta, "id");
                                if (!string.IsNullOrEmpty(id))
                                    JsonHelper.EnsureDict(Installed, "modules")[id] = meta;
                            }
                        }
                        else if (kind == "unregister_module")
                        {
                            string id = JsonHelper.GetStr(act, "id");
                            JsonHelper.EnsureDict(Installed, "modules").Remove(id);
                        }
                        else if (kind == "set_core_version")
                        {
                            Installed["core_version"] = JsonHelper.GetStr(act, "version", "1.0.0");
                        }
                    }
                    SaveInstalled();
                }

                // Also apply any direct staged .ts4script / .package files placed in _pending_updates
                if (Directory.Exists(PendingDir))
                {
                    foreach (string f in Directory.GetFiles(PendingDir))
                    {
                        string fn = Path.GetFileName(f);
                        if (handledFiles.Contains(fn)) continue;
                        if (fn.EndsWith(".ts4script", StringComparison.OrdinalIgnoreCase) ||
                            fn.EndsWith(".package", StringComparison.OrdinalIgnoreCase))
                        {
                            File.Copy(f, Path.Combine(ModDir, fn), true);
                            applied++;
                        }
                    }
                }

                try { Directory.Delete(PendingDir, true); } catch { }
                return applied > 0 ? string.Format("已自动应用 {0} 项待生效更新！", applied) : null;
            }
            catch (Exception ex)
            {
                return "应用暂存更新失败: " + ex.Message;
            }
        }

        private void StageAction(Dictionary<string, object> action)
        {
            Directory.CreateDirectory(PendingDir);
            Dictionary<string, object> pend = File.Exists(PendingJsonPath)
                ? JsonHelper.LoadDict(PendingJsonPath)
                : new Dictionary<string, object>();
            JsonHelper.EnsureList(pend, "actions").Add(action);
            JsonHelper.SaveAtomic(PendingJsonPath, pend);
            if (IsSims4Running())
                EnsureExitApplyWatcher();
        }

        private string ApplyProxy(string url)
        {
            string proxy = GetDownloadProxy();
            if (string.IsNullOrEmpty(proxy)) return url;
            if (url.StartsWith("https://github.com/", StringComparison.OrdinalIgnoreCase) ||
                url.StartsWith("https://raw.githubusercontent.com/", StringComparison.OrdinalIgnoreCase))
            {
                if (!proxy.EndsWith("/")) proxy += "/";
                return proxy + url;
            }
            return url;
        }

        private static string ComputeSha256(byte[] data)
        {
            using (var sha = SHA256.Create())
            {
                byte[] hash = sha.ComputeHash(data);
                var sb = new StringBuilder(hash.Length * 2);
                foreach (byte b in hash) sb.AppendFormat("{0:x2}", b);
                return sb.ToString();
            }
        }

        // Set once GitHub could not be reached but jsDelivr could, so the other files do not wait for GitHub again
        private static volatile bool _mirrorFirst;

        /// <summary>The same release file on jsDelivr (put there by mirror_files.py), or null for any other address
        /// and for the panel: jsDelivr does not serve .exe files.</summary>
        private static string MirrorUrl(string url)
        {
            string releases = AppMeta.RepoUrl + "/releases/download/";
            if (!url.StartsWith(releases, StringComparison.OrdinalIgnoreCase) || url.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)) return null;
            return AppMeta.RepoUrl.Replace("https://github.com/", "https://cdn.jsdelivr.net/gh/") + "@files-" + url.Substring(releases.Length);
        }

        private byte[] DownloadBytes(string url)
        {
            string mirror = MirrorUrl(url);
            if (mirror == null) return DownloadFrom(url);
            string first = _mirrorFirst ? mirror : url, second = _mirrorFirst ? url : mirror;
            try { return DownloadFrom(first); }
            catch (WebException ex)
            {
                byte[] data;
                try { data = DownloadFrom(second); }
                catch (WebException) { throw ex; }
                _mirrorFirst = second == mirror;
                return data;
            }
        }

        private byte[] DownloadFrom(string url)
        {
            using (var wc = new WebClient())
            {
                wc.Headers.Add("User-Agent", "SimKit-Panel/" + AppMeta.PanelVersion);
                return wc.DownloadData(ApplyProxy(url));
            }
        }

        /// <summary>Saves a module's own icon into Mods/SimKit_icons (never over an icon the panel itself has).</summary>
        private void SaveModuleIcon(string iconName, byte[] bytes)
        {
            if (string.IsNullOrEmpty(iconName) || bytes == null || bytes.Length == 0) return;
            if (iconName.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0) return;
            try
            {
                Directory.CreateDirectory(IconStore.ModuleIconDir);
                string fp = Path.Combine(IconStore.ModuleIconDir, iconName);
                string tmp = fp + ".tmp";
                File.WriteAllBytes(tmp, bytes);
                if (File.Exists(fp)) File.Delete(fp);
                File.Move(tmp, fp);
                IconStore.Forget(iconName);
            }
            catch { }
        }

        /// <summary>Downloads icons of catalog modules that are missing or changed (checked by SHA-256).</summary>
        private void DownloadModuleIcons(Dictionary<string, object> cat)
        {
            var all = new List<Dictionary<string, object>>();
            foreach (var m in JsonHelper.EnsureList(cat, "modules").OfType<Dictionary<string, object>>())
            {
                all.Add(m);
                if (m.ContainsKey("extra_icons"))
                    all.AddRange(JsonHelper.EnsureList(m, "extra_icons").OfType<Dictionary<string, object>>());
            }
            foreach (var m in all)
            {
                string icon = JsonHelper.GetStr(m, "icon");
                string url = JsonHelper.GetStr(m, "icon_url");
                string sha = JsonHelper.GetStr(m, "icon_sha256");
                if (string.IsNullOrEmpty(icon) || string.IsNullOrEmpty(url)) continue;
                if (icon.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0) continue;
                try
                {
                    string fp = Path.Combine(IconStore.ModuleIconDir, icon);
                    if (File.Exists(fp) && (string.IsNullOrEmpty(sha) ||
                        string.Equals(ComputeSha256(File.ReadAllBytes(fp)), sha, StringComparison.OrdinalIgnoreCase)))
                        continue;
                    byte[] bytes = DownloadBytes(url);
                    if (!string.IsNullOrEmpty(sha) && !string.Equals(ComputeSha256(bytes), sha, StringComparison.OrdinalIgnoreCase))
                        continue;
                    SaveModuleIcon(icon, bytes);
                }
                catch { }
            }
        }

        public Task<bool> FetchCatalogAsync()
        {
            return Task.Run(() =>
            {
                LastCatalogError = null;
                var errs = new List<string>();
                foreach (string url in GetCatalogUrls())
                {
                    try
                    {
                        byte[] raw = DownloadBytes(url);
                        string txt = Encoding.UTF8.GetString(raw);
                        var cat = JsonHelper.ParseDict(txt);
                        if (cat.ContainsKey("modules") || cat.ContainsKey("panel") || cat.ContainsKey("core"))
                        {
                            RemoteCatalog = cat;
                            LastCatalogSource = url;
                            _mirrorFirst = url.StartsWith("https://cdn.jsdelivr.net/", StringComparison.OrdinalIgnoreCase);
                            DownloadModuleIcons(cat);
                            return true;
                        }
                        errs.Add(url + " -> 清单格式无效");
                    }
                    catch (Exception ex)
                    {
                        errs.Add(url + " -> " + ex.Message);
                    }
                }
                LastCatalogError = string.Join("\n", errs);
                return false;
            });
        }

        // Sums the GitHub download_count of each module_<id>.zip asset over all releases.
        // Failure (offline, rate limit, API blocked) is silent: previous counts are kept and cards just show no count.
        public Task FetchDownloadCountsAsync()
        {
            return Task.Run(() =>
            {
                try
                {
                    string apiUrl = AppMeta.RepoUrl.Replace("https://github.com/", "https://api.github.com/repos/") + "/releases?per_page=100";
                    string txt = Encoding.UTF8.GetString(DownloadBytes(apiUrl));
                    var releases = new System.Web.Script.Serialization.JavaScriptSerializer { MaxJsonLength = 10485760 }
                        .DeserializeObject(txt) as object[];
                    if (releases == null) return;

                    var counts = new Dictionary<string, long>();
                    foreach (var r in releases)
                    {
                        var rel = r as Dictionary<string, object>;
                        if (rel == null || !rel.ContainsKey("assets")) continue;
                        var assets = rel["assets"] as object[];
                        if (assets == null) continue;
                        foreach (var a in assets)
                        {
                            var asset = a as Dictionary<string, object>;
                            if (asset == null) continue;
                            string name = JsonHelper.GetStr(asset, "name");
                            if (!name.StartsWith("module_", StringComparison.OrdinalIgnoreCase) ||
                                !name.EndsWith(".zip", StringComparison.OrdinalIgnoreCase)) continue;
                            string id = name.Substring(7, name.Length - 11);
                            long n = JsonHelper.GetLongNullable(asset, "download_count") ?? 0;
                            counts[id] = (counts.ContainsKey(id) ? counts[id] : 0) + n;
                        }
                    }
                    ModuleDownloadCounts = counts;
                }
                catch
                {
                }
            });
        }

        /// <summary>The latest version of that channel ("正式版" / "测试版") in a catalog entry, or null.</summary>
        public static Dictionary<string, object> VersionOf(Dictionary<string, object> remoteMod, string channel)
        {
            if (remoteMod == null) return null;
            if (JsonHelper.GetStr(remoteMod, "channel") == channel) return remoteMod;
            var test = remoteMod.ContainsKey("test_version") ? remoteMod["test_version"] as Dictionary<string, object> : null;
            return test != null && JsonHelper.GetStr(test, "channel") == channel ? test : null;
        }

        /// <summary>正式版 or 测试版: what the installed version is.</summary>
        public static string InstalledChannel(Dictionary<string, object> local, Dictionary<string, object> remoteMod)
        {
            // Modules installed before versions were marked do not say it themselves: look it up by version
            string version = JsonHelper.GetStr(local, "version", "0.0.0");
            foreach (string channel in new[] { "正式版", "测试版" })
            {
                var v = VersionOf(remoteMod, channel);
                if (v != null && JsonHelper.GetStr(v, "version") == version) return channel;
            }
            return JsonHelper.GetStr(local, "channel", "");
        }

        /// <summary>A newer version of the same channel as the installed one, or null. Only this is announced and installed automatically.</summary>
        public static Dictionary<string, object> UpdateFor(Dictionary<string, object> local, Dictionary<string, object> remoteMod)
        {
            if (local == null || remoteMod == null) return null;
            var v = VersionOf(remoteMod, InstalledChannel(local, remoteMod) == "测试版" ? "测试版" : "正式版");
            return v != null && VersionHelper.IsNewer(JsonHelper.GetStr(v, "version"), JsonHelper.GetStr(local, "version", "0.0.0")) ? v : null;
        }

        public int CountAvailableUpdates()
        {
            if (RemoteCatalog == null) return 0;
            int n = 0;
            var p = RemoteCatalog.ContainsKey("panel") ? RemoteCatalog["panel"] as Dictionary<string, object> : null;
            if (p != null && VersionHelper.IsNewer(JsonHelper.GetStr(p, "version"), AppMeta.PanelVersion)) n++;
            var c = RemoteCatalog.ContainsKey("core") ? RemoteCatalog["core"] as Dictionary<string, object> : null;
            if (c != null && VersionHelper.IsNewer(JsonHelper.GetStr(c, "version"), JsonHelper.GetStr(Installed, "core_version", "1.0.0"))) n++;

            var instMods = JsonHelper.EnsureDict(Installed, "modules");
            foreach (var o in JsonHelper.EnsureList(RemoteCatalog, "modules"))
            {
                var rm = o as Dictionary<string, object>;
                string id = JsonHelper.GetStr(rm, "id");
                if (instMods.ContainsKey(id) && UpdateFor(instMods[id] as Dictionary<string, object>, rm) != null)
                    n++;
            }
            return n;
        }

        public Task<string> InstallOrUpdateModuleAsync(Dictionary<string, object> remoteMod)
        {
            return Task.Run(() =>
            {
                string id = JsonHelper.GetStr(remoteMod, "id");
                string name = JsonHelper.GetStr(remoteMod, "name", id);
                string zipUrl = JsonHelper.GetStr(remoteMod, "zip_url");
                string expectedSha = JsonHelper.GetStr(remoteMod, "sha256").ToLowerInvariant();
                if (string.IsNullOrEmpty(zipUrl))
                    throw new Exception("模块清单缺少 zip_url 下载地址");

                byte[] zipBytes = DownloadBytes(zipUrl);
                if (!string.IsNullOrEmpty(expectedSha))
                {
                    string actual = ComputeSha256(zipBytes);
                    if (!string.Equals(actual, expectedSha, StringComparison.OrdinalIgnoreCase))
                        throw new Exception("SHA-256 校验失败，文件可能已损坏！");
                }

                string tmpZip = Path.Combine(Path.GetTempPath(), "simkit_mod_" + id + ".zip");
                File.WriteAllBytes(tmpZip, zipBytes);
                try
                {
                    return InstallModuleFromZipInternal(tmpZip, remoteMod);
                }
                finally
                {
                    try { File.Delete(tmpZip); } catch { }
                }
            });
        }

        public string ImportLocalZip(string zipPath)
        {
            return InstallModuleFromZipInternal(zipPath, null);
        }

        private string InstallModuleFromZipInternal(string zipPath, Dictionary<string, object> catalogFallback)
        {
            bool gameRunning = IsSims4Running();
            Dictionary<string, object> meta = null;
            var extractedFiles = new List<Tuple<string, byte[]>>();
            var pngs = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);

            using (var archive = ZipFile.OpenRead(zipPath))
            {
                foreach (var entry in archive.Entries)
                {
                    if (string.IsNullOrEmpty(entry.Name)) continue;
                    using (var ms = new MemoryStream())
                    using (var es = entry.Open())
                    {
                        es.CopyTo(ms);
                        byte[] bytes = ms.ToArray();
                        if (entry.Name.Equals("module.json", StringComparison.OrdinalIgnoreCase))
                        {
                            meta = JsonHelper.ParseDict(Encoding.UTF8.GetString(bytes));
                        }
                        else if (entry.Name.EndsWith(".ts4script", StringComparison.OrdinalIgnoreCase) ||
                                 entry.Name.EndsWith(".package", StringComparison.OrdinalIgnoreCase) ||
                                 entry.Name.EndsWith("_module.json", StringComparison.OrdinalIgnoreCase))
                        {
                            extractedFiles.Add(Tuple.Create(entry.Name, bytes));
                        }
                        else if (entry.Name.EndsWith(".png", StringComparison.OrdinalIgnoreCase))
                        {
                            pngs[entry.Name] = bytes;
                        }
                    }
                }
            }

            if (meta == null && catalogFallback != null)
                meta = new Dictionary<string, object>(catalogFallback);
            if (meta == null || string.IsNullOrEmpty(JsonHelper.GetStr(meta, "id")))
                throw new Exception("压缩包内缺少有效的 module.json 描述文件。");

            string id = JsonHelper.GetStr(meta, "id");
            string name = JsonHelper.GetStr(meta, "name", id);
            meta["files"] = extractedFiles.Select(f => (object)f.Item1).ToList();
            foreach (var png in pngs)
                SaveModuleIcon(png.Key, png.Value);

            if (!gameRunning)
            {
                Directory.CreateDirectory(ModDir);
                foreach (var f in extractedFiles)
                    File.WriteAllBytes(Path.Combine(ModDir, f.Item1), f.Item2);
                JsonHelper.EnsureDict(Installed, "modules")[id] = meta;
                SaveInstalled();
                return string.Format("模块「{0}」v{1} 已安装完成！重启或进入游戏即可生效。", name, JsonHelper.GetStr(meta, "version", "1.0.0"));
            }
            else
            {
                Directory.CreateDirectory(PendingDir);
                foreach (var f in extractedFiles)
                {
                    string stagedName = id + "__" + f.Item1;
                    File.WriteAllBytes(Path.Combine(PendingDir, stagedName), f.Item2);
                    StageAction(new Dictionary<string, object> { { "kind", "copy" }, { "staged", stagedName }, { "target", f.Item1 } });
                }
                StageAction(new Dictionary<string, object> { { "kind", "register_module" }, { "meta", meta } });
                return string.Format("模块「{0}」已下载并校验完毕！检测到《模拟人生 4》正在运行，关闭游戏后将自动应用安装。", name);
            }
        }

        public string UninstallModule(string modId)
        {
            var mods = JsonHelper.EnsureDict(Installed, "modules");
            var meta = mods.ContainsKey(modId) ? mods[modId] as Dictionary<string, object> : null;
            if (meta == null) return "未找到该模块。";
            string name = JsonHelper.GetStr(meta, "name", modId);
            var files = JsonHelper.EnsureList(meta, "files").Select(x => x.ToString()).ToList();
            string scriptFile = JsonHelper.GetStr(meta, "script_file");
            if (!string.IsNullOrEmpty(scriptFile) && !files.Contains(scriptFile)) files.Add(scriptFile);

            bool gameRunning = IsSims4Running();
            if (!gameRunning)
            {
                foreach (string fn in files)
                {
                    string p = Path.Combine(ModDir, fn);
                    if (File.Exists(p)) File.Delete(p);
                }
                mods.Remove(modId);
                SaveInstalled();
                return string.Format("已卸载模块「{0}」（个人配置文件已保留）。", name);
            }
            else
            {
                foreach (string fn in files)
                    StageAction(new Dictionary<string, object> { { "kind", "delete" }, { "target", fn } });
                StageAction(new Dictionary<string, object> { { "kind", "unregister_module" }, { "id", modId } });
                SetModuleEnabled(modId, false);
                return string.Format("已暂停模块「{0}」，文件将在关闭《模拟人生 4》后自动清理。", name);
            }
        }

        public Task<string> UpdateCoreAsync(Dictionary<string, object> coreSpec)
        {
            return Task.Run(() =>
            {
                string ver = JsonHelper.GetStr(coreSpec, "version", "1.0.0");
                var files = JsonHelper.EnsureList(coreSpec, "files");
                var downloaded = new List<Tuple<string, byte[]>>();
                foreach (var fo in files)
                {
                    var fd = fo as Dictionary<string, object>;
                    if (fd == null) continue;
                    string fn = JsonHelper.GetStr(fd, "name");
                    string url = JsonHelper.GetStr(fd, "url");
                    string sha = JsonHelper.GetStr(fd, "sha256");
                    byte[] data = DownloadBytes(url);
                    if (!string.IsNullOrEmpty(sha) && !string.Equals(ComputeSha256(data), sha, StringComparison.OrdinalIgnoreCase))
                        throw new Exception(fn + " SHA-256 校验失败！");
                    downloaded.Add(Tuple.Create(fn, data));
                }

                bool gameRunning = IsSims4Running();
                if (!gameRunning)
                {
                    foreach (var d in downloaded)
                        File.WriteAllBytes(Path.Combine(ModDir, d.Item1), d.Item2);
                    Installed["core_version"] = ver;
                    SaveInstalled();
                    return string.Format("SimKit Core 已更新至 v{0}！", ver);
                }
                else
                {
                    Directory.CreateDirectory(PendingDir);
                    foreach (var d in downloaded)
                    {
                        string st = "core__" + d.Item1;
                        File.WriteAllBytes(Path.Combine(PendingDir, st), d.Item2);
                        StageAction(new Dictionary<string, object> { { "kind", "copy" }, { "staged", st }, { "target", d.Item1 } });
                    }
                    StageAction(new Dictionary<string, object> { { "kind", "set_core_version" }, { "version", ver } });
                    return string.Format("SimKit Core v{0} 已下载暂存，关闭游戏后将自动应用！", ver);
                }
            });
        }

        public Task<string> SelfUpdatePanelAsync(Dictionary<string, object> panelSpec)
        {
            return Task.Run(() =>
            {
                string url = JsonHelper.GetStr(panelSpec, "url");
                string sha = JsonHelper.GetStr(panelSpec, "sha256");
                if (string.IsNullOrEmpty(url)) throw new Exception("缺少面板下载地址");

                byte[] exeBytes = DownloadBytes(url);
                if (!string.IsNullOrEmpty(sha) && !string.Equals(ComputeSha256(exeBytes), sha, StringComparison.OrdinalIgnoreCase))
                    throw new Exception("新版面板 SHA-256 校验失败！");

                string selfExe = Process.GetCurrentProcess().MainModule.FileName;
                string newExe = selfExe + ".new";
                string oldExe = selfExe + ".old";

                File.WriteAllBytes(newExe, exeBytes);
                if (File.Exists(oldExe))
                {
                    try { File.Delete(oldExe); }
                    catch { oldExe = selfExe + ".old" + DateTime.Now.Ticks; }
                }
                File.Move(selfExe, oldExe);
                File.Move(newExe, selfExe);
                return selfExe;
            });
        }

        public class AutoUpdateResult
        {
            public bool Online;
            public int UpdatedCount;
            public bool StagedForGameExit;
            public string RestartPanelExe;
            public string Summary;
        }

        /// <summary>
        /// Silently checks catalog.json when online and automatically updates already-installed modules,
        /// SimKit Core, and SimKit Panel (respecting Sims 4 file locks via staging).
        /// </summary>
        public async Task<AutoUpdateResult> AutoUpdateAllAsync()
        {
            var res = new AutoUpdateResult();
            bool ok = await FetchCatalogAsync();
            if (!ok || RemoteCatalog == null)
            {
                res.Online = false;
                return res;
            }
            res.Online = true;
            var notes = new List<string>();
            bool gameRunning = IsSims4Running();

            var staged = StagedVersions();

            // 1. Update already-installed modules
            var instMods = JsonHelper.EnsureDict(Installed, "modules");
            foreach (var o in JsonHelper.EnsureList(RemoteCatalog, "modules"))
            {
                string id = JsonHelper.GetStr(o as Dictionary<string, object>, "id");
                if (!instMods.ContainsKey(id)) continue;
                var rm = UpdateFor(instMods[id] as Dictionary<string, object>, o as Dictionary<string, object>);
                if (rm == null) continue;
                string rVer = JsonHelper.GetStr(rm, "version");
                if (!AlreadyStaged(staged, id, rVer))
                {
                    try
                    {
                        await InstallOrUpdateModuleAsync(rm);
                        res.UpdatedCount++;
                        if (gameRunning) res.StagedForGameExit = true;
                        notes.Add(JsonHelper.GetStr(rm, "name", id) + " v" + rVer);
                    }
                    catch { }
                }
            }

            // 2. Update Core
            var coreSpec = RemoteCatalog.ContainsKey("core") ? RemoteCatalog["core"] as Dictionary<string, object> : null;
            if (coreSpec != null && VersionHelper.IsNewer(JsonHelper.GetStr(coreSpec, "version"), JsonHelper.GetStr(Installed, "core_version", "1.0.0"))
                && !AlreadyStaged(staged, "core", JsonHelper.GetStr(coreSpec, "version")))
            {
                try
                {
                    await UpdateCoreAsync(coreSpec);
                    res.UpdatedCount++;
                    if (gameRunning) res.StagedForGameExit = true;
                    notes.Add("Core v" + JsonHelper.GetStr(coreSpec, "version"));
                }
                catch { }
            }

            // 3. Self-update Panel exe last (so modules/core finish first)
            var panelSpec = RemoteCatalog.ContainsKey("panel") ? RemoteCatalog["panel"] as Dictionary<string, object> : null;
            if (panelSpec != null && VersionHelper.IsNewer(JsonHelper.GetStr(panelSpec, "version"), AppMeta.PanelVersion))
            {
                try
                {
                    res.RestartPanelExe = await SelfUpdatePanelAsync(panelSpec);
                    res.UpdatedCount++;
                    notes.Add("Panel v" + JsonHelper.GetStr(panelSpec, "version"));
                }
                catch { }
            }

            if (notes.Count > 0)
            {
                res.Summary = res.StagedForGameExit
                    ? "已自动下载更新（关闭游戏后自动生效）：" + string.Join("、", notes)
                    : "已自动更新：" + string.Join("、", notes);
            }
            return res;
        }

        // ---- Imported Third-Party Local Mods (stored separately in SimKit_hub.json) ----

        public List<Dictionary<string, object>> GetImportedLocalMods()
        {
            var outList = new List<Dictionary<string, object>>();
            var list = JsonHelper.EnsureList(Hub, "imported_local_mods");
            foreach (var o in list)
            {
                var d = o as Dictionary<string, object>;
                if (d == null) continue;
                string p = JsonHelper.GetStr(d, "path");
                if (string.IsNullOrEmpty(p) || Directory.Exists(p) || File.Exists(p))
                    outList.Add(d);
            }
            return outList;
        }

        public bool IsLocalModImported(string modId)
        {
            return GetImportedLocalMods().Any(d => string.Equals(JsonHelper.GetStr(d, "id"), modId, StringComparison.OrdinalIgnoreCase));
        }

        public void ImportLocalModToPanel(LocalModInfo mod)
        {
            if (mod == null) return;
            var list = JsonHelper.EnsureList(Hub, "imported_local_mods");
            list.RemoveAll(o =>
            {
                var d = o as Dictionary<string, object>;
                return d != null && string.Equals(JsonHelper.GetStr(d, "id"), mod.Id, StringComparison.OrdinalIgnoreCase);
            });
            list.Add(new Dictionary<string, object>
            {
                { "id", mod.Id },
                { "name", mod.Name },
                { "path", mod.FullPath ?? "" },
                { "menu_count", mod.MenuCount }
            });
            SaveHub();
        }

        public void RemoveLocalModFromPanel(string modId)
        {
            var list = JsonHelper.EnsureList(Hub, "imported_local_mods");
            int removed = list.RemoveAll(o =>
            {
                var d = o as Dictionary<string, object>;
                return d != null && string.Equals(JsonHelper.GetStr(d, "id"), modId, StringComparison.OrdinalIgnoreCase);
            });
            if (removed > 0) SaveHub();
        }
    }
}
