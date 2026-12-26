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
            double padH = 14, double padV = 6, string borderHex = null, string iconName = null, double iconSize = 18, double radius = 12)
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
            bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(radius));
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
            trigHover.Setters.Add(new Setter(UIElement.OpacityProperty, 0.86, "bd"));
            tpl.Triggers.Add(trigHover);
            var trigPress = new Trigger { Property = Button.IsPressedProperty, Value = true };
            trigPress.Setters.Add(new Setter(UIElement.OpacityProperty, 0.72, "bd"));
            tpl.Triggers.Add(trigPress);
            var trigDis = new Trigger { Property = UIElement.IsEnabledProperty, Value = false };
            trigDis.Setters.Add(new Setter(UIElement.OpacityProperty, 0.42, "bd"));
            tpl.Triggers.Add(trigDis);
            btn.Template = tpl;

            if (!string.IsNullOrEmpty(iconName))
            {
                var sp = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                var img = IconStore.Get(iconName);
                if (img != null)
                {
                    var imgEl = new Image
                    {
                        Source = img, Width = iconSize, Height = iconSize,
                        Margin = new Thickness(0, 0, 7, 0),
                        VerticalAlignment = VerticalAlignment.Center
                    };
                    RenderOptions.SetBitmapScalingMode(imgEl, BitmapScalingMode.HighQuality);
                    sp.Children.Add(imgEl);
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
            GlassHelper.ConfigureWindowChrome(w, false);
            w.SizeToContent = SizeToContent.Height;
            w.Width = width;
            w.WindowStartupLocation = WindowStartupLocation.CenterOwner;
            w.ResizeMode = ResizeMode.NoResize;
            w.ShowInTaskbar = false;

            var outer = new Border
            {
                Background = Theme.ModalVeil(false)
            };

            w.SourceInitialized += (s, e) =>
            {
                bool acrylic = GlassHelper.ApplyAcrylicBackdrop(w);
                outer.Background = Theme.ModalVeil(acrylic);
            };

            var root = new DockPanel();
            var hdr = new Border
            {
                Background = AppMeta.Brush(Theme.GlassHeader),
                Padding = new Thickness(20, 14, 14, 14)
            };
            hdr.MouseLeftButtonDown += (s, e) => { if (e.ButtonState == MouseButtonState.Pressed) w.DragMove(); };

            var hdrDock = new DockPanel();
            var closeBtn = MakeButton("✕", Theme.GlassGhostBtn, Theme.InkSecondary, true, 9, 4, Theme.BorderSoft, null, 16, 12);
            closeBtn.IsCancel = true;
            closeBtn.Click += (s, e) => w.Close();
            DockPanel.SetDock(closeBtn, Dock.Right);
            hdrDock.Children.Add(closeBtn);
            hdrDock.Children.Add(new TextBlock
            {
                Text = titleText, FontFamily = MainFont, FontSize = 14.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center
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

    /// <summary>
    /// Message pop-up in the panel's own frosted style. Same call shape and results as MessageBox.Show.
    /// </summary>
    public class SimKitMessage : Window
    {
        private MessageBoxResult _result;

        public static MessageBoxResult Show(Window owner, string text, string caption,
            MessageBoxButton buttons = MessageBoxButton.OK, MessageBoxImage image = MessageBoxImage.None)
        {
            var dlg = new SimKitMessage(owner, text, caption, buttons, image);
            dlg.ShowDialog();
            return dlg._result;
        }

        private SimKitMessage(Window owner, string text, string caption, MessageBoxButton buttons, MessageBoxImage image)
        {
            if (owner != null && owner.IsLoaded) Owner = owner;
            bool yesNo = buttons == MessageBoxButton.YesNo || buttons == MessageBoxButton.YesNoCancel;
            // Closing with ✕ or Esc counts as "No" / "Cancel", like dismissing the Windows box.
            _result = buttons == MessageBoxButton.YesNoCancel ? MessageBoxResult.Cancel
                : yesNo ? MessageBoxResult.No
                : buttons == MessageBoxButton.OKCancel ? MessageBoxResult.Cancel : MessageBoxResult.OK;

            var stack = new StackPanel { Margin = new Thickness(20, 16, 20, 16) };
            var row = new DockPanel();
            string glyph = null, bg = null, fg = null;
            if (image == MessageBoxImage.Error || image == MessageBoxImage.Warning) { glyph = "!"; bg = Theme.DangerBg; fg = Theme.DangerFg; }
            else if (image == MessageBoxImage.Question) { glyph = "?"; bg = Theme.TonalBg; fg = Theme.TonalFg; }
            else if (image == MessageBoxImage.Information) { glyph = "i"; bg = Theme.TonalBg; fg = Theme.TonalFg; }
            if (glyph != null)
            {
                var badge = new Border
                {
                    Width = 30, Height = 30, CornerRadius = new CornerRadius(15), Background = AppMeta.Brush(bg),
                    Margin = new Thickness(0, 0, 12, 0), VerticalAlignment = VerticalAlignment.Top,
                    Child = new TextBlock
                    {
                        Text = glyph, FontFamily = UiFactory.MainFont, FontSize = 15, FontWeight = FontWeights.Bold,
                        Foreground = AppMeta.Brush(fg), HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center
                    }
                };
                DockPanel.SetDock(badge, Dock.Left);
                row.Children.Add(badge);
            }
            row.Children.Add(new TextBlock
            {
                Text = text ?? "", FontFamily = UiFactory.MainFont, FontSize = 13, TextWrapping = TextWrapping.Wrap,
                Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center, LineHeight = 20
            });
            stack.Children.Add(row);

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 18, 0, 0) };
            Action<string, MessageBoxResult, bool> addBtn = (label, res, primary) =>
            {
                var b = primary
                    ? UiFactory.MakeButton(label, Theme.Primary, "#FFFFFF", true, 20, 7, null, null, 16, 16)
                    : UiFactory.MakeButton(label, Theme.GlassGhostBtn, Theme.InkSecondary, false, 16, 7, Theme.BorderCard, null, 16, 16);
                b.Margin = new Thickness(8, 0, 0, 0);
                if (primary) b.IsDefault = true;
                b.Click += (s, e) => { _result = res; Close(); };
                foot.Children.Add(b);
            };
            if (yesNo)
            {
                addBtn("否", MessageBoxResult.No, false);
                if (buttons == MessageBoxButton.YesNoCancel) addBtn("取消", MessageBoxResult.Cancel, false);
                addBtn("是", MessageBoxResult.Yes, true);
            }
            else
            {
                if (buttons == MessageBoxButton.OKCancel) addBtn("取消", MessageBoxResult.Cancel, false);
                addBtn("确定", MessageBoxResult.OK, true);
            }
            stack.Children.Add(foot);

            UiFactory.MakeModalShell(this, string.IsNullOrEmpty(caption) ? "SimKit" : caption, stack, 420);
            if (Owner == null) WindowStartupLocation = WindowStartupLocation.CenterScreen;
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
                Foreground = AppMeta.Brush(Theme.InkSecondary), Margin = new Thickness(0, 0, 0, 8)
            });

            _box = new TextBox
            {
                Text = initial ?? "", FontFamily = UiFactory.MainFont, FontSize = 13,
                Padding = new Thickness(11, 8, 11, 8)
            };
            stack.Children.Add(_box);

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 16, 0, 0) };
            var cancel = UiFactory.MakeButton("取消", Theme.GlassGhostBtn, Theme.InkSecondary, false, 16, 7, Theme.BorderCard, null, 16, 16);
            cancel.IsCancel = true;
            cancel.Margin = new Thickness(0, 0, 8, 0);
            cancel.Click += (s, e) => { DialogResult = false; Close(); };
            var ok = UiFactory.MakeButton("确定", Theme.Primary, "#FFFFFF", true, 20, 7, null, null, 16, 16);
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
        public string ResultAutonomyKind { get; private set; }
        public bool ResultAutonomyOn { get; private set; }
        public string ResultSwitchKey { get; private set; }
        public bool ResultSwitchOn { get; private set; }

        private string _selectedTask;
        private readonly List<TaskMeta> _tasks = AppMeta.Tasks;
        private bool _autonomyOn;
        private readonly string _initExistingMode;
        private readonly bool? _initExistingCarry;
        private bool _carryUserTouched;
        private readonly Dictionary<string, object> _schedAuto;
        private readonly Dictionary<string, Button> _taskButtons = new Dictionary<string, Button>();
        private readonly ComboBox _startBox;
        private readonly ComboBox _endBox;
        private readonly Dictionary<int, CheckBox> _dayChecks = new Dictionary<int, CheckBox>();
        private readonly Button _btnRequire;
        private readonly Button _btnSuggest;
        private readonly TextBlock _autoHint;
        private readonly CheckBox _carryOverBox;
        private readonly TextBlock _carryHint;
        private readonly CheckBox _banCookQuickBox;

        public BlockEditorWindow(Window owner, Dictionary<string, object> schedAuto, Dictionary<string, object> existing = null)
        {
            Owner = owner;
            _schedAuto = schedAuto ?? new Dictionary<string, object>();
            _selectedTask = existing != null ? JsonHelper.GetStr(existing, "task", "eat") : "eat";
            _initExistingMode = existing != null ? JsonHelper.GetStr(existing, "mode", "") : "";
            _initExistingCarry = (existing != null && existing.ContainsKey("carry_over"))
                ? (bool?)JsonHelper.GetBool(existing, "carry_over", false)
                : null;
            _carryUserTouched = _initExistingCarry.HasValue;
            string initStart = existing != null ? JsonHelper.GetStr(existing, "start", "08:00") : "08:00";
            string initEnd = existing != null ? JsonHelper.GetStr(existing, "end", "09:00") : "09:00";
            var initDays = existing != null && existing.ContainsKey("days")
                ? TimeDaysHelper.ParseDays(existing["days"])
                : new HashSet<int> { 0, 1, 2, 3, 4, 5, 6 };

            var stack = new StackPanel { Margin = new Thickness(20, 14, 20, 18) };
            stack.Children.Add(SectionLabel("1. 选择活动类型"));
            var taskRow = new WrapPanel { Margin = new Thickness(0, 6, 0, 12) };
            foreach (var tm in _tasks)
            {
                var key = tm.Key;
                var b = UiFactory.MakeButton(tm.Label, Theme.GlassSubCard, Theme.InkPrimary, true, 13, 7, Theme.BorderSubCard, tm.IconName, 20, 14);
                b.Margin = new Thickness(0, 0, 8, 6);
                b.Click += (s, e) => SelectTask(key, false);
                _taskButtons[key] = b;
                taskRow.Children.Add(b);
            }
            stack.Children.Add(taskRow);

            stack.Children.Add(SectionLabel("2. 本活动自主性与延续规则（每个活动时段独立生效）"));
            var autoRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 7, 0, 4) };
            _btnRequire = UiFactory.MakeButton("强制执行（到点必须做）", Theme.GlassSubCard, Theme.InkPrimary, true, 14, 7, Theme.BorderSubCard, null, 16, 14);
            _btnRequire.Margin = new Thickness(0, 0, 10, 0);
            _btnRequire.Click += (s, e) => SetAutonomyChoice(false);

            _btnSuggest = UiFactory.MakeButton("建议执行（按需自主决定）", Theme.GlassSubCard, Theme.InkPrimary, true, 14, 7, Theme.BorderSubCard, null, 16, 14);
            _btnSuggest.Click += (s, e) => SetAutonomyChoice(true);

            autoRow.Children.Add(_btnRequire);
            autoRow.Children.Add(_btnSuggest);
            stack.Children.Add(autoRow);

            _autoHint = new TextBlock
            {
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary),
                TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 3, 0, 6)
            };
            stack.Children.Add(_autoHint);

            _carryOverBox = new CheckBox
            {
                Content = "允许活动延续到时段外",
                FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary),
                Margin = new Thickness(0, 4, 0, 2)
            };
            _carryOverBox.Click += (s, e) => { _carryUserTouched = true; UpdateCarryHint(); };
            stack.Children.Add(_carryOverBox);

            _carryHint = new TextBlock
            {
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary),
                TextWrapping = TextWrapping.Wrap, Margin = new Thickness(24, 0, 0, 8)
            };
            stack.Children.Add(_carryHint);

            _banCookQuickBox = new CheckBox
            {
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.WarnFg),
                Margin = new Thickness(0, 0, 0, 10)
            };
            stack.Children.Add(_banCookQuickBox);

            SelectTask(_selectedTask, true);

            stack.Children.Add(SectionLabel("3. 时间范围（24小时制，结束早于开始表示跨夜）"));
            var times = new List<string>();
            for (int h = 0; h < 24; h++)
                for (int m = 0; m < 60; m += 15)
                    times.Add(string.Format("{0:D2}:{1:D2}", h, m));

            var timeRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 8, 0, 12) };
            timeRow.Children.Add(new TextBlock { Text = "开始：", FontFamily = UiFactory.MainFont, FontSize = 13, VerticalAlignment = VerticalAlignment.Center });
            _startBox = new ComboBox { IsEditable = true, Width = 110, ItemsSource = times, Text = initStart, FontFamily = UiFactory.MonoFont, FontSize = 13, Margin = new Thickness(4, 0, 20, 0) };
            timeRow.Children.Add(_startBox);
            timeRow.Children.Add(new TextBlock { Text = "结束：", FontFamily = UiFactory.MainFont, FontSize = 13, VerticalAlignment = VerticalAlignment.Center });
            _endBox = new ComboBox { IsEditable = true, Width = 110, ItemsSource = times, Text = initEnd, FontFamily = UiFactory.MonoFont, FontSize = 13, Margin = new Thickness(4, 0, 0, 0) };
            timeRow.Children.Add(_endBox);
            stack.Children.Add(timeRow);

            stack.Children.Add(SectionLabel("4. 重复日期"));
            var presetRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 6, 0, 8) };
            var presets = new[] {
                Tuple.Create("每天", new[] { 0, 1, 2, 3, 4, 5, 6 }),
                Tuple.Create("工作日", new[] { 1, 2, 3, 4, 5 }),
                Tuple.Create("周末", new[] { 0, 6 })
            };
            foreach (var p in presets)
            {
                var set = new HashSet<int>(p.Item2);
                var pb = UiFactory.MakeButton(p.Item1, Theme.GlassSubCard, Theme.InkSecondary, false, 12, 4, Theme.BorderSubCard, null, 16, 12);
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

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 4, 0, 0) };
            var cancel = UiFactory.MakeButton("取消", Theme.GlassGhostBtn, Theme.InkSecondary, false, 18, 7, Theme.BorderCard, null, 16, 16);
            cancel.IsCancel = true;
            cancel.Margin = new Thickness(0, 0, 10, 0);
            cancel.Click += (s, e) => { DialogResult = false; Close(); };
            var save = UiFactory.MakeButton("保存时段", Theme.Primary, "#FFFFFF", true, 22, 7, null, null, 16, 16);
            save.IsDefault = true;
            save.Click += OnSave;
            foot.Children.Add(cancel);
            foot.Children.Add(save);
            stack.Children.Add(foot);

            UiFactory.MakeModalShell(this, existing != null ? "编辑活动时段" : "添加活动时段", stack, 560);
        }

        private static TextBlock SectionLabel(string t)
        {
            return new TextBlock { Text = t, FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary) };
        }

        private void SelectTask(string key, bool isInitial)
        {
            _selectedTask = key;
            foreach (var tm in _tasks)
            {
                Button b = _taskButtons[tm.Key];
                if (tm.Key == key)
                {
                    b.Background = AppMeta.Brush(tm.Bg);
                    b.Foreground = AppMeta.Brush(tm.Accent);
                    b.BorderBrush = AppMeta.Brush(tm.Accent);
                    b.BorderThickness = new Thickness(1.8);
                }
                else
                {
                    b.Background = AppMeta.Brush(Theme.GlassSubCard);
                    b.Foreground = AppMeta.Brush(Theme.InkPrimary);
                    b.BorderBrush = AppMeta.Brush(Theme.BorderSubCard);
                    b.BorderThickness = new Thickness(1);
                }
            }
            if (isInitial)
            {
                bool initAuto;
                if (_initExistingMode == "require") initAuto = false;
                else if (_initExistingMode == "suggest") initAuto = true;
                else initAuto = JsonHelper.GetBool(_schedAuto, AppMeta.GetTask(key).Kind, true);
                SetAutonomyChoice(initAuto);
                if (_initExistingCarry.HasValue)
                    _carryOverBox.IsChecked = _initExistingCarry.Value;
                else
                    _carryOverBox.IsChecked = DefaultCarryFor(key, initAuto);
            }
            else
            {
                SetAutonomyChoice(_autonomyOn);
                if (!_carryUserTouched)
                    _carryOverBox.IsChecked = DefaultCarryFor(key, _autonomyOn);
            }
            UpdateCarryHint();
            var meta = AppMeta.GetTask(key);
            bool hasSwitch = !string.IsNullOrEmpty(SwitchKeyOf(meta));
            _banCookQuickBox.Visibility = hasSwitch ? Visibility.Visible : Visibility.Collapsed;
            if (hasSwitch)
            {
                _banCookQuickBox.Content = meta.SwitchLabel ?? "同时禁止自主做饭与吃优格/麦片等一切速食（强制吃饭只吃现成餐盘或冰箱剩菜）";
                _banCookQuickBox.IsChecked = !JsonHelper.GetBool(_schedAuto, SwitchKeyOf(meta), true);
            }
        }

        private static string SwitchKeyOf(TaskMeta meta)
        {
            // Older schedules modules do not list their activities
            return meta.SwitchKey ?? (meta.Hints.Count == 0 && meta.Key == "eat" ? "cooking" : null);
        }

        private bool DefaultCarryFor(string taskKey, bool autoOn)
        {
            return autoOn
                ? JsonHelper.GetBool(_schedAuto, "carry_over", true)
                : JsonHelper.GetBool(_schedAuto, "required_carry", false);
        }

        private void UpdateCarryHint()
        {
            if (_carryHint == null || _carryOverBox == null) return;
            bool on = _carryOverBox.IsChecked == true;
            string hint;
            string hintKey = (_autonomyOn ? "suggest" : "require") + (on ? "_carry" : "_window");
            if (AppMeta.GetTask(_selectedTask).Hints.TryGetValue(hintKey, out hint))
            {
                _carryHint.Text = hint;
                _carryHint.Foreground = AppMeta.Brush(on ? Theme.PrimaryDark : Theme.InkSecondary);
                return;
            }
            bool isSleep = _selectedTask == "sleep";
            if (on)
            {
                if (_autonomyOn)
                {
                    _carryHint.Text = isSleep
                        ? "已开启：若时段结束时仍在睡觉不会打断；若错过时段且精力低于 80%，空闲时会补觉（精力 ≥80% 自动跳过，平时困了仍可自由休息）。"
                        : "已开启：若本时段因故遗忘未做（如错过洗澡），空闲时会自动补做（卫生/饱食度 ≥80% 时自动跳过）。";
                }
                else
                {
                    _carryHint.Text = isSleep
                        ? "已开启：若起床时间到了还没睡完，不会强行叫醒，会继续睡到模拟人自己选择起床（醒来后模组不会在时段外重新强制睡觉）。"
                        : "已开启：若时段结束时强制活动尚未完成，不会强行中断，会继续直到结束（其余时间仍禁止自主进行）。";
                }
                _carryHint.Foreground = AppMeta.Brush(Theme.PrimaryDark);
            }
            else
            {
                _carryHint.Text = _autonomyOn
                    ? (isSleep
                        ? "已关闭：时段结束后模组不再提醒，平时困了模拟人仍可自由选择休息。"
                        : "已关闭：若本时段因故错过，时段结束后模组不再提醒补做（不影响模拟人自己自主选择）。")
                    : "已关闭：强制活动会在活动时间段结束时立即强制停止。";
                _carryHint.Foreground = AppMeta.Brush(Theme.InkSecondary);
            }
        }

        private void SetAutonomyChoice(bool autoOn)
        {
            _autonomyOn = autoOn;
            if (!autoOn)
            {
                _btnRequire.Background = AppMeta.Brush(Theme.ForcedBg);
                _btnRequire.Foreground = AppMeta.Brush(Theme.ForcedFg);
                _btnRequire.BorderBrush = AppMeta.Brush(Theme.Primary);
                _btnRequire.BorderThickness = new Thickness(1.8);

                _btnSuggest.Background = AppMeta.Brush(Theme.GlassSubCard);
                _btnSuggest.Foreground = AppMeta.Brush(Theme.InkSecondary);
                _btnSuggest.BorderBrush = AppMeta.Brush(Theme.BorderSubCard);
                _btnSuggest.BorderThickness = new Thickness(1);
            }
            else
            {
                _btnSuggest.Background = AppMeta.Brush(Theme.SuccessBg);
                _btnSuggest.Foreground = AppMeta.Brush(Theme.SuccessFg);
                _btnSuggest.BorderBrush = AppMeta.Brush(Theme.SuccessFg);
                _btnSuggest.BorderThickness = new Thickness(1.8);

                _btnRequire.Background = AppMeta.Brush(Theme.GlassSubCard);
                _btnRequire.Foreground = AppMeta.Brush(Theme.InkSecondary);
                _btnRequire.BorderBrush = AppMeta.Brush(Theme.BorderSubCard);
                _btnRequire.BorderThickness = new Thickness(1);
            }
            var meta = AppMeta.GetTask(_selectedTask);
            var item = AppMeta.AutonomyItems.FirstOrDefault(a => a.Key == meta.Kind);
            string hint;
            if (!meta.Hints.TryGetValue(autoOn ? "suggest" : "require", out hint))
                hint = item != null ? (autoOn ? item.DescOn : item.DescOff) : "";
            _autoHint.Text = hint;
            _autoHint.Foreground = AppMeta.Brush(autoOn ? Theme.InkSecondary : Theme.ForcedFg);
            if (!_carryUserTouched && _carryOverBox != null)
                _carryOverBox.IsChecked = DefaultCarryFor(_selectedTask, autoOn);
            UpdateCarryHint();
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
                SimKitMessage.Show(this, ex.Message, "时间格式错误", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            var picked = new HashSet<int>(_dayChecks.Where(kv => kv.Value.IsChecked == true).Select(kv => kv.Key));
            if (picked.Count == 0)
            {
                SimKitMessage.Show(this, "请至少选择一天。", "提示", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            var block = new Dictionary<string, object>
            {
                { "task", _selectedTask },
                { "start", TimeDaysHelper.FmtTime(sMin) },
                { "end", TimeDaysHelper.FmtTime(eMin) },
                { "mode", _autonomyOn ? "suggest" : "require" },
                { "carry_over", _carryOverBox.IsChecked == true }
            };
            if (picked.SetEquals(new[] { 1, 2, 3, 4, 5 })) block["days"] = "weekdays";
            else if (picked.SetEquals(new[] { 0, 6 })) block["days"] = "weekends";
            else if (picked.Count < 7)
                block["days"] = new[] { 1, 2, 3, 4, 5, 6, 0 }.Where(d => picked.Contains(d)).Select(d => (object)AppMeta.DayKeys[d]).ToList();

            ResultBlock = block;
            ResultAutonomyKind = AppMeta.GetTask(_selectedTask).Kind;
            ResultAutonomyOn = _autonomyOn;
            ResultSwitchKey = SwitchKeyOf(AppMeta.GetTask(_selectedTask));
            ResultSwitchOn = _banCookQuickBox.IsChecked != true;
            DialogResult = true;
            Close();
        }
    }

    public class SettingsWindow : Window
    {
        public Dictionary<string, object> ResultSchedSettings { get; private set; }
        public string ResultHotkey { get; private set; }
        public string ResultLanguage { get; private set; }
        public bool ResultAutoUpdate { get; private set; }
        private readonly ComboBox _langBox;
        private readonly ComboBox _hotkey;
        private readonly ComboBox _every;
        private readonly ComboBox _giveUp;
        private readonly CheckBox _autoUpdateBox;

        public SettingsWindow(Window owner, Dictionary<string, object> schedCur, string curHotkey, string curLang, bool curAutoUpdate)
        {
            Owner = owner;
            var stack = new StackPanel { Margin = new Thickness(20, 14, 20, 18) };

            var grid = new Grid { Margin = new Thickness(0, 0, 0, 12) };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(195) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            for (int i = 0; i < 4; i++) grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(38) });

            _langBox = new ComboBox { FontFamily = UiFactory.MainFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center };
            int langIdx = 0;
            for (int i = 0; i < AppMeta.Languages.Length; i++)
            {
                var l = AppMeta.Languages[i];
                _langBox.Items.Add(new ComboBoxItem { Content = l.Item2, Tag = l.Item1 });
                if (string.Equals(l.Item1, curLang, StringComparison.OrdinalIgnoreCase)) langIdx = i;
            }
            _langBox.SelectedIndex = langIdx;

            _hotkey = new ComboBox { ItemsSource = AppMeta.Hotkeys, SelectedItem = curHotkey, FontFamily = UiFactory.MonoFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center };
            if (_hotkey.SelectedItem == null) _hotkey.SelectedIndex = 0;
            _every = new ComboBox { ItemsSource = new[] { 1, 2, 5, 10 }, SelectedItem = JsonHelper.GetInt(schedCur, "check_every_sim_minutes", 1), FontFamily = UiFactory.MonoFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center };
            if (_every.SelectedItem == null) _every.SelectedIndex = 0;
            _giveUp = new ComboBox { ItemsSource = new[] { 3, 5, 6, 8, 10, 12 }, SelectedItem = JsonHelper.GetInt(schedCur, "give_up_after_failed_attempts", 6), FontFamily = UiFactory.MonoFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center };
            if (_giveUp.SelectedItem == null) _giveUp.SelectedIndex = 2;

            AddRow(grid, 0, "游戏内通知与菜单语言：", _langBox);
            AddRow(grid, 1, "游戏内唤起面板快捷键：", _hotkey);
            AddRow(grid, 2, "日程检查频率（模拟分钟）：", _every);
            AddRow(grid, 3, "失败最大重试次数：", _giveUp);
            stack.Children.Add(grid);

            _autoUpdateBox = new CheckBox
            {
                Content = "打开面板且联网时，自动更新已安装的正式版模组、核心与面板",
                IsChecked = curAutoUpdate,
                FontFamily = UiFactory.MainFont, FontSize = 12.5, Foreground = AppMeta.Brush(Theme.InkPrimary),
                Margin = new Thickness(0, 2, 0, 10)
            };
            stack.Children.Add(_autoUpdateBox);

            stack.Children.Add(new TextBlock
            {
                Text = "提示：「在餐桌吃饭」「优先睡床」等活动行为偏好已独立放在日程表模块的「活动设置」页签中。",
                FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary),
                TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 14)
            });

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
            var cancel = UiFactory.MakeButton("取消", Theme.GlassGhostBtn, Theme.InkSecondary, false, 18, 7, Theme.BorderCard, null, 16, 16);
            cancel.IsCancel = true;
            cancel.Margin = new Thickness(0, 0, 10, 0);
            cancel.Click += (s, e) => { DialogResult = false; Close(); };
            var save = UiFactory.MakeButton("保存全局设置", Theme.Primary, "#FFFFFF", true, 22, 7, null, null, 16, 16);
            save.IsDefault = true;
            save.Click += (s, e) =>
            {
                var selLang = _langBox.SelectedItem as ComboBoxItem;
                ResultLanguage = selLang != null ? selLang.Tag.ToString() : "zh_cn";
                ResultHotkey = (_hotkey.SelectedItem ?? "ctrl+shift+m").ToString();
                ResultAutoUpdate = _autoUpdateBox.IsChecked == true;
                ResultSchedSettings = new Dictionary<string, object>
                {
                    { "language", ResultLanguage },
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

            UiFactory.MakeModalShell(this, "SimKit 全局设置", stack, 480);
        }

        private static void AddRow(Grid g, int row, string label, UIElement ctrl)
        {
            var tb = new TextBlock { Text = label, FontFamily = UiFactory.MainFont, FontSize = 12.5, VerticalAlignment = VerticalAlignment.Center, Foreground = AppMeta.Brush(Theme.InkSecondary) };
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
                FontFamily = UiFactory.MainFont, FontSize = 12.5, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), Margin = new Thickness(0, 0, 0, 6)
            });

            _urlsBox = new TextBox
            {
                Text = string.Join(Environment.NewLine, curUrls),
                AcceptsReturn = true, Height = 96, FontFamily = UiFactory.MonoFont, FontSize = 11.5,
                Padding = new Thickness(10, 7, 10, 7),
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto
            };
            stack.Children.Add(_urlsBox);

            stack.Children.Add(new TextBlock
            {
                Text = "可选：GitHub 下载加速前缀（如直连流畅请留空，例如 https://ghfast.top/）：",
                FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), Margin = new Thickness(0, 12, 0, 6)
            });
            _proxyBox = new TextBox
            {
                Text = curProxy ?? "", FontFamily = UiFactory.MonoFont, FontSize = 12,
                Padding = new Thickness(10, 7, 10, 7)
            };
            stack.Children.Add(_proxyBox);

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 16, 0, 0) };
            var reset = UiFactory.MakeButton("恢复默认源", Theme.TonalBg, Theme.TonalFg, false, 14, 7, Theme.TonalBorder, null, 16, 16);
            reset.Margin = new Thickness(0, 0, 8, 0);
            reset.Click += (s, e) => { _urlsBox.Text = string.Join(Environment.NewLine, AppMeta.DefaultCatalogUrls); _proxyBox.Text = ""; };

            var cancel = UiFactory.MakeButton("取消", Theme.GlassGhostBtn, Theme.InkSecondary, false, 16, 7, Theme.BorderCard, null, 16, 16);
            cancel.IsCancel = true;
            cancel.Margin = new Thickness(0, 0, 8, 0);
            cancel.Click += (s, e) => { DialogResult = false; Close(); };

            var save = UiFactory.MakeButton("保存更新源", Theme.Primary, "#FFFFFF", true, 20, 7, null, null, 16, 16);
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
