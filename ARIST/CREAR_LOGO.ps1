$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

function New-AtomPng([int]$size, [string]$outputPath) {
    $bitmap = [System.Drawing.Bitmap]::new($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bitmap)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $g.ScaleTransform($size / 512.0, $size / 512.0)

    $tile = [System.Drawing.Drawing2D.GraphicsPath]::new()
    $tile.AddArc(16, 16, 112, 112, 180, 90)
    $tile.AddArc(384, 16, 112, 112, 270, 90)
    $tile.AddArc(384, 384, 112, 112, 0, 90)
    $tile.AddArc(16, 384, 112, 112, 90, 90)
    $tile.CloseFigure()
    $bg = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
        [System.Drawing.Rectangle]::new(0, 0, 512, 512),
        [System.Drawing.Color]::FromArgb(255, 8, 18, 43),
        [System.Drawing.Color]::FromArgb(255, 12, 77, 137),
        45.0
    )
    $g.FillPath($bg, $tile)
    $g.DrawPath([System.Drawing.Pen]::new([System.Drawing.Color]::FromArgb(105, 116, 211, 255), 3), $tile)

    # Halo around the atomic nucleus.
    foreach ($layer in @(
        @{ R = 176; A = 8 }, @{ R = 148; A = 12 }, @{ R = 120; A = 17 },
        @{ R = 92; A = 24 }, @{ R = 70; A = 34 }
    )) {
        $r = [int]$layer.R
        $brush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb([int]$layer.A, 41, 164, 255))
        $g.FillEllipse($brush, 256 - $r, 256 - $r, 2 * $r, 2 * $r)
        $brush.Dispose()
    }

    # Three clean orbital paths, with subtle cyan variation.
    foreach ($orbit in @(
        @{ Angle = 0; Color = [System.Drawing.Color]::FromArgb(225, 116, 218, 255) },
        @{ Angle = 60; Color = [System.Drawing.Color]::FromArgb(205, 61, 177, 255) },
        @{ Angle = -60; Color = [System.Drawing.Color]::FromArgb(205, 61, 177, 255) }
    )) {
        $state = $g.Save()
        $g.TranslateTransform(256, 256)
        $g.RotateTransform([float]$orbit.Angle)
        $pen = [System.Drawing.Pen]::new($orbit.Color, 7)
        $g.DrawEllipse($pen, -194, -74, 388, 148)
        $pen.Dispose()
        $g.Restore($state)
    }

    # Bright electrons at the ends of each orbit.
    foreach ($angle in @(0, 60, -60)) {
        $radians = [Math]::PI * $angle / 180.0
        foreach ($side in @(-1, 1)) {
            $x = 256 + $side * 194 * [Math]::Cos($radians)
            $y = 256 + $side * 194 * [Math]::Sin($radians)
            foreach ($layer in @(@{ R = 28; A = 30 }, @{ R = 19; A = 80 })) {
                $radius = [int]$layer.R
                $brush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb([int]$layer.A, 64, 196, 255))
                $g.FillEllipse($brush, [float]($x - $radius), [float]($y - $radius), 2 * $radius, 2 * $radius)
                $brush.Dispose()
            }
            $core = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
                [System.Drawing.RectangleF]::new([float]($x - 12), [float]($y - 12), 24, 24),
                [System.Drawing.Color]::White,
                [System.Drawing.Color]::FromArgb(255, 72, 203, 255), 45.0)
            $g.FillEllipse($core, [float]($x - 12), [float]($y - 12), 24, 24)
            $core.Dispose()
        }
    }

    # Glassy nucleus with ARIST's initial.
    $nucleus = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
        [System.Drawing.Rectangle]::new(205, 205, 102, 102),
        [System.Drawing.Color]::FromArgb(255, 137, 231, 255),
        [System.Drawing.Color]::FromArgb(255, 37, 118, 236), 45.0)
    $g.FillEllipse($nucleus, 205, 205, 102, 102)
    $nucleus.Dispose()
    $g.DrawEllipse([System.Drawing.Pen]::new([System.Drawing.Color]::FromArgb(230, 194, 245, 255), 4), 205, 205, 102, 102)
    $font = [System.Drawing.Font]::new('Georgia', 62, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $format = [System.Drawing.StringFormat]::new()
    $format.Alignment = [System.Drawing.StringAlignment]::Center
    $format.LineAlignment = [System.Drawing.StringAlignment]::Center
    $g.DrawString('A', $font, [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 244, 251, 255)), [System.Drawing.RectangleF]::new(210, 199, 92, 108), $format)

    $g.Dispose()
    $bitmap.Save($outputPath, [System.Drawing.Imaging.ImageFormat]::Png)
    $bitmap.Dispose()
}

$preview = Join-Path $PSScriptRoot 'arist-logo.png'
$icoPath = Join-Path $PSScriptRoot 'arist-logo.ico'
New-AtomPng 512 $preview

$sizes = @(16, 24, 32, 40, 48, 64, 128, 256)
$frames = @()
foreach ($size in $sizes) {
    $frame = Join-Path ([System.IO.Path]::GetTempPath()) ("arist-icon-{0}.png" -f $size)
    New-AtomPng $size $frame
    $frames += ,([System.IO.File]::ReadAllBytes($frame))
    Remove-Item -LiteralPath $frame -Force
}

$stream = [System.IO.File]::Create($icoPath)
$writer = [System.IO.BinaryWriter]::new($stream)
$writer.Write([UInt16]0); $writer.Write([UInt16]1); $writer.Write([UInt16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
    $size = $sizes[$i]
    $writer.Write([byte]$(if ($size -eq 256) { 0 } else { $size }))
    $writer.Write([byte]$(if ($size -eq 256) { 0 } else { $size }))
    $writer.Write([byte]0); $writer.Write([byte]0)
    $writer.Write([UInt16]1); $writer.Write([UInt16]32)
    $writer.Write([UInt32]$frames[$i].Length)
    $writer.Write([UInt32]$offset)
    $offset += $frames[$i].Length
}
foreach ($frame in $frames) { $writer.Write($frame) }
$writer.Dispose(); $stream.Dispose()
Write-Host "Logo creado: $icoPath"
