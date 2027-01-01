#!/bin/bash
# Builds RoboMacro.zip: the macro's source beside the official, signed Python from python.org. There's no home-made exe in it:
# antivirus programs often take an unsigned exe that few people have downloaded for a virus.
#   build/portable.sh <folder with the unpacked python.org files> <folder with wheels> <msvcp140.dll> <output folder>
set -e
py=$1 wheels=$2 msvcp=$3 out=$4/RoboMacro
cd "$(dirname "$0")/.."
rm -rf "$out"; mkdir -p "$out/python"
tar c --exclude=__pycache__ --exclude=.pytest_cache hivemind robo models main.py LICENSE.md NOTICE.md README.md | tar x -C "$out"
tar c -C "$py" --exclude=libs --exclude=NEWS.txt --exclude=idlelib --exclude=venv --exclude=ensurepip --exclude=lib2to3 --exclude=turtledemo --exclude=tcl/*/demos \
  --exclude=site-packages --exclude='*.lib' --exclude=tcl/nmake . | tar x -C "$out/python"
cp "$msvcp" "${msvcp%.dll}_1.dll" "$out/python/"  # Microsoft's C++ runtime, for the screen reader
site=$out/python/Lib/site-packages; mkdir -p "$site"
for w in mss numpy onnxruntime_directml pillow winrt_ typing_extensions packaging flatbuffers protobuf; do
  for f in "$wheels"/$w*.whl; do python3 -m zipfile -e "$f" "$site"; done
done
rm -rf "$site"/onnxruntime/{transformers,tools,quantization} "$site"/numpy/*/tests "$site"/numpy/tests
# Only what's in this folder: another Python on the PC doesn't matter
printf '%s\r\n' Lib DLLs 'Lib\site-packages' .. > "$out/python/python312._pth"
printf '%s\r\n' '@echo off' 'cd /d "%~dp0"' 'if not exist python\pythonw.exe goto unpack' 'start "" python\pythonw.exe main.py' 'exit /b 0' \
  ':unpack' 'echo Right-click RoboMacro.zip, choose "Extract All", and start RoboMacro from the new folder.' 'pause' > "$out/RoboMacro.bat"
