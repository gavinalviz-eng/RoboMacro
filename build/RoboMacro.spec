# Builds the folder dist/RoboMacro with RoboMacro.exe in it (not one self-unpacking file: antivirus programs often take
# those for a virus):  pip install -r requirements.txt pyinstaller  then  pyinstaller build/RoboMacro.spec
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs, collect_submodules

root = Path(SPECPATH).parent
datas = [(str(root / "models"), "models"), (str(root / "LICENSE.md"), "."), (str(root / "NOTICE.md"), "."),
         (str(root / "robo" / "default_ways.json"), "robo"), (str(root / "robo" / "routes.json"), "robo")]
datas += [(str(root / "hivemind" / d), f"hivemind/{d}") for d in ("data", "patterns", "templates")]
binaries, hidden = collect_dynamic_libs("onnxruntime"), collect_submodules("hivemind", on_error="ignore") + collect_submodules("robo")
d, b, h = collect_all("winrt")
a = Analysis([str(root / "main.py")], pathex=[str(root)], datas=datas + d, binaries=binaries + b, hiddenimports=hidden + h,
             excludes=["sympy", "mpmath", "pytest", "setuptools", "onnxruntime.transformers", "onnxruntime.tools",
                       "onnxruntime.quantization"])
# Windows 10 and 11 bring their own C runtime
a.binaries = [x for x in a.binaries if not Path(x[0]).name.lower().startswith(("api-ms-win", "ucrtbase"))]
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="RoboMacro", console=False, upx=False,
          icon=str(root / "build" / "icon.ico"), version=str(root / "build" / "version.txt"))
COLLECT(exe, a.binaries, a.datas, name="RoboMacro", upx=False)
