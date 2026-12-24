param(
    [ValidateSet('', 'test', 'core', 'all', 'edit')]
    [string]$Mode = '',

    [string[]]$Extra = @(),

    [string]$Output = 'repo_bundle.txt'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root

function Get-ProjectTree {
    param(
        [string]$BasePath,
        [string]$ExcludeFileName
    )

    $excludeDirs = @('__pycache__', '.pytest_cache', '.git', 'project.git', 'log', 'Instrument_Guides')
    $lines = [System.Collections.Generic.List[string]]::new()
    $lines.Add('.')

    function Walk {
        param(
            [string]$DirPath,
            [string]$Prefix
        )

        $items = @(
            Get-ChildItem -LiteralPath $DirPath -Force |
                Where-Object {
                    if ($_.PSIsContainer) {
                        $excludeDirs -notcontains $_.Name
                    } else {
                        $_.Name -ne $ExcludeFileName -and $_.Extension -ne '.pyc'
                    }
                } |
                Sort-Object @{ Expression = { -not $_.PSIsContainer } }, Name
        )

        for ($i = 0; $i -lt $items.Count; $i++) {
            $item = $items[$i]
            $isLast = ($i -eq ($items.Count - 1))
            $connector = if ($isLast) { '└── ' } else { '├── ' }
            $suffix = if ($item.PSIsContainer) { '/' } else { '' }
            $lines.Add("$Prefix$connector$($item.Name)$suffix")

            if ($item.PSIsContainer) {
                $childPrefix = $Prefix + $(if ($isLast) { '    ' } else { '│   ' })
                Walk -DirPath $item.FullName -Prefix $childPrefix
            }
        }
    }

    Walk -DirPath $BasePath -Prefix ''
    return $lines
}

if (-not $Mode) {
    $menu = @(
        @{ Key = '1'; Mode = 'test'; Desc = 'test - 寫新測項（AGENTS.md、open_bench、驅動、範例測項）' },
        @{ Key = '2'; Mode = 'core'; Desc = 'core - 改核心架構（main.py、探索、visa_base、bench、驅動）' },
        @{ Key = '3'; Mode = 'all';  Desc = 'all  - 整包匯出（所有 git 追蹤的 .py / .md / .gitignore）' },
        @{ Key = '4'; Mode = 'edit'; Desc = 'edit - 自選檔案（支援單選或逗號多選，如 2,5）' }
    )

    Write-Host '請選擇打包模式：' -ForegroundColor Cyan
    foreach ($item in $menu) {
        Write-Host "  $($item.Key). $($item.Desc)" -ForegroundColor Yellow
    }

    while (-not $Mode) {
        $choice = (Read-Host '輸入編號或模式名稱 [預設 1: test]').Trim().ToLower()
        if (-not $choice) {
            $Mode = 'test'
            break
        }
        $hit = $menu | Where-Object { $_.Key -eq $choice -or $_.Mode -eq $choice } | Select-Object -First 1
        if ($hit) {
            $Mode = $hit.Mode
        } else {
            Write-Host "無效輸入：$choice，請輸入 1、2、3、4 或 test / core / all / edit。" -ForegroundColor Red
        }
    }
}

switch ($Mode) {
    'test' {
        $files = @(
            'AGENTS.md',
            'common/bench.py',
            'drivers/ITECH_IT6412.py',
            'drivers/Picotest_M3500A.py',
            'tests/quick_dmm_check.py'
        )
    }
    'core' {
        $files = @(
            'AGENTS.md',
            'main.py',
            'instrument_discovery.py',
            'common/bench.py',
            'common/visa_base.py',
            'drivers/ITECH_IT6412.py',
            'drivers/Picotest_M3500A.py'
        )
    }
    'all' {
        $files = @(git ls-files -- '*.py' '*.md' '.gitignore')
    }
    'edit' {
        $candidates = @(
            Get-ChildItem -LiteralPath $root -Recurse -File |
                Where-Object {
                    $rel = $_.FullName.Substring($root.Length).TrimStart('\', '/') -replace '\\', '/'
                    $rel -notmatch '^(?:__pycache__|\.pytest_cache|\.git|project\.git|log|Instrument_Guides)/' -and
                    $rel -notmatch '/__pycache__/' -and
                    ($_.Extension -in '.py', '.md' -or $_.Name -eq '.gitignore')
                } |
                ForEach-Object {
                    $_.FullName.Substring($root.Length).TrimStart('\', '/') -replace '\\', '/'
                } |
                Sort-Object
        )

        if ($candidates.Count -eq 0) {
            throw '找不到可選擇的檔案。'
        }

        Write-Host '請選擇要打包的檔案（單選或逗號分隔多選，例如 2,5）：' -ForegroundColor Cyan
        for ($i = 0; $i -lt $candidates.Count; $i++) {
            Write-Host ("  {0}. {1}" -f ($i + 1), $candidates[$i]) -ForegroundColor Yellow
        }

        $selected = [System.Collections.Generic.List[string]]::new()
        while ($selected.Count -eq 0) {
            $rawPick = (Read-Host "輸入編號 [1..$($candidates.Count)] 或相對路徑（可逗號分隔）").Trim()
            $tokens = @($rawPick -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
            if ($tokens.Count -eq 0) {
                Write-Host '未輸入任何項目，請重新選擇。' -ForegroundColor Red
                continue
            }

            $temp = [System.Collections.Generic.List[string]]::new()
            $invalid = [System.Collections.Generic.List[string]]::new()

            foreach ($token in $tokens) {
                if ($token -match '^\d+$') {
                    $idx = [int]$token - 1
                    if ($idx -ge 0 -and $idx -lt $candidates.Count) {
                        $pathItem = $candidates[$idx]
                        if (-not $temp.Contains($pathItem)) {
                            $temp.Add($pathItem)
                        }
                    } else {
                        $invalid.Add($token)
                    }
                } else {
                    $normalized = $token -replace '\\', '/'
                    if ($candidates -contains $normalized) {
                        if (-not $temp.Contains($normalized)) {
                            $temp.Add($normalized)
                        }
                    } else {
                        $invalid.Add($token)
                    }
                }
            }

            if ($invalid.Count -gt 0) {
                Write-Host "無效項目：$($invalid -join ', ')，請重新選擇。" -ForegroundColor Red
            } else {
                $selected = $temp
            }
        }
        $files = @($selected)
    }
}

$binaryExts = @(
    '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp', '.ico',
    '.pdf', '.zip', '.7z', '.tar', '.gz',
    '.exe', '.dll', '.pyd', '.pyc', '.bin'
)

$allTargets = @($files + $Extra) | Where-Object { $_ } | Select-Object -Unique
$sb = [System.Text.StringBuilder]::new()
$included = [System.Collections.Generic.List[string]]::new()

[void]$sb.AppendLine('===== PROJECT STRUCTURE =====')
foreach ($treeLine in (Get-ProjectTree -BasePath $root -ExcludeFileName ([System.IO.Path]::GetFileName($Output)))) {
    [void]$sb.AppendLine($treeLine)
}
[void]$sb.AppendLine('')

foreach ($relPath in $allTargets) {
    $fullPath = Join-Path $root $relPath
    if (-not (Test-Path -LiteralPath $fullPath -PathType Leaf)) {
        Write-Warning "Skip missing file: $relPath"
        continue
    }

    $ext = [System.IO.Path]::GetExtension($fullPath).ToLowerInvariant()
    if ($binaryExts -contains $ext) {
        Write-Warning "Skip binary file: $relPath"
        continue
    }

    $fs = [System.IO.File]::OpenRead($fullPath)
    try {
        $buf = New-Object byte[] 4096
        $read = $fs.Read($buf, 0, $buf.Length)
    } finally {
        $fs.Dispose()
    }
    if ($read -gt 0 -and ([Array]::IndexOf($buf, [byte]0, 0, $read) -ge 0)) {
        Write-Warning "Skip non-text file (NUL byte detected): $relPath"
        continue
    }

    [void]$sb.AppendLine("===== FILE: $relPath =====")
    [void]$sb.AppendLine((Get-Content -LiteralPath $fullPath -Raw -Encoding UTF8))
    [void]$sb.AppendLine('')
    $included.Add($relPath)
}

$content = $sb.ToString()
$outPath = Join-Path $root $Output
[System.IO.File]::WriteAllText(
    $outPath,
    $content,
    [System.Text.UTF8Encoding]::new($false)
)

Write-Host "Mode: $Mode | Files: $($included.Count) | Chars: $($content.Length) -> $Output" -ForegroundColor Green
$included | ForEach-Object { Write-Host "  - $_" }
