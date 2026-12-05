param([switch]$CreateAdmin)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$local = Join-Path $PSScriptRoot 'data/mariadb'
$server = Join-Path $local 'mariadb-11.4.10-winx64/bin/mariadbd.exe'
$config = Join-Path $local 'db/my.ini'
$password = Join-Path $local 'db-password.txt'
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'

if (!(Test-Path $server) -or !(Test-Path $config) -or !(Test-Path $password)) {
    throw 'The workspace MariaDB instance is missing. Follow the setup in README.md.'
}

$env:DB_PASSWORD = [IO.File]::ReadAllText($password).Trim()
if (!(Get-Process mariadbd -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $server.Replace('/', '\') })) {
    Start-Process -FilePath $server -ArgumentList @("--defaults-file=`"$config`"", '--bind-address=127.0.0.1', '--skip-ssl') -WindowStyle Hidden
    Start-Sleep -Seconds 3
}

if ($CreateAdmin) {
    & $python manage.py createsuperuser
} else {
    & $python manage.py runserver 127.0.0.1:8000 --noreload
}
exit $LASTEXITCODE
