$ErrorActionPreference = 'Stop'
$nativeRoot = Split-Path -Parent $PSScriptRoot
$compiler = Get-Command kotlinc.bat -ErrorAction SilentlyContinue
if (-not $compiler) {
    $localCompiler = Join-Path $nativeRoot '.tools/kotlin/kotlinc/bin/kotlinc.bat'
    if (Test-Path -LiteralPath $localCompiler) { $compilerPath = $localCompiler }
    else { throw 'Install Kotlin CLI 2.1.20+ and JDK 21, or unpack them under native/.tools/kotlin and native/.tools/jdk.' }
} else { $compilerPath = $compiler.Source }
if (-not $env:JAVA_HOME) {
    $localJdk = Get-ChildItem -LiteralPath (Join-Path $nativeRoot '.tools/jdk') -Directory -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($localJdk) { $env:JAVA_HOME = $localJdk.FullName }
}
$java = if ($env:JAVA_HOME) { Join-Path $env:JAVA_HOME 'bin/java.exe' } else { 'java' }
Push-Location $nativeRoot
try {
    $source = 'modules/noise-listener/android/src/main/java/org/pathguide/noise'
    $output = '.tools/engine-tests.jar'
    New-Item -ItemType Directory -Path '.tools' -Force | Out-Null
    & $compilerPath "$source/NoiseDetector.kt" "$source/RelayAddress.kt" "$source/RelayTransport.kt" "$source/GuardianAlertDiff.kt" "$source/VoiceChoiceParser.kt" 'tests/EngineTest.kt' -include-runtime -d $output
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $java --add-modules jdk.httpserver -jar $output
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
