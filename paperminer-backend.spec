# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata


block_cipher = None

packages_to_collect = [
    "fastapi",
    "langchain",
    "langchain_core",
    "langchain_community",
    "langchain_openai",
    "langchain_qdrant",
    "langchain_text_splitters",
    "langchain_mineru",
    "qdrant_client",
    "uvicorn",
]

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]

datas = []
for package in packages_to_collect:
    hiddenimports += collect_submodules(package)
    datas += collect_data_files(package, include_py_files=False)

for distribution in [
    "fastapi",
    "langchain",
    "langchain-core",
    "langchain-community",
    "langchain-openai",
    "langchain-qdrant",
    "langchain-text-splitters",
    "langchain-mineru",
    "qdrant-client",
    "uvicorn",
]:
    datas += copy_metadata(distribution)


a = Analysis(
    ["desktop_runner.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="paperminer-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="paperminer-backend",
)
