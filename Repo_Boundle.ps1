$sb = [System.Text.StringBuilder]::new()
git ls-files -- "*.py" "*.md" "*.json" ".gitignore" | ForEach-Object {
    [void]$sb.AppendLine("===== FILE: $_ =====")
    [void]$sb.AppendLine((Get-Content -LiteralPath $_ -Raw -Encoding UTF8))
    [void]$sb.AppendLine("")
}
[System.IO.File]::WriteAllText(
    (Join-Path (Get-Location) "repo_bundle.txt"),
    $sb.ToString(),
    [System.Text.UTF8Encoding]::new($false)
)