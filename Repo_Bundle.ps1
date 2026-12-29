param(
    [ValidateSet('driver', 'script', 'all', 'edit')]
    [string]$Mode,
    [string[]]$Extra = @(),
    [string]$Output = 'repo_bundle.txt'
)

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root

$excludeDirs = @(
    '__pycache__',
    '.pytest_cache',
    '.git',
    '.venv',
    'venv',
    'dist',
    'build',
    'project.git',
    'log',
    'Instrument_Guides',
    '__init__.py'
)

$excludePattern = '(^|/)(' + (($excludeDirs | ForEach-Object { [regex]::Escape($_) }) -join '|') + ')(/|$)'

function Get-ProjectFiles {
    param(
        [string]$BasePath,
        [string]$SubDir = ''
    )

    $scanRoot = if ($SubDir) { Join-Path -Path $BasePath -ChildPath $SubDir } else { $BasePath }
    if (-not (Test-Path -LiteralPath $scanRoot -PathType Container)) {
        return @()
    }

    return @(
        Get-ChildItem -LiteralPath $scanRoot -Recurse -File -Force |
            ForEach-Object {
                $_.FullName.Substring($BasePath.Length).TrimStart('\', '/').Replace('\', '/')
            } |
            Where-Object {
                $name = [System.IO.Path]::GetFileName($_)
                $ext = [System.IO.Path]::GetExtension($_).ToLowerInvariant()
                ($_ -notmatch $excludePattern) -and
                (($ext -in @('.py', '.md')) -or ($name -eq '.gitignore'))
            } |
            Sort-Object
    )
}

function Get-ProjectTree {
    param(
        [string]$BasePath,
        [string]$ExcludeFileName
    )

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
                    }
                    else {
                        ($_.Name -ne $ExcludeFileName) -and ($_.Extension -ne '.pyc')
                    }
                } |
                Sort-Object -Property @{ Expression = { -not $_.PSIsContainer } }, Name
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
        @{ Key = '1'; Mode = 'driver'; Desc = 'driver  - 寫新驅動 (AGENTS.md, open_bench, visa_base)' },
        @{ Key = '2'; Mode = 'script'; Desc = 'script  - 寫新測試腳本 (AGENTS.md, open_bench, 驅動, 範例測項)' },
        @{ Key = '3'; Mode = 'all';    Desc = 'all     - 整包匯出 (所有 .py / .md / .gitignore)' },
        @{ Key = '4'; Mode = 'edit';   Desc = 'edit    - 自選檔案 (支援單選或逗號多選，如 2,5)' }
    )

    Write-Host '請選擇打包模式：' -ForegroundColor Cyan
    foreach ($item in $menu) {
        Write-Host ("  [{0}] {1}" -f $item.Key, $item.Desc) -ForegroundColor Yellow
    }

    while (-not $Mode) {
        $choice = (Read-Host '輸入編號或模式名稱 (預設 1: driver)').Trim().ToLower()
        if (-not $choice) {
            $Mode = 'driver'
            break
        }

        $hit = $menu |
            Where-Object { ($_.Key -eq $choice) -or ($_.Mode -eq $choice) } |
            Select-Object -First 1

        if ($hit) {
            $Mode = $hit.Mode
        }
        else {
            Write-Host "無效輸入: $choice，請輸入 1/2/3/4 或 driver/script/all/edit" -ForegroundColor Red
        }
    }
}

switch ($Mode) {
    'driver' {
        $files = @(
            'AGENTS.md',
            'common/bench.py',
            'common/visa_base.py'
        )
    }
    'script' {
        $driverFiles = @(Get-ProjectFiles -BasePath $root -SubDir 'drivers' | Where-Object { $_ -like '*.py' })
        $testFiles   = @(Get-ProjectFiles -BasePath $root -SubDir 'tests'   | Where-Object { $_ -like '*.py' })
        $files = @(
            'AGENTS.md',
            'common/bench.py'
        ) + $driverFiles + $testFiles
    }
    'all' {
        $files = @(Get-ProjectFiles -BasePath $root)
    }
    'edit' {
        $candidates = @(Get-ProjectFiles -BasePath $root)

        if ($candidates.Count -eq 0) {
            throw '找不到可選擇的檔案'
        }

        Write-Host '請選擇要打包的檔案 (單選或逗號分隔多選，例如 2,5)：' -ForegroundColor Cyan
        for ($i = 0; $i -lt $candidates.Count; $i++) {
            Write-Host ("  [{0}] {1}" -f ($i + 1), $candidates[$i]) -ForegroundColor Yellow
        }

        $selected = [System.Collections.Generic.List[string]]::new()
        while ($selected.Count -eq 0) {
            $rawPick = (Read-Host ("輸入編號 (1-{0}) 或相對路徑，可逗號分隔" -f $candidates.Count)).Trim()
            $tokens = @(
                $rawPick -split ',' |
                    ForEach-Object { $_.Trim() } |
                    Where-Object { $_ }
            )

            if ($tokens.Count -eq 0) {
                Write-Host '未輸入任何項目，請重新選擇' -ForegroundColor Red
                continue
            }

            $temp = [System.Collections.Generic.List[string]]::new()
            $invalid = [System.Collections.Generic.List[string]]::new()

            foreach ($token in $tokens) {
                if ($token -match '^\d+$') {
                    $idx = [int]$token - 1
                    if (($idx -ge 0) -and ($idx -lt $candidates.Count)) {
                        $pathItem = $candidates[$idx]
                        if (-not $temp.Contains($pathItem)) {
                            $temp.Add($pathItem)
                        }
                    }
                    else {
                        $invalid.Add($token)
                    }
                }
                else {
                    $normalized = $token.Replace('\', '/')
                    if ($candidates -contains $normalized) {
                        if (-not $temp.Contains($normalized)) {
                            $temp.Add($normalized)
                        }
                    }
                    else {
                        $invalid.Add($token)
                    }
                }
            }

            if ($invalid.Count -gt 0) {
                Write-Host ("無效項目: {0}，請重新選擇" -f ($invalid -join ', ')) -ForegroundColor Red
            }
            else {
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

$allTargets = @(
    @($files) + @($Extra) |
        Where-Object { $_ } |
        Select-Object -Unique
)

$sb = [System.Text.StringBuilder]::new()
$included = [System.Collections.Generic.List[string]]::new()

[void]$sb.AppendLine('===== PROJECT STRUCTURE =====')
foreach ($treeLine in (Get-ProjectTree -BasePath $root -ExcludeFileName ([System.IO.Path]::GetFileName($Output)))) {
    [void]$sb.AppendLine($treeLine)
}
[void]$sb.AppendLine()

foreach ($relPath in $allTargets) {
    $fullPath = Join-Path -Path $root -ChildPath $relPath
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
    }
    finally {
        $fs.Dispose()
    }

    if (($read -gt 0) -and ([Array]::IndexOf($buf, [byte]0, 0, $read) -ge 0)) {
        Write-Warning "Skip non-text file (NUL byte detected): $relPath"
        continue
    }

    [void]$sb.AppendLine("===== FILE: $relPath =====")
    [void]$sb.AppendLine((Get-Content -LiteralPath $fullPath -Raw -Encoding UTF8))
    [void]$sb.AppendLine()
    $included.Add($relPath)
}

$content = $sb.ToString()
$outPath = Join-Path -Path $root -ChildPath $Output
[System.IO.File]::WriteAllText($outPath, $content, [System.Text.UTF8Encoding]::new($false))

Write-Host ("Mode: {0} | Files: {1} | Chars: {2} | Output: {3}" -f $Mode, $included.Count, $content.Length, $Output) -ForegroundColor Green
$included | ForEach-Object { Write-Host "  - $_" }
