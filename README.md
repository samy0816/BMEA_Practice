# Berkenbusch Practice

A local demonstration platform for managing infrastructure master data and driver measurement runs. The included synthetic dataset is fictional and does not describe real infrastructure.

## Run locally

Start the backend in one PowerShell terminal:

```powershell
cd .\berkenbusch-simulator\backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8002
```

Start the frontend in another terminal:

```powershell
cd .\berkenbusch-simulator\frontend
npm ci
npm run dev -- --host 127.0.0.1
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). The backend API documentation is at [http://127.0.0.1:8002/docs](http://127.0.0.1:8002/docs).

## Local demo workflow

- Sign in as `superadmin` / `superadmin`. There is no public sign-up.
- The super admin creates admins, drivers, and inspectors, and assigns each driver or inspector to an admin.
- An admin uploads master-data files or generates synthetic master data, then assigns each area to one of their drivers.
- Drivers can upload a measurement CSV and route KMZ, or use **Use synthetic data** for a sample run in their assigned area.
- Admins can inspect their drivers' saved runs and view measurement points and anomalies on a map.
- Inspector accounts currently have a placeholder page until their workflow is defined.

Passwords are hashed and sessions are stored locally in SQLite. This is a local prototype; change the bootstrap password and review the authentication/storage setup before exposing it beyond a trusted development machine.

Application data is stored under `berkenbusch-simulator\backend\uploads`. Synthetic input files can also be generated from the repository root with `generate_synthetic_data.py`.
