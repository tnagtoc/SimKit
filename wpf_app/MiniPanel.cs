using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;

namespace SimKitPanel
{
    /// <summary>
    /// Small always-on-top window. Any module can show lines in it by writing SimKit_mini_&lt;module&gt;.json in the
    /// Mods folder: {"title": "...", "updated_at": unix seconds, "rows": [{"label": "...", "value": "...", "percent": 0-100}]}.
    /// "percent" is optional and draws a bar under the row.
    /// </summary>
    public class MiniPanelWindow : Window
    {
        private readonly string _modDir;
        private readonly StackPanel _body = new StackPanel();
        private readonly DispatcherTimer _timer;
        private readonly Action<double, double> _onMoved;

        public MiniPanelWindow(string modDir, double left, double top, Action onClosedByUser, Action<double, double> onMoved)
        {
            _modDir = modDir;
            _onMoved = onMoved;
            Title = "SimKit 迷你面板";
            Topmost = true;
            ShowInTaskbar = false;
            GlassHelper.ConfigureWindowChrome(this, false);
            SizeToContent = SizeToContent.Height;
            Width = 270;
            ResizeMode = ResizeMode.NoResize;
            if (!double.IsNaN(left) && !double.IsNaN(top) && left > -10000 && top > -10000)
            {
                WindowStartupLocation = WindowStartupLocation.Manual;
                Left = left;
                Top = top;
            }
            else
            {
                WindowStartupLocation = WindowStartupLocation.Manual;
                Left = SystemParameters.WorkArea.Right - Width - 24;
                Top = SystemParameters.WorkArea.Top + 24;
            }

            var outer = new Border { Background = Theme.ModalVeil(false), CornerRadius = new CornerRadius(14) };
            SourceInitialized += (s, e) =>
            {
                bool acrylic = GlassHelper.ApplyAcrylicBackdrop(this);
                outer.Background = Theme.ModalVeil(acrylic);
            };

            var root = new DockPanel();
            var hdr = new Border { Background = AppMeta.Brush(Theme.GlassHeader), Padding = new Thickness(12, 7, 8, 7) };
            hdr.MouseLeftButtonDown += (s, e) => { if (e.ButtonState == MouseButtonState.Pressed) DragMove(); };
            var hdrDock = new DockPanel();
            var closeBtn = UiFactory.MakeButton("✕", Theme.GlassGhostBtn, Theme.InkSecondary, true, 7, 2, Theme.BorderSoft, null, 16, 10);
            closeBtn.FontSize = 10.5;
            closeBtn.Click += (s, e) => { Close(); if (onClosedByUser != null) onClosedByUser(); };
            DockPanel.SetDock(closeBtn, Dock.Right);
            hdrDock.Children.Add(closeBtn);
            hdrDock.Children.Add(new TextBlock
            {
                Text = "SimKit 迷你面板", FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                Foreground = AppMeta.Brush(Theme.InkPrimary), VerticalAlignment = VerticalAlignment.Center
            });
            hdr.Child = hdrDock;
            DockPanel.SetDock(hdr, Dock.Top);
            root.Children.Add(hdr);
            _body.Margin = new Thickness(12, 8, 12, 10);
            root.Children.Add(_body);
            outer.Child = root;
            Content = outer;

            LocationChanged += (s, e) => { if (_onMoved != null) _onMoved(Left, Top); };
            _timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
            _timer.Tick += (s, e) => Refresh();
            _timer.Start();
            Closed += (s, e) => _timer.Stop();
            Refresh();
        }

        public void Refresh()
        {
            _body.Children.Clear();
            double unixNow = (DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalSeconds;
            int sections = 0;
            string[] files;
            try { files = Directory.GetFiles(_modDir, "SimKit_mini_*.json"); }
            catch { files = new string[0]; }
            foreach (var f in files.OrderBy(x => x))
            {
                Dictionary<string, object> d;
                try { d = JsonHelper.LoadDict(f); } catch { continue; }
                double updated = JsonHelper.GetDouble(d, "updated_at", 0);
                if (unixNow - updated > 86400) continue;
                var rows = JsonHelper.EnsureList(d, "rows").OfType<Dictionary<string, object>>().ToList();
                if (rows.Count == 0) continue;
                sections++;
                bool stale = unixNow - updated > 60;
                _body.Children.Add(new TextBlock
                {
                    Text = JsonHelper.GetStr(d, "title", Path.GetFileNameWithoutExtension(f)) + (stale ? "（游戏未在运行）" : ""),
                    FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.SemiBold,
                    Foreground = AppMeta.Brush(Theme.PrimaryDark), Margin = new Thickness(0, sections > 1 ? 8 : 0, 0, 4)
                });
                foreach (var r in rows)
                {
                    var line = new DockPanel { Margin = new Thickness(0, 2, 0, 0) };
                    var val = new TextBlock
                    {
                        Text = JsonHelper.GetStr(r, "value"), FontFamily = UiFactory.MainFont, FontSize = 11.5, FontWeight = FontWeights.SemiBold,
                        Foreground = AppMeta.Brush(stale ? Theme.InkMuted : Theme.InkPrimary), Margin = new Thickness(8, 0, 0, 0)
                    };
                    DockPanel.SetDock(val, Dock.Right);
                    line.Children.Add(val);
                    line.Children.Add(new TextBlock
                    {
                        Text = JsonHelper.GetStr(r, "label"), FontFamily = UiFactory.MainFont, FontSize = 11.5,
                        Foreground = AppMeta.Brush(Theme.InkSecondary), TextTrimming = TextTrimming.CharacterEllipsis
                    });
                    _body.Children.Add(line);
                    if (r.ContainsKey("percent") && r["percent"] != null)
                    {
                        double pct = Math.Max(0, Math.Min(100, JsonHelper.GetDouble(r, "percent", 0)));
                        var track = new Grid { Height = 5, Margin = new Thickness(0, 3, 0, 2) };
                        track.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(pct, GridUnitType.Star) });
                        track.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(100 - pct, GridUnitType.Star) });
                        var bg = new Border { CornerRadius = new CornerRadius(3), Background = AppMeta.Brush("#66E8B8CE") };
                        Grid.SetColumnSpan(bg, 2);
                        track.Children.Add(bg);
                        track.Children.Add(new Border { CornerRadius = new CornerRadius(3), Background = AppMeta.Brush(Theme.Primary) });
                        _body.Children.Add(track);
                    }
                }
            }
            if (sections == 0)
            {
                _body.Children.Add(new TextBlock
                {
                    Text = "暂无内容。安装并启用会显示在这里的模块（例如「挚爱」）后，进入游戏即可看到。",
                    FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkMuted), TextWrapping = TextWrapping.Wrap
                });
            }
        }
    }
}
