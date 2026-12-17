# Run the offline exchange in two private work folders. Only ZIPs cross the boundary.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Demo,
    [string]$Image,
    [string]$Context = 'desktop-linux'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = (Resolve-Path -LiteralPath $Demo).Path
$run = Join-Path $root ("tmp\offline-" + [guid]::NewGuid().ToString('N'))
if ($run.Contains(',')) { throw 'Docker bind mounts require a project path without commas.' }

function Invoke-LocalDocker {
    & docker --context $Context @args
    if ($LASTEXITCODE) { throw "Docker failed with exit code $LASTEXITCODE." }
}

Push-Location -LiteralPath $root
try {
    foreach ($dir in 'app\backend','app\frontend','app\scripts','sender','receiver','logs') {
        New-Item -ItemType Directory -Path (Join-Path $run $dir) | Out-Null
    }
    Write-Output "Evidence directory: $run"
    if (!$Image) {
        $build = New-Item -ItemType Directory -Path "$run\dependencies"
        Copy-Item -LiteralPath "$PSScriptRoot\sandbox\Dockerfile" -Destination $build.FullName
        & uv export --frozen --no-emit-project --no-header --group dev --output-file "$build\requirements.txt" --quiet
        if ($LASTEXITCODE) { throw 'Cannot export locked application dependencies.' }
        Invoke-LocalDocker build --iidfile "$run\image-id.txt" $build.FullName
        $Image = (Get-Content -LiteralPath "$run\image-id.txt" -Raw).Trim()
    }
    $imageId = Invoke-LocalDocker image inspect --format '{{.Id}}' $Image
    if ($imageId -notmatch '^sha256:[a-f0-9]{64}$') { throw 'Expected a local image digest.' }
    Get-ChildItem -LiteralPath backend -File -Filter '*.py' | Copy-Item -Destination "$run\app\backend"
    Copy-Item -LiteralPath "$PSScriptRoot\check_offline_exchange.py","$PSScriptRoot\graduation_case.py" -Destination "$run\app\scripts"
    # The API server requires the static site directory, but no browser or host profile.
    Copy-Item -LiteralPath $source -Destination "$run\sender\demo.zip"
    Get-FileHash -LiteralPath $source -Algorithm SHA256 | Select-Object Hash |
        ConvertTo-Json | Set-Content -LiteralPath "$run\logs\input.json" -Encoding UTF8

    function Invoke-ExchangeStage([string]$Folder, [string]$Stage) {
        $options = @(
            'create','--pull','never','--network','none','--read-only','--user','65532:65532',
            '--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128',
            '--tmpfs','/tmp:rw,nosuid,nodev,noexec,size=256m,mode=1777',
            '--mount',"type=bind,source=$run\app,target=/app,readonly",
            '--mount',"type=bind,source=$run\$Folder,target=/work",
            $imageId,'python','-B','-m','scripts.check_offline_exchange',
            '--folder','/work','--stage',$Stage
        )
        $cid = Invoke-LocalDocker @options
        if ($cid -notmatch '^[a-f0-9]{64}$') { throw 'Failed to obtain the container ID.' }
        try {
            $meta = (Invoke-LocalDocker inspect $cid | ConvertFrom-Json)[0]
            [ordered]@{
                image = $meta.Image; container = $cid; folder = $Folder
                network = $meta.HostConfig.NetworkMode; user = $meta.Config.User
                readOnlyRoot = $meta.HostConfig.ReadonlyRootfs
                mounts = @($meta.Mounts | Select-Object Destination,RW)
            } | ConvertTo-Json -Depth 4 | Set-Content "$run\logs\$Stage.json" -Encoding UTF8
            Write-Output "Starting $Stage"
            & docker --context $Context start --attach $cid 2>&1 |
                ForEach-Object { $_.ToString() } | Tee-Object -FilePath "$run\logs\$Stage.log"
            $status = $LASTEXITCODE
            $code = Invoke-LocalDocker inspect --format '{{.State.ExitCode}}' $cid
            if ($status -or $code -ne '0') { throw "$Stage stopped. See $run\logs\$Stage.log" }
        } finally {
            Invoke-LocalDocker rm $cid | Out-Null
        }
    }
    Invoke-ExchangeStage sender sender
    foreach ($name in 'no-pdf.zip','full.zip') {
        Copy-Item -LiteralPath "$run\sender\$name" -Destination "$run\receiver"
    }
    Invoke-ExchangeStage receiver receiver
    Copy-Item -LiteralPath "$run\receiver\reply.zip" -Destination "$run\sender"
    Invoke-ExchangeStage sender return
    Invoke-ExchangeStage receiver check-receiver
    Write-Output "Exchange complete: $run"
} finally {
    Pop-Location
}
