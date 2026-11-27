$ErrorActionPreference = 'Continue'
Set-Location -Path $PSScriptRoot

function Refresh-SessionPath {
  $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
  $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
  $extra = @('C:\Program Files\Git\cmd', 'C:\Program Files\GitHub CLI')
  $parts = @($machinePath, $userPath) + $extra | Where-Object { $_ }
  $env:Path = ($parts -join ';')
}

function Ensure-Tool {
  param(
    [string]$CommandName,
    [string]$WingetId,
    [string]$DisplayName
  )
  Refresh-SessionPath
  if (Get-Command $CommandName -ErrorAction SilentlyContinue) {
    return
  }

  Write-Host "$DisplayName is not installed. Installing via winget..." -ForegroundColor Yellow
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    throw "$DisplayName is required and winget was not found. Please install $DisplayName manually and re-run."
  }

  winget install --id $WingetId -e --accept-source-agreements --accept-package-agreements
  if ($LASTEXITCODE -ne 0) {
    throw "Failed to install $DisplayName via winget (exit code $LASTEXITCODE)."
  }

  Refresh-SessionPath
  if (-not (Get-Command $CommandName -ErrorAction SilentlyContinue)) {
    throw "$DisplayName was installed, but was not detected in PATH yet. Please double-click push-to-github.bat again."
  }
}

try {
  Write-Host '=== NovaRAG Chatbot -> Push to GitHub ===' -ForegroundColor Cyan

  Ensure-Tool -CommandName 'git' -WingetId 'Git.Git' -DisplayName 'Git'
  Ensure-Tool -CommandName 'gh' -WingetId 'GitHub.cli' -DisplayName 'GitHub CLI'

  gh auth status *> $null
  if ($LASTEXITCODE -ne 0) {
    Write-Host 'You are not signed in to GitHub CLI. Opening browser sign-in...' -ForegroundColor Yellow
    gh auth login --web --git-protocol https
    if ($LASTEXITCODE -ne 0) {
      throw 'GitHub sign-in did not complete.'
    }
  }

  gh auth setup-git *> $null

  $gitName = (& git config user.name 2>$null)
  $gitEmail = (& git config user.email 2>$null)
  if (-not $gitName -or -not $gitEmail) {
    $ghUserRaw = (& gh api user 2>$null)
    if ($LASTEXITCODE -eq 0 -and $ghUserRaw) {
      $ghUserJson = $ghUserRaw | ConvertFrom-Json
      if (-not $gitName) {
        $resolvedName = if ($ghUserJson.name) { $ghUserJson.name } else { $ghUserJson.login }
        git config user.name "$resolvedName"
      }
      if (-not $gitEmail) {
        $resolvedEmail = if ($ghUserJson.email) { $ghUserJson.email } else { "$($ghUserJson.id)+$($ghUserJson.login)@users.noreply.github.com" }
        git config user.email "$resolvedEmail"
      }
    }
  }

  if (-not (Test-Path (Join-Path $PSScriptRoot '.git'))) {
    Write-Host 'Initializing Git repository (branch: main)...' -ForegroundColor Cyan
    git init -b main
    if ($LASTEXITCODE -ne 0) { throw 'git init failed.' }
  } else {
    git branch -M main *> $null
  }

  git add -A
  if ($LASTEXITCODE -ne 0) { throw 'git add failed.' }

  git diff --cached --quiet
  if ($LASTEXITCODE -ne 0) {
    $msg = Read-Host 'Commit message (press Enter for "Push RAG chatbot project to GitHub")'
    if ([string]::IsNullOrWhiteSpace($msg)) {
      $msg = 'Push RAG chatbot project to GitHub'
    }
    git commit -m "$msg"
    if ($LASTEXITCODE -ne 0) { throw 'git commit failed.' }
  } else {
    Write-Host 'No new local changes to commit.' -ForegroundColor Gray
  }

  $originUrl = (& git remote get-url origin 2>$null)
  if ($LASTEXITCODE -ne 0 -or -not $originUrl) {
    $defaultRepo = Split-Path -Leaf $PSScriptRoot
    $repoInput = Read-Host "GitHub repo name or existing URL (press Enter for '$defaultRepo')"
    if ([string]::IsNullOrWhiteSpace($repoInput)) {
      $repoInput = $defaultRepo
    }

    if ($repoInput -match '^https?://' -or $repoInput -match '^git@') {
      Write-Host "Setting remote origin to $repoInput and pushing..." -ForegroundColor Cyan
      git remote add origin "$repoInput"
      git push -u origin main
      if ($LASTEXITCODE -ne 0) { throw 'git push to specified remote failed.' }
    } else {
      $visChoice = Read-Host 'Visibility: [1] Public (default) or [2] Private'
      $visFlag = if ($visChoice -eq '2') { '--private' } else { '--public' }

      Write-Host "Creating GitHub repository '$repoInput' ($visFlag) and pushing..." -ForegroundColor Cyan
      gh repo create "$repoInput" $visFlag --source=. --remote=origin --push
      if ($LASTEXITCODE -ne 0) { throw 'gh repo create / push failed.' }
    }
  } else {
    Write-Host "Pushing to existing origin ($originUrl)..." -ForegroundColor Cyan
    git push -u origin main
    if ($LASTEXITCODE -ne 0) { throw 'git push failed.' }
  }

  Write-Host ''
  Write-Host 'Successfully pushed to GitHub!' -ForegroundColor Green
  $openWeb = Read-Host 'Open repository in your browser? [Y/n]'
  if ($openWeb -ne 'n' -and $openWeb -ne 'N') {
    gh repo view --web
  }
} catch {
  Write-Host ''
  Write-Host "Error: $($_.Exception.Message)" -ForegroundColor Red
  exit 1
}
