param([switch]$DisposableRunner, [switch]$CompiledPayload)
$ErrorActionPreference = 'Stop'
if (-not $DisposableRunner -or $env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'MSI installation validation requires an explicit disposable hosted Windows runner.'
}
$installRoot = Join-Path $env:ProgramFiles 'FileTree'
$shortcut = Join-Path $env:ProgramData 'Microsoft/Windows/Start Menu/Programs/FileTree.lnk'
$installer = New-Object -ComObject WindowsInstaller.Installer
$upgradeCode = '{1CF91EA0-1ED2-45CB-B2FC-A6F321F67B73}'
$related = @($installer.RelatedProducts($upgradeCode))
if ((Test-Path -LiteralPath $installRoot) -or (Test-Path -LiteralPath $shortcut) -or $related.Count -gt 0) {
    throw 'Existing FileTree installation/shortcut/product found; refusing installer validation.'
}
$scratch = Join-Path $env:RUNNER_TEMP ('filetree-msi-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $scratch | Out-Null
$build = Join-Path $scratch 'build'
New-Item -ItemType Directory -Path $build | Out-Null
$payload = Join-Path $build 'fixture.dist'
function New-FixturePayload {
    New-Item -ItemType Directory -Path (Join-Path $payload 'PySide6/translations') -Force | Out-Null
    # A native PE and small runtime fixtures prove installer behavior, not a compiled FileTree launch.
    Copy-Item -LiteralPath (Join-Path $env:SystemRoot 'System32/where.exe') -Destination (Join-Path $payload 'FileTree.exe')
    [IO.File]::WriteAllBytes((Join-Path $payload 'Qt6Core.dll'), [Text.Encoding]::UTF8.GetBytes('owned library fixture'))
    foreach ($name in @('qtbase_zh_TW.qm', 'qtbase_zh_CN.qm', 'qtbase_ja.qm', 'qtbase_ko.qm')) {
        [IO.File]::WriteAllBytes((Join-Path $payload ('PySide6/translations/' + $name)),
                               [Text.Encoding]::UTF8.GetBytes('owned catalogue fixture'))
    }
    New-Item -ItemType Directory -Path (Join-Path $payload 'PySide6/plugins/platforms') -Force | Out-Null
    [IO.File]::WriteAllBytes((Join-Path $payload 'PySide6/plugins/platforms/qwindows.dll'),
                           [Text.Encoding]::UTF8.GetBytes('owned platform fixture'))
    # The package drafts require the native folder reader and the stable Python runtime it loads.
    New-Item -ItemType Directory -Path (Join-Path $payload 'je_file_tree') -Force | Out-Null
    [IO.File]::WriteAllBytes((Join-Path $payload 'je_file_tree/_native.pyd'),
                           [Text.Encoding]::UTF8.GetBytes('owned native reader fixture'))
    [IO.File]::WriteAllBytes((Join-Path $payload 'python3.dll'), [Text.Encoding]::UTF8.GetBytes('owned runtime fixture'))
}
function Read-OwnedInventory([string]$root) {
    $pending = [Collections.Generic.Stack[string]]::new()
    $pending.Push($root)
    $inventory = @{}
    while ($pending.Count -gt 0) {
        $current = $pending.Pop()
        $item = Get-Item -LiteralPath $current -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Payload contains a link.' }
        $relative = [IO.Path]::GetRelativePath($root, $current)
        if ($item.PSIsContainer) {
            $inventory[$relative] = '<directory>'
            foreach ($child in Get-ChildItem -LiteralPath $current -Force) { $pending.Push($child.FullName) }
        } else {
            $inventory[$relative] = (Get-FileHash -LiteralPath $current -Algorithm SHA256).Hash
        }
    }
    return $inventory
}
function Confirm-Inventory([string]$root, [hashtable]$expected) {
    $actual = Read-OwnedInventory $root
    if ($actual.Count -ne $expected.Count) { throw 'Payload inventory has missing or unexpected entries.' }
    foreach ($relative in $expected.Keys) {
        if (-not $actual.ContainsKey($relative) -or $actual[$relative] -ne $expected[$relative]) {
            throw "Payload differs: $relative"
        }
    }
}
function Copy-CompiledPayload {
    $sourceBuild = Join-Path $env:GITHUB_WORKSPACE 'build/standalone'
    foreach ($directory in @((Join-Path $env:GITHUB_WORKSPACE 'build'), $sourceBuild)) {
        if ((Get-Item -LiteralPath $directory).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Compiled source ancestors contain a link.'
        }
    }
    $folders = @(Get-ChildItem -LiteralPath $sourceBuild -Directory -Filter '*.dist')
    if ($folders.Count -ne 1) { throw 'Expected one owned compiled standalone folder.' }
    $script:compiledRoot = $folders[0].FullName
    $script:originalInventory = Read-OwnedInventory $compiledRoot
    foreach ($relative in $originalInventory.Keys) {
        $destination = Join-Path $payload $relative
        if ($originalInventory[$relative] -eq '<directory>') {
            New-Item -ItemType Directory -Path $destination -Force | Out-Null
        } else {
            New-Item -ItemType Directory -Path (Split-Path $destination -Parent) -Force | Out-Null
            Copy-Item -LiteralPath (Join-Path $compiledRoot $relative) -Destination $destination
        }
    }
    Confirm-Inventory $payload $originalInventory
    Confirm-Inventory $compiledRoot $originalInventory
    if (-not $originalInventory.ContainsKey('FileTree.exe')) { throw 'Compiled FileTree.exe missing.' }
    foreach ($required in @('Qt6Core.dll', 'qwindows.dll', 'qtbase_zh_TW.qm', 'qtbase_zh_CN.qm', 'qtbase_ja.qm', 'qtbase_ko.qm')) {
        $matches = @($originalInventory.Keys | Where-Object { [IO.Path]::GetFileName($_) -eq $required })
        if ($matches.Count -ne 1) { throw "Compiled runtime incomplete or ambiguous: $required" }
    }
}
if ($CompiledPayload) {
    # Copy into a separate fresh payload; the compiler output is never edited or launched.
    $payload = Join-Path $build 'compiled.dist'
    New-Item -ItemType Directory -Path $payload | Out-Null
    Copy-CompiledPayload
} else { New-FixturePayload }
$payloadInventory = Read-OwnedInventory $payload
$evidence = @{ phase = 'starting'; fixture_only = (-not $CompiledPayload); compiled_payload = [bool]$CompiledPayload;
               app_launched = $false; cleanup_verified = $false }
$proofPath = Join-Path $scratch 'msi-proof.json'
function Save-Proof {
    [IO.File]::WriteAllText($proofPath, ($evidence | ConvertTo-Json -Depth 6), [Text.UTF8Encoding]::new($false))
    Copy-Item -LiteralPath $proofPath -Destination 'msi-proof.json'
}
function Invoke-OwnedInstaller([string]$operation, [string]$logName) {
    if ((Get-FileHash -LiteralPath $msi -Algorithm SHA256).Hash -ne $msiHash) {
        throw 'Owned MSI changed; refusing installer action.'
    }
    $arguments = @($operation, ('"' + $msi + '"'), '/qn', '/norestart', '/l*v',
                   ('"' + (Join-Path $scratch $logName) + '"'))
    $process = Start-Process -FilePath (Join-Path $env:SystemRoot 'System32/msiexec.exe') `
        -ArgumentList $arguments -Wait -PassThru -WindowStyle Hidden
    if ($process.ExitCode -notin @(0, 3010)) { throw "Owned MSI operation failed: $($process.ExitCode)" }
}
function Confirm-OwnedPayload {
    Confirm-Inventory $installRoot $payloadInventory
    Confirm-Inventory $payload $payloadInventory
    if (-not (Test-Path -LiteralPath $shortcut)) { throw 'Owned Start-menu shortcut missing.' }
    if ($CompiledPayload) {
        Confirm-Inventory $compiledRoot $originalInventory
    }
}
function Initialize-WindowCheck {
    # MainWindowHandle can be a temporary window or an input indicator belonging to this process.
    Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public sealed class FileTreeWindow {
    delegate bool Visit(IntPtr hwnd, IntPtr unused);
    [DllImport("user32.dll", SetLastError=true)] static extern bool EnumWindows(Visit visit, IntPtr unused);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int id);
    [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr hwnd, uint command);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr hwnd);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr hwnd, StringBuilder text, int size);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int size);
    [DllImport("user32.dll")] static extern bool PostMessageW(IntPtr hwnd, uint message, IntPtr w, IntPtr l);

    public IntPtr Handle;
    public string ClassName;
    public string Title;

    static bool IsRoot(IntPtr hwnd, int processId) {
        return GetWindowThreadProcessId(hwnd, out int id) != 0 && id == processId &&
               IsWindowVisible(hwnd) && GetWindow(hwnd, 4 /* GW_OWNER */) == IntPtr.Zero;
    }

    public static List<FileTreeWindow> Roots(int processId) {
        var windows = new List<FileTreeWindow>();
        if (!EnumWindows((hwnd, unused) => {
            if (IsRoot(hwnd, processId)) {
                var name = new StringBuilder(256);
                var title = new StringBuilder(256);
                GetClassName(hwnd, name, name.Capacity);
                GetWindowText(hwnd, title, title.Capacity);
                windows.Add(new FileTreeWindow { Handle=hwnd, ClassName=name.ToString(), Title=title.ToString() });
            }
            return true;
        }, IntPtr.Zero)) {
            // No visible windows may exist yet on a fresh runner desktop.
            int error = Marshal.GetLastWin32Error();
            if (error != 0) throw new System.ComponentModel.Win32Exception(error);
        }
        return windows;
    }

    public bool RequestClose(int processId) {
        return IsRoot(Handle, processId) && IsWindowEnabled(Handle) &&
               PostMessageW(Handle, 0x0010 /* WM_CLOSE */, IntPtr.Zero, IntPtr.Zero);
    }
}
'@
}
function Select-WorkspaceWindow($Windows) {
    $workspaces = @($Windows | Where-Object {
        $_.ClassName -cmatch '^Qt[0-9]+QWindowIcon$' -and $_.Title -cmatch '^FileTree(?: ?\(.+\)|（.+）)?$'
    })
    if ($workspaces.Count -gt 1) { throw 'Found multiple installed FileTree workspaces.' }
    if ($workspaces.Count -eq 1) { return $workspaces[0] }
}
function Test-InstalledLaunch {
    Initialize-WindowCheck
    $exe = Join-Path $installRoot 'FileTree.exe'
    $process = Start-Process -FilePath $exe -PassThru
    try {
        [void]$process.Handle  # retain the child handle through WaitForExit and ExitCode
        $timer = [Diagnostics.Stopwatch]::StartNew()
        $handle = [IntPtr]::Zero
        $evidence.app_close_requested = $false
        while (-not $process.HasExited -and $timer.Elapsed.TotalSeconds -lt 180) {
            $windows = [FileTreeWindow]::Roots($process.Id)
            $workspace = Select-WorkspaceWindow $windows
            if ($null -eq $workspace) {
                $handle = [IntPtr]::Zero
            } elseif ($workspace.Handle -ne $handle) {
                $handle = $workspace.Handle
                $readyAt = $timer.Elapsed.TotalSeconds + 5
            } elseif ($timer.Elapsed.TotalSeconds -ge $readyAt) {
                $evidence.app_window_title = $workspace.Title
                $evidence.app_window_class = $workspace.ClassName
                if ($process.HasExited -or -not $workspace.RequestClose($process.Id)) {
                    throw 'Cannot send WM_CLOSE to the installed FileTree workspace.'
                }
                $evidence.app_close_requested = $true
                break
            }
            Start-Sleep -Milliseconds 500
        }
        if (-not $evidence.app_close_requested) {
            if ($process.HasExited) { throw "Installed FileTree ended before WM_CLOSE: $($process.ExitCode)" }
            $evidence.app_window_classes = @($windows | ForEach-Object { $_.ClassName })
            throw 'Installed FileTree showed no stable workspace within 180 seconds.'
        }
        if (-not $process.WaitForExit(90000)) { throw 'Installed FileTree did not close within 90 seconds of WM_CLOSE.' }
        $evidence.app_exit_code = $process.ExitCode
        if ($process.ExitCode -ne 0) { throw "Installed FileTree closed with exit code $($process.ExitCode)" }
        $evidence.app_launched = $true
    } finally {
        if (-not $process.HasExited) {
            $process.Kill()
            [void]$process.WaitForExit(10000)
        }
        $process.Dispose()
    }
}
$attempted = $false
try {
    Save-Proof
    python tools/build_msi.py --version 1.2.3 --source $build --output $scratch
    if ($LASTEXITCODE -ne 0) { throw 'MSI fixture compilation failed.' }
    $msi = Join-Path $scratch 'FileTree-1.2.3-windows-x64.msi'
    $msiHash = (Get-FileHash -LiteralPath $msi -Algorithm SHA256).Hash
    python tools/package_standalone.py --version 1.2.3 --source $build --output $scratch
    if ($LASTEXITCODE -ne 0) { throw 'Owned package review archive failed.' }
    $drafts = Join-Path $scratch 'package-drafts'
    python tools/prepare_packages.py --version 1.2.3 --source $scratch --output $drafts
    if ($LASTEXITCODE -ne 0) { throw 'Owned package review drafts failed.' }
    $evidence.package_drafts_prepared = $true
    $evidence.package_provenance = Get-Content -LiteralPath (Join-Path $drafts 'provenance.json') -Raw |
        ConvertFrom-Json -AsHashtable
    $evidence.phase = 'installing'
    Save-Proof
    $attempted = $true
    Invoke-OwnedInstaller '/i' 'install.log'
    Confirm-OwnedPayload
    $evidence.phase = 'upgrading'
    Save-Proof
    $changedName = if ($CompiledPayload) { 'installer-validation.txt' } else { 'Qt6Core.dll' }
    $changedFile = Join-Path $payload $changedName
    [IO.File]::WriteAllBytes($changedFile, [Text.Encoding]::UTF8.GetBytes('owned upgraded library fixture'))
    $payloadInventory[$changedName] = (Get-FileHash -LiteralPath $changedFile -Algorithm SHA256).Hash
    python tools/build_msi.py --version 1.2.4 --source $build --output $scratch
    if ($LASTEXITCODE -ne 0) { throw 'MSI upgrade fixture compilation failed.' }
    $msi = Join-Path $scratch 'FileTree-1.2.4-windows-x64.msi'
    $msiHash = (Get-FileHash -LiteralPath $msi -Algorithm SHA256).Hash
    Invoke-OwnedInstaller '/i' 'upgrade.log'
    Confirm-OwnedPayload
    $products = @($installer.RelatedProducts($upgradeCode))
    if ($products.Count -ne 1 -or $installer.ProductInfo($products[0], 'VersionString') -ne '1.2.4') {
        throw 'Owned major upgrade did not leave exactly the expected new product.'
    }
    $evidence.upgrade_verified = $true
    if ($CompiledPayload) {
        $evidence.phase = 'launching'
        Save-Proof
        Test-InstalledLaunch
    }
    $evidence.installed_files = @($payloadInventory.Values | Where-Object { $_ -ne '<directory>' }).Count
    $evidence.shortcut_verified = $true
    $evidence.source_preserved = $true
    $evidence.phase = 'validated'
    Save-Proof
} catch {
    $evidence.phase = 'failed'
    $evidence.error = $_.Exception.Message
    throw
} finally {
    try {
        if ($attempted) { Invoke-OwnedInstaller '/x' 'uninstall.log' }
        if ((Test-Path -LiteralPath $installRoot) -or (Test-Path -LiteralPath $shortcut) -or
            @($installer.RelatedProducts($upgradeCode)).Count -gt 0) {
            throw 'Owned installation was not completely removed.'
        }
        $evidence.cleanup_verified = $true
        if ($evidence.phase -eq 'validated') { $evidence.phase = 'complete' }
    } finally {
        Save-Proof
        Get-ChildItem -LiteralPath $scratch -Filter '*.log' -File | Copy-Item -Destination .
    }
}
