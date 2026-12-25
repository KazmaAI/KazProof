"""Build the one file that puts KazProof on a computer with Windows: KazProof-Setup-VERSION.cmd and its checksum.

    python tools/setup_file.py --output FOLDER                 from the last commit
    python tools/setup_file.py --output FOLDER --commit NAME   from another one

It is a start script with a ZIP archive behind it. `src/kazproof/interfaces/window/setup.py` says why. The archive holds the package,
the icon, and those modules of the package that the setup itself needs, so everything comes from the same commit. The same commit
gives the same bytes on every system, with the same versions of pip and setuptools. Nothing is downloaded and nothing is installed.
`tools/release.py` puts the same file into a release.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools")]

WINDOW = "kazproof/interfaces/window/"
NEEDED = ("kazproof/__init__.py", "kazproof/interfaces/__init__.py", "kazproof/sources/__init__.py", "kazproof/sources/programs.py", *(WINDOW + n for n in ("__init__.py", "computer.py", "program.py", "setup.py", "setup_window.py", "web/texts/windows.en.json", "web/texts/windows.ar.json")))
ICON = WINDOW + "web/kazproof.ico"
MODULE = "kazproof.interfaces.window.program"  # what the Start menu starts
GET = "winget install --id Python.Python.3.14 --exact --source winget --scope user"

SCRIPT = r"""@echo off
rem KazProof Setup @VERSION@
rem You can read this script. A ZIP archive with the program comes after its last line, and any ZIP program opens it.
rem The script looks for Python 3.11 or newer, and that Python opens the window of the setup out of this same file.
rem Nothing is downloaded before you agree to the command that is shown to you.
setlocal DisableDelayedExpansion
rem Windows would otherwise take a program of the same name out of the folder with the downloads.
set "NoDefaultCurrentDirectoryInExePath=1"
if "%~1"=="--start" goto start
title KazProof Setup
echo.
echo   KazProof Setup is starting. This window closes by itself.
rem The newer launcher of Python would otherwise download one without a question.
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "SELF=%~f0"
set "TEST=import sys, tkinter, venv, ensurepip; sys.exit(sys.version_info < (3, 11) or 'windowsapps' in sys.base_prefix.lower())"
set "FOUND="
call :find
if "%FOUND%"=="launcher" goto launcher
if defined FOUND goto direct

set "GET=@GET@"
for /f "tokens=2 delims=:." %%C in ('chcp') do set "PAGE=%%C"
chcp 65001 >nul
call :account
if defined SIGNED goto leave
set "WHY=KazProof needs Python 3.11 or newer from python.org, and did not find it on this computer. An older Python, or one from the Microsoft Store, cannot be used."
set "THEN=start this file again"
set "WHY_AR=يحتاج KazProof إلى Python 3.11 أو أحدث من python.org، ولم يجده على هذا الجهاز. لا يمكن استخدام إصدار أقدم من Python ولا إصدار من Microsoft Store."
set "THEN_AR=ثم شغّل هذا الملف من جديد"
if "%~1"=="--remove" goto removing
if "%~1"=="--repair" goto repairing
goto question

:removing
rem Windows started this to remove KazProof, and the Python that it came with is gone.
set "WHY=The removal of KazProof needs Python 3.11 or newer from python.org, and did not find it on this computer. You can remove Python again afterwards."
set "THEN=remove KazProof again in the list of installed apps"
set "WHY_AR=تحتاج إزالة KazProof إلى Python 3.11 أو أحدث من python.org، ولم تجده على هذا الجهاز. يمكنك إزالة Python بعد ذلك."
set "THEN_AR=ثم أزل KazProof من جديد في قائمة التطبيقات المثبتة"
goto question

:repairing
rem The Start menu started this, because the Python that KazProof uses is gone.
set "WHY=KazProof cannot start. It needs Python 3.11 or newer from python.org, and did not find it on this computer. Perhaps somebody removed it. Your projects and settings are kept."
set "THEN=start KazProof again in the Start menu"
set "WHY_AR=تعذّر بدء KazProof. يحتاج إلى Python 3.11 أو أحدث من python.org، ولم يجده على هذا الجهاز. ربما أزاله أحد. تبقى مشاريعك وإعداداتك."
set "THEN_AR=ثم شغّل KazProof من جديد من قائمة ابدأ"

:question
where winget >nul 2>nul
if errorlevel 1 goto by_hand
set "EN=%WHY%||Windows can download and install the right one for you. This uses the internet and needs no administrator. The black window shows how far it is. Leave it open, KazProof goes on by itself. This command does it:||%GET%||Download and install Python now?"
set "AR=%WHY_AR%||يستطيع Windows تنزيل الإصدار المناسب وتثبيته لك. يستخدم ذلك الإنترنت ولا يحتاج إلى مسؤول النظام. تعرض النافذة السوداء ما يجري. اتركها مفتوحة، وسيتابع KazProof من تلقاء نفسه. هذا هو الأمر:||%GET%||هل تريد تنزيل Python وتثبيته الآن؟"
call :box YesNo
if "%ERRORLEVEL%"=="6" goto get
echo   Nothing was installed and nothing was changed.
goto leave

:get
echo.
echo   %GET%
echo.
call %GET%
call :find
if "%FOUND%"=="launcher" goto launcher
if defined FOUND goto direct
set "EN=Python could not be installed. Nothing of KazProof was changed.||Look whether the internet works, then %THEN%. If that does not help, install Python 3.11 or newer from python.org yourself."
set "AR=تعذّر تثبيت Python. لم يتغير شيء من KazProof.||تأكد من أن الإنترنت يعمل، %THEN_AR%. إذا لم ينفع ذلك فثبّت Python 3.11 أو أحدث من python.org بنفسك."
call :box OK
goto leave

:by_hand
set "EN=%WHY% Nothing was changed.||Open python.org in your browser. Below Downloads, Windows, choose a file with the name Windows installer. The file with the name install manager is not enough. Install Python with it, then %THEN%."
set "AR=%WHY_AR% لم يتغير شيء.||افتح python.org في المتصفح. تحت Downloads ثم Windows اختر ملفًا اسمه Windows installer. الملف الذي اسمه install manager لا يكفي. ثبّت Python به %THEN_AR%."
call :box OK
goto leave

:launcher
if defined PAGE chcp %PAGE% >nul
start "" pyw -3 -I "%SELF%" %*
exit /b 0

:direct
if defined PAGE chcp %PAGE% >nul
start "" "%FOUND%" -I "%SELF%" %*
exit /b 0

:start
rem The Start menu opens KazProof with this file. If the Python that KazProof uses was removed, the setup opens and repairs that.
title KazProof
if exist "%~dp0env\Scripts\pythonw.exe" "%~dp0env\Scripts\python.exe" -E -P -c "import @MODULE@" >nul 2>nul && goto open
start "KazProof" "%SystemRoot%\System32\cmd.exe" /d /c @"%~f0" --repair
exit /b 1

:open
start "" "%~dp0env\Scripts\pythonw.exe" %2 %3 %4 %5 %6 %7 %8 %9
exit /b 0

:leave
if defined PAGE chcp %PAGE% >nul
exit /b 1

:find
py -3 -I -c "%TEST%" >nul 2>nul && set "FOUND=launcher" && exit /b
rem The folder goes over in a variable. As a word after "call", a user name with a percent sign or a caret would be changed.
for %%P in (python.exe) do set "TRY=%%~dp$PATH:P"& call :try
for %%R in (HKCU HKLM) do for /f "tokens=2,*" %%A in ('reg query "%%R\Software\Python\PythonCore" /s /v ExecutablePath 2^>nul ^| find "REG_SZ"') do set "TRY=%%~dpB"& call :try
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%LOCALAPPDATA%\Python\pythoncore-3*" "%ProgramFiles%\Python3*") do set "TRY=%%~D\"& call :try
exit /b

:try
if defined FOUND exit /b
if not defined TRY exit /b
if not exist "%TRY%pythonw.exe" exit /b
"%TRY%python.exe" -I -c "%TEST%" >nul 2>nul && set "FOUND=%TRY%pythonw.exe"
exit /b

:account
rem A Python for the account of an administrator whose password was typed would help nobody. So this is looked at before anything is offered. The setup looks once more.
set "CODE=[DllImport(!wtsapi32.dll!, CharSet = CharSet.Unicode)] public static extern bool WTSQuerySessionInformationW(IntPtr a, int b, int c, out IntPtr d, out int e);"
set "SIGNED="
for /f "tokens=1,2 delims=/" %%P in ('powershell -NoProfile -Command "$type = Add-Type -PassThru -Name Session -MemberDefinition $env:CODE.Replace('!', [string][char]34); $at = [IntPtr]::Zero; $size = 0; if ($type::WTSQuerySessionInformationW([IntPtr]::Zero, -1, 5, [ref]$at, [ref]$size)) { $signed = [Runtime.InteropServices.Marshal]::PtrToStringUni($at); $runs = [Environment]::UserName; $short = { param($x) $x.Substring(0, [Math]::Min(20, $x.Length)) }; if ($signed -and $runs -and -not [string]::Equals((& $short $signed), (& $short $runs), 'OrdinalIgnoreCase')) { $signed + '/' + $runs } }" 2^>nul') do set "SIGNED=%%P"& set "RUNS=%%Q"
if not defined SIGNED exit /b
set "EN=You are signed in as %SIGNED%, but the setup runs as %RUNS%. KazProof would then belong to %RUNS%, and you would not find it.||Nothing was downloaded and nothing was changed. Open the setup file with a double click, without an administrator."
set "AR=سجّلت الدخول باسم %SIGNED%، لكن التثبيت يعمل باسم %RUNS%. عندئذ يكون KazProof لحساب %RUNS% ولن تجده.||لم يُنزَّل شيء ولم يتغير شيء. افتح ملف التثبيت بنقرة مزدوجة، دون مسؤول النظام."
call :box OK
echo   Nothing was downloaded and nothing was changed.
exit /b

:box
call powershell -NoProfile -Command "Add-Type -AssemblyName System.Windows.Forms; $ar = (Get-UICulture).TwoLetterISOLanguageName -eq 'ar'; $text = $(if ($ar) { $env:AR } else { $env:EN }).Replace('|', [Environment]::NewLine); $way = $(if ($ar) { 'RtlReading, RightAlign' } else { 0 }); exit [int][System.Windows.Forms.MessageBox]::Show($text, 'KazProof Setup', '%~1', 'Information', 'Button1', $way)"
exit /b %ERRORLEVEL%
"""

BEGIN = '''"""The beginning of the setup of KazProof. An old Python can read this file as well, so that it can say what is missing."""
import os
import sys


def stop(text):
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, u"KazProof Setup", 0x10 | 0x10000)
    else:
        sys.stderr.write(text + u"\\n")
    sys.exit(1)


if sys.version_info < (3, 11):
    stop(u"KazProof needs Python 3.11 or newer, and this is Python %d.%d. Install a newer one from python.org, then start this file again." % sys.version_info[:2])
try:
    import tkinter
except ImportError:
    stop(u"This Python cannot open windows, because its part tcl/tk is missing. Start the installer of Python again, choose Modify, tick tcl/tk, then start this file again.")
from kazproof.interfaces.window.setup_window import main

sys.exit(main(__import__("pathlib").Path(__file__).resolve().parent))
'''


def name(version: str) -> str:
    return f"KazProof-Setup-{version}.cmd"


def script(version: str) -> bytes:
    """Windows reads a script with its own line ends only, or it does not find every label."""
    return SCRIPT.replace("@VERSION@", version).replace("@GET@", GET).replace("@MODULE@", MODULE).replace("\n", "\r\n").encode("utf-8")


def build(wheel: str, data: bytes, moment: int, commit: str) -> bytes:
    """The setup file for a package of this name."""
    from release import archive, held
    package, version = held(data), wheel.split("-")[1]
    about = {"version": version, "wheel": wheel, "commit": commit}
    members = {"__main__.py": BEGIN.encode("ascii"), "package/about.json": json.dumps(about, sort_keys=True).encode("ascii"), f"package/{wheel}": data, "package/KazProof.ico": package[ICON], **{n: package[n] for n in NEEDED}}
    return archive(members, moment, before=script(version))


def main() -> int:
    import release
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--output", type=Path, required=True, help="folder for the file")
    parser.add_argument("--commit", default="HEAD", help="what it is built from. Changes that are not committed are not in it")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="kazproof-setup-") as place:
        try:
            about = release.build(args.commit, Path(place) / "release")
        except release.Failure as problem:
            print(problem, file=sys.stderr)
            return 1
        made = name(about["version"])
        if made not in about["files"]:
            print("this commit has no setup yet", file=sys.stderr)
            return 1
        data = (Path(place) / "release" / made).read_bytes()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / made).write_bytes(data)
    (args.output / f"{made}.sha256").write_bytes(f"{release.sha256(data)}  {made}\n".encode("ascii"))
    print(f"{release.sha256(data)}  {made}  {len(data):,} bytes, from {about['commit'][:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
