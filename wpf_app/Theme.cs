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
    /// Minimalist borderless frosted milk-pink design system ("Pale Sakura Glass")
    /// using native Windows 11 hardware Acrylic backdrop + layered translucent glass surfaces.
    /// </summary>
    public static class Theme
    {
        // Pale Sakura Pink (soft, light, airy — never harsh or saturated)
        public const string Primary = "#F28CB6";
        public const string PrimaryHover = "#EB7AA8";
        public const string PrimaryDark = "#C25684";

        // Soft Milk-Blush Tonal Containers
        public const string TonalBg = "#CCFDECF4";
        public const string TonalBorder = "#00FFFFFF";
        public const string TonalFg = "#BE5381";

        // Navigation Active Pill (translucent blush glass)
        public const string NavActiveBg = "#D4FFE7F2";
        public const string NavActiveFg = "#BF4F7E";
        public const string NavHoverBg = "#75FFF0F7";
        public const string NavIdleFg = "#6B5763";

        // Layered Frosted Glass Surfaces (creamy sakura frosted glass — clearly translucent yet bright & crisp)
        public const string GlassCard = "#A8FFFFFF";      // 66% white frost for main panels
        public const string GlassSubCard = "#CCFFFFFF";   // 80% white frost for inner list cards
        public const string GlassHeader = "#70FFFFFF";    // 44% frost for top bar
        public const string GlassRail = "#8CFFFFFF";      // 55% frosted glass left rail
        public const string GlassWell = "#78FFFFFF";      // 47% frost for inner wells
        public const string GlassPillBar = "#9EFFFFFF";   // 62% frosted capsule for segmented tabs
        public const string GlassGhostBtn = "#9EFFFFFF";  // 62% frosted ghost button

        // Borderless cards: only kept ultra-sheer for inputs/focus
        public const string BorderSoft = "#00FFFFFF";
        public const string BorderCard = "#00FFFFFF";
        public const string BorderSubCard = "#00FFFFFF";
        public const string BorderAccent = "#F28CB6";

        // Soft Warm Plum-Gray Ink Hierarchy
        public const string InkPrimary = "#362831";
        public const string InkSecondary = "#786470";
        public const string InkMuted = "#A38E9B";

        // Soft Pastel Semantic Pills
        public const string SuccessBg = "#CCEAFAF2";
        public const string SuccessFg = "#279166";
        public const string ForcedBg = "#CCFDECF3";
        public const string ForcedFg = "#CF5582";
        public const string CarryBg = "#CCF5EEFF";
        public const string CarryFg = "#875EE3";
        public const string WarnBg = "#CCFFF6E8";
        public const string WarnBorder = "#00FFFFFF";
        public const string WarnFg = "#A86B1A";
        public const string DangerBg = "#CCFFF0F3";
        public const string DangerBorder = "#00FFFFFF";
        public const string DangerFg = "#D1586D";

        public static Brush WindowVeil(bool nativeAcrylic)
        {
            var lg = new LinearGradientBrush
            {
                StartPoint = new Point(0, 0),
                EndPoint = new Point(1, 1)
            };
            if (nativeAcrylic)
            {
                // Creamy ~56-58% pale sakura frosted veil: unmistakably frosted Acrylic without looking overly transparent
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#94FFF6FA"), 0.0));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#8CFFEBF3"), 0.5));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#94FFF7FB"), 1.0));
            }
            else
            {
                // Clean airy blush fallback for older Windows builds
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FFF7FA"), 0.0));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FDEFF5"), 0.5));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FFF6FA"), 1.0));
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
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#B8FFF7FA"), 0.0));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#B0FFEDF4"), 1.0));
            }
            else
            {
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FFF9FC"), 0.0));
                lg.GradientStops.Add(new GradientStop(AppMeta.Hex("#FDF0F6"), 1.0));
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
    <Setter Property='Width' Value='6'/>
    <Setter Property='MinWidth' Value='6'/>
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
                      <Border x:Name='thumbBd' CornerRadius='3' Background='#78E5A8C3' Margin='1,0'/>
                      <ControlTemplate.Triggers>
                        <Trigger Property='IsMouseOver' Value='True'>
                          <Setter TargetName='thumbBd' Property='Background' Value='#CCF28CB6'/>
                        </Trigger>
                        <Trigger Property='IsDragging' Value='True'>
                          <Setter TargetName='thumbBd' Property='Background' Value='#FFF28CB6'/>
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
        <Setter Property='Height' Value='6'/>
        <Setter Property='MinHeight' Value='6'/>
      </Trigger>
    </Style.Triggers>
  </Style>

  <!-- Clean Rounded CheckBox (Pale Sakura Pink) -->
  <Style TargetType='CheckBox'>
    <Setter Property='Cursor' Value='Hand'/>
    <Setter Property='Foreground' Value='#362831'/>
    <Setter Property='VerticalContentAlignment' Value='Center'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='CheckBox'>
          <StackPanel Orientation='Horizontal' VerticalAlignment='Center' Background='Transparent'>
            <Border x:Name='box' Width='17' Height='17' CornerRadius='5'
                    Background='#B8FFFFFF' BorderBrush='#E8C4D5' BorderThickness='1.3'
                    VerticalAlignment='Center' Margin='0,0,7,0'>
              <Path x:Name='checkMark' Data='M 3.2,8.2 L 6.6,11.6 L 12.8,4.6'
                    Stroke='#FFFFFF' StrokeThickness='2' StrokeStartLineCap='Round'
                    StrokeEndLineCap='Round' StrokeLineJoin='Round' Visibility='Collapsed'/>
            </Border>
            <ContentPresenter VerticalAlignment='Center' RecognizesAccessKey='True'/>
          </StackPanel>
          <ControlTemplate.Triggers>
            <Trigger Property='IsMouseOver' Value='True'>
              <Setter TargetName='box' Property='BorderBrush' Value='#F28CB6'/>
            </Trigger>
            <Trigger Property='IsChecked' Value='True'>
              <Setter TargetName='box' Property='Background' Value='#F28CB6'/>
              <Setter TargetName='box' Property='BorderBrush' Value='#F28CB6'/>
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

  <!-- Clean Frosted Borderless TextBox -->
  <Style TargetType='TextBox'>
    <Setter Property='Foreground' Value='#362831'/>
    <Setter Property='CaretBrush' Value='#F28CB6'/>
    <Setter Property='SelectionBrush' Value='#FAD2E3'/>
    <Setter Property='Background' Value='#B8FFFFFF'/>
    <Setter Property='BorderBrush' Value='Transparent'/>
    <Setter Property='BorderThickness' Value='1.5'/>
    <Setter Property='Padding' Value='10,7,10,7'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='TextBox'>
          <Border x:Name='bd' CornerRadius='11' Background='{TemplateBinding Background}'
                  BorderBrush='{TemplateBinding BorderBrush}' BorderThickness='{TemplateBinding BorderThickness}'>
            <ScrollViewer x:Name='PART_ContentHost' Margin='0' VerticalAlignment='Center'/>
          </Border>
          <ControlTemplate.Triggers>
            <!-- Only editable boxes light up; read-only ones (e.g. the dark log) keep their own background. -->
            <MultiTrigger>
              <MultiTrigger.Conditions>
                <Condition Property='IsKeyboardFocused' Value='True'/>
                <Condition Property='IsReadOnly' Value='False'/>
              </MultiTrigger.Conditions>
              <Setter TargetName='bd' Property='Background' Value='#E6FFFFFF'/>
              <Setter TargetName='bd' Property='BorderBrush' Value='#F28CB6'/>
            </MultiTrigger>
            <MultiTrigger>
              <MultiTrigger.Conditions>
                <Condition Property='IsMouseOver' Value='True'/>
                <Condition Property='IsReadOnly' Value='False'/>
              </MultiTrigger.Conditions>
              <Setter TargetName='bd' Property='Background' Value='#D8FFFFFF'/>
            </MultiTrigger>
          </ControlTemplate.Triggers>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
  </Style>

  <!-- Clean Frosted Borderless ComboBox -->
  <Style TargetType='ComboBoxItem'>
    <Setter Property='Padding' Value='10,6,10,6'/>
    <Setter Property='Foreground' Value='#362831'/>
    <Setter Property='Background' Value='Transparent'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='ComboBoxItem'>
          <Border x:Name='itemBd' CornerRadius='9' Background='{TemplateBinding Background}'
                  Padding='{TemplateBinding Padding}' Margin='3,1'>
            <ContentPresenter VerticalAlignment='Center'/>
          </Border>
          <ControlTemplate.Triggers>
            <Trigger Property='IsHighlighted' Value='True'>
              <Setter TargetName='itemBd' Property='Background' Value='#FFF0F6'/>
              <Setter Property='Foreground' Value='#BF4F7E'/>
            </Trigger>
            <Trigger Property='IsSelected' Value='True'>
              <Setter TargetName='itemBd' Property='Background' Value='#FDE5F0'/>
              <Setter Property='Foreground' Value='#BF4F7E'/>
              <Setter Property='FontWeight' Value='SemiBold'/>
            </Trigger>
          </ControlTemplate.Triggers>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
  </Style>

  <Style TargetType='ComboBox'>
    <Setter Property='Foreground' Value='#362831'/>
    <Setter Property='Background' Value='#B8FFFFFF'/>
    <Setter Property='BorderBrush' Value='Transparent'/>
    <Setter Property='BorderThickness' Value='1.5'/>
    <Setter Property='Padding' Value='10,6,28,6'/>
    <Setter Property='SnapsToDevicePixels' Value='True'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='ComboBox'>
          <Grid>
            <Border x:Name='bd' CornerRadius='11' Background='{TemplateBinding Background}'
                    BorderBrush='{TemplateBinding BorderBrush}' BorderThickness='{TemplateBinding BorderThickness}'/>
            <ToggleButton x:Name='ToggleButton' Focusable='False' ClickMode='Press'
                          IsChecked='{Binding Path=IsDropDownOpen, Mode=TwoWay, RelativeSource={RelativeSource TemplatedParent}}'
                          Background='Transparent' BorderThickness='0' Cursor='Hand'>
              <ToggleButton.Template>
                <ControlTemplate TargetType='ToggleButton'>
                  <Grid Background='Transparent'>
                    <Path HorizontalAlignment='Right' VerticalAlignment='Center' Margin='0,0,10,0'
                          Data='M 0,0 L 4.5,4.5 L 9,0' Stroke='#A87B90' StrokeThickness='1.6'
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
                     Foreground='{TemplateBinding Foreground}' FontFamily='{TemplateBinding FontFamily}' FontSize='{TemplateBinding FontSize}'
                     Background='Transparent' BorderThickness='0' Padding='9,5,26,5' VerticalContentAlignment='Center'/>
            <Popup x:Name='Popup' Placement='Bottom' IsOpen='{TemplateBinding IsDropDownOpen}'
                   AllowsTransparency='True' Focusable='False' PopupAnimation='Fade' VerticalOffset='4'>
              <Border MinWidth='{TemplateBinding ActualWidth}' MaxHeight='240' CornerRadius='13'
                      Background='#F2FFFFFF' Padding='3,4'>
                <ScrollViewer VerticalScrollBarVisibility='Auto'>
                  <StackPanel IsItemsHost='True'/>
                </ScrollViewer>
              </Border>
            </Popup>
          </Grid>
          <ControlTemplate.Triggers>
            <!-- Editable combo boxes (e.g. start/end time) show their text in the text box; WPF never fills
                 SelectionBoxItem for them, so without this the chosen value is invisible.
                 The text box only displays the value: clicks pass through to the toggle so the list still opens. -->
            <Trigger Property='IsEditable' Value='True'>
              <Setter TargetName='PART_EditableTextBox' Property='Visibility' Value='Visible'/>
              <Setter TargetName='PART_EditableTextBox' Property='IsHitTestVisible' Value='False'/>
              <Setter TargetName='ContentSite' Property='Visibility' Value='Collapsed'/>
            </Trigger>
            <Trigger Property='IsMouseOver' Value='True'>
              <Setter TargetName='bd' Property='Background' Value='#D8FFFFFF'/>
            </Trigger>
            <Trigger Property='IsDropDownOpen' Value='True'>
              <Setter TargetName='bd' Property='Background' Value='#E6FFFFFF'/>
              <Setter TargetName='bd' Property='BorderBrush' Value='#F28CB6'/>
            </Trigger>
          </ControlTemplate.Triggers>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
  </Style>

  <!-- Minimalist Frosted Borderless ToolTip -->
  <Style TargetType='ToolTip'>
    <Setter Property='Background' Value='#EBFFFFFF'/>
    <Setter Property='Foreground' Value='#362831'/>
    <Setter Property='BorderThickness' Value='0'/>
    <Setter Property='Padding' Value='10,6,10,6'/>
    <Setter Property='FontSize' Value='11.5'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='ToolTip'>
          <Border CornerRadius='10' Background='{TemplateBinding Background}'
                  Padding='{TemplateBinding Padding}'>
            <ContentPresenter/>
          </Border>
        </ControlTemplate>
      </Setter.Value>
    </Setter>
  </Style>

  <!-- Minimalist Sakura-Pink Slider -->
  <Style TargetType='Slider'>
    <Setter Property='Cursor' Value='Hand'/>
    <Setter Property='IsSnapToTickEnabled' Value='True'/>
    <Setter Property='VerticalAlignment' Value='Center'/>
    <Setter Property='Template'>
      <Setter.Value>
        <ControlTemplate TargetType='Slider'>
          <Grid VerticalAlignment='Center' Height='24'>
            <Border Height='6' CornerRadius='3' Background='#66E8B8CE' VerticalAlignment='Center'/>
            <Track x:Name='PART_Track'>
              <Track.DecreaseRepeatButton>
                <RepeatButton Command='Slider.DecreaseLarge' Focusable='False'>
                  <RepeatButton.Template>
                    <ControlTemplate TargetType='RepeatButton'>
                      <Border Height='6' CornerRadius='3' Background='#F28CB6' VerticalAlignment='Center'/>
                    </ControlTemplate>
                  </RepeatButton.Template>
                </RepeatButton>
              </Track.DecreaseRepeatButton>
              <Track.Thumb>
                <Thumb>
                  <Thumb.Template>
                    <ControlTemplate TargetType='Thumb'>
                      <Border x:Name='thumbBd' Width='16' Height='16' CornerRadius='8'
                              Background='#FFFFFF' BorderBrush='#F28CB6' BorderThickness='2.5'/>
                      <ControlTemplate.Triggers>
                        <Trigger Property='IsMouseOver' Value='True'>
                          <Setter TargetName='thumbBd' Property='Background' Value='#FFF0F6'/>
                          <Setter TargetName='thumbBd' Property='BorderThickness' Value='3'/>
                        </Trigger>
                      </ControlTemplate.Triggers>
                    </ControlTemplate>
                  </Thumb.Template>
                </Thumb>
              </Track.Thumb>
              <Track.IncreaseRepeatButton>
                <RepeatButton Command='Slider.IncreaseLarge' Focusable='False' Opacity='0'/>
              </Track.IncreaseRepeatButton>
            </Track>
          </Grid>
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

        [DllImport("dwmapi.dll")]
        private static extern int DwmExtendFrameIntoClientArea(IntPtr hwnd, ref MARGINS pMarInset);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern int GetWindowLong(IntPtr hWnd, int nIndex);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern int SetWindowLong(IntPtr hWnd, int nIndex, int dwNewLong);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);

        private const int GWL_STYLE = -16;
        private const int WS_SYSMENU = 0x00080000;
        private const uint SWP_NOSIZE = 0x0001;
        private const uint SWP_NOMOVE = 0x0002;
        private const uint SWP_NOZORDER = 0x0004;
        private const uint SWP_FRAMECHANGED = 0x0020;

        [StructLayout(LayoutKind.Sequential)]
        private struct MARGINS
        {
            public int Left, Right, Top, Bottom;
        }

        private const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;
        private const int DWMWA_WINDOW_CORNER_PREFERENCE = 33;
        private const int DWMWA_BORDER_COLOR = 34;
        private const int DWMWA_SYSTEMBACKDROP_TYPE = 38;
        private const int DWMWCP_ROUND = 2;
        private const int DWMSBT_TRANSIENTWINDOW = 3; // Hardware Acrylic frosted glass

        public static void ConfigureWindowChrome(Window w, bool resizable)
        {
            // SingleBorderWindow keeps WS_CAPTION so Windows 11 DWM activates TRUE Acrylic blur + rounded corners,
            // while removing WS_SYSMENU in ApplyAcrylicBackdrop prevents native _ [] X ghost glyphs!
            w.WindowStyle = WindowStyle.SingleBorderWindow;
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

                // Strip WS_SYSMENU so DWM draws ZERO native minimize/maximize/close glyphs over our custom header
                int style = GetWindowLong(hwnd, GWL_STYLE);
                SetWindowLong(hwnd, GWL_STYLE, style & ~WS_SYSMENU);
                SetWindowPos(hwnd, IntPtr.Zero, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED);

                var src = HwndSource.FromHwnd(hwnd);
                if (src != null && src.CompositionTarget != null)
                    src.CompositionTarget.BackgroundColor = Colors.Transparent;

                var margins = new MARGINS { Left = -1, Right = -1, Top = -1, Bottom = -1 };
                DwmExtendFrameIntoClientArea(hwnd, ref margins);

                int lightMode = 0;
                DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ref lightMode, sizeof(int));

                int round = DWMWCP_ROUND;
                DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ref round, sizeof(int));

                // Hide outer DWM border line (DWMWA_COLOR_NONE = 0xFFFFFFFE) for pure borderless glass
                int noBorder = unchecked((int)0xFFFFFFFE);
                DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, ref noBorder, sizeof(int));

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
