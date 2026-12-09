@echo off
setlocal EnableExtensions DisableDelayedExpansion

if not exist ".ai-harness\" (
    echo Run update.cmd from a project with an installed .ai-harness directory. 1>&2
    exit /b 1
)
python -c "import sys; sys.exit(sys.version_info < (3, 9))"
if errorlevel 1 (
    echo Install Python 3.9 or newer and add python.exe to PATH. 1>&2
    exit /b 1
)

if not defined AI_HARNESS_REVISION set "AI_HARNESS_REVISION=refs/heads/main"
set "stage=%TEMP%\ai-harness-update-%RANDOM%-%RANDOM%"
mkdir "%stage%" || exit /b 1
set "status=1"
curl.exe -fsSL "https://codeload.github.com/Ryllaz/ai-project-scaffold/zip/%AI_HARNESS_REVISION%" -o "%stage%\template.zip" || goto cleanup
mkdir "%stage%\project" || goto cleanup
tar.exe -xf "%stage%\template.zip" --strip-components 1 -C "%stage%\project" || goto cleanup
python -X utf8 -B "%stage%\project\.ai-harness\update.py" %*
set "status=%ERRORLEVEL%"

:cleanup
rmdir /s /q "%stage%"
exit /b %status%
