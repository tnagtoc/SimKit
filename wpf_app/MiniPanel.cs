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
    /// A row with "percent" is drawn as a progress bar with "value" written on it. A module rewrites its file every few
    /// seconds while it has something to show; files older than StaleSeconds are ignored. When no file has rows the
    /// window hides itself and comes back on its own.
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
        }

        /// <summary>Rows written more than this many seconds ago are ignored (the game is closed or the module stopped).</summary>
        public const double StaleSeconds = 15;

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
                if (unixNow - JsonHelper.GetDouble(d, "updated_at", 0) > StaleSeconds) continue;
                var rows = JsonHelper.EnsureList(d, "rows").OfType<Dictionary<string, object>>().ToList();
                if (rows.Count == 0) continue;
                sections++;
                if (sections > 1) _body.Children.Add(new Border { Height = 8 });
                foreach (var r in rows)
                {
                    _body.Children.Add(new TextBlock
                    {
                        Text = JsonHelper.GetStr(r, "label"), FontFamily = UiFactory.MainFont, FontSize = 11.5,
                        Foreground = AppMeta.Brush(Theme.InkSecondary), TextTrimming = TextTrimming.CharacterEllipsis,
                        Margin = new Thickness(0, 2, 0, 3)
                    });
                    if (r.ContainsKey("percent") && r["percent"] != null)
                        _body.Children.Add(MakeBar(JsonHelper.GetDouble(r, "percent", 0), JsonHelper.GetStr(r, "value")));
                    else
                        _body.Children.Add(new TextBlock
                        {
                            Text = JsonHelper.GetStr(r, "value"), FontFamily = UiFactory.MainFont, FontSize = 12, FontWeight = FontWeights.SemiBold,
                            Foreground = AppMeta.Brush(Theme.InkPrimary)
                        });
                }
            }
            // Nothing to show right now: the window stays out of the way until a module has something again.
            if (sections == 0) { if (IsVisible) Hide(); }
            else if (!IsVisible) Show();
        }

        /// <summary>Progress bar with its number written on it.</summary>
        public static UIElement MakeBar(double percent, string text)
        {
            double pct = Math.Max(0, Math.Min(100, percent));
            var g = new Grid { Height = 16, Margin = new Thickness(0, 0, 0, 2) };
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(pct, GridUnitType.Star) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(100 - pct, GridUnitType.Star) });
            var bg = new Border { CornerRadius = new CornerRadius(8), Background = AppMeta.Brush("#66E8B8CE") };
            Grid.SetColumnSpan(bg, 2);
            g.Children.Add(bg);
            g.Children.Add(new Border { CornerRadius = new CornerRadius(8), Background = AppMeta.Brush(Theme.Primary) });
            var tb = new TextBlock
            {
                Text = string.IsNullOrEmpty(text) ? Math.Round(pct) + "" : text, FontFamily = UiFactory.MainFont, FontSize = 10.5,
                FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary),
                HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center
            };
            Grid.SetColumnSpan(tb, 2);
            g.Children.Add(tb);
            return g;
        }
    }
}
