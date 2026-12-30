param([Parameter(Mandatory=$true)][string]$Exe)
$ErrorActionPreference='Stop'
$assembly=[Reflection.Assembly]::LoadFile((Resolve-Path -LiteralPath $Exe).Path)
$flags=[Reflection.BindingFlags]'NonPublic,Static'
$cleanup=$assembly.GetType('Program').GetMethod('CleanOldVersions',$flags)
$id=$assembly.GetType('PayloadVersion').GetField('Id',$flags).GetRawConstantValue()
$temp=[IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$dir=Join-Path $temp ('musiccut-launcher-'+[guid]::NewGuid().ToString('N'))
$cache=Join-Path $dir 'Runtime'
function New-TestRuntime([string]$name) {
    $item=Join-Path $cache $name
    [void][IO.Directory]::CreateDirectory((Join-Path $item 'app\bin'))
    [void][IO.Directory]::CreateDirectory((Join-Path $item 'runtime'))
    foreach($entry in 'app\musiccut.py','runtime\pythonw.exe','app\bin\ffmpeg.exe','app\bin\ffprobe.exe','app\bin\ffplay.exe'){
        [IO.File]::WriteAllText((Join-Path $item $entry),'test')
    }
    [IO.File]::WriteAllText((Join-Path $item '.complete'),$name)
    return $item
}
try {
    $active=New-TestRuntime $id
    $old=New-TestRuntime '1.5.0-0000000000000000'
    $busy=New-TestRuntime '1.5.1-0000000000000001'
    $unrecognized=New-TestRuntime '1.5.2-0000000000000002'
    $invalid=New-TestRuntime '1.5.3-0000000000000003'
    $newer=New-TestRuntime '99.0.0-1111111111111111'
    $custom=New-TestRuntime 'My projects'
    $userFile=Join-Path $unrecognized 'app\my-project.musiccut'
    [IO.File]::WriteAllText($userFile,'keep')
    [IO.File]::WriteAllText((Join-Path $invalid '.complete'),'wrong')
    $lock=[IO.File]::OpenRead((Join-Path $busy 'runtime\pythonw.exe'))
    try {
        $cleanup.Invoke($null,[object[]]@([string]$cache))
        if(Test-Path -LiteralPath $old){throw 'Unused version still present'}
        foreach($path in $busy,$invalid,$active,$newer,$custom,$userFile){
            if(!(Test-Path -LiteralPath $path)){throw "Unexpected removal of $path"}
        }
    } finally {$lock.Dispose()}
    $cleanup.Invoke($null,[object[]]@([string]$cache))
    if(Test-Path -LiteralPath $busy){throw 'Unlocked version not removed'}
    Write-Output 'Launcher cleanup tests OK'
} finally {
    $checked=[IO.Path]::GetFullPath($dir)
    if([IO.Path]::GetDirectoryName($checked) -eq $temp.TrimEnd('\') -and
       [IO.Path]::GetFileName($checked) -match '^musiccut-launcher-[0-9a-f]{32}$' -and
       (Test-Path -LiteralPath $checked)){
        Remove-Item -LiteralPath $checked -Force -Recurse
    }
}
