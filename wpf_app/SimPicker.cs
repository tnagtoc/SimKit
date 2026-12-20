using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;

namespace SimKitPanel
{
    /// <summary>The latest SimKit_live.json the panel read (kept by MainWindow), for components that list Sims.</summary>
    public static class LiveData
    {
        public static Dictionary<string, object> Current = new Dictionary<string, object>();

        public static List<Dictionary<string, object>> Sims()
        {
            return JsonHelper.EnsureList(Current, "sims").OfType<Dictionary<string, object>>().ToList();
        }

        public static string AgeCn(string rawAge)
        {
            string k = (rawAge ?? "").Trim().ToLowerInvariant().Replace("_", "").Replace(" ", "");
            switch (k)
            {
                case "infant": return "婴儿";
                case "toddler": return "幼儿";
                case "child": return "儿童";
                case "teen": return "青少年";
                case "youngadult": return "青年";
                case "adult": return "成年";
                case "elder": return "老年";
                default: return rawAge ?? "";
            }
        }
    }

    /// <summary>
    /// Reusable Sim picker: lists the Sims the game reports (active household + Sims on the lot), with a search box.
    /// Use SimPickerDialog.Pick(owner, title, filter) -> picked Sim or null.
    /// </summary>
    public class SimPickerDialog : Window
    {
        public long PickedId { get; private set; }
        public string PickedName { get; private set; }

        private readonly StackPanel _list = new StackPanel();
        private readonly TextBox _search;
        private readonly Func<Dictionary<string, object>, bool> _filter;

        public static SimPickerDialog Pick(Window owner, string title, Func<Dictionary<string, object>, bool> filter = null)
        {
            var dlg = new SimPickerDialog(owner, title, filter);
            return dlg.ShowDialog() == true ? dlg : null;
        }

        private SimPickerDialog(Window owner, string title, Func<Dictionary<string, object>, bool> filter)
        {
            if (owner != null && owner.IsLoaded) Owner = owner;
            _filter = filter;
            var stack = new StackPanel { Margin = new Thickness(18, 14, 18, 16) };
            _search = new TextBox { FontFamily = UiFactory.MainFont, FontSize = 13, Padding = new Thickness(11, 8, 11, 8) };
            _search.TextChanged += (s, e) => Render();
            stack.Children.Add(new TextBlock
            {
                Text = "搜索名字：", FontFamily = UiFactory.MainFont, FontSize = 12, Foreground = AppMeta.Brush(Theme.InkSecondary),
                Margin = new Thickness(0, 0, 0, 6)
            });
            stack.Children.Add(_search);
            stack.Children.Add(new Border
            {
                Background = AppMeta.Brush(Theme.GlassWell), CornerRadius = new CornerRadius(14), Margin = new Thickness(0, 10, 0, 0),
                Child = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, MaxHeight = 360, Content = _list }
            });
            _list.Margin = new Thickness(8);

            var foot = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 14, 0, 0) };
            var cancel = UiFactory.MakeButton("取消", Theme.GlassGhostBtn, Theme.InkSecondary, false, 16, 7, Theme.BorderCard, null, 16, 16);
            cancel.Click += (s, e) => { DialogResult = false; Close(); };
            foot.Children.Add(cancel);
            stack.Children.Add(foot);

            UiFactory.MakeModalShell(this, title, stack, 420);
            if (Owner == null) WindowStartupLocation = WindowStartupLocation.CenterScreen;
            Render();
            Loaded += (s, e) => _search.Focus();
        }

        private void Render()
        {
            _list.Children.Clear();
            string q = (_search.Text ?? "").Trim().ToLowerInvariant();
            var sims = LiveData.Sims();
            int shown = 0;
            foreach (var s in sims)
            {
                long? id = JsonHelper.GetLongNullable(s, "id");
                if (!id.HasValue) continue;
                if (_filter != null && !_filter(s)) continue;
                string name = JsonHelper.GetStr(s, "name", "?");
                if (q.Length > 0 && !name.ToLowerInvariant().Contains(q)) continue;
                shown++;
                string meta = LiveData.AgeCn(JsonHelper.GetStr(s, "age")) + (JsonHelper.GetBool(s, "in_household", false) ? " · 本家庭" : "");
                var btn = new Button
                {
                    Background = AppMeta.Brush(Theme.GlassSubCard), BorderThickness = new Thickness(0), Cursor = System.Windows.Input.Cursors.Hand,
                    HorizontalContentAlignment = HorizontalAlignment.Stretch, Padding = new Thickness(12, 8, 12, 8), Margin = new Thickness(0, 0, 0, 6)
                };
                var row = new DockPanel();
                var metaTb = new TextBlock { Text = meta, FontFamily = UiFactory.MainFont, FontSize = 11.5, Foreground = AppMeta.Brush(Theme.InkSecondary), VerticalAlignment = VerticalAlignment.Center };
                DockPanel.SetDock(metaTb, Dock.Right);
                row.Children.Add(metaTb);
                row.Children.Add(new TextBlock { Text = name, FontFamily = UiFactory.MainFont, FontSize = 13, FontWeight = FontWeights.SemiBold, Foreground = AppMeta.Brush(Theme.InkPrimary) });
                btn.Content = row;
                long pid = id.Value;
                string pname = name;
                btn.Click += (se, e) => { PickedId = pid; PickedName = pname; DialogResult = true; Close(); };
                var tpl = new ControlTemplate(typeof(Button));
                var bd = new FrameworkElementFactory(typeof(Border));
                bd.SetValue(Border.CornerRadiusProperty, new CornerRadius(11));
                bd.SetValue(Border.BackgroundProperty, new TemplateBindingExtension(Button.BackgroundProperty));
                bd.SetValue(Border.PaddingProperty, new TemplateBindingExtension(Button.PaddingProperty));
                var cp = new FrameworkElementFactory(typeof(ContentPresenter));
                cp.SetValue(ContentPresenter.HorizontalAlignmentProperty, HorizontalAlignment.Stretch);
                bd.AppendChild(cp);
                tpl.VisualTree = bd;
                btn.Template = tpl;
                _list.Children.Add(btn);
            }
            if (shown == 0)
            {
                _list.Children.Add(new TextBlock
                {
                    Text = sims.Count == 0 ? "进入游戏生活模式后，家庭成员和在场的模拟市民会出现在这里。" : "没有符合条件的模拟市民。",
                    FontFamily = UiFactory.MainFont, FontSize = 12, Foreground = AppMeta.Brush(Theme.InkMuted),
                    TextWrapping = TextWrapping.Wrap, TextAlignment = TextAlignment.Center, Margin = new Thickness(6, 18, 6, 18)
                });
            }
        }
    }
}
