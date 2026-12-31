<#
.SYNOPSIS
    Audita o repositorio GADAP Mail em busca de vazamento de segredos ou violacoes de governanca.
.DESCRIPTION
    Falha com exit code 1 se detectar:
      1. Arquivos .env, .dev.vars ou secrets.json reais (exceto .env.example / .dev.vars.example)
      2. Variaveis NEXT_PUBLIC_* com nomes sensiveis
      3. Referencias a segredos exclusivos de backend dentro de frontend/src/
      4. Chaves privadas PEM ou tokens hardcoded (incluindo RESEND_API_KEY re_*)
#>

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$Violations = [System.Collections.Generic.List[string]]::new()

$ExcludedDirRegex = '(\\|/)(node_modules|\.venv|\.next|\.git|__pycache__|\.pytest_cache|out|\.cloudflare|dist)(\\|/|$)'
$AllowedExtensions = @('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.py', '.sql', '.json', '.toml', '.md', '.example', '.yml', '.yaml', '.ps1', '.sh', '.txt')

Write-Host "=== GADAP Mail - Auditoria de Segredos ===" -ForegroundColor Cyan
Write-Host "Raiz analisada: $RepoRoot"

if (Test-Path (Join-Path $RepoRoot '.git')) {
    $GitFiles = & git -C $RepoRoot ls-files --cached --others --exclude-standard
    $AllFiles = $GitFiles | ForEach-Object {
        $Full = Join-Path $RepoRoot $_
        if (Test-Path -LiteralPath $Full -PathType Leaf) { Get-Item -LiteralPath $Full -Force }
    }
} else {
    $AllFiles = Get-ChildItem -Path $RepoRoot -Recurse -File -Force | Where-Object {
        $_.FullName -notmatch $ExcludedDirRegex
    }
}

foreach ($File in $AllFiles) {
    $RelPath = $File.FullName.Substring($RepoRoot.Length).TrimStart('\', '/')
    $Name = $File.Name

    # 1. Bloquear arquivos .env, .dev.vars e secrets.json reais
    if (
        $Name -eq '.env' -or
        ($Name -like '.env.*' -and $Name -ne '.env.example') -or
        $Name -eq '.dev.vars' -or
        $Name -eq 'secrets.json'
    ) {
        $Violations.Add("[ENV_REAL] Arquivo de ambiente/segredos real encontrado: $RelPath")
        continue
    }

    # Ignorar o proprio script para evitar falso positivo nas regexes
    if ($RelPath -replace '\\', '/' -eq 'scripts/check-secrets.ps1') {
        continue
    }

    $Ext = $File.Extension.ToLowerInvariant()
    if ($Ext -notin $AllowedExtensions -and $Name -ne '.gitignore' -and $Name -ne '.env.example' -and $Name -ne '.dev.vars.example') {
        continue
    }

    $Content = $null
    try {
        $Content = Get-Content -Path $File.FullName -Raw -ErrorAction Stop
    } catch {
        continue
    }
    if ([string]::IsNullOrEmpty($Content)) {
        continue
    }

    # 2. NEXT_PUBLIC_* com nomes sensiveis
    $SensitivePublicMatches = [regex]::Matches($Content, 'NEXT_PUBLIC_[A-Z0-9_]*(SECRET|SERVICE_ROLE|API_TOKEN|API_KEY|PRIVATE_KEY|PASSWORD)[A-Z0-9_]*')
    foreach ($Match in $SensitivePublicMatches) {
        $Violations.Add("[NEXT_PUBLIC_SECRET] Variavel sensivel exposta em ${RelPath}: $($Match.Value)")
    }

    # 3. Referencias a segredos de backend dentro de frontend/src/
    $NormRel = $RelPath -replace '\\', '/'
    if ($NormRel.StartsWith('frontend/src/')) {
        if ($Content -match 'SUPABASE_SERVICE_ROLE_KEY|CLOUDFLARE_API_TOKEN|SUPABASE_JWT_SECRET|INBOUND_WORKER_HMAC_SECRET|RESEND_API_KEY') {
            $Violations.Add("[FRONTEND_SECRET_REF] Referencia a segredo de backend em $RelPath")
        }
    }

    # 4. Chaves privadas PEM
    if ($Content -match '-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----') {
        $Violations.Add("[PRIVATE_KEY] Chave privada detectada em $RelPath")
    }

    # 5. Atribuicoes hardcoded de segredos (na mesma linha, evitando falso positivo em chave vazia seguida de outra variavel)
    if ($Content -match '(?i)(CLOUDFLARE_API_TOKEN|SUPABASE_SERVICE_ROLE_KEY|SUPABASE_JWT_SECRET|INBOUND_WORKER_HMAC_SECRET|RESEND_API_KEY)[ \t]*=[ \t]*["'']?[A-Za-z0-9_\-\.]{24,}["'']?') {
        $MatchedLine = $Matches[0]
        if ($MatchedLine -notmatch '(?i)(example|placeholder|changeme|your[_-]|xxx|dummy|test[_-])') {
            $Violations.Add("[HARDCODED_SECRET] Possivel segredo hardcoded em $RelPath")
        }
    }

    # 6. Padrao de chave Resend (re_...)
    if ($Content -match '\bre_[A-Za-z0-9]{20,}\b') {
        $Violations.Add("[RESEND_KEY] Possivel chave Resend (re_...) detectada em $RelPath")
    }
}

if ($Violations.Count -gt 0) {
    Write-Host ""
    Write-Host "FALHA: $($Violations.Count) violacao(oes) de governanca encontrada(s):" -ForegroundColor Red
    foreach ($V in $Violations) {
        Write-Host "  - $V" -ForegroundColor Red
    }
    exit 1
}

Write-Host "OK: 0 violacoes encontradas em $($AllFiles.Count) arquivo(s) verificado(s)." -ForegroundColor Green
exit 0
