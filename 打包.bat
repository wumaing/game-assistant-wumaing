@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在打包，约需 1-2 分钟...
rem manifest 必须用绝对路径：--specpath 在 build 下，相对路径会变成 build\build\app.manifest
rem --uac-admin：让 exe 声明 requireAdministrator，双击自动请求提权（只写 manifest 文件不够，PyInstaller 会按此开关重写权限级别）
rem --icon：exe 文件图标（资源管理器/桌面快捷方式）；--add-data：把 assets 里的图标打进 exe，供窗口标题栏/任务栏运行时读取
"D:\a\Python\python.exe" -m PyInstaller --noconfirm --onefile --noconsole --name "游戏助手" --uac-admin --manifest "%~dp0build\app.manifest" --icon "%~dp0assets\icon.ico" --add-data "%~dp0assets;assets" --collect-all customtkinter --distpath . --workpath build --specpath build app.py
echo.
echo 完成，产物：游戏助手.exe
pause
