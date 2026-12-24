using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace SimKitPanel
{
    public class TaskMeta
    {
        public string Key;
        public string Label;
        public string IconName;
        public string Kind;
        public Color Accent;
        public Color Bg;
        /// <summary>suggest, require, suggest_carry, suggest_window, require_carry, require_window</summary>
        public Dictionary<string, string> Hints = new Dictionary<string, string>();
        /// <summary>Optional extra tick box: ticked = that autonomy switch is off.</summary>
        public string SwitchKey;
        public string SwitchLabel;
    }

    public class AutonomyMeta
    {
        public string Key;
        public string Title;
        public string IconName;
        public string DescOn;
        public string DescOff;
        public bool DefaultVal;
    }

    public static class AppMeta
    {
        public const string WindowTitle = "SimKit 模组中心";
        public const string PanelVersion = "1.4.0";
        public const string RepoUrl = "https://github.com/tnagtoc/SimKit";

        public static readonly string[] DefaultCatalogUrls =
        {
            "https://github.com/tnagtoc/SimKit/releases/latest/download/catalog.json",
            "https://raw.githubusercontent.com/tnagtoc/SimKit/main/catalog.json",
            "https://cdn.jsdelivr.net/gh/tnagtoc/SimKit@main/catalog.json"
        };

        public static readonly string[] DayCn = { "周日", "周一", "周二", "周三", "周四", "周五", "周六" };
        public static readonly string[] DayKeys = { "sun", "mon", "tue", "wed", "thu", "fri", "sat" };
        public static readonly string[] Hotkeys = { "ctrl+shift+m", "ctrl+shift+s", "ctrl+alt+s", "f9", "f10", "f11" };
        public static readonly Tuple<string, string>[] Languages =
        {
            Tuple.Create("auto",  "自动跟随游戏 (Auto)"),
            Tuple.Create("zh_cn", "简体中文"),
            Tuple.Create("zh_tw", "繁體中文"),
            Tuple.Create("en",    "English"),
            Tuple.Create("ja",    "日本語"),
            Tuple.Create("ko",    "한국어"),
            Tuple.Create("fr",    "Français"),
            Tuple.Create("de",    "Deutsch"),
            Tuple.Create("es",    "Español"),
            Tuple.Create("pt_br", "Português (Brasil)"),
            Tuple.Create("ru",    "Русский"),
            Tuple.Create("it",    "Italiano"),
            Tuple.Create("pl",    "Polski"),
        };

        /// <summary>The activities of the installed schedules module (its module.json).</summary>
        public static List<TaskMeta> Tasks { get { return _moduleTasks ?? BuiltInTasks; } }
        private static volatile List<TaskMeta> _moduleTasks;
        private static volatile Dictionary<string, string> _moduleNotes;

        public static void LoadActivities(Dictionary<string, object> moduleMeta)
        {
            var tasks = new List<TaskMeta>();
            var notes = new Dictionary<string, string>();
            if (moduleMeta != null)
            {
                foreach (var a in JsonHelper.EnsureList(moduleMeta, "activities").OfType<Dictionary<string, object>>())
                {
                    try
                    {
                        var tm = new TaskMeta
                        {
                            Key = JsonHelper.GetStr(a, "key"),
                            Label = JsonHelper.GetStr(a, "label"),
                            IconName = JsonHelper.GetStr(a, "icon"),
                            Kind = JsonHelper.GetStr(a, "kind"),
                            Accent = Hex(JsonHelper.GetStr(a, "accent", "#8A8F98")),
                            Bg = Hex(JsonHelper.GetStr(a, "bg", "#CCF1F2F4"))
                        };
                        if (string.IsNullOrEmpty(tm.Key)) continue;
                        foreach (var kv in JsonHelper.EnsureDict(a, "hints"))
                            tm.Hints[kv.Key] = kv.Value != null ? kv.Value.ToString() : "";
                        var sw = a.ContainsKey("switch") ? a["switch"] as Dictionary<string, object> : null;
                        if (sw != null)
                        {
                            tm.SwitchKey = JsonHelper.GetStr(sw, "key");
                            tm.SwitchLabel = JsonHelper.GetStr(sw, "label");
                        }
                        tasks.Add(tm);
                    }
                    catch { }
                }
                foreach (var kv in JsonHelper.EnsureDict(moduleMeta, "notes"))
                    notes[kv.Key] = kv.Value != null ? kv.Value.ToString() : "";
            }
            _moduleTasks = tasks.Count > 0 ? tasks : null;
            _moduleNotes = notes;
        }

        public static string NoteText(string note)
        {
            string s;
            var notes = _moduleNotes;
            if (notes != null && notes.TryGetValue(note, out s)) return s;
            return NoteCn.TryGetValue(note, out s) ? s : note;
        }

        // Used while a schedules module older than 1.1.0 (without its own list) is installed.
        private static readonly List<TaskMeta> BuiltInTasks = new List<TaskMeta>
        {
            new TaskMeta { Key = "sleep",    Label = "睡觉", IconName = "sleep.png",    Kind = "sleeping",  Accent = Hex("#8575E6"), Bg = Hex("#CCF3F0FF") },
            new TaskMeta { Key = "eat",      Label = "吃饭", IconName = "eat.png",      Kind = "eating",    Accent = Hex("#DF8450"), Bg = Hex("#CCFFF3EB") },
            new TaskMeta { Key = "shower",   Label = "洗澡", IconName = "shower.png",   Kind = "showering", Accent = Hex("#459CE0"), Bg = Hex("#CCECF6FF") },
            new TaskMeta { Key = "work",     Label = "工作", IconName = "work.png",     Kind = "working",   Accent = Hex("#3A9B6D"), Bg = Hex("#CCECF8F2") },
            new TaskMeta { Key = "homework", Label = "作业", IconName = "homework.png", Kind = "homework",  Accent = Hex("#D86AA0"), Bg = Hex("#CCFDEFF6") },
        };

        public static readonly List<AutonomyMeta> AutonomyItems = new List<AutonomyMeta>
        {
            new AutonomyMeta {
                Key = "eating", Title = "吃饭自主", IconName = "eat.png", DefaultVal = true,
                DescOn  = "开启：建议按点吃饭（饥饿低于 80% 才吃），平时可自由进食。",
                DescOff = "关闭：强制按点吃饭，且禁止平时自主偷吃。"
            },
            new AutonomyMeta {
                Key = "cooking", Title = "做饭与速食自主", IconName = "cook.png", DefaultVal = true,
                DescOn  = "开启：允许模拟人自主做饭，以及拿优格、麦片等速食。",
                DescOff = "关闭：彻底禁止自主做饭，同时禁止吃优格/麦片/微波炉等一切速食；强制吃饭时也只吃现成餐盘或冰箱剩菜。"
            },
            new AutonomyMeta {
                Key = "sleeping", Title = "睡觉自主", IconName = "sleep.png", DefaultVal = true,
                DescOn  = "日程表会建议模拟市民在时段内睡觉，模拟市民会根据自身状态选择是否睡觉（精力低于80%），其他活动也可能拖延睡眠",
                DescOff = "关闭：强制按点睡觉、不提前醒来，且禁止平时自主睡觉/打盹。"
            },
            new AutonomyMeta {
                Key = "showering", Title = "洗澡自主", IconName = "shower.png", DefaultVal = true,
                DescOn  = "开启：建议按点洗澡（卫生低于 80% 才洗），平时可自由洗澡。",
                DescOff = "关闭：强制排队洗澡，且禁止平时自主洗澡/泡澡。"
            },
            new AutonomyMeta {
                Key = "working", Title = "工作自主", IconName = "work.png", DefaultVal = true,
                DescOn  = "开启：上班时间外仅建议完成职业任务。",
                DescOff = "关闭：强制按点上班并完成未完成的职业每日/晋升任务。"
            },
            new AutonomyMeta {
                Key = "homework", Title = "作业自主", IconName = "homework.png", DefaultVal = true,
                DescOn  = "开启：建议按点写作业。",
                DescOff = "关闭：强制按点写作业。"
            },
            new AutonomyMeta {
                Key = "carry_over", Title = "建议任务顺延", IconName = "menu.png", DefaultVal = true,
                DescOn  = "开启：建议型任务（如作业/洗澡）超时未完成时，顺延到空闲时补做。",
                DescOff = "关闭：时间段结束即放弃未完成的建议任务。"
            },
            new AutonomyMeta {
                Key = "required_carry", Title = "强制任务顺延", IconName = "menu.png", DefaultVal = false,
                DescOn  = "开启：强制型任务（除睡觉外）若未完成，顺延到下一个空档补做（不会抢占新的强制日程）。",
                DescOff = "关闭：强制任务时间段结束即停止，不顺延。"
            },
        };

        public static readonly Dictionary<string, string> StatusCn = new Dictionary<string, string>
        {
            { "free", "自由活动" }, { "pending", "准备中" }, { "queued", "前往中" },
            { "running", "执行中" }, { "waiting", "等待中" }, { "done", "已完成" },
            { "skipped", "已跳过" }, { "cancelled", "玩家取消" }, { "gave_up", "已放弃" }
        };

        public static readonly Dictionary<string, string> NoteCn = new Dictionary<string, string>
        {
            { "no prepared food or leftovers", "没有现成食物或冰箱剩菜（等待中）" },
            { "waiting for prepared food or leftovers", "等待现成餐盘或冰箱剩菜" },
            { "no food on lot", "地块上暂无食物" },
            { "waiting for food", "等待餐盘空出" },
            { "following your order", "正在执行你的手动指令" },
            { "finishing what they are doing", "正在完成手头动作" },
            { "all beds are occupied", "所有床位被占用" },
            { "no bed on this lot", "地块上没有床" },
            { "not hungry", "不饿（已跳过）" },
            { "not tired", "不困（已跳过）" },
            { "not dirty", "不脏（已跳过）" },
            { "on the way", "正在前往" },
            { "at work", "上班中" },
            { "going to work", "前往上班" },
            { "working on career tasks", "正在做职业任务" },
            { "no homework", "没有作业" },
            { "cancelled by player", "已被玩家手动取消" },
            { "caring for baby/toddler", "正在优先照顾婴幼儿" },
            { "feeding a hungry baby/toddler", "正在喂食饥饿的婴幼儿" },
            { "using toilet", "正在上厕所" },
        };

        public static TaskMeta GetTask(string key)
        {
            return Tasks.FirstOrDefault(t => t.Key == key)
                ?? new TaskMeta { Key = key, Label = key, IconName = "menu.png", Kind = key, Accent = Hex("#8A8F98"), Bg = Hex("#CCF1F2F4") };
        }

        public static Color Hex(string hex)
        {
            return (Color)ColorConverter.ConvertFromString(hex);
        }

        public static SolidColorBrush Brush(string hex)
        {
            var b = new SolidColorBrush(Hex(hex));
            b.Freeze();
            return b;
        }

        public static SolidColorBrush Brush(Color c)
        {
            var b = new SolidColorBrush(c);
            b.Freeze();
            return b;
        }
    }

    public static class IconStore
    {
        private static readonly Dictionary<string, BitmapImage> Cache = new Dictionary<string, BitmapImage>();

        /// <summary>Folder with icons that came with modules (Mods/SimKit_icons). Set by ModuleManager.</summary>
        public static string ModuleIconDir;

        public static void Forget(string iconFileName)
        {
            if (iconFileName != null) lock (Cache) Cache.Remove(iconFileName);
        }

        public static BitmapImage Get(string iconFileName)
        {
            lock (Cache) return GetLocked(iconFileName);
        }

        private static BitmapImage GetLocked(string iconFileName)
        {
            if (string.IsNullOrEmpty(iconFileName)) iconFileName = "menu.png";
            BitmapImage img;
            if (Cache.TryGetValue(iconFileName, out img))
                return img;

            var asm = Assembly.GetExecutingAssembly();
            string resName = "icon." + iconFileName;
            using (var stream = asm.GetManifestResourceStream(resName))
            {
                if (stream != null)
                {
                    var bi = new BitmapImage();
                    bi.BeginInit();
                    bi.CacheOption = BitmapCacheOption.OnLoad;
                    bi.StreamSource = stream;
                    bi.EndInit();
                    bi.Freeze();
                    Cache[iconFileName] = bi;
                    return bi;
                }
            }
            // Icons that modules bring with them (from the module zip or the online catalog)
            if (!string.IsNullOrEmpty(ModuleIconDir) && iconFileName.IndexOfAny(System.IO.Path.GetInvalidFileNameChars()) < 0)
            {
                string fp = System.IO.Path.Combine(ModuleIconDir, iconFileName);
                if (System.IO.File.Exists(fp))
                {
                    try
                    {
                        var bi = new BitmapImage();
                        bi.BeginInit();
                        bi.CacheOption = BitmapCacheOption.OnLoad;
                        bi.StreamSource = new System.IO.MemoryStream(System.IO.File.ReadAllBytes(fp));
                        bi.EndInit();
                        bi.Freeze();
                        Cache[iconFileName] = bi;
                        return bi;
                    }
                    catch { }
                }
            }
            if (iconFileName != "menu.png") return GetLocked("menu.png");
            return null;
        }
    }

    public static class VersionHelper
    {
        public static bool IsNewer(string remoteVer, string localVer)
        {
            if (string.IsNullOrWhiteSpace(remoteVer)) return false;
            if (string.IsNullOrWhiteSpace(localVer)) return true;
            var a = ParseParts(remoteVer);
            var b = ParseParts(localVer);
            int n = Math.Max(a.Length, b.Length);
            for (int i = 0; i < n; i++)
            {
                int va = i < a.Length ? a[i] : 0;
                int vb = i < b.Length ? b[i] : 0;
                if (va != vb) return va > vb;
            }
            return false;
        }

        private static int[] ParseParts(string v)
        {
            v = v.Trim().TrimStart('v', 'V');
            int dash = v.IndexOf('-');
            if (dash >= 0) v = v.Substring(0, dash);
            return v.Split('.').Select(p => { int x; return int.TryParse(p, out x) ? x : 0; }).ToArray();
        }
    }

    public static class TimeDaysHelper
    {
        public static int ParseTime(string raw)
        {
            if (string.IsNullOrWhiteSpace(raw))
                throw new ArgumentException("时间不能为空");
            string t = raw.Trim().ToLowerInvariant().Replace(" ", "").Replace(".", ":");
            var m = Regex.Match(t, @"^(\d{1,2})(?::(\d{2}))?(am|pm)?$");
            if (!m.Success)
                throw new ArgumentException("时间格式无效（例如 08:00 或 22:30）");
            int h = int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture);
            int mi = m.Groups[2].Success ? int.Parse(m.Groups[2].Value, CultureInfo.InvariantCulture) : 0;
            string ap = m.Groups[3].Value;
            if (mi > 59) throw new ArgumentException("分钟不能大于 59");
            if (!string.IsNullOrEmpty(ap))
            {
                if (h < 1 || h > 12) throw new ArgumentException("12小时制小时需在 1-12 之间");
                h = ap == "pm" ? (h % 12 + 12) : (h % 12);
            }
            if (h == 24 && mi == 0) h = 0;
            if (h > 23) throw new ArgumentException("小时不能大于 23");
            return h * 60 + mi;
        }

        public static string FmtTime(int minutes)
        {
            return string.Format(CultureInfo.InvariantCulture, "{0:D2}:{1:D2}", minutes / 60, minutes % 60);
        }

        public static HashSet<int> ParseDays(object daysObj)
        {
            var all = new HashSet<int> { 0, 1, 2, 3, 4, 5, 6 };
            if (daysObj == null) return all;
            var items = new List<string>();
            if (daysObj is string)
            {
                string s = ((string)daysObj).Trim();
                if (string.IsNullOrEmpty(s)) return all;
                items.AddRange(Regex.Split(s, @"[,\s]+").Where(x => !string.IsNullOrEmpty(x)));
            }
            else if (daysObj is IEnumerable)
            {
                foreach (var o in (IEnumerable)daysObj)
                    if (o != null) items.Add(o.ToString().Trim());
            }
            if (items.Count == 0) return all;
            var res = new HashSet<int>();
            foreach (var raw in items)
            {
                string d = raw.ToLowerInvariant();
                if (d == "everyday" || d == "daily" || d == "all") { foreach (var x in all) res.Add(x); continue; }
                if (d == "weekdays") { foreach (var x in new[] { 1, 2, 3, 4, 5 }) res.Add(x); continue; }
                if (d == "weekends" || d == "weekend") { res.Add(0); res.Add(6); continue; }
                string p3 = d.Length >= 3 ? d.Substring(0, 3) : d;
                int idx = Array.IndexOf(AppMeta.DayKeys, p3);
                if (idx >= 0) res.Add(idx);
            }
            return res.Count > 0 ? res : all;
        }

        public static string FmtDaysCn(object daysObj)
        {
            var ds = ParseDays(daysObj);
            if (ds.Count == 7) return "每天";
            if (ds.SetEquals(new[] { 1, 2, 3, 4, 5 })) return "工作日 (周一至周五)";
            if (ds.SetEquals(new[] { 0, 6 })) return "周末 (周六、周日)";
            int[] order = { 1, 2, 3, 4, 5, 6, 0 };
            return string.Join("、", order.Where(d => ds.Contains(d)).Select(d => AppMeta.DayCn[d]));
        }

        public static string NormName(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            return Regex.Replace(s.Replace('_', ' ').ToLowerInvariant(), @"\s+", " ").Trim();
        }
    }

    public static class JsonHelper
    {
        private static readonly JavaScriptSerializer Serializer = new JavaScriptSerializer { MaxJsonLength = 10485760 };

        public static Dictionary<string, object> ParseDict(string text)
        {
            var obj = Serializer.DeserializeObject(text) as Dictionary<string, object>;
            return obj ?? new Dictionary<string, object>();
        }

        public static Dictionary<string, object> LoadDict(string path)
        {
            return ParseDict(File.ReadAllText(path, Encoding.UTF8));
        }

        public static void SaveAtomic(string path, object data)
        {
            string dir = Path.GetDirectoryName(path);
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                Directory.CreateDirectory(dir);
            string json = PrettySerialize(data, 0);
            string tmp = path + ".tmp";
            File.WriteAllText(tmp, json, new UTF8Encoding(false));
            if (File.Exists(path))
                File.Replace(tmp, path, null);
            else
                File.Move(tmp, path);
        }

        public static string GetStr(Dictionary<string, object> d, string key, string def = "")
        {
            object v;
            if (d != null && d.TryGetValue(key, out v) && v != null) return v.ToString();
            return def;
        }

        public static bool GetBool(Dictionary<string, object> d, string key, bool def = false)
        {
            object v;
            if (d != null && d.TryGetValue(key, out v) && v != null)
            {
                if (v is bool) return (bool)v;
                bool b;
                if (bool.TryParse(v.ToString(), out b)) return b;
            }
            return def;
        }

        public static int GetInt(Dictionary<string, object> d, string key, int def = 0)
        {
            object v;
            if (d != null && d.TryGetValue(key, out v) && v != null)
            {
                try { return Convert.ToInt32(v, CultureInfo.InvariantCulture); } catch { }
            }
            return def;
        }

        public static long? GetLongNullable(Dictionary<string, object> d, string key)
        {
            object v;
            if (d != null && d.TryGetValue(key, out v) && v != null)
            {
                try { return Convert.ToInt64(v, CultureInfo.InvariantCulture); } catch { }
            }
            return null;
        }

        public static double GetDouble(Dictionary<string, object> d, string key, double def = 0)
        {
            object v;
            if (d != null && d.TryGetValue(key, out v) && v != null)
            {
                try { return Convert.ToDouble(v, CultureInfo.InvariantCulture); } catch { }
            }
            return def;
        }

        public static Dictionary<string, object> EnsureDict(Dictionary<string, object> d, string key)
        {
            object v;
            if (d.TryGetValue(key, out v) && v is Dictionary<string, object>)
                return (Dictionary<string, object>)v;
            var nd = new Dictionary<string, object>();
            d[key] = nd;
            return nd;
        }

        public static List<object> EnsureList(Dictionary<string, object> d, string key)
        {
            object v;
            if (d.TryGetValue(key, out v))
            {
                if (v is List<object>) return (List<object>)v;
                if (v is object[])
                {
                    var lst = new List<object>((object[])v);
                    d[key] = lst;
                    return lst;
                }
                if (v is ArrayList)
                {
                    var lst = new List<object>();
                    foreach (var x in (ArrayList)v) lst.Add(x);
                    d[key] = lst;
                    return lst;
                }
            }
            var nl = new List<object>();
            d[key] = nl;
            return nl;
        }

        public static string PrettySerialize(object obj, int indent)
        {
            if (obj == null) return "null";
            if (obj is bool) return ((bool)obj) ? "true" : "false";
            if (obj is int || obj is long || obj is short || obj is byte)
                return Convert.ToInt64(obj, CultureInfo.InvariantCulture).ToString(CultureInfo.InvariantCulture);
            if (obj is double || obj is float || obj is decimal)
                return Convert.ToDouble(obj, CultureInfo.InvariantCulture).ToString("R", CultureInfo.InvariantCulture);
            if (obj is string)
                return EscapeStr((string)obj);

            var dict = obj as IDictionary<string, object>;
            if (dict != null)
            {
                if (dict.Count == 0) return "{}";
                var sb = new StringBuilder();
                sb.Append("{\n");
                string pad = new string(' ', (indent + 1) * 2);
                int i = 0;
                foreach (var kv in dict)
                {
                    sb.Append(pad).Append(EscapeStr(kv.Key)).Append(": ").Append(PrettySerialize(kv.Value, indent + 1));
                    if (++i < dict.Count) sb.Append(",");
                    sb.Append("\n");
                }
                sb.Append(new string(' ', indent * 2)).Append("}");
                return sb.ToString();
            }

            var seq = obj as IEnumerable;
            if (seq != null)
            {
                var items = new List<object>();
                foreach (var x in seq) items.Add(x);
                if (items.Count == 0) return "[]";
                bool allPrimitives = items.All(x => x == null || x is string || x is bool || x is int || x is long || x is double);
                if (allPrimitives && items.Count <= 6)
                    return "[" + string.Join(", ", items.Select(x => PrettySerialize(x, indent))) + "]";
                var sb = new StringBuilder();
                sb.Append("[\n");
                string pad = new string(' ', (indent + 1) * 2);
                for (int i = 0; i < items.Count; i++)
                {
                    sb.Append(pad).Append(PrettySerialize(items[i], indent + 1));
                    if (i + 1 < items.Count) sb.Append(",");
                    sb.Append("\n");
                }
                sb.Append(new string(' ', indent * 2)).Append("]");
                return sb.ToString();
            }

            return EscapeStr(obj.ToString());
        }

        private static string EscapeStr(string s)
        {
            var sb = new StringBuilder(s.Length + 2);
            sb.Append('"');
            foreach (char c in s)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\b': sb.Append("\\b"); break;
                    case '\f': sb.Append("\\f"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < 0x20) sb.AppendFormat("\\u{0:x4}", (int)c);
                        else sb.Append(c);
                        break;
                }
            }
            sb.Append('"');
            return sb.ToString();
        }
    }
}
