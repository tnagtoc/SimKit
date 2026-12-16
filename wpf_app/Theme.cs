using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Shell;

namespace SimKitPanel
{
    /// <summary>
    /// Google Material 3 inspired minimalist frosted rose-pink design system ("Sakura Frost")
    /// with native Windows 11 hardware Acrylic blur + rounded corners and clean fallback on Windows 10.
    /// </summary>
    public static class Theme
    {
        // Primary Brand Rose (calm, refined sakura pink — never garish)
        public const string Primary = "#E85A94";
        public const string PrimaryHover = "#D94682";
        public const string PrimaryDark = "#B52762";

        // Tonal Blush Containers
        public const string TonalBg = "#FCE7F1";
        public const string TonalBorder = "#F4C2D8";
        public const string TonalFg = "#B02560";

        // Navigation Active Pill (Google M3 style)
        public const string NavActiveBg = "#FCE0ED";
        public const string NavActiveFg = "#B51E5E";
        public const string NavHoverBg = "#75FCE7F1";
        public const string NavIdleFg = "#5B4853";

        // Frosted Glass Surfaces
        public const string GlassCard = "#D6FFFFFF";
        public const string GlassSubCard = "#EBFFFFFF";
        public const string GlassHeader = "#8CFFFFFF";
        public const string GlassRail = "#A8FFFFFF";
        public const string GlassWell = "#88FFF5F9";
        public const string GlassPillBar = "#A6FFFFFF";
        public const string GlassGhostBtn = "#B8FFFFFF";

        // Delicate Rose Hairline Borders
        public const string BorderSoft = "#7AECC5D7";
        public const string BorderCard = "#96EFCDDD";
        public const string BorderSubCard = "#B8F2D6E3";
        public const string BorderAccent = "#E85A94";

        // Warm Plum-Charcoal Ink Hierarchy
        public const string InkPrimary = "#2B1F27";
        public const string InkSecondary = "#6D5865";
        public const string InkMuted = "#9A8491";

        // Semantic Soft Pastels
        public const string SuccessBg = "#E4F7EE";
        public const string SuccessFg = "#1A8759";
        public const string ForcedBg = "#FDE6EF";
        public const string ForcedFg = "#C92A62";
        public const string CarryBg = "#F3E9FF";
        public const string CarryFg = "#7A3AED";
        public const string WarnBg = "#FFF4E3";
        public const string WarnBorder = "#F5CE93";
        public const string WarnFg = "#9A5B06";
        public const string DangerBg = "#FFF0F3";
        public const string DangerBorder = "#F6C2CE";
        public const string DangerFg = "#C9354D";

        public static Brush WindowVeil(bool nativeAcrylic)
        {
            var lg = new LinearGradientBrush
            {
                StartPoint = new Point(0, 0),
                EndPoint = new Point(1, 1)
            };
            if (nativeAcrylic)
            {
                // Translucent sakura-frost veil letting live Windows 11 Acrylic blur glow through
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#A8FFF7FA"), 0.0));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#9EFFEAf3"), 0.52));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#A8FFF5F9"), 1.0));
            }
            else
            {
                // Clean airy blush-white frost fallback for older Windows builds
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FCF5F8"), 0.0));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FAEAF1"), 0.52));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FBF3F7"), 1.0));
            }
            lg.Freeze();
            return lg;
        }

        public static Brush ModalVeil(bool nativeAcrylic)
        {
            var lg = new LinearGradientBrush
            {
                StartPoint = new Point(0, 0),
                EndPoint = new Point(1, 1)
            };
            if (nativeAcrylic)
            {
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#D8FFF8FB"), 0.0));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#D2FFEDF5"), 1.0));
            }
            else
            {
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FFF9FB"), 0.0));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FCEEF5"), 1.0));
            }
            lg.Freeze();
            return lg;
        }

        public static void InstallGlobalStyles(Application app)
        {
            if (app == null) return;
            const string xaml = @"
<ResourceDictionary xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation'
                    xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml'>

  <!-- Minimalist Floating Thin ScrollBar -->
  <Style TargetType='ScrollBar'>
    <Setter Property='Width' Value='7'/>
    <Setter Property='MinWidth' Value='7'/>
    <Setter Property='Background' Value='Transparent'/>
    <Setter Property='Margin' Value='2,4,2,4'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='ScrollBar'>
          <Grid Background='Transparent'>
            <Track x:Name='PART_Track' IsDirectionReversed='True'>
              <Track.DecreaseRepeatButton>
                <RepeatButton Command='ScrollBar.PageUpCommand' Opacity='0' Focusable='False'/>
              </Track.DecreaseRepeatButton>
              <Track.Thumb>
                <Thumb>
                  <Thumb.Template>
                    <ControlTemplate TargetType='Thumb'>
                      <Border x:Name='thumbBd' CornerRadius='3.5' Background='#90D6A9BF' Margin='1,0'/>
                      <ControlTemplate.Triggers>
                        <Trigger Property='IsMouseOver' Value='True'>
                          <Setter TargetName='thumbBd' Property='Background' Value='#D8E85A94'/>
                        </Trigger>
                        <Trigger Property='IsDragging' Value='True'>
                          <Setter TargetName='thumbBd' Property='Background' Value='#FFE85A94'/>
                        </Trigger>
                      </ControlTemplate.Triggers>
                    </ControlTemplate>
                  </Thumb.Template>
                </Thumb>
              </Track.Thumb>
              <Track.IncreaseRepeatButton>
                <RepeatButton Command='ScrollBar.PageDownCommand' Opacity='0' Focusable='False'/>
              </Track.IncreaseRepeatButton>
            </Track>
          </Grid>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
    <Style.Triggers>
      <Trigger Property='Orientation' Value='Horizontal'>
        <Setter Property='Width' Value='Auto'/>
        <Setter Property='MinWidth' Value='0'/>
        <Setter Property='Height' Value='7'/>
        <Setter Property='MinHeight' Value='7'/>
      </Trigger>
    </Style.Triggers>
  </Style>

  <!-- Clean Rounded CheckBox (Sakura Pink) -->
  <Style TargetType='CheckBox'>
    <Setter Property='Cursor' Value='Hand'/>
    <Setter Property='Foreground' Value='#2B1F27'/>
    <Setter Property='VerticalContentAlignment' Value='Center'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='CheckBox'>
          <StackPanel Orientation='Horizontal' VerticalAlignment='Center' Background='Transparent'>
            <Border x:Name='box' Width='17' Height='17' CornerRadius='5'
                    Background='#EEFFFFFF' BorderBrush='#DFBACB' BorderThickness='1.5'
                    VerticalAlignment='Center' Margin='0,0,7,0'>
              <Path x:Name='checkMark' Data='M 3.2,8.2 L 6.6,11.6 L 12.8,4.6'
                    Stroke='#FFFFFF' StrokeThickness='2' StrokeStartLineCap='Round'
                    StrokeEndLineCap='Round' StrokeLineJoin='Round' Visibility='Collapsed'/>
            </Border>
            <ContentPresenter VerticalAlignment='Center' RecognizesAccessKey='True'/>
          </StackPanel>
          <ControlTemplate.Triggers>
            <Trigger Property='IsMouseOver' Value='True'>
              <Setter TargetName='box' Property='BorderBrush' Value='#E85A94'/>
            </Trigger>
            <Trigger Property='IsChecked' Value='True'>
              <Setter TargetName='box' Property='Background' Value='#E85A94'/>
              <Setter TargetName='box' Property='BorderBrush' Value='#E85A94'/>
              <Setter TargetName='checkMark' Property='Visibility' Value='Visible'/>
            </Trigger>
            <Trigger Property='IsEnabled' Value='False'>
              <Setter Property='Opacity' Value='0.45'/>
            </Trigger>
          </ControlTemplate.Triggers>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
  </Style>

  <!-- Clean Frosted Rounded TextBox -->
  <Style TargetType='TextBox'>
    <Setter Property='Foreground' Value='#2B1F27'/>
    <Setter Property='CaretBrush' Value='#E85A94'/>
    <Setter Property='SelectionBrush' Value='#F8B4D0'/>
    <Setter Property='Background' Value='#EEFFFFFF'/>
    <Setter Property='BorderBrush' Value='#E9C9D8'/>
    <Setter Property='BorderThickness' Value='1'/>
    <Setter Property='Padding' Value='10,7,10,7'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='TextBox'>
          <Border x:Name='bd' CornerRadius='10' Background='{TemplateBinding Background}'
                  BorderBrush='{TemplateBinding BorderBrush}' BorderThickness='{TemplateBinding BorderThickness}'>
            <ScrollViewer x:Name='PART_ContentHost' Margin='0' VerticalAlignment='Center'/>
          </Border>
          <ControlTemplate.Triggers>
            <Trigger Property='IsKeyboardFocused' Value='True'>
              <Setter TargetName='bd' Property='BorderBrush' Value='#E85A94'/>
              <Setter TargetName='bd' Property='BorderThickness' Value='1.5'/>
            </Trigger>
            <Trigger Property='IsMouseOver' Value='True'>
              <Setter TargetName='bd' Property='BorderBrush' Value='#E99BC0'/>
            </Trigger>
          </ControlTemplate.Triggers>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
  </Style>

  <!-- Clean Frosted Rounded ComboBox -->
  <Style TargetType='ComboBoxItem'>
    <Setter Property='Padding' Value='10,6,10,6'/>
    <Setter Property='Foreground' Value='#2B1F27'/>
    <Setter Property='Background' Value='Transparent'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='ComboBoxItem'>
          <Border x:Name='itemBd' CornerRadius='8' Background='{TemplateBinding Background}'
                  Padding='{TemplateBinding Padding}' Margin='3,1'>
            <ContentPresenter VerticalAlignment='Center'/>
          </Border>
          <ControlTemplate.Triggers>
            <Trigger Property='IsHighlighted' Value='True'>
              <Setter TargetName='itemBd' Property='Background' Value='#FCE7F1'/>
              <Setter Property='Foreground' Value='#B51E5E'/>
            </Trigger>
            <Trigger Property='IsSelected' Value='True'>
              <Setter TargetName='itemBd' Property='Background' Value='#FADCEB'/>
              <Setter Property='Foreground' Value='#B51E5E'/>
              <Setter Property='FontWeight' Value='SemiBold'/>
            </Trigger>
          </ControlTemplate.Triggers>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
  </Style>

  <Style TargetType='ComboBox'>
    <Setter Property='Foreground' Value='#2B1F27'/>
    <Setter Property='Background' Value='#EEFFFFFF'/>
    <Setter Property='BorderBrush' Value='#E9C9D8'/>
    <Setter Property='BorderThickness' Value='1'/>
    <Setter Property='Padding' Value='10,6,28,6'/>
    <Setter Property='SnapsToDevicePixels' Value='True'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='ComboBox'>
          <Grid>
            <Border x:Name='bd' CornerRadius='10' Background='{TemplateBinding Background}'
                    BorderBrush='{TemplateBinding BorderBrush}' BorderThickness='{TemplateBinding BorderThickness}'/>
            <ToggleButton x:Name='ToggleButton' Focusable='False' ClickMode='Press'
                          IsChecked='{Binding Path=IsDropDownOpen, Mode=TwoWay, RelativeSource={RelativeSource TemplatedParent}}'
                          Background='Transparent' BorderThickness='0' Cursor='Hand'>
              <ToggleButton.Template>
                <ControlTemplate TargetType='ToggleButton'>
                  <Grid Background='Transparent'>
                    <Path HorizontalAlignment='Right' VerticalAlignment='Center' Margin='0,0,10,0'
                          Data='M 0,0 L 4.5,4.5 L 9,0' Stroke='#9B6D84' StrokeThickness='1.6'
                          StrokeStartLineCap='Round' StrokeEndLineCap='Round'/>
                  </Grid>
                </ControlTemplate>
              </ToggleButton.Template>
            </ToggleButton>
            <ContentPresenter x:Name='ContentSite' IsHitTestVisible='False'
                              Content='{TemplateBinding SelectionBoxItem}'
                              ContentTemplate='{TemplateBinding SelectionBoxItemTemplate}'
                              Margin='10,5,28,5' VerticalAlignment='Center' HorizontalAlignment='Left'/>
            <TextBox x:Name='PART_EditableTextBox' Visibility='Hidden' IsReadOnly='{TemplateBinding IsReadOnly}'
                     Background='Transparent' BorderThickness='0' Padding='9,5,26,5' VerticalContentAlignment='Center'/>
            <Popup x:Name='Popup' Placement='Bottom' IsOpen='{TemplateBinding IsDropDownOpen}'
                   AllowsTransparency='True' Focusable='False' PopupAnimation='Fade' VerticalOffset='4'>
              <Border MinWidth='{TemplateBinding ActualWidth}' MaxHeight='240' CornerRadius='12'
                      Background='#FAFFFFFF' BorderBrush='#EBC9D9' BorderThickness='1' Padding='2,4'>
                <ScrollViewer VerticalScrollBarVisibility='Auto'>
                  <StackPanel IsItemsHost='True'/>
                </ScrollViewer>
              </Border>
            </Popup>
          </Grid>
          <ControlTemplate.Triggers>
            <Trigger Property='IsEditable' Value='True'>
              <Setter TargetName='PART_EditableTextBox' Property='Visibility' Value='Visible'/>
              <Setter TargetName='ContentSite' Property='Visibility' Value='Hidden'/>
            </Trigger>
            <Trigger Property='IsMouseOver' Value='True'>
              <Setter TargetName='bd' Property='BorderBrush' Value='#E85A94'/>
            </Trigger>
            <Trigger Property='IsDropDownOpen' Value='True'>
              <Setter TargetName='bd' Property='BorderBrush' Value='#E85A94'/>
              <Setter TargetName='bd' Property='BorderThickness' Value='1.5'/>
            </Trigger>
          </ControlTemplate.Triggers>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
  </Style>

  <!-- Minimalist Frosted ToolTip -->
  <Style TargetType='ToolTip'>
    <Setter Property='Background' Value='#F5FFFFFF'/>
    <Setter Property='Foreground' Value='#2B1F27'/>
    <Setter Property='BorderBrush' Value='#EBC5D7'/>
    <Setter Property='BorderThickness' Value='1'/>
    <Setter Property='Padding' Value='10,6,10,6'/>
    <Setter Property='FontSize' Value='11.5'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='ToolTip'>
          <Border CornerRadius='10' Background='{TemplateBinding Background}'
                  BorderBrush='{TemplateBinding BorderBrush}' BorderThickness='{TemplateBinding BorderThickness}'
                  Padding='{TemplateBinding Padding}'>
            <ContentPresenter/>
          </Border>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
  </Style>
</ResourceDictionary>";
            try
            {
                var rd = (ResourceDictionary)XamlReader.Parse(xaml);
                app.Resources.MergedDictionaries.Add(rd);
            }
            catch { }
        }
    }

    public static class GlassHelper
    {
        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

        private const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;
        private const int DWMWA_WINDOW_CORNER_PREFERENCE = 33;
        private const int DWMWA_SYSTEMBACKDROP_TYPE = 38;
        private const int DWMWCP_ROUND = 2;
        private const int DWMSBT_TRANSIENTWINDOW = 3; // Hardware Acrylic frosted glass

        public static void ConfigureWindowChrome(Window w, bool resizable)
        {
            w.WindowStyle = WindowStyle.None;
            w.AllowsTransparency = false;
            w.Background = Brushes.Transparent;
            TextOptions.SetTextFormattingMode(w, TextFormattingMode.Display);
            RenderOptions.SetBitmapScalingMode(w, BitmapScalingMode.HighQuality);

            WindowChrome.SetWindowChrome(w, new WindowChrome
            {
                CaptionHeight = 0,
                CornerRadius = new CornerRadius(16),
                GlassFrameThickness = new Thickness(-1),
                ResizeBorderThickness = resizable ? new Thickness(7) : new Thickness(0),
                UseAeroCaptionButtons = false
            });
        }

        public static bool ApplyAcrylicBackdrop(Window w)
        {
            try
            {
                var helper = new WindowInteropHelper(w);
                IntPtr hwnd = helper.Handle;
                if (hwnd == IntPtr.Zero) return false;

                var src = HwndSource.FromHwnd(hwnd);
                if (src != null && src.CompositionTarget != null)
                    src.CompositionTarget.BackgroundColor = Colors.Transparent;

                int lightMode = 0;
                DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ref lightMode, sizeof(int));

                int round = DWMWCP_ROUND;
                DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ref round, sizeof(int));

                int acrylic = DWMSBT_TRANSIENTWINDOW;
                int hr = DwmSetWindowAttribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, ref acrylic, sizeof(int));
                return hr == 0;
            }
            catch
            {
                return false;
            }
        }
    }
}
