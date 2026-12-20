using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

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

        public SchemaModuleView(string modDir, Dictionary<string, object> meta, Action<string> onToast)
        {
            _meta = meta;
            _onToast = onToast;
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
                    bool controlBelow = type == "multiselect";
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

        private void Save()
        {
            JsonHelper.SaveAtomic(_cfgPath, _cfg);
            if (_onToast != null) _onToast("已保存并同步至游戏");
        }
    }
}
