using System;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;

namespace FoxoSetup
{
    internal sealed class SetupArgs
    {
        public bool Silent;
        public bool VerySilent;
        public bool Uninstall;
        public bool NoRelaunch;
        public string DirOverride;
        public int WaitPid;
        public string RenderPreviewDir;
    }

    internal sealed class InstallerWindow : Window
    {
        private readonly SetupArgs _args;
        private readonly string _selfExe;
        private readonly PayloadTrailer _trailer;
        private readonly bool _isUninstallMode;
        private readonly bool _isLegacyMigration;
        private readonly string _legacySourceDir;

        private readonly Border _shellBorder;
        private readonly Grid _pageHost;
        private readonly FoxoGhostIconButton _closeBtn;
        private readonly TextBlock _titleBadgeText;

        private UIElement _currentPage;
        private bool _isBusy;
        private string _activeInstallDir;
        private CancellationTokenSource _cts;

        // Setup page controls
        private Grid _setupPage;
        private TextBox _pathInput;
        private TextBlock _spaceHintText;
        private TextBlock _pathErrorText;
        private FoxoToggleSwitch _desktopToggle;
        private FoxoToggleSwitch _startMenuToggle;
        private FoxoToggleSwitch _migrateToggle;
        private FoxoPrimaryButton _installBtn;

        // Progress page controls
        private Grid _progressPage;
        private FoxoStatusDot _statusDot;
        private TextBlock _progressTitle;
        private TextBlock _progressPercent;
        private FoxoProgressBar _progressBar;
        private TextBlock _progressBytesText;
        private TextBlock _progressFileText;

        // Finish page controls
        private Grid _finishPage;
        private FoxoAnimatedCheckmark _finishCheck;
        private TextBlock _finishTitle;
        private TextBlock _finishSubtitle;
        private TextBlock _finishPathText;
        private StackPanel _launchRowPanel;
        private FoxoToggleSwitch _launchToggle;
        private FoxoPrimaryButton _finishBtn;

        // Uninstall confirm page controls
        private Grid _uninstallPage;
        private TextBlock _uninstallPathText;
        private FoxoToggleSwitch _removeDataToggle;
        private FoxoPrimaryButton _confirmUninstallBtn;
        private string _pendingSelfDeleteDir;

        public InstallerWindow(SetupArgs args, string selfExe, PayloadTrailer trailer)
        {
            _args = args;
            _selfExe = selfExe;
            _trailer = trailer;
            _isUninstallMode = args.Uninstall || trailer == null;
            _isLegacyMigration = !_isUninstallMode && PackageExtractor.DetectLegacySingleFileMigration(selfExe);
            _legacySourceDir = _isLegacyMigration ? Path.GetDirectoryName(selfExe) : null;

            Title = _isUninstallMode ? "卸载 Foxo" : string.Format("Foxo v{0} 安装程序", VersionInfo.AppVersion);
            Width = 592;
            Height = _isLegacyMigration ? 544 : 500;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            ResizeMode = ResizeMode.NoResize;
            FontFamily = FoxoTheme.UiFont;
            TextOptions.SetTextFormattingMode(this, TextFormattingMode.Ideal);
            TextOptions.SetTextRenderingMode(this, TextRenderingMode.ClearType);

            Grid outerRoot = new Grid { Margin = new Thickness(16) };

            _shellBorder = new Border
            {
                Background = FoxoTheme.Brush(FoxoTheme.BgWindow),
                BorderBrush = FoxoTheme.Brush(FoxoTheme.BorderLight),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(18),
                ClipToBounds = false,
                Effect = new DropShadowEffect
                {
                    Color = Color.FromRgb(45, 28, 20),
                    BlurRadius = 24,
                    ShadowDepth = 6,
                    Direction = 270,
                    Opacity = 0.14
                }
            };

            Grid shellGrid = new Grid();
            shellGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(56) });
            shellGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1) });
            shellGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });

            // Title bar
            Grid titleBar = BuildTitleBar(out _titleBadgeText, out _closeBtn);
            Grid.SetRow(titleBar, 0);
            shellGrid.Children.Add(titleBar);

            Border headerDivider = new Border
            {
                Height = 1,
                Background = FoxoTheme.Brush(FoxoTheme.BorderLight),
                Margin = new Thickness(20, 0, 20, 0)
            };
            Grid.SetRow(headerDivider, 1);
            shellGrid.Children.Add(headerDivider);

            _pageHost = new Grid
            {
                Margin = new Thickness(24, 18, 24, 22),
                ClipToBounds = true
            };
            Grid.SetRow(_pageHost, 2);
            shellGrid.Children.Add(_pageHost);

            _shellBorder.Child = shellGrid;
            outerRoot.Children.Add(_shellBorder);
            Content = outerRoot;

            BuildAllPages();

            // Resolve initial install directory
            if (!string.IsNullOrWhiteSpace(_args.DirOverride))
            {
                _activeInstallDir = PackageExtractor.NormalizeDirPath(_args.DirOverride);
            }
            else if (_isUninstallMode)
            {
                _activeInstallDir = ResolveUninstallTargetDir();
            }
            else
            {
                string prev = PackageExtractor.ReadPreviousInstallDir();
                if (_isLegacyMigration && PackageExtractor.IsSameDirectory(prev, _legacySourceDir))
                {
                    prev = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Foxo");
                }
                _activeInstallDir = prev;
            }

            _pathInput.Text = _activeInstallDir;
            _uninstallPathText.Text = _activeInstallDir;
            ValidateInstallPath();

            Loaded += OnWindowLoaded;
        }

        private string ResolveUninstallTargetDir()
        {
            string selfDir = Path.GetDirectoryName(_selfExe);
            if (!string.IsNullOrEmpty(selfDir) &&
                (File.Exists(Path.Combine(selfDir, PackageExtractor.ManifestFileName)) ||
                 File.Exists(Path.Combine(selfDir, "Foxo.exe"))))
            {
                return selfDir.TrimEnd('\\');
            }
            return PackageExtractor.ReadPreviousInstallDir();
        }

        private Grid BuildTitleBar(out TextBlock badgeText, out FoxoGhostIconButton closeButton)
        {
            Grid bar = new Grid
            {
                Background = Brushes.Transparent,
                Margin = new Thickness(20, 0, 14, 0)
            };
            bar.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            bar.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            bar.MouseLeftButtonDown += (s, e) =>
            {
                if (e.ButtonState == MouseButtonState.Pressed)
                {
                    try { DragMove(); } catch { }
                }
            };

            StackPanel left = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                VerticalAlignment = VerticalAlignment.Center
            };
            left.Children.Add(FoxoTheme.CreateFoxoLogo(26));
            left.Children.Add(new TextBlock
            {
                Text = "Foxo",
                FontFamily = FoxoTheme.UiFont,
                FontSize = 15.5,
                FontWeight = FontWeights.Bold,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary),
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(10, 0, 0, 0)
            });

            badgeText = new TextBlock
            {
                Text = _isUninstallMode ? "卸载程序" : string.Format("v{0}", VersionInfo.AppVersion),
                FontFamily = FoxoTheme.UiFont,
                FontSize = 11.5,
                FontWeight = FontWeights.Bold,
                Foreground = FoxoTheme.Brush(_isUninstallMode ? FoxoTheme.Danger : FoxoTheme.AccentDark)
            };
            Border pill = new Border
            {
                Background = FoxoTheme.Brush(_isUninstallMode ? FoxoTheme.DangerBg : FoxoTheme.AccentBg),
                BorderBrush = FoxoTheme.Brush(_isUninstallMode ? FoxoTheme.DangerBorder : FoxoTheme.AccentBadgeBorder),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(10),
                Padding = new Thickness(8, 2, 8, 2),
                Margin = new Thickness(9, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = badgeText
            };
            left.Children.Add(pill);
            Grid.SetColumn(left, 0);
            bar.Children.Add(left);

            StackPanel right = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                VerticalAlignment = VerticalAlignment.Center
            };
            FoxoGhostIconButton minBtn = new FoxoGhostIconButton(isClose: false)
            {
                Margin = new Thickness(0, 0, 4, 0),
                ToolTip = "最小化"
            };
            minBtn.Click += (s, e) => WindowState = WindowState.Minimized;

            closeButton = new FoxoGhostIconButton(isClose: true) { ToolTip = "关闭" };
            closeButton.Click += (s, e) =>
            {
                if (!_isBusy) Close();
            };

            right.Children.Add(minBtn);
            right.Children.Add(closeButton);
            Grid.SetColumn(right, 1);
            bar.Children.Add(right);

            return bar;
        }

        private void BuildAllPages()
        {
            _setupPage = BuildSetupPage();
            _progressPage = BuildProgressPage();
            _finishPage = BuildFinishPage();
            _uninstallPage = BuildUninstallConfirmPage();

            foreach (UIElement page in new UIElement[] { _setupPage, _progressPage, _finishPage, _uninstallPage })
            {
                page.Visibility = Visibility.Collapsed;
                _pageHost.Children.Add(page);
            }
        }

        private Grid BuildSetupPage()
        {
            Grid page = new Grid();
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            page.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            // Hero header
            StackPanel hero = new StackPanel { Margin = new Thickness(0, 0, 0, 14) };
            hero.Children.Add(new TextBlock
            {
                Text = "安装 Foxo 游戏实时翻译",
                FontSize = 19,
                FontWeight = FontWeights.Bold,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary)
            });
            hero.Children.Add(new TextBlock
            {
                Text = "外部透明覆盖层 · 零注入更安全 · DirectML 显卡加速 OCR",
                FontSize = 12.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextSecondary),
                Margin = new Thickness(0, 4, 0, 0)
            });

            if (_isLegacyMigration)
            {
                Border migBanner = new Border
                {
                    Background = FoxoTheme.Brush(FoxoTheme.AccentBg),
                    BorderBrush = FoxoTheme.Brush(FoxoTheme.AccentBadgeBorder),
                    BorderThickness = new Thickness(1),
                    CornerRadius = new CornerRadius(10),
                    Padding = new Thickness(12, 8, 12, 8),
                    Margin = new Thickness(0, 10, 0, 0),
                    Child = new TextBlock
                    {
                        Text = "检测到从旧版单文件升级，已为您选择独立安装目录并支持自动迁移配置与词库。",
                        FontSize = 12,
                        Foreground = FoxoTheme.Brush(FoxoTheme.AccentDark),
                        TextWrapping = TextWrapping.Wrap
                    }
                };
                hero.Children.Add(migBanner);
            }
            Grid.SetRow(hero, 0);
            page.Children.Add(hero);

            // Card 1: Install path
            StackPanel pathCardContent = new StackPanel();
            pathCardContent.Children.Add(new TextBlock
            {
                Text = "安装目录",
                FontSize = 13,
                FontWeight = FontWeights.Bold,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary),
                Margin = new Thickness(0, 0, 0, 8)
            });

            Grid pathRow = new Grid();
            pathRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            pathRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(10) });
            pathRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            Border inputFrame = new Border
            {
                Background = FoxoTheme.Brush(FoxoTheme.SurfaceElevated),
                BorderBrush = FoxoTheme.Brush(FoxoTheme.BorderCtrl),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(9),
                Height = 36,
                Padding = new Thickness(10, 0, 10, 0)
            };
            _pathInput = new TextBox
            {
                BorderThickness = new Thickness(0),
                Background = Brushes.Transparent,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary),
                CaretBrush = FoxoTheme.Brush(FoxoTheme.Accent),
                FontFamily = FoxoTheme.UiFont,
                FontSize = 13,
                VerticalContentAlignment = VerticalAlignment.Center
            };
            _pathInput.TextChanged += (s, e) => ValidateInstallPath();
            inputFrame.Child = _pathInput;
            Grid.SetColumn(inputFrame, 0);
            pathRow.Children.Add(inputFrame);

            FoxoSecondaryButton browseBtn = new FoxoSecondaryButton("浏览", minWidth: 74, height: 36);
            browseBtn.Click += (s, e) =>
            {
                string picked = ModernFolderPicker.PickFolder(this, _pathInput.Text);
                if (!string.IsNullOrWhiteSpace(picked))
                {
                    // Append \Foxo when user picks a root or non-Foxo parent directory
                    string normalized = PackageExtractor.NormalizeDirPath(picked);
                    string leaf = Path.GetFileName(normalized.TrimEnd('\\', '/'));
                    if (!string.Equals(leaf, "Foxo", StringComparison.OrdinalIgnoreCase) &&
                        !File.Exists(Path.Combine(normalized, "Foxo.exe")))
                    {
                        normalized = Path.Combine(normalized, "Foxo");
                    }
                    _pathInput.Text = normalized;
                }
            };
            Grid.SetColumn(browseBtn, 2);
            pathRow.Children.Add(browseBtn);
            pathCardContent.Children.Add(pathRow);

            _spaceHintText = new TextBlock
            {
                FontSize = 11.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextMuted),
                Margin = new Thickness(2, 7, 0, 0)
            };
            pathCardContent.Children.Add(_spaceHintText);

            _pathErrorText = new TextBlock
            {
                FontSize = 11.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.Danger),
                Margin = new Thickness(2, 4, 0, 0),
                TextWrapping = TextWrapping.Wrap,
                Visibility = Visibility.Collapsed
            };
            pathCardContent.Children.Add(_pathErrorText);

            Border pathCard = FoxoTheme.CreateCard(pathCardContent, new Thickness(14, 12, 14, 12));
            pathCard.Margin = new Thickness(0, 0, 0, 12);
            Grid.SetRow(pathCard, 1);
            page.Children.Add(pathCard);

            // Card 2: Shortcuts & options
            StackPanel optStack = new StackPanel();
            _desktopToggle = new FoxoToggleSwitch(true);
            optStack.Children.Add(CreateToggleRow("创建桌面快捷方式", "在桌面生成 Foxo 启动图标", _desktopToggle));
            optStack.Children.Add(FoxoTheme.CreateHairline(new Thickness(0, 9, 0, 9)));

            _startMenuToggle = new FoxoToggleSwitch(true);
            optStack.Children.Add(CreateToggleRow("创建开始菜单快捷方式", "在开始菜单添加启动与卸载入口", _startMenuToggle));

            if (_isLegacyMigration)
            {
                optStack.Children.Add(FoxoTheme.CreateHairline(new Thickness(0, 9, 0, 9)));
                _migrateToggle = new FoxoToggleSwitch(true);
                optStack.Children.Add(CreateToggleRow("迁移旧目录配置与词库", "自动复制原目录 config.json 与 data 词库", _migrateToggle));
            }

            Border optCard = FoxoTheme.CreateCard(optStack, new Thickness(14, 12, 14, 12));
            Grid.SetRow(optCard, 2);
            page.Children.Add(optCard);

            // Footer
            Grid footer = new Grid { Margin = new Thickness(0, 14, 0, 0) };
            footer.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            footer.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            TextBlock licenseLbl = new TextBlock
            {
                Text = "GNU AGPL-3.0 开源免费软件",
                FontSize = 12,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextMuted),
                VerticalAlignment = VerticalAlignment.Center
            };
            Grid.SetColumn(licenseLbl, 0);
            footer.Children.Add(licenseLbl);

            _installBtn = new FoxoPrimaryButton("立即安装", isDanger: false, minWidth: 128, height: 40);
            _installBtn.Click += (s, e) => BeginInstallFlow();
            Grid.SetColumn(_installBtn, 1);
            footer.Children.Add(_installBtn);

            Grid.SetRow(footer, 4);
            page.Children.Add(footer);

            return page;
        }

        private Grid BuildProgressPage()
        {
            Grid page = new Grid();
            page.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            page.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });

            StackPanel center = new StackPanel { VerticalAlignment = VerticalAlignment.Center };

            StackPanel headRow = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(0, 0, 0, 14)
            };
            _statusDot = new FoxoStatusDot(FoxoTheme.Accent) { Margin = new Thickness(0, 0, 10, 0) };
            _progressTitle = new TextBlock
            {
                Text = string.Format("正在安装 Foxo v{0}...", VersionInfo.AppVersion),
                FontSize = 18,
                FontWeight = FontWeights.Bold,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary),
                VerticalAlignment = VerticalAlignment.Center
            };
            headRow.Children.Add(_statusDot);
            headRow.Children.Add(_progressTitle);
            center.Children.Add(headRow);

            StackPanel cardInner = new StackPanel();
            Grid pctRow = new Grid { Margin = new Thickness(0, 0, 0, 10) };
            pctRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            pctRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            _progressBytesText = new TextBlock
            {
                Text = "正在准备...",
                FontSize = 12.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextSecondary),
                VerticalAlignment = VerticalAlignment.Center
            };
            _progressPercent = new TextBlock
            {
                Text = "0%",
                FontSize = 15,
                FontWeight = FontWeights.Bold,
                Foreground = FoxoTheme.Brush(FoxoTheme.AccentDark),
                VerticalAlignment = VerticalAlignment.Center
            };
            Grid.SetColumn(_progressBytesText, 0);
            Grid.SetColumn(_progressPercent, 1);
            pctRow.Children.Add(_progressBytesText);
            pctRow.Children.Add(_progressPercent);
            cardInner.Children.Add(pctRow);

            _progressBar = new FoxoProgressBar();
            cardInner.Children.Add(_progressBar);

            _progressFileText = new TextBlock
            {
                Text = "等待开始...",
                FontFamily = FoxoTheme.MonoFont,
                FontSize = 11.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextMuted),
                TextTrimming = TextTrimming.CharacterEllipsis,
                Margin = new Thickness(0, 10, 0, 0)
            };
            cardInner.Children.Add(_progressFileText);

            center.Children.Add(FoxoTheme.CreateCard(cardInner, new Thickness(18, 16, 18, 16)));
            center.Children.Add(new TextBlock
            {
                Text = "安装过程中会保留您的个人配置、词库包与本地缓存数据，请稍候...",
                FontSize = 12,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextMuted),
                Margin = new Thickness(2, 12, 0, 0)
            });

            Grid.SetRow(center, 1);
            page.Children.Add(center);
            return page;
        }

        private Grid BuildFinishPage()
        {
            Grid page = new Grid();
            page.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            StackPanel body = new StackPanel
            {
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Stretch
            };

            _finishCheck = new FoxoAnimatedCheckmark
            {
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 0, 0, 14)
            };
            body.Children.Add(_finishCheck);

            _finishTitle = new TextBlock
            {
                Text = string.Format("Foxo v{0} 安装完成", VersionInfo.AppVersion),
                FontSize = 19,
                FontWeight = FontWeights.Bold,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary),
                HorizontalAlignment = HorizontalAlignment.Center
            };
            body.Children.Add(_finishTitle);

            _finishSubtitle = new TextBlock
            {
                Text = "已自动创建快捷方式并注册卸载入口，随时可以开启翻译",
                FontSize = 12.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextSecondary),
                HorizontalAlignment = HorizontalAlignment.Center,
                Margin = new Thickness(0, 5, 0, 18)
            };
            body.Children.Add(_finishSubtitle);

            StackPanel summaryInner = new StackPanel();
            _finishPathText = new TextBlock
            {
                FontSize = 12.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextSecondary),
                TextTrimming = TextTrimming.CharacterEllipsis
            };
            summaryInner.Children.Add(_finishPathText);

            _launchRowPanel = new StackPanel();
            _launchRowPanel.Children.Add(FoxoTheme.CreateHairline(new Thickness(0, 10, 0, 10)));
            _launchToggle = new FoxoToggleSwitch(true);
            _launchRowPanel.Children.Add(CreateToggleRow("立即启动 Foxo", "点击完成后直接打开软件主界面", _launchToggle));
            summaryInner.Children.Add(_launchRowPanel);

            body.Children.Add(FoxoTheme.CreateCard(summaryInner, new Thickness(16, 13, 16, 13)));
            Grid.SetRow(body, 0);
            page.Children.Add(body);

            Grid footer = new Grid { Margin = new Thickness(0, 14, 0, 0) };
            _finishBtn = new FoxoPrimaryButton("完成", isDanger: false, minWidth: 124, height: 40)
            {
                HorizontalAlignment = HorizontalAlignment.Right
            };
            _finishBtn.Click += (s, e) =>
            {
                if (!_isUninstallMode && _launchToggle.IsChecked && !_args.NoRelaunch)
                {
                    try { PackageExtractor.LaunchInstalledFoxo(_activeInstallDir); } catch { }
                }
                Close();
            };
            footer.Children.Add(_finishBtn);
            Grid.SetRow(footer, 1);
            page.Children.Add(footer);

            return page;
        }

        private Grid BuildUninstallConfirmPage()
        {
            Grid page = new Grid();
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            page.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            page.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

            StackPanel hero = new StackPanel { Margin = new Thickness(0, 0, 0, 16) };
            hero.Children.Add(new TextBlock
            {
                Text = "卸载 Foxo",
                FontSize = 19,
                FontWeight = FontWeights.Bold,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary)
            });
            hero.Children.Add(new TextBlock
            {
                Text = "将移除程序文件、快捷方式及系统卸载注册信息",
                FontSize = 12.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextSecondary),
                Margin = new Thickness(0, 4, 0, 0)
            });
            Grid.SetRow(hero, 0);
            page.Children.Add(hero);

            StackPanel cardInner = new StackPanel();
            cardInner.Children.Add(new TextBlock
            {
                Text = "当前安装目录",
                FontSize = 12.5,
                FontWeight = FontWeights.Bold,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary),
                Margin = new Thickness(0, 0, 0, 4)
            });
            _uninstallPathText = new TextBlock
            {
                FontSize = 12.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextSecondary),
                TextTrimming = TextTrimming.CharacterEllipsis
            };
            cardInner.Children.Add(_uninstallPathText);
            cardInner.Children.Add(FoxoTheme.CreateHairline(new Thickness(0, 12, 0, 12)));

            _removeDataToggle = new FoxoToggleSwitch(false);
            cardInner.Children.Add(CreateToggleRow(
                "同时删除个人配置、词库与缓存",
                "默认关闭，保留 config.json 与 data 目录方便日后重装",
                _removeDataToggle));

            Border card = FoxoTheme.CreateCard(cardInner, new Thickness(16, 14, 16, 14));
            Grid.SetRow(card, 1);
            page.Children.Add(card);

            StackPanel btns = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                HorizontalAlignment = HorizontalAlignment.Right,
                Margin = new Thickness(0, 14, 0, 0)
            };
            FoxoSecondaryButton cancelBtn = new FoxoSecondaryButton("取消", minWidth: 88, height: 40)
            {
                Margin = new Thickness(0, 0, 10, 0)
            };
            cancelBtn.Click += (s, e) => Close();

            _confirmUninstallBtn = new FoxoPrimaryButton("确认卸载", isDanger: true, minWidth: 118, height: 40);
            _confirmUninstallBtn.Click += (s, e) => BeginUninstallFlow();

            btns.Children.Add(cancelBtn);
            btns.Children.Add(_confirmUninstallBtn);
            Grid.SetRow(btns, 3);
            page.Children.Add(btns);

            return page;
        }

        private static Grid CreateToggleRow(string title, string subtitle, FoxoToggleSwitch toggle)
        {
            Grid row = new Grid();
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            StackPanel textCol = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) };
            textCol.Children.Add(new TextBlock
            {
                Text = title,
                FontSize = 13,
                FontWeight = FontWeights.Medium,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextPrimary)
            });
            textCol.Children.Add(new TextBlock
            {
                Text = subtitle,
                FontSize = 11.5,
                Foreground = FoxoTheme.Brush(FoxoTheme.TextMuted),
                Margin = new Thickness(0, 2, 0, 0)
            });
            Grid.SetColumn(textCol, 0);
            row.Children.Add(textCol);

            toggle.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(toggle, 1);
            row.Children.Add(toggle);
            return row;
        }

        private void OnWindowLoaded(object sender, RoutedEventArgs e)
        {
            if (!string.IsNullOrWhiteSpace(_args.RenderPreviewDir))
            {
                RenderAllPreviews(_args.RenderPreviewDir);
                Close();
                return;
            }

            // Smooth window open fade + subtle upward glide
            TranslateTransform shift = new TranslateTransform(0, 14);
            _shellBorder.RenderTransform = shift;
            _shellBorder.Opacity = 0.0;
            CubicEase ease = new CubicEase { EasingMode = EasingMode.EaseOut };
            Duration d = TimeSpan.FromMilliseconds(240);
            shift.BeginAnimation(TranslateTransform.YProperty, new DoubleAnimation(14.0, 0.0, d) { EasingFunction = ease });
            _shellBorder.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimation(0.0, 1.0, d) { EasingFunction = ease });

            if (_isUninstallMode)
            {
                SwitchPage(_uninstallPage, animate: false);
            }
            else if (_args.Silent)
            {
                _titleBadgeText.Text = string.Format("自动更新 v{0}", VersionInfo.AppVersion);
                BeginInstallFlow();
            }
            else
            {
                SwitchPage(_setupPage, animate: false);
            }
        }

        private void SwitchPage(UIElement target, bool animate, bool forward = true)
        {
            if (!animate || _currentPage == null)
            {
                if (_currentPage != null) _currentPage.Visibility = Visibility.Collapsed;
                target.Visibility = Visibility.Visible;
                target.Opacity = 1.0;
                target.RenderTransform = null;
            }
            else
            {
                FoxoTheme.AnimatePageTransition(_pageHost, _currentPage, target, forward);
            }
            _currentPage = target;
        }

        private void ValidateInstallPath()
        {
            if (_isUninstallMode) return;
            string raw = (_pathInput.Text ?? "").Trim();
            long required = _trailer != null ? _trailer.UncompressedSize + 20L * 1024 * 1024 : VersionInfo.RequiredDiskBytes;

            if (string.IsNullOrWhiteSpace(raw) || raw.Length < 3 || !Path.IsPathRooted(raw))
            {
                ShowPathError("请输入有效的绝对安装路径（例如 C:\\Program Files\\Foxo）");
                _spaceHintText.Text = string.Format("需要磁盘空间：{0}", PackageExtractor.FormatBytes(required));
                _installBtn.IsEnabled = false;
                return;
            }

            string full;
            try
            {
                full = PackageExtractor.NormalizeDirPath(raw);
            }
            catch
            {
                ShowPathError("路径包含非法字符，请重新选择目录");
                _installBtn.IsEnabled = false;
                return;
            }

            if (_isLegacyMigration && PackageExtractor.IsSameDirectory(full, _legacySourceDir))
            {
                ShowPathError("旧版单文件升级不能安装到原 Foxo.exe 所在目录，请选择新目录");
                _installBtn.IsEnabled = false;
                return;
            }

            string unsafeReason;
            if (PackageExtractor.IsUnsafeTargetDir(full, out unsafeReason))
            {
                ShowPathError(unsafeReason ?? "所选目录不允许作为安装路径，请选择独立子文件夹");
                _installBtn.IsEnabled = false;
                return;
            }

            long avail = PackageExtractor.GetAvailableDiskBytes(full);
            _spaceHintText.Text = string.Format(
                "所需空间：{0}    可用空间：{1}",
                PackageExtractor.FormatBytes(required),
                PackageExtractor.FormatBytes(avail));

            if (avail >= 0 && avail < required)
            {
                ShowPathError("目标磁盘可用空间不足，请更换其他盘符或清理空间");
                _installBtn.IsEnabled = false;
                return;
            }

            _pathErrorText.Visibility = Visibility.Collapsed;
            _activeInstallDir = full;
            bool isUpgrade = File.Exists(Path.Combine(full, "Foxo.exe"));
            _installBtn.Text = isUpgrade ? "覆盖更新" : "立即安装";
            _installBtn.IsEnabled = true;
        }

        private void ShowPathError(string msg)
        {
            _pathErrorText.Text = msg;
            _pathErrorText.Visibility = Visibility.Visible;
        }

        private async void BeginInstallFlow()
        {
            if (_isBusy) return;
            _isBusy = true;
            _closeBtn.IsEnabled = false;
            _closeBtn.Opacity = 0.35;
            _cts = new CancellationTokenSource();

            string targetDir = _args.Silent
                ? PackageExtractor.NormalizeDirPath(_activeInstallDir)
                : PackageExtractor.NormalizeDirPath(_pathInput.Text);
            _activeInstallDir = targetDir;

            _progressTitle.Text = _args.Silent
                ? string.Format("正在自动更新 Foxo v{0}...", VersionInfo.AppVersion)
                : string.Format("正在安装 Foxo v{0}...", VersionInfo.AppVersion);
            _progressBar.SetImmediate(0);
            _progressPercent.Text = "0%";
            _progressBytesText.Text = "正在校验安装包...";
            _progressFileText.Text = targetDir;

            SwitchPage(_progressPage, animate: !_args.Silent, forward: true);
            _statusDot.StartPulse();

            InstallOptions opts = new InstallOptions
            {
                TargetDir = targetDir,
                CreateDesktopShortcut = _args.Silent ? true : _desktopToggle.IsChecked,
                CreateStartMenuShortcut = _args.Silent ? true : _startMenuToggle.IsChecked,
                MigrateLegacyUserData = _isLegacyMigration && _migrateToggle != null && _migrateToggle.IsChecked,
                LegacySourceDir = _legacySourceDir,
                WaitPid = _args.WaitPid,
                ForceCloseTarget = true
            };

            try
            {
                await Task.Run(() =>
                {
                    PackageExtractor.Install(
                        _selfExe,
                        _trailer,
                        opts,
                        (pct, file, written, total) =>
                        {
                            Dispatcher.BeginInvoke(new Action(() =>
                            {
                                _progressBar.Value = pct;
                                _progressPercent.Text = string.Format("{0}%", (int)Math.Round(pct * 100.0));
                                if (total > 0 && written > 0)
                                {
                                    _progressBytesText.Text = string.Format(
                                        "已写入 {0} / {1}",
                                        PackageExtractor.FormatBytes(written),
                                        PackageExtractor.FormatBytes(total));
                                }
                                _progressFileText.Text = file;
                            }));
                        },
                        status =>
                        {
                            Dispatcher.BeginInvoke(new Action(() =>
                            {
                                _progressTitle.Text = status;
                            }));
                        },
                        _cts.Token);
                });

                _isBusy = false;
                _closeBtn.IsEnabled = true;
                _closeBtn.Opacity = 1.0;

                if (_args.Silent)
                {
                    if (!_args.NoRelaunch)
                    {
                        try { PackageExtractor.LaunchInstalledFoxo(_activeInstallDir); } catch { }
                    }
                    Close();
                    return;
                }

                _finishTitle.Text = string.Format("Foxo v{0} 安装完成", VersionInfo.AppVersion);
                _finishSubtitle.Text = "快捷方式与卸载入口已就绪，您的配置和词库已完整保留";
                _finishPathText.Text = "安装位置：" + _activeInstallDir;
                _launchRowPanel.Visibility = Visibility.Visible;
                SwitchPage(_finishPage, animate: true, forward: true);
                _finishCheck.PlayEntrance();
            }
            catch (Exception ex)
            {
                _isBusy = false;
                _closeBtn.IsEnabled = true;
                _closeBtn.Opacity = 1.0;
                MessageBox.Show(
                    this,
                    "安装过程中发生错误：\n\n" + ex.Message,
                    "Foxo 安装程序",
                    MessageBoxButton.OK,
                    MessageBoxImage.Error);
                if (_args.Silent)
                {
                    Close();
                }
                else
                {
                    SwitchPage(_setupPage, animate: true, forward: false);
                }
            }
        }

        private async void BeginUninstallFlow()
        {
            if (_isBusy) return;
            _isBusy = true;
            _closeBtn.IsEnabled = false;
            _closeBtn.Opacity = 0.35;

            bool removeData = _removeDataToggle.IsChecked;
            _progressTitle.Text = "正在卸载 Foxo...";
            _progressBar.SetImmediate(0);
            _progressPercent.Text = "0%";
            _progressBytesText.Text = "准备移除程序文件...";
            _progressFileText.Text = _activeInstallDir;

            SwitchPage(_progressPage, animate: true, forward: true);
            _statusDot.StartPulse();

            try
            {
                await Task.Run(() =>
                {
                    PackageExtractor.Uninstall(
                        _activeInstallDir,
                        removeData,
                        (pct, detail) =>
                        {
                            Dispatcher.BeginInvoke(new Action(() =>
                            {
                                _progressBar.Value = pct;
                                _progressPercent.Text = string.Format("{0}%", (int)Math.Round(pct * 100.0));
                                _progressBytesText.Text = "正在清理...";
                                _progressFileText.Text = detail;
                            }));
                        },
                        status =>
                        {
                            Dispatcher.BeginInvoke(new Action(() =>
                            {
                                _progressTitle.Text = status;
                            }));
                        });
                });

                _isBusy = false;
                _closeBtn.IsEnabled = true;
                _closeBtn.Opacity = 1.0;

                _finishTitle.Text = "Foxo 已卸载完成";
                _finishSubtitle.Text = removeData
                    ? "程序文件与个人配置数据已全部清理"
                    : "程序文件已移除，个人配置与词库目录已为您保留";
                _finishPathText.Text = "原安装目录：" + _activeInstallDir;
                _launchRowPanel.Visibility = Visibility.Collapsed;
                _pendingSelfDeleteDir = _activeInstallDir;
                SwitchPage(_finishPage, animate: true, forward: true);
                _finishCheck.PlayEntrance();
            }
            catch (Exception ex)
            {
                _isBusy = false;
                _closeBtn.IsEnabled = true;
                _closeBtn.Opacity = 1.0;
                MessageBox.Show(
                    this,
                    "卸载过程中发生错误：\n\n" + ex.Message,
                    "卸载 Foxo",
                    MessageBoxButton.OK,
                    MessageBoxImage.Error);
                SwitchPage(_uninstallPage, animate: true, forward: false);
            }
        }

        protected override void OnClosed(EventArgs e)
        {
            string dir = _pendingSelfDeleteDir;
            _pendingSelfDeleteDir = null;
            if (!string.IsNullOrWhiteSpace(dir))
            {
                PackageExtractor.ScheduleSelfDelete(dir);
            }
            base.OnClosed(e);
        }

        private void RenderAllPreviews(string outDir)
        {
            Directory.CreateDirectory(outDir);

            // 1. Setup page
            _titleBadgeText.Text = string.Format("v{0}", VersionInfo.AppVersion);
            SwitchPage(_setupPage, animate: false);
            SaveWindowPng(Path.Combine(outDir, "01_setup.png"));

            // 2. Progress page
            _progressTitle.Text = string.Format("正在安装 Foxo v{0}...", VersionInfo.AppVersion);
            _progressBar.SetImmediate(0.64);
            _progressPercent.Text = "64%";
            _progressBytesText.Text = "已写入 192.4 / 300.6 MB";
            _progressFileText.Text = "_internal/models/ocr/ch_PP-OCRv5_rec_mobile_fp16.onnx";
            SwitchPage(_progressPage, animate: false);
            SaveWindowPng(Path.Combine(outDir, "02_progress.png"));

            // 3. Finish page
            _finishTitle.Text = string.Format("Foxo v{0} 安装完成", VersionInfo.AppVersion);
            _finishSubtitle.Text = "快捷方式与卸载入口已就绪，您的配置和词库已完整保留";
            _finishPathText.Text = "安装位置：C:\\Program Files\\Foxo";
            _launchRowPanel.Visibility = Visibility.Visible;
            SwitchPage(_finishPage, animate: false);
            SaveWindowPng(Path.Combine(outDir, "03_finish.png"));

            // 4. Uninstall confirm page
            _titleBadgeText.Text = "卸载程序";
            _uninstallPathText.Text = "C:\\Program Files\\Foxo";
            SwitchPage(_uninstallPage, animate: false);
            SaveWindowPng(Path.Combine(outDir, "04_uninstall.png"));
        }

        private void SaveWindowPng(string pngPath)
        {
            UpdateLayout();
            double dpi = 96.0;
            int w = (int)Math.Ceiling(ActualWidth);
            int h = (int)Math.Ceiling(ActualHeight);
            if (w <= 0 || h <= 0)
            {
                w = (int)Width;
                h = (int)Height;
            }
            RenderTargetBitmap rtb = new RenderTargetBitmap(w, h, dpi, dpi, PixelFormats.Pbgra32);
            rtb.Render(this);
            PngBitmapEncoder enc = new PngBitmapEncoder();
            enc.Frames.Add(BitmapFrame.Create(rtb));
            using (FileStream fs = new FileStream(pngPath, FileMode.Create, FileAccess.Write))
            {
                enc.Save(fs);
            }
        }
    }
}
