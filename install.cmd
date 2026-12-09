@echo off
setlocal EnableExtensions DisableDelayedExpansion

python -c "import sys; sys.exit(sys.version_info < (3, 9))"
if errorlevel 1 (
    echo Install Python 3.9 or newer and add python.exe to PATH. 1>&2
    exit /b 1
)

if not defined AI_HARNESS_REVISION set "AI_HARNESS_REVISION=refs/heads/main"
set "stage=%TEMP%\ai-harness-%RANDOM%-%RANDOM%"
mkdir "%stage%" || exit /b 1
set "status=1"
curl.exe -fsSL "https://codeload.github.com/Ryllaz/ai-project-scaffold/zip/%AI_HARNESS_REVISION%" -o "%stage%\template.zip" || goto cleanup
mkdir "%stage%\project" || goto cleanup
tar.exe -xf "%stage%\template.zip" --strip-components 1 -C "%stage%\project" || goto cleanup
set "source=%stage%\project\.ai-harness"
if not exist "%source%\init.py" (
    echo Unexpected template archive. 1>&2
    goto cleanup
)

if exist ".ai-harness\" (
    python -X utf8 -B "%source%\connect.py" "."
) else (
    python -X utf8 -B "%source%\init.py" "." %*
)
set "status=%ERRORLEVEL%"

:cleanup
rmdir /s /q "%stage%"
exit /b %status%
