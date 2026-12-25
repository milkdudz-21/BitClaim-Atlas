$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
dotnet publish map/BitCraftMapOverlay.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true -o dist
if ($LASTEXITCODE) { throw "Map build failed" }
python make_icon.py
if ($LASTEXITCODE) { throw "Icon build failed" }
python -m PyInstaller --log-level WARN --noconfirm --clean --windowed --onefile --icon assets/claim.ico --add-data "assets/claim.ico:assets" --add-data "map/Fallback.json:map" --name BitClaimAtlas app.py
if ($LASTEXITCODE) { throw 'Build failed' }
