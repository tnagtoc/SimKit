using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace SimKitPanel
{
    /// <summary>
    /// Automatically builds a clean WPF settings page for any future module with ui_type == "schema".
    /// New modules don't even require rebuilding SimKit_Panel.exe!
    /// </summary>
    public class SchemaModuleView : Border
    {
        private readonly string _cfgPath;
        private readonly Dictionary<string, object> _meta;
        private readonly Dictionary<string, object> _cfg;
        private readonly Action<string> _onToast;
        private readonly string _modDir;
        private readonly List<Action> _liveRefreshers = new List<Action>();
        private readonly Dictionary<string, ImageSource> _pictures = new Dictionary<string, ImageSource>();

        /// <summary>Re-reads files that modules write while the game runs (list rows). Called by the main window's poll.</summary>
        public void RefreshLive()
        {
            foreach (var a in _liveRefreshers) { try { a(); } catch { } }
        }

        public SchemaModuleView(string modDir, Dictionary<string, object> meta, Action<string> onToast)
        {
            _meta = meta;
            _onToast = onToast;
            _modDir = modDir;
            string modId = JsonHelper.GetStr(meta, "id", "addon");
            string cfgFile = JsonHelper.GetStr(meta, "config_file", "SimKit_" + modId + "_config.json");
            _cfgPath = Path.Combine(modDir, cfgFile);
            _cfg = File.Exists(_cfgPath) ? JsonHelper.LoadDict(_cfgPath) : new Dictionary<string, object>();

            Background = AppMeta.Brush(Theme.GlassCard);
            CornerRadius = new CornerRadius(18);
            BorderBrush = AppMeta.Brush(Theme.BorderCard);
            BorderThickness = new Thickness(1);
            Padding = new Thickness(20, 17, 20, 17);

            var dock = new DockPanel();

            var hdr = new StackPanel { Margin = new Thickness(0, 0, 0, 14) };
            var titleRow = new StackPanel { Orientation = Orientation.Horizontal };
            var ic = IconStore.Get(JsonHelper.GetStr(meta, "icon", "menu.png"));
            if (ic != null)
                titleRow.Children.Add(new Image { Source = ic, Width = 26, Height = 26, Margin = new Thickness(0, 0, 10, 0) });
            titleRow.Children.Add(new TextBlock
            {
                Text = JsonHelper.GetStr(meta, "name", modId), FontFamily = UiFactory.MainFont,
                FontSize = 16, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary),
                VerticalAlignment = VerticalAlignment.Center
            });
            titleRow.Children.Add(new TextBlock
            {
                Text = "  v" + JsonHelper.GetStr(meta, "version", "1.0.0"), FontFamily = UiFactory.MonoFont,
                FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary), VerticalAlignment = VerticalAlignment.Center
            });
            hdr.Children.Add(titleRow);
            string desc = JsonHelper.GetStr(meta, "description");
            if (!string.IsNullOrEmpty(desc))
            {
                hdr.Children.Add(new TextBlock
                {
                    Text = desc, FontFamily = UiFactory.MainFont, FontSize = 12, Foreground = AppMeta.Brush(Theme.InkSecondary),
                    TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 0)
                });
            }
            DockPanel.SetDock(hdr, Dock.Top);
            dock.Children.Add(hdr);

            var body = new StackPanel();
            var schema = JsonHelper.EnsureList(meta, "schema");
            if (schema.Count == 0)
            {
                body.Children.Add(new TextBlock
                {
                    Text = "此模块无需额外配置，已在游戏中自动生效。", FontFamily = UiFactory.MainFont,
                    FontSize = 13, Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 20, 0, 0)
                });
            }
            else
            {
                foreach (var itemObj in schema)
                {
                    var item = itemObj as Dictionary<string, object>;
                    if (item == null) continue;
                    string type = JsonHelper.GetStr(item, "type", "bool");
                    string key = JsonHelper.GetStr(item, "key");
                    string label = JsonHelper.GetStr(item, "label", key);
                    string idesc = JsonHelper.GetStr(item, "desc");

                    if (type == "section")
                    {
                        body.Children.Add(new TextBlock
                        {
                            Text = label, FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.SemiBold,
                            Foreground = AppMeta.Brush(Theme.PrimaryDark), Margin = new Thickness(0, 12, 0, 6)
                        });
                        continue;
                    }

                    if (type == "note")
                    {
                        string noteText = !string.IsNullOrEmpty(idesc) ? idesc : label;
                        body.Children.Add(new Border
                        {
                            Background = AppMeta.Brush(Theme.TonalBg), CornerRadius = new CornerRadius(12),
                            Padding = new Thickness(14, 9, 14, 9), Margin = new Thickness(0, 0, 0, 9),
                            Child = new TextBlock
                            {
                                Text = noteText, FontFamily = UiFactory.MainFont, FontSize = 12, TextWrapping = TextWrapping.Wrap,
                                Foreground = AppMeta.Brush(Theme.TonalFg)
                            }
                        });
                        continue;
                    }

                    var card = new Border
                    {
                        Background = AppMeta.Brush(Theme.GlassSubCard), BorderBrush = AppMeta.Brush(Theme.BorderSubCard),
                        BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(14),
                        Padding = new Thickness(15, 11, 15, 11), Margin = new Thickness(0, 0, 0, 9)
                    };
                    var row = new DockPanel();

                    UIElement control = BuildControl(type, key, item);
                    // A multi-select list can be wide, so it sits under the description instead of on the right.
                    bool controlBelow = type == "multiselect" || type == "list" || type == "pending_list" || type == "bin_list";
                    if (control != null && !controlBelow)
                    {
                        DockPanel.SetDock(control, Dock.Right);
                        row.Children.Add(control);
                    }

                    var info = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
                    info.Children.Add(new TextBlock { Text = label, FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary) });
                    if (!string.IsNullOrEmpty(idesc))
                    {
                        info.Children.Add(new TextBlock
                        {
                            Text = idesc, FontFamily = UiFactory.MainFont, FontSize = 11.5,
                            Foreground = AppMeta.Brush(Theme.InkSecondary), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 12, 0)
                        });
                    }
                    if (control != null && controlBelow)
                    {
                        var fe = control as FrameworkElement;
                        if (fe != null) fe.Margin = new Thickness(0, 8, 0, 0);
                        info.Children.Add(control);
                    }
                    row.Children.Add(info);
                    card.Child = row;
                    body.Children.Add(card);
                }
            }

            dock.Children.Add(new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = body });
            Child = dock;
        }

        private UIElement BuildControl(string type, string key, Dictionary<string, object> item)
        {
            if (type == "bool")
            {
                bool def = JsonHelper.GetBool(item, "default", true);
                bool cur = _cfg.ContainsKey(key) ? JsonHelper.GetBool(_cfg, key, def) : def;
                var btn = UiFactory.MakeButton(cur ? "已开启" : "已关闭", cur ? Theme.SuccessBg : Theme.ForcedBg, cur ? Theme.SuccessFg : Theme.ForcedFg, true, 15, 6.5, null, null, 16, 14);
                btn.VerticalAlignment = VerticalAlignment.Center;
                btn.Click += (s, e) =>
                {
                    bool next = !JsonHelper.GetBool(_cfg, key, def);
                    _cfg[key] = next;
                    btn.Content = next ? "已开启" : "已关闭";
                    btn.Background = AppMeta.Brush(next ? Theme.SuccessBg : Theme.ForcedBg);
                    btn.Foreground = AppMeta.Brush(next ? Theme.SuccessFg : Theme.ForcedFg);
                    Save();
                };
                return btn;
            }
            if (type == "select")
            {
                var opts = JsonHelper.EnsureList(item, "options").OfType<Dictionary<string, object>>().ToList();
                string def = JsonHelper.GetStr(item, "default");
                string cur = _cfg.ContainsKey(key) ? JsonHelper.GetStr(_cfg, key, def) : def;
                var cb = new ComboBox { Width = 160, FontFamily = UiFactory.MainFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center };
                int selIdx = 0;
                for (int i = 0; i < opts.Count; i++)
                {
                    string v = JsonHelper.GetStr(opts[i], "value");
                    string l = JsonHelper.GetStr(opts[i], "label", v);
                    cb.Items.Add(new ComboBoxItem { Content = l, Tag = v });
                    if (v == cur) selIdx = i;
                }
                if (cb.Items.Count > 0) cb.SelectedIndex = selIdx;
                cb.SelectionChanged += (s, e) =>
                {
                    var ci = cb.SelectedItem as ComboBoxItem;
                    if (ci != null) { _cfg[key] = ci.Tag.ToString(); Save(); }
                };
                return cb;
            }
            if (type == "slider")
            {
                double min = JsonHelper.GetDouble(item, "min", 0);
                double max = JsonHelper.GetDouble(item, "max", 10);
                double step = JsonHelper.GetDouble(item, "step", 1);
                if (step <= 0) step = 1;
                if (max < min) max = min;
                string suffix = JsonHelper.GetStr(item, "suffix");
                double def = JsonHelper.GetDouble(item, "default", min);
                double cur = _cfg.ContainsKey(key) ? JsonHelper.GetDouble(_cfg, key, def) : def;
                Func<double, double> snap = v => Math.Max(min, Math.Min(max, min + Math.Round((v - min) / step) * step));
                cur = snap(cur);
                Func<double, string> fmt = v => v.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture) + suffix;

                var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                var slider = new Slider
                {
                    Minimum = min, Maximum = max, Value = cur, Width = 180,
                    TickFrequency = step, SmallChange = step, LargeChange = step * 2,
                    IsSnapToTickEnabled = true, VerticalAlignment = VerticalAlignment.Center
                };
                var valText = new TextBlock
                {
                    Text = fmt(cur), FontFamily = UiFactory.MonoFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                    Foreground = AppMeta.Brush(Theme.PrimaryDark), HorizontalAlignment = HorizontalAlignment.Center
                };
                var valPill = new Border
                {
                    Background = AppMeta.Brush(Theme.TonalBg), CornerRadius = new CornerRadius(10),
                    Padding = new Thickness(10, 2.5, 10, 2.5), Margin = new Thickness(10, 0, 0, 0),
                    MinWidth = 52, VerticalAlignment = VerticalAlignment.Center, Child = valText
                };
                double saved = cur;
                Action commit = () =>
                {
                    double v = snap(slider.Value);
                    if (Math.Abs(v - saved) < 1e-9) return;
                    saved = v;
                    _cfg[key] = v;
                    Save();
                };
                slider.ValueChanged += (s, e) => valText.Text = fmt(snap(slider.Value));
                slider.PreviewMouseLeftButtonUp += (s, e) => commit();
                slider.LostMouseCapture += (s, e) => commit();
                slider.KeyUp += (s, e) => commit();
                sp.Children.Add(slider);
                sp.Children.Add(valPill);
                return sp;
            }
            if (type == "multiselect")
            {
                var opts = JsonHelper.EnsureList(item, "options").OfType<Dictionary<string, object>>().ToList();
                var chosen = new HashSet<string>();
                if (_cfg.ContainsKey(key))
                {
                    var curList = _cfg[key] as System.Collections.IEnumerable;
                    if (curList != null && !(_cfg[key] is string))
                        foreach (var o in curList) if (o != null) chosen.Add(o.ToString());
                }
                else
                {
                    foreach (var o in JsonHelper.EnsureList(item, "default")) if (o != null) chosen.Add(o.ToString());
                }
                var wrap = new WrapPanel();
                var boxes = new List<CheckBox>();
                foreach (var opt in opts)
                {
                    string v = JsonHelper.GetStr(opt, "value");
                    var cb = new CheckBox
                    {
                        Content = JsonHelper.GetStr(opt, "label", v), Tag = v, IsChecked = chosen.Contains(v),
                        FontFamily = UiFactory.MainFont, FontSize = 12.5, Margin = new Thickness(0, 0, 14, 4)
                    };
                    boxes.Add(cb);
                    wrap.Children.Add(cb);
                }
                RoutedEventHandler onChange = (s, e) =>
                {
                    _cfg[key] = boxes.Where(b => b.IsChecked == true).Select(b => (object)b.Tag.ToString()).ToList();
                    Save();
                };
                foreach (var cb in boxes) { cb.Checked += onChange; cb.Unchecked += onChange; }
                return wrap;
            }
            if (type == "time")
            {
                string def = JsonHelper.GetStr(item, "default", "00:00");
                string cur = _cfg.ContainsKey(key) ? JsonHelper.GetStr(_cfg, key, def) : def;
                var times = new List<string>();
                for (int h = 0; h < 24; h++)
                    for (int m = 0; m < 60; m += 15)
                        times.Add(string.Format("{0:D2}:{1:D2}", h, m));
                var tb = new ComboBox { IsEditable = true, Width = 110, ItemsSource = times, Text = cur, FontFamily = UiFactory.MonoFont, FontSize = 13, VerticalAlignment = VerticalAlignment.Center };
                string saved = cur;
                Action commit = () =>
                {
                    string raw = tb.Text;
                    int minutes;
                    try { minutes = TimeDaysHelper.ParseTime(raw); }
                    catch { tb.Text = saved; return; }
                    string v = string.Format("{0:D2}:{1:D2}", minutes / 60, minutes % 60);
                    if (v == saved) return;
                    saved = v;
                    _cfg[key] = v;
                    Save();
                };
                tb.SelectionChanged += (s, e) => { if (tb.SelectedItem != null) { tb.Text = (string)tb.SelectedItem; commit(); } };
                tb.LostKeyboardFocus += (s, e) => commit();
                return tb;
            }
            if (type == "sim")
            {
                // Picks one Sim with the shared Sim picker; stored as {"id": ..., "name": ...}.
                var curRef = _cfg.ContainsKey(key) ? _cfg[key] as Dictionary<string, object> : null;
                string curName = curRef != null ? JsonHelper.GetStr(curRef, "name") : "";
                var btn = UiFactory.MakeButton(string.IsNullOrEmpty(curName) ? "选择模拟人…" : curName,
                    Theme.TonalBg, Theme.TonalFg, true, 14, 6, null, null, 16, 14);
                btn.VerticalAlignment = VerticalAlignment.Center;
                btn.Click += (s, e) =>
                {
                    var pick = SimPickerDialog.Pick(Window.GetWindow(btn), JsonHelper.GetStr(item, "label", "选择模拟人"));
                    if (pick == null) return;
                    _cfg[key] = new Dictionary<string, object> { { "id", pick.PickedId }, { "name", pick.PickedName } };
                    btn.Content = pick.PickedName;
                    Save();
                };
                return btn;
            }
            if (type == "list") return BuildList(key, item);
            if (type == "pending_list") return BuildPendingList(item);
            if (type == "bin_list") return BuildBinList(item);
            if (type == "button")
            {
                // Leaves the file named in "file" for the module, which looks for it while the game runs.
                string file = JsonHelper.GetStr(item, "file");
                var btn = UiFactory.MakeButton(JsonHelper.GetStr(item, "button"), Theme.Primary, "#FFFFFF", true, 14, 6, null, null, 16, 14);
                btn.VerticalAlignment = VerticalAlignment.Center;
                btn.Click += (s, e) =>
                {
                    if (string.IsNullOrEmpty(file) || file.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0) return;
                    bool running = ModuleManager.IsSims4Running();
                    if (running)
                        JsonHelper.SaveAtomic(Path.Combine(_modDir, file), new Dictionary<string, object> { { "open", true } });
                    string said = JsonHelper.GetStr(item, running ? "done_text" : "offline_text");
                    if (_onToast != null && !string.IsNullOrEmpty(said)) _onToast(said);
                };
                return btn;
            }
            if (type == "int" || type == "text")
            {
                string def = item.ContainsKey("default") && item["default"] != null ? item["default"].ToString() : "";
                string cur = _cfg.ContainsKey(key) && _cfg[key] != null ? _cfg[key].ToString() : def;
                var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                var tb = new TextBox { Text = cur, Width = type == "int" ? 80 : 180, Padding = new Thickness(8, 5, 8, 5), FontFamily = UiFactory.MonoFont, FontSize = 12.5 };
                var sv = UiFactory.MakeButton("应用", Theme.Primary, "#FFFFFF", true, 12, 5.5, null, null, 16, 13);
                sv.Margin = new Thickness(6, 0, 0, 0);
                sv.Click += (s, e) =>
                {
                    if (type == "int")
                    {
                        int val;
                        if (!int.TryParse(tb.Text.Trim(), out val)) return;
                        _cfg[key] = val;
                    }
                    else _cfg[key] = tb.Text;
                    Save();
                };
                sp.Children.Add(tb); sp.Children.Add(sv);
                return sp;
            }
            return null;
        }

        // ---- list: records made of Sim fields, e.g. [{"devoted": {"id","name"}, "object": {"id","name"}}] ----
        // Item options (all texts belong to the module):
        //   fields: [{"key", "type": "sim", "pick_title", "unique": true (a Sim may be used in this field only once),
        //             "not_same_as": "<other field key>"}]
        //   item_title, add_label, remove_label, empty_text, confirm_add, confirm_remove: templates where {field} is
        //   the Sim's name and {field.id} its id
        //   rows_file + item_key: a file the module writes ({"items": {"<item_key>": [{"label","value","percent"?}]}});
        //   rows with "percent" are drawn as progress bars. rows_pending_text shows while a record has no rows yet.

        private static string FillTemplate(string t, Dictionary<string, object> rec)
        {
            if (string.IsNullOrEmpty(t) || rec == null) return t ?? "";
            foreach (var kv in rec)
            {
                var r = kv.Value as Dictionary<string, object>;
                if (r == null) continue;
                t = t.Replace("{" + kv.Key + ".id}", JsonHelper.GetStr(r, "id"));
                t = t.Replace("{" + kv.Key + "}", JsonHelper.GetStr(r, "name"));
            }
            return t;
        }

        private static long? RefId(Dictionary<string, object> rec, string field)
        {
            var r = rec != null && rec.ContainsKey(field) ? rec[field] as Dictionary<string, object> : null;
            return r == null ? null : JsonHelper.GetLongNullable(r, "id");
        }

        private UIElement BuildList(string key, Dictionary<string, object> item)
        {
            var fields = JsonHelper.EnsureList(item, "fields").OfType<Dictionary<string, object>>()
                .Where(f => JsonHelper.GetStr(f, "type", "sim") == "sim" && !string.IsNullOrEmpty(JsonHelper.GetStr(f, "key"))).ToList();
            var outer = new StackPanel();
            var addBtn = UiFactory.MakeButton(JsonHelper.GetStr(item, "add_label", "＋"), Theme.Primary, "#FFFFFF", true, 14, 5, null, null, 16, 14);
            addBtn.HorizontalAlignment = HorizontalAlignment.Left;
            addBtn.Margin = new Thickness(0, 0, 0, 8);
            var listHost = new StackPanel();
            outer.Children.Add(addBtn);
            outer.Children.Add(listHost);
            string rowsFile = JsonHelper.GetStr(item, "rows_file");
            string rowsPath = string.IsNullOrEmpty(rowsFile) || rowsFile.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0
                ? null : Path.Combine(_modDir, rowsFile);

            Func<List<Dictionary<string, object>>> records = () =>
                JsonHelper.EnsureList(_cfg, key).OfType<Dictionary<string, object>>().ToList();

            Action render = null;
            render = () =>
            {
                Dictionary<string, object> rowsByKey = null;
                if (rowsPath != null && File.Exists(rowsPath))
                {
                    try { rowsByKey = JsonHelper.EnsureDict(JsonHelper.LoadDict(rowsPath), "items"); } catch { }
                }
                listHost.Children.Clear();
                var recs = records();
                if (recs.Count == 0)
                {
                    string empty = JsonHelper.GetStr(item, "empty_text");
                    if (!string.IsNullOrEmpty(empty))
                        listHost.Children.Add(new TextBlock
                        {
                            Text = empty, FontFamily = UiFactory.MainFont, FontSize = 12, TextWrapping = TextWrapping.Wrap,
                            Foreground = AppMeta.Brush(Theme.InkSecondary)
                        });
                    return;
                }
                foreach (var rec in recs)
                {
                    var captured = rec;
                    var recCard = new Border
                    {
                        Background = AppMeta.Brush(Theme.GlassWell), CornerRadius = new CornerRadius(12),
                        Padding = new Thickness(13, 9, 11, 9), Margin = new Thickness(0, 0, 0, 7)
                    };
                    var dock = new DockPanel();
                    var rm = UiFactory.MakeButton(JsonHelper.GetStr(item, "remove_label", "✕"), Theme.DangerBg, Theme.DangerFg, false, 10, 4, Theme.DangerBorder, null, 16, 12);
                    rm.FontSize = 11.5;
                    rm.VerticalAlignment = VerticalAlignment.Top;
                    rm.Click += (s, e) =>
                    {
                        string q = FillTemplate(JsonHelper.GetStr(item, "confirm_remove"), captured);
                        if (!string.IsNullOrEmpty(q) && SimKitMessage.Show(Window.GetWindow(rm), q, JsonHelper.GetStr(_meta, "name"),
                                MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes)
                            return;
                        JsonHelper.EnsureList(_cfg, key).Remove(captured);
                        Save();
                        render();
                    };
                    DockPanel.SetDock(rm, Dock.Right);
                    dock.Children.Add(rm);
                    var info = new StackPanel { Margin = new Thickness(0, 0, 10, 0) };
                    info.Children.Add(new TextBlock
                    {
                        Text = FillTemplate(JsonHelper.GetStr(item, "item_title"), rec), FontFamily = UiFactory.MainFont, FontSize = 13,
                        FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary), TextWrapping = TextWrapping.Wrap
                    });
                    string rk = FillTemplate(JsonHelper.GetStr(item, "item_key"), rec);
                    var rows = rowsByKey != null && rowsByKey.ContainsKey(rk) ? rowsByKey[rk] as System.Collections.IEnumerable : null;
                    var rowList = rows == null ? new List<Dictionary<string, object>>() : rows.OfType<Dictionary<string, object>>().ToList();
                    if (rowList.Count == 0)
                    {
                        string pending = JsonHelper.GetStr(item, "rows_pending_text");
                        if (!string.IsNullOrEmpty(pending))
                            info.Children.Add(new TextBlock
                            {
                                Text = pending, FontFamily = UiFactory.MainFont, FontSize = 11.5, TextWrapping = TextWrapping.Wrap,
                                Foreground = AppMeta.Brush(Theme.InkMuted), Margin = new Thickness(0, 4, 0, 0)
                            });
                    }
                    foreach (var r in rowList)
                    {
                        bool bar = r.ContainsKey("percent") && r["percent"] != null;
                        var line = new DockPanel { Margin = new Thickness(0, 6, 0, bar ? 3 : 0) };
                        if (!bar)
                        {
                            var val = new TextBlock
                            {
                                Text = JsonHelper.GetStr(r, "value"), FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                                Foreground = AppMeta.Brush(Theme.InkPrimary), Margin = new Thickness(10, 0, 0, 0)
                            };
                            DockPanel.SetDock(val, Dock.Right);
                            line.Children.Add(val);
                        }
                        line.Children.Add(new TextBlock
                        {
                            Text = JsonHelper.GetStr(r, "label"), FontFamily = UiFactory.MainFont, FontSize = 12,
                            Foreground = AppMeta.Brush(Theme.InkSecondary), TextWrapping = TextWrapping.Wrap
                        });
                        info.Children.Add(line);
                        if (bar) info.Children.Add(MiniPanelWindow.MakeBar(JsonHelper.GetDouble(r, "percent", 0), JsonHelper.GetStr(r, "value")));
                    }
                    dock.Children.Add(info);
                    recCard.Child = dock;
                    listHost.Children.Add(recCard);
                }
            };

            addBtn.Click += (s, e) =>
            {
                var owner = Window.GetWindow(addBtn);
                var rec = new Dictionary<string, object>();
                foreach (var f in fields)
                {
                    string fk = JsonHelper.GetStr(f, "key");
                    var taken = new HashSet<long>();
                    if (JsonHelper.GetBool(f, "unique", false))
                        foreach (var other in records()) { long? id = RefId(other, fk); if (id.HasValue) taken.Add(id.Value); }
                    string sameAs = JsonHelper.GetStr(f, "not_same_as");
                    long? avoid = string.IsNullOrEmpty(sameAs) ? null : RefId(rec, sameAs);
                    var pick = SimPickerDialog.Pick(owner, FillTemplate(JsonHelper.GetStr(f, "pick_title", JsonHelper.GetStr(f, "label", fk)), rec), sim =>
                    {
                        long? id = JsonHelper.GetLongNullable(sim, "id");
                        return id.HasValue && !taken.Contains(id.Value) && (!avoid.HasValue || avoid.Value != id.Value);
                    });
                    if (pick == null) return;
                    rec[fk] = new Dictionary<string, object> { { "id", pick.PickedId }, { "name", pick.PickedName } };
                }
                string q = FillTemplate(JsonHelper.GetStr(item, "confirm_add"), rec);
                if (!string.IsNullOrEmpty(q) && SimKitMessage.Show(owner, q, JsonHelper.GetStr(_meta, "name"),
                        MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes)
                    return;
                JsonHelper.EnsureList(_cfg, key).Add(rec);
                Save();
                render();
            };

            render();
            if (rowsPath != null)
            {
                // Rebuild only when the module rewrote its rows file, so buttons are not replaced under the mouse.
                DateTime lastWrite = File.Exists(rowsPath) ? File.GetLastWriteTimeUtc(rowsPath) : DateTime.MinValue;
                _liveRefreshers.Add(() =>
                {
                    DateTime w = File.Exists(rowsPath) ? File.GetLastWriteTimeUtc(rowsPath) : DateTime.MinValue;
                    if (w == lastWrite) return;
                    lastWrite = w;
                    render();
                });
            }
            return outer;
        }

        // ---- pending_list: what the module does when the game closes (see ModuleManager.PlannedByModule) ----
        // Item options: remove_label, empty_text
        private UIElement BuildPendingList(Dictionary<string, object> item)
        {
            string owner = JsonHelper.GetStr(_meta, "id");
            var host = new StackPanel();
            string shown = null;
            Action refresh = null;
            refresh = () =>
            {
                var planned = ModuleManager.PlannedByModule(_modDir, owner);
                // Rebuild only when the list changed, so buttons are not replaced under the mouse.
                string now = string.Join("|", planned.Select(a => JsonHelper.GetStr(a, "item") + JsonHelper.GetStr(a, "image")).ToArray());
                if (now == shown) return;
                shown = now;
                host.Children.Clear();
                if (planned.Count == 0)
                {
                    host.Children.Add(new TextBlock
                    {
                        Text = JsonHelper.GetStr(item, "empty_text"), FontFamily = UiFactory.MainFont, FontSize = 12,
                        TextWrapping = TextWrapping.Wrap, Foreground = AppMeta.Brush(Theme.InkSecondary)
                    });
                    return;
                }
                bool pictures = HasPictures(planned);
                foreach (var a in planned)
                {
                    string id = JsonHelper.GetStr(a, "item");
                    host.Children.Add(BuildFileRow(a, JsonHelper.GetStr(a, "desc"), pictures,
                        FileButton(JsonHelper.GetStr(item, "remove_label", "✕"), true, () => { ModuleManager.CancelPlanned(_modDir, owner, id); refresh(); })));
                }
            };
            try { refresh(); } catch { }
            _liveRefreshers.Add(refresh);
            return host;
        }

        // ---- bin_list: files a module has moved out of the way, which can be put back or deleted for good ----
        // Item options: file (json with "items": [{id, title, text, path, restore_to, time, image, image_mask}]), keep_days,
        // days_text, restore_label, restored_text, delete_label, delete_confirm, deleted_text, empty_text.
        // Only the files are touched: the module drops entries whose file is gone by itself.
        private UIElement BuildBinList(Dictionary<string, object> item)
        {
            string owner = JsonHelper.GetStr(_meta, "id");
            string listPath = Path.Combine(_modDir, Path.GetFileName(JsonHelper.GetStr(item, "file")));
            var host = new StackPanel();
            string shown = null;
            Action refresh = null;
            refresh = () =>
            {
                var planned = new HashSet<string>(ModuleManager.PlannedByModule(_modDir, owner).Select(a => JsonHelper.GetStr(a, "item")));
                var files = (File.Exists(listPath) ? JsonHelper.EnsureList(JsonHelper.LoadDict(listPath), "items") : new List<object>())
                    .OfType<Dictionary<string, object>>()
                    .Where(a => !planned.Contains(JsonHelper.GetStr(a, "id")) && File.Exists(JsonHelper.GetStr(a, "path"))).ToList();
                string now = string.Join("|", files.Select(a => JsonHelper.GetStr(a, "id") + JsonHelper.GetStr(a, "image")).ToArray());
                if (now == shown) return;
                shown = now;
                host.Children.Clear();
                if (files.Count == 0)
                {
                    host.Children.Add(new TextBlock
                    {
                        Text = JsonHelper.GetStr(item, "empty_text"), FontFamily = UiFactory.MainFont, FontSize = 12,
                        TextWrapping = TextWrapping.Wrap, Foreground = AppMeta.Brush(Theme.InkSecondary)
                    });
                    return;
                }
                bool pictures = HasPictures(files);
                foreach (var a in files)
                {
                    string path = JsonHelper.GetStr(a, "path"), target = JsonHelper.GetStr(a, "restore_to"), title = JsonHelper.GetStr(a, "title");
                    string desc = JsonHelper.GetStr(a, "text");
                    int keep = JsonHelper.GetInt(item, "keep_days");
                    if (keep > 0)
                    {
                        var since = new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc).AddSeconds(JsonHelper.GetDouble(a, "time"));
                        var made = File.GetCreationTimeUtc(path);
                        if (made > since) since = made;
                        int left = Math.Max(0, (int)Math.Ceiling((since.AddDays(keep) - DateTime.UtcNow).TotalDays));
                        desc += (desc == "" ? "" : " · ") + JsonHelper.GetStr(item, "days_text", "{0}").Replace("{0}", left.ToString());
                    }
                    var restore = FileButton(JsonHelper.GetStr(item, "restore_label"), false, () =>
                    {
                        PutBack(path, target);
                        refresh();
                        if (_onToast != null) _onToast(JsonHelper.GetStr(item, "restored_text"));
                    });
                    var delete = FileButton(JsonHelper.GetStr(item, "delete_label"), true, () =>
                    {
                        if (SimKitMessage.Show(Window.GetWindow(this), JsonHelper.GetStr(item, "delete_confirm").Replace("{0}", title),
                            JsonHelper.GetStr(item, "delete_label"), MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
                        if (File.Exists(path))
                        {
                            File.SetAttributes(path, FileAttributes.Normal);
                            File.Delete(path);
                        }
                        refresh();
                        if (_onToast != null) _onToast(JsonHelper.GetStr(item, "deleted_text"));
                    });
                    host.Children.Add(BuildFileRow(a, desc, pictures, restore, delete));
                }
            };
            try { refresh(); } catch { }
            _liveRefreshers.Add(refresh);
            return host;
        }

        /// <summary>Moves a file back to where it was; beside the file that has taken its place since, if there is one.</summary>
        private static void PutBack(string path, string target)
        {
            string dir = Path.GetDirectoryName(target), name = Path.GetFileNameWithoutExtension(target), ext = Path.GetExtension(target);
            Directory.CreateDirectory(dir);
            for (int n = 2; File.Exists(target); n++) target = Path.Combine(dir, name + " (" + n + ")" + ext);
            File.Move(path, target);
        }

        private static bool HasPictures(List<Dictionary<string, object>> files)
        {
            return files.Any(a => !string.IsNullOrEmpty(JsonHelper.GetStr(a, "image")));
        }

        private Button FileButton(string text, bool danger, Action onClick)
        {
            var btn = UiFactory.MakeButton(text, danger ? Theme.DangerBg : Theme.TonalBg, danger ? Theme.DangerFg : Theme.TonalFg,
                false, 10, 4, danger ? Theme.DangerBorder : null, null, 16, 12);
            btn.FontSize = 11.5;
            btn.VerticalAlignment = VerticalAlignment.Center;
            btn.Click += (s, e) =>
            {
                try { onClick(); }
                catch (Exception ex) { if (_onToast != null) _onToast(ex.Message); }
            };
            return btn;
        }

        /// <summary>One file of a list: its picture if any in the list has one, title and description, and the buttons on the right.</summary>
        private UIElement BuildFileRow(Dictionary<string, object> a, string desc, bool pictures, params Button[] buttons)
        {
            var dock = new DockPanel();
            var right = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            foreach (var b in buttons)
            {
                if (right.Children.Count > 0) b.Margin = new Thickness(7, 0, 0, 0);
                right.Children.Add(b);
            }
            DockPanel.SetDock(right, Dock.Right);
            dock.Children.Add(right);
            if (pictures)
            {
                string path = JsonHelper.GetStr(a, "image");
                ImageSource source;
                if (!_pictures.TryGetValue(path, out source))
                    _pictures[path] = source = LoadPicture(path, JsonHelper.GetStr(a, "image_mask"));
                var pic = new Image
                {
                    Width = 56, Height = 56, Stretch = Stretch.Uniform, Margin = new Thickness(0, 0, 11, 0),
                    VerticalAlignment = VerticalAlignment.Center, Source = source
                };
                RenderOptions.SetBitmapScalingMode(pic, BitmapScalingMode.HighQuality);
                DockPanel.SetDock(pic, Dock.Left);
                dock.Children.Add(pic);
            }
            var info = new StackPanel { Margin = new Thickness(0, 0, 10, 0), VerticalAlignment = VerticalAlignment.Center };
            info.Children.Add(new TextBlock
            {
                Text = JsonHelper.GetStr(a, "title"), FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), TextWrapping = TextWrapping.Wrap
            });
            info.Children.Add(new TextBlock
            {
                Text = desc, FontFamily = UiFactory.MainFont, FontSize = 11.5,
                Foreground = AppMeta.Brush(Theme.InkSecondary), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 0, 0)
            });
            dock.Children.Add(info);
            return new Border
            {
                Background = AppMeta.Brush(Theme.GlassWell), CornerRadius = new CornerRadius(12), Child = dock,
                Padding = new Thickness(13, 9, 11, 9), Margin = new Thickness(0, 0, 0, 7)
            };
        }

        /// <summary>A picture file, see-through where the optional mask picture (same size, grey) is dark. Null if unreadable.</summary>
        private static ImageSource LoadPicture(string path, string maskPath)
        {
            try
            {
                if (string.IsNullOrEmpty(path) || !File.Exists(path)) return null;
                BitmapSource img = ReadPicture(path);
                try
                {
                    if (!string.IsNullOrEmpty(maskPath) && File.Exists(maskPath))
                    {
                        BitmapSource mask = new FormatConvertedBitmap(ReadPicture(maskPath), PixelFormats.Gray8, null, 0);
                        int w = img.PixelWidth, h = img.PixelHeight;
                        if (mask.PixelWidth == w && mask.PixelHeight == h)
                        {
                            var colour = new byte[w * h * 4];
                            var alpha = new byte[w * h];
                            new FormatConvertedBitmap(img, PixelFormats.Bgra32, null, 0).CopyPixels(colour, w * 4, 0);
                            mask.CopyPixels(alpha, w, 0);
                            for (int i = 0; i < alpha.Length; i++) colour[i * 4 + 3] = alpha[i];
                            img = BitmapSource.Create(w, h, 96, 96, PixelFormats.Bgra32, null, colour, w * 4);
                            img.Freeze();
                        }
                    }
                }
                catch { }
                return img;
            }
            catch { return null; }
        }

        private static BitmapSource ReadPicture(string path)
        {
            // From memory, so the file stays free for the module to remove
            return BitmapFrame.Create(new MemoryStream(File.ReadAllBytes(path)), BitmapCreateOptions.IgnoreColorProfile, BitmapCacheOption.OnLoad);
        }

        private void Save()
        {
            JsonHelper.SaveAtomic(_cfgPath, _cfg);
            if (_onToast != null) _onToast("已保存并同步至游戏");
        }
    }
}
