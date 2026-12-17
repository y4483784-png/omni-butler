# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

SPECDIR = Path(SPECPATH).resolve()
DESKTOP = SPECDIR.parent
REPO = DESKTOP.parent
BACKEND = REPO / "backend"
HERMES = REPO / "packages" / "hermes_basic_tools"

for entry in (str(BACKEND), str(REPO), str(HERMES / "vendor"), str(HERMES / "shims")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "sqlalchemy.dialects.sqlite",
    "bcrypt",
    "yaml",
    "multipart",
    "email.mime.multipart",
    "fastapi",
    "starlette",
    "pydantic",
    "pydantic_settings",
    "sqlalchemy",
    "itsdangerous",
    "cryptography",
    "httpx",
    "openai",
    "langgraph",
    "docx",
    "openpyxl",
    "pypdf",
    "fitz",
    "psutil",
    "defusedxml",
]
hiddenimports += collect_submodules("app")
hiddenimports += collect_submodules("desktop")
hiddenimports += collect_submodules("fastapi")
hiddenimports += collect_submodules("starlette")
hiddenimports += collect_submodules("uvicorn")

datas = [
    (str(BACKEND / "app"), "app"),
    (str(HERMES / "vendor"), "packages/hermes_basic_tools/vendor"),
    (str(HERMES / "shims"), "packages/hermes_basic_tools/shims"),
]

a = Analysis(
    [str(DESKTOP / "runtime_entry.py")],
    pathex=[str(BACKEND), str(REPO), str(HERMES / "vendor"), str(HERMES / "shims")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "celery",
        "redis",
        "boto3",
        "botocore",
        "qdrant_client",
        "psycopg",
        "ragas",
        "datasets",
        "langchain_openai",
        "docker",
        "pytest",
        "alembic",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="omni-runtime",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="omni-runtime",
)
