@echo off
setlocal
call "C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat" >nul 2>&1
if errorlevel 1 (
    echo ERROR: vcvars64.bat failed
    exit /b 1
)
if not exist "%~dp0bin" mkdir "%~dp0bin"

echo Building eff_mod_switcher.dll ...
cl /nologo /std:c++17 /O2 /MT /utf-8 /EHsc /LD ^
   "%~dp0src\eff_mod_switcher.cpp" ^
   /Fe:"%~dp0bin\eff_mod_switcher.dll" ^
   /Fo:"%~dp0bin\\" ^
   user32.lib gdi32.lib gdiplus.lib
if errorlevel 1 exit /b 1

echo Building eff_mod_switcher_preview.exe ...
cl /nologo /std:c++17 /O2 /MT /utf-8 /EHsc ^
   "%~dp0src\preview_main.cpp" ^
   /Fe:"%~dp0bin\eff_mod_switcher_preview.exe" ^
   /Fo:"%~dp0bin\\" ^
   user32.lib gdi32.lib gdiplus.lib
if errorlevel 1 exit /b 1

echo Building test_core.exe (offline regression harness) ...
cl /nologo /std:c++17 /O2 /MT /utf-8 /EHsc ^
   "%~dp0src\test_core.cpp" ^
   /Fe:"%~dp0bin\test_core.exe" ^
   /Fo:"%~dp0bin\\" ^
   user32.lib gdi32.lib gdiplus.lib
if errorlevel 1 exit /b 1

"%~dp0bin\test_core.exe"
if errorlevel 1 (
    echo TESTS_FAILED
    exit /b 1
)

echo BUILD_OK
