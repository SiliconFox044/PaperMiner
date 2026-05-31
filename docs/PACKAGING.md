# PaperMiner Windows Packaging

This document records the packaging flow for the Windows desktop beta.

## Build Order

1. Create and activate a dedicated Python environment:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

2. Build the frontend:

```powershell
cd frontend
pnpm install
pnpm build
cd ..
```

3. Build the backend sidecar:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_backend.ps1 -PythonExe .\.venv\Scripts\python.exe
```

Expected backend output:

```text
dist/backend/paperminer-backend/paperminer-backend.exe
```

4. Build the Electron unpacked app first:

```powershell
cd desktop
npm install
npm run pack
```

5. Build the NSIS installer:

```powershell
npm run build:installer
```

Expected installer output:

```text
desktop/dist/
```

## Runtime Layout

The packaged Electron app expects:

```text
resources/
├── backend/
│   └── paperminer-backend/
│       └── paperminer-backend.exe
└── frontend-dist/
    └── index.html
```

User data and API keys are written to:

```text
%LOCALAPPDATA%\PaperMiner\
```

## Verification

Minimum checks before distributing an installer:

- Start `dist/backend/paperminer-backend/paperminer-backend.exe` directly and verify `/api/health`.
- Run the unpacked Electron app and confirm it opens the setup page.
- Install the NSIS `.exe`, start PaperMiner, configure API keys, and run one PDF upload/retrieval/QA flow.
- Close PaperMiner and confirm no `paperminer-backend.exe` process remains.
