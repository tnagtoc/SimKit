using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Effects;

namespace SimKitPanel
{
    public static class UiFactory
    {
        public static FontFamily MainFont = new FontFamily("Microsoft YaHei UI, Segoe UI");
        public static FontFamily MonoFont = new FontFamily("Consolas, Courier New");

        public static Button MakeButton(string text, string bgHex, string fgHex, bool bold = false,
            double padH = 14, double padV = 6, string borderHex = null, string iconName = null, double iconSize = 18)
        {
            var btn = new Button
            {
                Cursor = Cursors.Hand,
                FontFamily = MainFont,
                FontSize = 12.5,
                FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal,
                Foreground = AppMeta.Brush(fgHex),
                Background = AppMeta.Brush(bgHex),
                BorderThickness = new Thickness(borderHex != null ? 1 : 0),
                BorderBrush = borderHex != null ? AppMeta.Brush(borderHex) : Brushes.Transparent,
                Padding = new Thickness(padH, padV, padH, padV),
            };

            var tpl = new ControlTemplate(typeof(Button));
            var bd = new FrameworkElementFactory(typeof(Border));
            bd.Name = "bd";
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(8));
            bd.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
            bd.SetValue(Border.BorderBrushProperty, new TemplateBindingExtension(Button.BorderBrushProperty));
            bd.SetValue(Border.BorderThicknessProperty, new TemplateBindingExtension(Button.BorderThicknessProperty));
            bd.SetValue(Border.PaddingProperty, new TemplateBindingExtension(Button.PaddingProperty));
            var cp = new FrameworkElementFactory(typeof(ContentPresenter));
            cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Center);
            cp.SetValue(ContentPresenter.VerticalAlignmentProperty, VerticalAlignment.Center);
            bd.AppendChild(cp);
            tpl.VisualTree = bd;

            var trigHover = new Trigger { Property = UIElement.IsMouseOverProperty, Value = true };
            trigHover.Setters.Add(new Setter(UIElement.OpacityProperty, 0.88, "bd"));
            tpl.Triggers.Add(trigHover);
            var trigPress = new Trigger { Property = Button.IsPressedProperty, Value = true };
            trigPress.Setters.Add(new Setter(UIElement.OpacityProperty, 0.75, "bd"));
            tpl.Triggers.Add(trigPress);
            var trigDis = new Trigger { Property = UIElement.IsEnabledProperty, Value = false };
            trigDis.Setters.Add(new Setter(UIElement.OpacityProperty, 0.45, "bd"));
            tpl.Triggers.Add(trigDis);
            btn.Template = tpl;

            if (!string.IsNullOrEmpty(iconName))
            {
                var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                var img = IconStore.Get(iconName);
                if (img != null)
                {
                    sp.Children.Add(new Image
                    {
                        Source = img, Width = iconSize, Height = iconSize,
                        Margin = new Thickness(0, 0, 6, 0),
                        VerticalAlignment = VerticalAlignment.Center
                    });
                }
                sp.Children.Add(new TextBlock { Text = text, VerticalAlignment = VerticalAlignment.Center });
                btn.Content = sp;
            }
            else
            {
                btn.Content = text;
            }
            return btn;
        }

        public static Border MakeModalShell(Window w, string titleText, UIElement content, double width)
        {
            w.WindowStyle = WindowStyle.None;
            w.AllowsTransparency = true;
            w.Background = Brushes.Transparent;
            w.SizeToContent = SizeToContent.Height;
            w.Width = width;
            w.WindowStartupLocation = WindowStartupLocation.CenterOwner;
            w.ResizeMode = ResizeMode.NoResize;
            w.ShowInTaskbar = false;

            var outer = new Border
            {
                Margin = new Thickness(14),
                CornerRadius = new CornerRadius(14),
                Background = AppMeta.Brush("#F7F9FC"),
                BorderBrush = AppMeta.Brush("#D4DCEB"),
                BorderThickness = new Thickness(1),
                Effect = new DropShadowEffect { BlurRadius = 20, ShadowDepth = 4, Opacity = 0.22, Color = Colors.Black }
            };

            var root = new DockPanel();
            var hdr = new Border
            {
                Background = Brushes.White,
                CornerRadius = new CornerRadius(14, 14, 0, 0),
                BorderBrush = AppMeta.Brush("#E6ECF5"),
                BorderThickness = new Thickness(0, 0, 0, 1),
                Padding = new Thickness(18, 12, 12, 12)
            };
            hdr.MouseLeftButtonDown += (s, e) => { if (e.ButtonState == MouseButtonState.Pressed) w.DragMove(); };

            var hdrDock = new DockPanel();
            var closeBtn = MakeButton("✕", "#F2F4F8", "#5F6B82", true, 9, 3);
            closeBtn.IsCancel = true;
            closeBtn.Click += (s, e) => w.Close();
            DockPanel.SetDock(closeBtn, Dock.Right);
            hdrDock.Children.Add(closeBtn);
            hdrDock.Children.Add(new TextBlock
            {
                Text = titleText, FontFamily = MainFont, FontSize = 14, FontWeight = FontWeights.Bold,
                Foreground = AppMeta.Brush("#1E2433"), VerticalAlignment = VerticalAlignment.Center
            });
            hdr.Child = hdrDock;

            DockPanel.SetDock(hdr, Dock.Top);
            root.Children.Add(hdr);
            root.Children.Add(content);
            outer.Child = root;
            w.Content = outer;
            return outer;
        }
    }

    public class PromptDialog : Window
    {
        public string ResultText { get; private set; }
        private readonly TextBox _box;

        public PromptDialog(Window owner, string title, string prompt, string initial = "")
        {
            Owner = owner;
            var stack = new StackPanel { Margin = new Thickness(18, 14, 18, 16) };
            stack.Children.Add(new TextBlock
            {
                Text = prompt, FontFamily = UiFactory.MainFont, FontSize = 12.5,
                Foreground = AppMeta.Brush("#3A4458"), Margin = new Thickness(0, 0, 0, 8)
            });

            _box = new TextBox
            {
                Text = initial ?? "", FontFamily = UiFactory.MainFont, FontSize = 13,
                Padding = new Thickness(10, 7, 10, 7), Background = Brushes.White,
                BorderBrush = AppMeta.Brush("#CBD5E6"), BorderThickness = new Thickness(1)
            };
            stack.Children.Add(_box);

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 16, 0, 0) };
            var cancel = UiFactory.MakeButton("取消", "#FFFFFF", "#4B5568", false, 14, 6, "#D4DCEB");
            cancel.IsCancel = true;
            cancel.Margin = new Thickness(0, 0, 8, 0);
            cancel.Click += (s, e) => { DialogResult = false; Close(); };
            var ok = UiFactory.MakeButton("确定", "#3B6EF5", "#FFFFFF", true, 18, 6);
            ok.IsDefault = true;
            ok.Click += (s, e) => { ResultText = (_box.Text ?? "").Trim(); DialogResult = true; Close(); };
            foot.Children.Add(cancel);
            foot.Children.Add(ok);
            stack.Children.Add(foot);

            UiFactory.MakeModalShell(this, title, stack, 400);
            Loaded += (s, e) => { _box.Focus(); _box.SelectAll(); };
        }
    }

    public class BlockEditorWindow : Window
    {
        public Dictionary<string, object> ResultBlock { get; private set; }
        private string _selectedTask;
        private readonly Dictionary<string, Button> _taskButtons = new Dictionary<string, Button>();
        private readonly ComboBox _startBox;
        private readonly ComboBox _endBox;
        private readonly Dictionary<int, CheckBox> _dayChecks = new Dictionary<int, CheckBox>();

        public BlockEditorWindow(Window owner, Dictionary<string, object> existing = null)
        {
            Owner = owner;
            _selectedTask = existing != null ? JsonHelper.GetStr(existing, "task", "eat") : "eat";
            string initStart = existing != null ? JsonHelper.GetStr(existing, "start", "08:00") : "08:00";
            string initEnd = existing != null ? JsonHelper.GetStr(existing, "end", "09:00") : "09:00";
            var initDays = existing != null && existing.ContainsKey("days")
                ? TimeDaysHelper.ParseDays(existing["days"])
                : new HashSet<int> { 0, 1, 2, 3, 4, 5, 6 };

            var stack = new StackPanel { Margin = new Thickness(20, 14, 20, 18) };
            stack.Children.Add(SectionLabel("1. 选择活动类型"));
            var taskRow = new WrapPanel { Margin = new Thickness(0, 6, 0, 14) };
            foreach (var tm in AppMeta.Tasks)
            {
                var key = tm.Key;
                var b = UiFactory.MakeButton(tm.Label, "#FFFFFF", "#1E2433", true, 12, 7, "#D4DCEB", tm.IconName, 20);
                b.Margin = new Thickness(0, 0, 8, 6);
                b.Click += (s, e) => SelectTask(key);
                _taskButtons[key] = b;
                taskRow.Children.Add(b);
            }
            stack.Children.Add(taskRow);
            SelectTask(_selectedTask);

            stack.Children.Add(SectionLabel("2. 时间范围（24小时制，结束早于开始表示跨夜）"));
            var times = new List<string>();
            for (int h = 0; h < 24; h++)
                for (int m = 0; m < 60; m += 15)
                    times.Add(string.Format("{0:D2}:{1:D2}", h, m));

            var timeRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 8, 0, 14) };
            timeRow.Children.Add(new TextBlock { Text = "开始：", FontFamily = UiFactory.MainFont, FontSize = 13, VerticalAlignment = VerticalAlignment.Center });
            _startBox = new ComboBox { IsEditable = true, Width = 110, ItemsSource = times, Text = initStart, FontFamily = UiFactory.MonoFont, FontSize = 13, Margin = new Thickness(4, 0, 20, 0) };
            timeRow.Children.Add(_startBox);
            timeRow.Children.Add(new TextBlock { Text = "结束：", FontFamily = UiFactory.MainFont, FontSize = 13, VerticalAlignment = VerticalAlignment.Center });
            _endBox = new ComboBox { IsEditable = true, Width = 110, ItemsSource = times, Text = initEnd, FontFamily = UiFactory.MonoFont, FontSize = 13, Margin = new Thickness(4, 0, 0, 0) };
            timeRow.Children.Add(_endBox);
            stack.Children.Add(timeRow);

            stack.Children.Add(SectionLabel("3. 重复日期"));
            var presetRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 6, 0, 8) };
            var presets = new[] {
                Tuple.Create("每天", new[] { 0, 1, 2, 3, 4, 5, 6 }),
                Tuple.Create("工作日", new[] { 1, 2, 3, 4, 5 }),
                Tuple.Create("周末", new[] { 0, 6 })
            };
            foreach (var p in presets)
            {
                var set = new HashSet<int>(p.Item2);
                var pb = UiFactory.MakeButton(p.Item1, "#FFFFFF", "#3A4458", false, 11, 4, "#D4DCEB");
                pb.Margin = new Thickness(0, 0, 8, 0);
                pb.Click += (s, e) => { foreach (var kv in _dayChecks) kv.Value.IsChecked = set.Contains(kv.Key); };
                presetRow.Children.Add(pb);
            }
            stack.Children.Add(presetRow);

            var dayRow = new WrapPanel { Margin = new Thickness(0, 2, 0, 14) };
            foreach (int d in new[] { 1, 2, 3, 4, 5, 6, 0 })
            {
                var cb = new CheckBox
                {
                    Content = AppMeta.DayCn[d], IsChecked = initDays.Contains(d),
                    FontFamily = UiFactory.MainFont, FontSize = 12.5, Margin = new Thickness(0, 0, 12, 4),
                    VerticalContentAlignment = VerticalAlignment.Center
                };
                _dayChecks[d] = cb;
                dayRow.Children.Add(cb);
            }
            stack.Children.Add(dayRow);

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 6, 0, 0) };
            var cancel = UiFactory.MakeButton("取消", "#FFFFFF", "#4B5568", false, 16, 7, "#D4DCEB");
            cancel.IsCancel = true;
            cancel.Margin = new Thickness(0, 0, 10, 0);
            cancel.Click += (s, e) => { DialogResult = false; Close(); };
            var save = UiFactory.MakeButton("保存时段", "#3B6EF5", "#FFFFFF", true, 20, 7);
            save.IsDefault = true;
            save.Click += OnSave;
            foot.Children.Add(cancel);
            foot.Children.Add(save);
            stack.Children.Add(foot);

            UiFactory.MakeModalShell(this, existing != null ? "编辑活动时段" : "添加活动时段", stack, 520);
        }

        private static TextBlock SectionLabel(string t)
        {
            return new TextBlock { Text = t, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.Bold, Foreground = AppMeta.Brush("#1E2433") };
        }

        private void SelectTask(string key)
        {
            _selectedTask = key;
            foreach (var tm in AppMeta.Tasks)
            {
                Button b = _taskButtons[tm.Key];
                if (tm.Key == key)
                {
                    b.Background = AppMeta.Brush(tm.Bg);
                    b.Foreground = AppMeta.Brush(tm.Accent);
                    b.BorderBrush = AppMeta.Brush(tm.Accent);
                    b.BorderThickness = new Thickness(2);
                }
                else
                {
                    b.Background = Brushes.White;
                    b.Foreground = AppMeta.Brush("#1E2433");
                    b.BorderBrush = AppMeta.Brush("#D4DCEB");
                    b.BorderThickness = new Thickness(1);
                }
            }
        }

        private void OnSave(object sender, RoutedEventArgs e)
        {
            int sMin, eMin;
            try
            {
                sMin = TimeDaysHelper.ParseTime(_startBox.Text);
                eMin = TimeDaysHelper.ParseTime(_endBox.Text);
            }
            catch (Exception ex)
            {
                MessageBox.Show(this, ex.Message, "时间格式错误", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            var picked = new HashSet<int>(_dayChecks.Where(kv => kv.Value.IsChecked == true).Select(kv => kv.Key));
            if (picked.Count == 0)
            {
                MessageBox.Show(this, "请至少选择一天。", "提示", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            var block = new Dictionary<string, object>
            {
                { "task", _selectedTask },
                { "start", TimeDaysHelper.FmtTime(sMin) },
                { "end", TimeDaysHelper.FmtTime(eMin) }
            };
            if (picked.SetEquals(new[] { 1, 2, 3, 4, 5 })) block["days"] = "weekdays";
            else if (picked.SetEquals(new[] { 0, 6 })) block["days"] = "weekends";
            else if (picked.Count < 7)
                block["days"] = new[] { 1, 2, 3, 4, 5, 6, 0 }.Where(d => picked.Contains(d)).Select(d => (object)AppMeta.DayKeys[d]).ToList();

            ResultBlock = block;
            DialogResult = true;
            Close();
        }
    }

    public class SettingsWindow : Window
    {
        public Dictionary<string, object> ResultSchedSettings { get; private set; }
        public string ResultHotkey { get; private set; }
        private readonly CheckBox _eatTable;
        private readonly CheckBox _sleepBed;
        private readonly ComboBox _hotkey;
        private readonly ComboBox _every;
        private readonly ComboBox _giveUp;

        public SettingsWindow(Window owner, Dictionary<string, object> schedCur, string curHotkey)
        {
            Owner = owner;
            var stack = new StackPanel { Margin = new Thickness(20, 14, 20, 18) };

            _eatTable = new CheckBox
            {
                Content = "吃饭优先坐餐桌 (eat_at_table)",
                IsChecked = JsonHelper.GetBool(schedCur, "eat_at_table", true),
                FontFamily = UiFactory.MainFont, FontSize = 13, Margin = new Thickness(0, 0, 0, 10)
            };
            _sleepBed = new CheckBox
            {
                Content = "睡觉优先选床（有空床时禁止睡沙发/浴缸）",
                IsChecked = JsonHelper.GetBool(schedCur, "sleep_in_bed", false),
                FontFamily = UiFactory.MainFont, FontSize = 13, Margin = new Thickness(0, 0, 0, 14)
            };
            stack.Children.Add(_eatTable);
            stack.Children.Add(_sleepBed);

            var grid = new Grid { Margin = new Thickness(0, 0, 0, 14) };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(195) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            for (int i = 0; i < 3; i++) grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(36) });

            _hotkey = new ComboBox { ItemsSource = AppMeta.Hotkeys, SelectedItem = curHotkey, FontFamily = UiFactory.MonoFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center };
            if (_hotkey.SelectedItem == null) _hotkey.SelectedIndex = 0;
            _every = new ComboBox { ItemsSource = new[] { 1, 2, 5, 10 }, SelectedItem = JsonHelper.GetInt(schedCur, "check_every_sim_minutes", 1), FontFamily = UiFactory.MonoFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center };
            if (_every.SelectedItem == null) _every.SelectedIndex = 0;
            _giveUp = new ComboBox { ItemsSource = new[] { 3, 5, 6, 8, 10, 12 }, SelectedItem = JsonHelper.GetInt(schedCur, "give_up_after_failed_attempts", 6), FontFamily = UiFactory.MonoFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center };
            if (_giveUp.SelectedItem == null) _giveUp.SelectedIndex = 2;

            AddRow(grid, 0, "游戏内唤起面板快捷键：", _hotkey);
            AddRow(grid, 1, "日程检查频率（模拟分钟）：", _every);
            AddRow(grid, 2, "失败最大重试次数：", _giveUp);
            stack.Children.Add(grid);

            stack.Children.Add(new TextBlock
            {
                Text = "提示：推荐在模拟人生 4 画面设置中开启「无边框全屏」，点击小人弹出面板零闪烁，按 Esc 关闭后自动切回游戏。",
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush("#6E7B91"),
                TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 14)
            });

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
            var cancel = UiFactory.MakeButton("取消", "#FFFFFF", "#4B5568", false, 16, 7, "#D4DCEB");
            cancel.IsCancel = true;
            cancel.Margin = new Thickness(0, 0, 10, 0);
            cancel.Click += (s, e) => { DialogResult = false; Close(); };
            var save = UiFactory.MakeButton("保存设置", "#3B6EF5", "#FFFFFF", true, 20, 7);
            save.IsDefault = true;
            save.Click += (s, e) =>
            {
                ResultHotkey = (_hotkey.SelectedItem ?? "ctrl+shift+m").ToString();
                ResultSchedSettings = new Dictionary<string, object>
                {
                    { "eat_at_table", _eatTable.IsChecked == true },
                    { "sleep_in_bed", _sleepBed.IsChecked == true },
                    { "menu_hotkey", ResultHotkey },
                    { "check_every_sim_minutes", (int)(_every.SelectedItem ?? 1) },
                    { "give_up_after_failed_attempts", (int)(_giveUp.SelectedItem ?? 6) },
                };
                DialogResult = true;
                Close();
            };
            foot.Children.Add(cancel);
            foot.Children.Add(save);
            stack.Children.Add(foot);

            UiFactory.MakeModalShell(this, "SimKit 全局设置", stack, 470);
        }

        private static void AddRow(Grid g, int row, string label, UIElement ctrl)
        {
            var tb = new TextBlock { Text = label, FontFamily = UiFactory.MainFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center, Foreground = AppMeta.Brush("#3A4458") };
            Grid.SetRow(tb, row); Grid.SetColumn(tb, 0);
            Grid.SetRow(ctrl, row); Grid.SetColumn(ctrl, 1);
            g.Children.Add(tb);
            g.Children.Add(ctrl);
        }
    }

    public class UpdateSourceWindow : Window
    {
        public List<string> ResultUrls { get; private set; }
        public string ResultProxy { get; private set; }
        private readonly TextBox _urlsBox;
        private readonly TextBox _proxyBox;

        public UpdateSourceWindow(Window owner, List<string> curUrls, string curProxy)
        {
            Owner = owner;
            var stack = new StackPanel { Margin = new Thickness(20, 14, 20, 18) };
            stack.Children.Add(new TextBlock
            {
                Text = "更新源 catalog.json 地址（每行一个，按顺序自动回退备用源）：",
                FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.Bold,
                Foreground = AppMeta.Brush("#1E2433"), Margin = new Thickness(0, 0, 0, 6)
            });

            _urlsBox = new TextBox
            {
                Text = string.Join(Environment.NewLine, curUrls),
                AcceptsReturn = true, Height = 96, FontFamily = UiFactory.MonoFont, FontSize = 11.5,
                Padding = new Thickness(8, 6, 8, 6), Background = Brushes.White,
                BorderBrush = AppMeta.Brush("#CBD5E6"), BorderThickness = new Thickness(1),
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto
            };
            stack.Children.Add(_urlsBox);

            stack.Children.Add(new TextBlock
            {
                Text = "可选：GitHub 下载加速前缀（如直连流畅请留空，例如 https://ghfast.top/）：",
                FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.Bold,
                Foreground = AppMeta.Brush("#1E2433"), Margin = new Thickness(0, 12, 0, 6)
            });
            _proxyBox = new TextBox
            {
                Text = curProxy ?? "", FontFamily = UiFactory.MonoFont, FontSize = 12,
                Padding = new Thickness(8, 6, 8, 6), Background = Brushes.White,
                BorderBrush = AppMeta.Brush("#CBD5E6"), BorderThickness = new Thickness(1)
            };
            stack.Children.Add(_proxyBox);

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 16, 0, 0) };
            var reset = UiFactory.MakeButton("恢复默认源", "#FFFFFF", "#4B5568", false, 12, 6, "#D4DCEB");
            reset.Margin = new Thickness(0, 0, 8, 0);
            reset.Click += (s, e) => { _urlsBox.Text = string.Join(Environment.NewLine, AppMeta.DefaultCatalogUrls); _proxyBox.Text = ""; };

            var cancel = UiFactory.MakeButton("取消", "#FFFFFF", "#4B5568", false, 14, 6, "#D4DCEB");
            cancel.IsCancel = true;
            cancel.Margin = new Thickness(0, 0, 8, 0);
            cancel.Click += (s, e) => { DialogResult = false; Close(); };

            var save = UiFactory.MakeButton("保存更新源", "#3B6EF5", "#FFFFFF", true, 18, 6);
            save.IsDefault = true;
            save.Click += (s, e) =>
            {
                ResultUrls = _urlsBox.Text.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries)
                    .Select(u => u.Trim()).Where(u => u.StartsWith("http", StringComparison.OrdinalIgnoreCase)).ToList();
                if (ResultUrls.Count == 0) ResultUrls = AppMeta.DefaultCatalogUrls.ToList();
                ResultProxy = (_proxyBox.Text ?? "").Trim();
                DialogResult = true;
                Close();
            };
            foot.Children.Add(reset);
            foot.Children.Add(cancel);
            foot.Children.Add(save);
            stack.Children.Add(foot);

            UiFactory.MakeModalShell(this, "在线更新源与加速镜像设置", stack, 560);
        }
    }
}
