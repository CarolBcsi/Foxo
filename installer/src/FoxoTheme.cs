using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Shapes;

namespace FoxoSetup
{
    /// <summary>
    /// Foxo warm-porcelain flat design system tokens, vector FO/XO logo, and 60fps animated WPF controls.
    /// Palette mirrors foxo/ui/widgets.py THEME exactly.
    /// </summary>
    internal static class FoxoTheme
    {
        public static readonly Color BgWindow = ColorFromHex("#FFF4F0");
        public static readonly Color CardBg = ColorFromHex("#F9ECE6");
        public static readonly Color SurfaceElevated = ColorFromHex("#FDF8F5");
        public static readonly Color SurfaceSoft = ColorFromHex("#F3E3DC");
        public static readonly Color SurfaceMuted = ColorFromHex("#EDE0D9");
        public static readonly Color BorderLight = ColorFromHex("#EADAD3");
        public static readonly Color BorderCtrl = ColorFromHex("#DECBC2");
        public static readonly Color BorderHover = ColorFromHex("#CBB5AA");

        public static readonly Color Accent = ColorFromHex("#FF9500");
        public static readonly Color AccentHover = ColorFromHex("#F28B00");
        public static readonly Color AccentPressed = ColorFromHex("#D97A00");
        public static readonly Color AccentDark = ColorFromHex("#C46A00");
        public static readonly Color AccentBg = ColorFromHex("#FAEBDD");
        public static readonly Color AccentBadgeBorder = ColorFromHex("#F0C999");

        public static readonly Color TextPrimary = ColorFromHex("#1D1D1F");
        public static readonly Color TextSecondary = ColorFromHex("#57534E");
        public static readonly Color TextMuted = ColorFromHex("#8A827C");

        public static readonly Color Success = ColorFromHex("#34C759");
        public static readonly Color SuccessBg = ColorFromHex("#ECF7EE");
        public static readonly Color SuccessBorder = ColorFromHex("#B7E4C1");

        public static readonly Color Danger = ColorFromHex("#FF3B30");
        public static readonly Color DangerHover = ColorFromHex("#E63228");
        public static readonly Color DangerPressed = ColorFromHex("#C82820");
        public static readonly Color DangerBg = ColorFromHex("#FDECEB");
        public static readonly Color DangerBorder = ColorFromHex("#F5B8B4");

        public static readonly FontFamily UiFont = new FontFamily("Noto Sans SC, HarmonyOS Sans SC, Microsoft YaHei UI, Segoe UI");
        public static readonly FontFamily MonoFont = new FontFamily("Cascadia Mono, Consolas, Courier New");

        public static Color ColorFromHex(string hex)
        {
            return (Color)ColorConverter.ConvertFromString(hex);
        }

        public static SolidColorBrush Brush(Color c)
        {
            SolidColorBrush b = new SolidColorBrush(c);
            b.Freeze();
            return b;
        }

        public static SolidColorBrush AnimatableBrush(Color c)
        {
            return new SolidColorBrush(c);
        }

        /// <summary>
        /// Renders the exact flat single-color #FF9500 rounded-square 2x2 FO/XO vector logo from foxo/logo.py.
        /// </summary>
        public static UIElement CreateFoxoLogo(double size)
        {
            Canvas canvas = new Canvas
            {
                Width = 100,
                Height = 100,
                SnapsToDevicePixels = false
            };

            SolidColorBrush stroke = Brush(Accent);
            double strokeWidth = 5.6;

            // 1. Outer rounded rectangle: (6.8, 6.8, 86.4, 86.4), r = 21.5
            Rectangle outer = new Rectangle
            {
                Width = 86.4,
                Height = 86.4,
                RadiusX = 21.5,
                RadiusY = 21.5,
                Stroke = stroke,
                StrokeThickness = strokeWidth,
                Fill = Brushes.Transparent
            };
            Canvas.SetLeft(outer, 6.8);
            Canvas.SetTop(outer, 6.8);
            canvas.Children.Add(outer);

            // 2. Top-left F (rounded top-left corner)
            PathGeometry fGeom = new PathGeometry();
            PathFigure fMain = new PathFigure { StartPoint = new Point(24.4, 43.6), IsClosed = false };
            fMain.Segments.Add(new LineSegment(new Point(24.4, 26.0), true));
            fMain.Segments.Add(new QuadraticBezierSegment(new Point(24.4, 22.4), new Point(28.0, 22.4), true));
            fMain.Segments.Add(new LineSegment(new Point(42.4, 22.4), true));
            fGeom.Figures.Add(fMain);

            PathFigure fBar = new PathFigure { StartPoint = new Point(24.4, 33.2), IsClosed = false };
            fBar.Segments.Add(new LineSegment(new Point(39.4, 33.2), true));
            fGeom.Figures.Add(fBar);

            canvas.Children.Add(new System.Windows.Shapes.Path
            {
                Data = fGeom,
                Stroke = stroke,
                StrokeThickness = strokeWidth,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
                StrokeLineJoin = PenLineJoin.Round
            });

            // 3. Top-right O: (56.8, 22.4, 20.0, 21.2), r = 10.0
            Rectangle oTop = new Rectangle
            {
                Width = 20.0,
                Height = 21.2,
                RadiusX = 10.0,
                RadiusY = 10.0,
                Stroke = stroke,
                StrokeThickness = strokeWidth,
                Fill = Brushes.Transparent
            };
            Canvas.SetLeft(oTop, 56.8);
            Canvas.SetTop(oTop, 22.4);
            canvas.Children.Add(oTop);

            // 4. Bottom-left X
            PathGeometry xGeom = new PathGeometry();
            PathFigure x1 = new PathFigure { StartPoint = new Point(24.0, 56.8), IsClosed = false };
            x1.Segments.Add(new LineSegment(new Point(42.4, 77.2), true));
            xGeom.Figures.Add(x1);
            PathFigure x2 = new PathFigure { StartPoint = new Point(42.4, 56.8), IsClosed = false };
            x2.Segments.Add(new LineSegment(new Point(24.0, 77.2), true));
            xGeom.Figures.Add(x2);

            canvas.Children.Add(new System.Windows.Shapes.Path
            {
                Data = xGeom,
                Stroke = stroke,
                StrokeThickness = strokeWidth,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
                StrokeLineJoin = PenLineJoin.Round
            });

            // 5. Bottom-right O: (56.8, 56.4, 20.0, 21.2), r = 10.0
            Rectangle oBot = new Rectangle
            {
                Width = 20.0,
                Height = 21.2,
                RadiusX = 10.0,
                RadiusY = 10.0,
                Stroke = stroke,
                StrokeThickness = strokeWidth,
                Fill = Brushes.Transparent
            };
            Canvas.SetLeft(oBot, 56.8);
            Canvas.SetTop(oBot, 56.4);
            canvas.Children.Add(oBot);

            return new Viewbox
            {
                Width = size,
                Height = size,
                Stretch = Stretch.Uniform,
                Child = canvas
            };
        }

        public static Border CreateCard(UIElement child, Thickness padding)
        {
            return new Border
            {
                Background = Brush(CardBg),
                BorderBrush = Brush(BorderLight),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(12),
                Padding = padding,
                Child = child
            };
        }

        public static Border CreateHairline(Thickness margin)
        {
            return new Border
            {
                Height = 1,
                Background = Brush(BorderLight),
                Margin = margin
            };
        }

        public static void AnimatePageTransition(Grid host, UIElement oldPage, UIElement newPage, bool forward)
        {
            if (newPage == null) return;
            double offset = forward ? 26.0 : -26.0;

            TranslateTransform inTrans = new TranslateTransform(offset, 0);
            newPage.RenderTransform = inTrans;
            newPage.Opacity = 0.0;
            newPage.Visibility = Visibility.Visible;
            if (!host.Children.Contains(newPage))
            {
                host.Children.Add(newPage);
            }

            CubicEase ease = new CubicEase { EasingMode = EasingMode.EaseOut };
            Duration dur = TimeSpan.FromMilliseconds(240);

            inTrans.BeginAnimation(TranslateTransform.XProperty, new DoubleAnimation(offset, 0.0, dur) { EasingFunction = ease });
            newPage.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(0.0, 1.0, dur) { EasingFunction = ease });

            if (oldPage != null && oldPage != newPage)
            {
                TranslateTransform outTrans = new TranslateTransform(0, 0);
                oldPage.RenderTransform = outTrans;
                Duration outDur = TimeSpan.FromMilliseconds(180);
                DoubleAnimation fadeOut = new DoubleAnimation(1.0, 0.0, outDur) { EasingFunction = ease };
                fadeOut.Completed += (s, e) =>
                {
                    oldPage.Visibility = Visibility.Collapsed;
                    oldPage.RenderTransform = null;
                };
                outTrans.BeginAnimation(TranslateTransform.XProperty, new DoubleAnimation(0.0, -offset * 0.6, outDur) { EasingFunction = ease });
                oldPage.BeginAnimation(UIElement.OpacityProperty, fadeOut);
            }
        }
    }

    internal sealed class FoxoPrimaryButton : Border
    {
        private readonly SolidColorBrush _bgBrush;
        private readonly TextBlock _label;
        private readonly ScaleTransform _scale;
        private readonly Color _normalColor;
        private readonly Color _hoverColor;
        private readonly Color _pressedColor;
        private bool _isPressed;

        public event RoutedEventHandler Click;

        public string Text
        {
            get { return _label.Text; }
            set { _label.Text = value; }
        }

        public FoxoPrimaryButton(string text, bool isDanger = false, double minWidth = 118, double height = 38)
        {
            _normalColor = isDanger ? FoxoTheme.Danger : FoxoTheme.Accent;
            _hoverColor = isDanger ? FoxoTheme.DangerHover : FoxoTheme.AccentHover;
            _pressedColor = isDanger ? FoxoTheme.DangerPressed : FoxoTheme.AccentPressed;
            _bgBrush = FoxoTheme.AnimatableBrush(_normalColor);

            MinWidth = minWidth;
            Height = height;
            Padding = new Thickness(18, 0, 18, 0);
            CornerRadius = new CornerRadius(10);
            Background = _bgBrush;
            Cursor = Cursors.Hand;
            RenderTransformOrigin = new Point(0.5, 0.5);
            _scale = new ScaleTransform(1.0, 1.0);
            RenderTransform = _scale;

            _label = new TextBlock
            {
                Text = text,
                FontFamily = FoxoTheme.UiFont,
                FontSize = 13.5,
                FontWeight = FontWeights.Bold,
                Foreground = Brushes.White,
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center
            };
            Child = _label;

            IsEnabledChanged += (s, e) =>
            {
                Opacity = IsEnabled ? 1.0 : 0.48;
                Cursor = IsEnabled ? Cursors.Hand : Cursors.Arrow;
            };
        }

        private void AnimateColor(Color to, int ms)
        {
            _bgBrush.BeginAnimation(SolidColorBrush.ColorProperty, new ColorAnimation(to, TimeSpan.FromMilliseconds(ms))
            {
                EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut }
            });
        }

        private void AnimateScale(double to, int ms)
        {
            CubicEase ease = new CubicEase { EasingMode = EasingMode.EaseOut };
            _scale.BeginAnimation(ScaleTransform.ScaleXProperty, new DoubleAnimation(to, TimeSpan.FromMilliseconds(ms)) { EasingFunction = ease });
            _scale.BeginAnimation(ScaleTransform.ScaleYProperty, new DoubleAnimation(to, TimeSpan.FromMilliseconds(ms)) { EasingFunction = ease });
        }

        protected override void OnMouseEnter(MouseEventArgs e)
        {
            base.OnMouseEnter(e);
            if (IsEnabled) AnimateColor(_hoverColor, 140);
        }

        protected override void OnMouseLeave(MouseEventArgs e)
        {
            base.OnMouseLeave(e);
            _isPressed = false;
            if (IsEnabled)
            {
                AnimateColor(_normalColor, 160);
                AnimateScale(1.0, 120);
            }
        }

        protected override void OnMouseLeftButtonDown(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonDown(e);
            if (!IsEnabled) return;
            _isPressed = true;
            CaptureMouse();
            AnimateColor(_pressedColor, 70);
            AnimateScale(0.972, 80);
            e.Handled = true;
        }

        protected override void OnMouseLeftButtonUp(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonUp(e);
            if (!_isPressed) return;
            _isPressed = false;
            ReleaseMouseCapture();
            AnimateScale(1.0, 130);
            bool inside = IsMouseOver;
            AnimateColor(inside ? _hoverColor : _normalColor, 140);
            if (inside && IsEnabled && Click != null)
            {
                Click(this, new RoutedEventArgs());
            }
            e.Handled = true;
        }
    }

    internal sealed class FoxoSecondaryButton : Border
    {
        private readonly SolidColorBrush _bgBrush;
        private readonly SolidColorBrush _borderBrush;
        private readonly TextBlock _label;
        private readonly ScaleTransform _scale;
        private bool _isPressed;

        public event RoutedEventHandler Click;

        public string Text
        {
            get { return _label.Text; }
            set { _label.Text = value; }
        }

        public FoxoSecondaryButton(string text, double minWidth = 76, double height = 36)
        {
            _bgBrush = FoxoTheme.AnimatableBrush(FoxoTheme.SurfaceElevated);
            _borderBrush = FoxoTheme.AnimatableBrush(FoxoTheme.BorderCtrl);

            MinWidth = minWidth;
            Height = height;
            Padding = new Thickness(14, 0, 14, 0);
            CornerRadius = new CornerRadius(9);
            Background = _bgBrush;
            BorderBrush = _borderBrush;
            BorderThickness = new Thickness(1);
            Cursor = Cursors.Hand;
            RenderTransformOrigin = new Point(0.5, 0.5);
            _scale = new ScaleTransform(1.0, 1.0);
            RenderTransform = _scale;

            _label = new TextBlock
            {
                Text = text,
                FontFamily = FoxoTheme.UiFont,
                FontSize = 13,
                FontWeight = FontWeights.Medium,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary),
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center
            };
            Child = _label;

            IsEnabledChanged += (s, e) =>
            {
                Opacity = IsEnabled ? 1.0 : 0.48;
                Cursor = IsEnabled ? Cursors.Hand : Cursors.Arrow;
            };
        }

        private void AnimateState(Color bg, Color border, double scale, int ms)
        {
            CubicEase ease = new CubicEase { EasingMode = EasingMode.EaseOut };
            Duration d = TimeSpan.FromMilliseconds(ms);
            _bgBrush.BeginAnimation(SolidColorBrush.ColorProperty, new ColorAnimation(bg, d) { EasingFunction = ease });
            _borderBrush.BeginAnimation(SolidColorBrush.ColorProperty, new ColorAnimation(border, d) { EasingFunction = ease });
            _scale.BeginAnimation(ScaleTransform.ScaleXProperty, new DoubleAnimation(scale, d) { EasingFunction = ease });
            _scale.BeginAnimation(ScaleTransform.ScaleYProperty, new DoubleAnimation(scale, d) { EasingFunction = ease });
        }

        protected override void OnMouseEnter(MouseEventArgs e)
        {
            base.OnMouseEnter(e);
            if (IsEnabled) AnimateState(FoxoTheme.SurfaceSoft, FoxoTheme.BorderHover, 1.0, 130);
        }

        protected override void OnMouseLeave(MouseEventArgs e)
        {
            base.OnMouseLeave(e);
            _isPressed = false;
            if (IsEnabled) AnimateState(FoxoTheme.SurfaceElevated, FoxoTheme.BorderCtrl, 1.0, 150);
        }

        protected override void OnMouseLeftButtonDown(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonDown(e);
            if (!IsEnabled) return;
            _isPressed = true;
            CaptureMouse();
            AnimateState(FoxoTheme.SurfaceMuted, FoxoTheme.BorderHover, 0.975, 75);
            e.Handled = true;
        }

        protected override void OnMouseLeftButtonUp(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonUp(e);
            if (!_isPressed) return;
            _isPressed = false;
            ReleaseMouseCapture();
            bool inside = IsMouseOver;
            AnimateState(
                inside ? FoxoTheme.SurfaceSoft : FoxoTheme.SurfaceElevated,
                inside ? FoxoTheme.BorderHover : FoxoTheme.BorderCtrl,
                1.0,
                120);
            if (inside && IsEnabled && Click != null)
            {
                Click(this, new RoutedEventArgs());
            }
            e.Handled = true;
        }
    }

    internal sealed class FoxoGhostIconButton : Border
    {
        private readonly SolidColorBrush _bgBrush;
        private readonly SolidColorBrush _iconBrush;
        private readonly bool _isClose;
        private bool _isPressed;

        public event RoutedEventHandler Click;

        public FoxoGhostIconButton(bool isClose)
        {
            _isClose = isClose;
            _bgBrush = FoxoTheme.AnimatableBrush(Colors.Transparent);
            _iconBrush = FoxoTheme.AnimatableBrush(FoxoTheme.TextSecondary);

            Width = 30;
            Height = 30;
            CornerRadius = new CornerRadius(8);
            Background = _bgBrush;
            Cursor = Cursors.Hand;

            System.Windows.Shapes.Path iconPath = new System.Windows.Shapes.Path
            {
                Stroke = _iconBrush,
                StrokeThickness = 1.6,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
                Width = 10,
                Height = 10,
                HorizontalAlignment = HorizontalAlignment.Center,
                VerticalAlignment = VerticalAlignment.Center
            };
            if (isClose)
            {
                iconPath.Data = Geometry.Parse("M 1,1 L 9,9 M 9,1 L 1,9");
            }
            else
            {
                iconPath.Data = Geometry.Parse("M 1,5 L 9,5");
            }
            Child = iconPath;
        }

        protected override void OnMouseEnter(MouseEventArgs e)
        {
            base.OnMouseEnter(e);
            Duration d = TimeSpan.FromMilliseconds(130);
            _bgBrush.BeginAnimation(SolidColorBrush.ColorProperty, new ColorAnimation(_isClose ? FoxoTheme.DangerBg : FoxoTheme.SurfaceSoft, d));
            _iconBrush.BeginAnimation(SolidColorBrush.ColorProperty, new ColorAnimation(_isClose ? FoxoTheme.Danger : FoxoTheme.TextPrimary, d));
        }

        protected override void OnMouseLeave(MouseEventArgs e)
        {
            base.OnMouseLeave(e);
            _isPressed = false;
            Duration d = TimeSpan.FromMilliseconds(150);
            _bgBrush.BeginAnimation(SolidColorBrush.ColorProperty, new ColorAnimation(Colors.Transparent, d));
            _iconBrush.BeginAnimation(SolidColorBrush.ColorProperty, new ColorAnimation(FoxoTheme.TextSecondary, d));
        }

        protected override void OnMouseLeftButtonDown(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonDown(e);
            _isPressed = true;
            CaptureMouse();
            e.Handled = true;
        }

        protected override void OnMouseLeftButtonUp(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonUp(e);
            if (!_isPressed) return;
            _isPressed = false;
            ReleaseMouseCapture();
            if (IsMouseOver && Click != null)
            {
                Click(this, new RoutedEventArgs());
            }
            e.Handled = true;
        }
    }

    internal sealed class FoxoToggleSwitch : Border
    {
        private const double TrackW = 42;
        private const double TrackH = 24;
        private const double ThumbD = 18;
        private const double MarginPx = 3;

        private readonly SolidColorBrush _trackBrush;
        private readonly Border _thumb;
        private readonly TranslateTransform _thumbShift;
        private bool _isChecked;
        private bool _isPressed;

        public event Action<bool> Toggled;

        public bool IsChecked
        {
            get { return _isChecked; }
            set { SetChecked(value, animate: true); }
        }

        public FoxoToggleSwitch(bool initialChecked)
        {
            _isChecked = initialChecked;
            _trackBrush = FoxoTheme.AnimatableBrush(initialChecked ? FoxoTheme.Accent : FoxoTheme.BorderCtrl);

            Width = TrackW;
            Height = TrackH;
            CornerRadius = new CornerRadius(TrackH / 2.0);
            Background = _trackBrush;
            Cursor = Cursors.Hand;

            _thumbShift = new TranslateTransform(initialChecked ? (TrackW - ThumbD - MarginPx * 2) : 0, 0);
            _thumb = new Border
            {
                Width = ThumbD,
                Height = ThumbD,
                CornerRadius = new CornerRadius(ThumbD / 2.0),
                Background = Brushes.White,
                HorizontalAlignment = HorizontalAlignment.Left,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(MarginPx, 0, 0, 0),
                RenderTransform = _thumbShift
            };
            Child = _thumb;
        }

        public void SetChecked(bool value, bool animate)
        {
            if (_isChecked == value) return;
            _isChecked = value;
            double targetX = value ? (TrackW - ThumbD - MarginPx * 2) : 0.0;
            Color targetColor = value ? FoxoTheme.Accent : FoxoTheme.BorderCtrl;
            if (animate)
            {
                CubicEase ease = new CubicEase { EasingMode = EasingMode.EaseOut };
                Duration d = TimeSpan.FromMilliseconds(180);
                _thumbShift.BeginAnimation(TranslateTransform.XProperty, new DoubleAnimation(targetX, d) { EasingFunction = ease });
                _trackBrush.BeginAnimation(SolidColorBrush.ColorProperty, new ColorAnimation(targetColor, d) { EasingFunction = ease });
            }
            else
            {
                _thumbShift.BeginAnimation(TranslateTransform.XProperty, null);
                _thumbShift.X = targetX;
                _trackBrush.BeginAnimation(SolidColorBrush.ColorProperty, null);
                _trackBrush.Color = targetColor;
            }
            if (Toggled != null) Toggled(value);
        }

        protected override void OnMouseLeftButtonDown(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonDown(e);
            if (!IsEnabled) return;
            _isPressed = true;
            CaptureMouse();
            _thumb.BeginAnimation(FrameworkElement.WidthProperty, new DoubleAnimation(ThumbD + 4, TimeSpan.FromMilliseconds(90)));
            if (_isChecked)
            {
                _thumbShift.BeginAnimation(TranslateTransform.XProperty, new DoubleAnimation(TrackW - (ThumbD + 4) - MarginPx * 2, TimeSpan.FromMilliseconds(90)));
            }
            e.Handled = true;
        }

        protected override void OnMouseLeftButtonUp(MouseButtonEventArgs e)
        {
            base.OnMouseLeftButtonUp(e);
            if (!_isPressed) return;
            _isPressed = false;
            ReleaseMouseCapture();
            _thumb.BeginAnimation(FrameworkElement.WidthProperty, new DoubleAnimation(ThumbD, TimeSpan.FromMilliseconds(140)));
            if (IsMouseOver && IsEnabled)
            {
                SetChecked(!_isChecked, animate: true);
            }
            else
            {
                double restX = _isChecked ? (TrackW - ThumbD - MarginPx * 2) : 0.0;
                _thumbShift.BeginAnimation(TranslateTransform.XProperty, new DoubleAnimation(restX, TimeSpan.FromMilliseconds(140)));
            }
            e.Handled = true;
        }
    }

    internal sealed class FoxoProgressBar : Border
    {
        private readonly Border _fill;
        private double _value;

        public FoxoProgressBar()
        {
            Height = 10;
            CornerRadius = new CornerRadius(5);
            Background = FoxoTheme.Brush(FoxoTheme.SurfaceSoft);
            ClipToBounds = true;

            _fill = new Border
            {
                Height = 10,
                Width = 0,
                CornerRadius = new CornerRadius(5),
                Background = FoxoTheme.Brush(FoxoTheme.Accent),
                HorizontalAlignment = HorizontalAlignment.Left
            };
            Child = _fill;
            SizeChanged += (s, e) => UpdateFillWidth(animate: false);
        }

        public double Value
        {
            get { return _value; }
            set
            {
                _value = Math.Max(0.0, Math.Min(1.0, value));
                UpdateFillWidth(animate: true);
            }
        }

        public void SetImmediate(double value)
        {
            _value = Math.Max(0.0, Math.Min(1.0, value));
            UpdateFillWidth(animate: false);
        }

        private void UpdateFillWidth(bool animate)
        {
            double maxW = ActualWidth > 0 ? ActualWidth : 460;
            double targetW = maxW * _value;
            if (animate)
            {
                _fill.BeginAnimation(FrameworkElement.WidthProperty, new DoubleAnimation(targetW, TimeSpan.FromMilliseconds(160))
                {
                    EasingFunction = new CubicEase { EasingMode = EasingMode.EaseOut }
                });
            }
            else
            {
                _fill.BeginAnimation(FrameworkElement.WidthProperty, null);
                _fill.Width = targetW;
            }
        }
    }

    internal sealed class FoxoStatusDot : Grid
    {
        private readonly Ellipse _halo;
        private readonly Ellipse _core;

        public FoxoStatusDot(Color color)
        {
            Width = 14;
            Height = 14;
            _halo = new Ellipse
            {
                Width = 14,
                Height = 14,
                Fill = FoxoTheme.Brush(color),
                Opacity = 0.25,
                RenderTransformOrigin = new Point(0.5, 0.5),
                RenderTransform = new ScaleTransform(1.0, 1.0)
            };
            _core = new Ellipse
            {
                Width = 8,
                Height = 8,
                Fill = FoxoTheme.Brush(color)
            };
            Children.Add(_halo);
            Children.Add(_core);
        }

        public void StartPulse()
        {
            ScaleTransform st = (ScaleTransform)_halo.RenderTransform;
            DoubleAnimation scaleAnim = new DoubleAnimation(0.85, 1.45, TimeSpan.FromMilliseconds(950))
            {
                AutoReverse = true,
                RepeatBehavior = RepeatBehavior.Forever,
                EasingFunction = new SineEase { EasingMode = EasingMode.EaseInOut }
            };
            DoubleAnimation opAnim = new DoubleAnimation(0.35, 0.08, TimeSpan.FromMilliseconds(950))
            {
                AutoReverse = true,
                RepeatBehavior = RepeatBehavior.Forever,
                EasingFunction = new SineEase { EasingMode = EasingMode.EaseInOut }
            };
            st.BeginAnimation(ScaleTransform.ScaleXProperty, scaleAnim);
            st.BeginAnimation(ScaleTransform.ScaleYProperty, scaleAnim);
            _halo.BeginAnimation(UIElement.OpacityProperty, opAnim);
        }
    }

    internal sealed class FoxoAnimatedCheckmark : Grid
    {
        private readonly ScaleTransform _circleScale;

        public FoxoAnimatedCheckmark()
        {
            Width = 60;
            Height = 60;
            _circleScale = new ScaleTransform(1.0, 1.0);
            Border circle = new Border
            {
                Width = 60,
                Height = 60,
                CornerRadius = new CornerRadius(30),
                Background = FoxoTheme.Brush(FoxoTheme.SuccessBg),
                BorderBrush = FoxoTheme.Brush(FoxoTheme.SuccessBorder),
                BorderThickness = new Thickness(1.5),
                RenderTransformOrigin = new Point(0.5, 0.5),
                RenderTransform = _circleScale
            };
            System.Windows.Shapes.Path check = new System.Windows.Shapes.Path
            {
                Data = Geometry.Parse("M 17,31 L 26,40 L 43,21"),
                Stroke = FoxoTheme.Brush(FoxoTheme.Success),
                StrokeThickness = 3.4,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
                StrokeLineJoin = PenLineJoin.Round
            };
            Children.Add(circle);
            Children.Add(check);
        }

        public void PlayEntrance()
        {
            BackEase ease = new BackEase { EasingMode = EasingMode.EaseOut, Amplitude = 0.45 };
            Duration d = TimeSpan.FromMilliseconds(320);
            _circleScale.BeginAnimation(ScaleTransform.ScaleXProperty, new DoubleAnimation(0.65, 1.0, d) { EasingFunction = ease });
            _circleScale.BeginAnimation(ScaleTransform.ScaleYProperty, new DoubleAnimation(0.65, 1.0, d) { EasingFunction = ease });
        }
    }
}
