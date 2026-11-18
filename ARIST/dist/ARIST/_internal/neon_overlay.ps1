param([Parameter(Mandatory=$true)][string]$FlagPath, [Parameter(Mandatory=$true)][int]$ParentPid)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class AristWindowStyle {
  [DllImport("user32.dll", EntryPoint="GetWindowLongW", SetLastError=true)] public static extern int GetWindowLong(IntPtr hWnd, int nIndex);
  [DllImport("user32.dll", EntryPoint="SetWindowLongW", SetLastError=true)] public static extern int SetWindowLong(IntPtr hWnd, int nIndex, int dwNewLong);
}
'@
$window = New-Object System.Windows.Window
$window.WindowStyle = [System.Windows.WindowStyle]::None
$window.ResizeMode = [System.Windows.ResizeMode]::NoResize
$window.AllowsTransparency = $true
$window.Background = [System.Windows.Media.Brushes]::Transparent
$window.Topmost = $true
$window.ShowInTaskbar = $false
$window.ShowActivated = $false
$window.IsHitTestVisible = $false
$window.Width = [System.Windows.SystemParameters]::PrimaryScreenWidth
$window.Height = 14
$window.Left = 0
$window.Top = [System.Windows.SystemParameters]::PrimaryScreenHeight - 14
$window.WindowStartupLocation = [System.Windows.WindowStartupLocation]::Manual
$window.Opacity = 0.92
$stack = New-Object System.Windows.Controls.Grid
$stack.VerticalAlignment = [System.Windows.VerticalAlignment]::Stretch
foreach ($spec in @(@{Height=12;Color='#075BFF';Blur=12;Opacity=.42}, @{Height=8;Color='#087EFF';Blur=10;Opacity=.58}, @{Height=5;Color='#15B7FF';Blur=7;Opacity=.75}, @{Height=2;Color='#73DFFF';Blur=5;Opacity=.9})) {
  $bar = New-Object System.Windows.Controls.Border
  $bar.Height = $spec.Height
  $bar.VerticalAlignment = [System.Windows.VerticalAlignment]::Bottom
  $brush = New-Object System.Windows.Media.SolidColorBrush
  $brush.Color = [System.Windows.Media.ColorConverter]::ConvertFromString($spec.Color)
  $bar.Background = $brush
  $shadow = New-Object System.Windows.Media.Effects.DropShadowEffect
  $shadow.Color = [System.Windows.Media.ColorConverter]::ConvertFromString($spec.Color)
  $shadow.BlurRadius = $spec.Blur
  $shadow.ShadowDepth = 0
  $shadow.Opacity = $spec.Opacity
  $bar.Effect = $shadow
  $stack.Children.Add($bar) | Out-Null
}
$window.Content = $stack
$window.Add_SourceInitialized({
  $handle = (New-Object System.Windows.Interop.WindowInteropHelper($window)).Handle
  $style = [AristWindowStyle]::GetWindowLong($handle, -20)
  [AristWindowStyle]::SetWindowLong($handle, -20, ($style -bor 0x20 -bor 0x80)) | Out-Null
})
$timer = New-Object System.Windows.Threading.DispatcherTimer
$timer.Interval = [TimeSpan]::FromMilliseconds(180)
$timer.Add_Tick({
  if (-not (Get-Process -Id $ParentPid -ErrorAction SilentlyContinue)) { $timer.Stop(); $window.Close(); return }
  $window.Visibility = if (Test-Path -LiteralPath $FlagPath) { [System.Windows.Visibility]::Visible } else { [System.Windows.Visibility]::Hidden }
})
$window.Visibility = [System.Windows.Visibility]::Hidden
$window.Add_Closed({ $timer.Stop(); [System.Windows.Threading.Dispatcher]::CurrentDispatcher.BeginInvokeShutdown([System.Windows.Threading.DispatcherPriority]::Normal) | Out-Null })
$timer.Start()
$window.Show()
[System.Windows.Threading.Dispatcher]::Run()
