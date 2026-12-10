
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

import json
import csv
import hashlib
import hmac
import io
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
import zipfile
import math
import xml.etree.ElementTree as ET

from contextlib import closing
from datetime import datetime, timezone


# --------------------------------------------------
# 1. APPLICATION SETUP
# --------------------------------------------------

app = FastAPI(
    title="Berkenbusch Simulator",
    description="Master data management API",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BACKEND_DIR = Path(__file__).resolve().parent
UPLOAD_ROOT = BACKEND_DIR / "uploads"
UPLOAD_DIR = UPLOAD_ROOT / "master_data"
DATABASE_PATH = UPLOAD_ROOT / "platform.sqlite3"
GENERATOR_PATH = BACKEND_DIR.parents[1] / "generate_synthetic_data.py"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)

PASSWORD_ITERATIONS = 310_000
SESSION_LIFETIME_SECONDS = 7 * 24 * 60 * 60


def connect_db():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return f"{salt.hex()}${digest.hex()}"


def password_matches(password, stored_hash):
    try:
        salt_hex, digest_hex = stored_hash.split("$", 1)
        expected = bytes.fromhex(digest_hex)
        actual = bytes.fromhex(hash_password(password, bytes.fromhex(salt_hex)).split("$", 1)[1])
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def initialize_database():
    with closing(connect_db()) as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('superadmin', 'admin', 'driver', 'inspector')),
                admin_id INTEGER REFERENCES users(id),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS area_assignments (
                admin_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                area_id TEXT NOT NULL,
                driver_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                PRIMARY KEY (admin_id, area_id)
            );
            """
        )
        db.execute(
            """
            INSERT OR IGNORE INTO users (username, password_hash, role, created_at)
            VALUES (?, ?, 'superadmin', ?)
            """,
            (
                "superadmin",
                hash_password("superadmin"),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        db.commit()


initialize_database()


def owner_admin_id(user):
    return user["id"] if user["role"] == "admin" else user["admin_id"]


def admin_upload_dir(admin_id):
    directory = UPLOAD_ROOT / "admins" / str(admin_id)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def master_data_dir(admin_id):
    directory = admin_upload_dir(admin_id) / "master_data"
    directory.mkdir(parents=True, exist_ok=True)

    # Keep the repository's bundled demo master data available to new admins.
    filenames = (
        "areas.geojson",
        "pipelines.geojson",
        "materials.csv",
        "gas_installations.geojson",
    )
    if not any((directory / filename).exists() for filename in filenames):
        if all((UPLOAD_DIR / filename).exists() for filename in filenames):
            for filename in filenames:
                shutil.copyfile(UPLOAD_DIR / filename, directory / filename)
    return directory


def user_from_session(token):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).timestamp()
    with closing(connect_db()) as db:
        row = db.execute(
            """
            SELECT users.id, users.username, users.role, users.admin_id
            FROM sessions JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
            """,
            (token_hash, now),
        ).fetchone()
    return dict(row) if row else None


@app.middleware("http")
async def authenticate_api_requests(request: Request, call_next):
    path = request.url.path
    # Let the CORS middleware answer browser preflight requests without a token.
    if (
        request.method == "OPTIONS"
        or not path.startswith("/api/")
        or path == "/api/auth/login"
    ):
        return await call_next(request)

    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    user = user_from_session(token) if scheme.lower() == "bearer" and token else None
    if user is None:
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": "Please log in to continue"}, status_code=401)

    expected_roles = {
        "/api/superadmin/": "superadmin",
        "/api/admin/": "admin",
        "/api/driver/": "driver",
        "/api/inspector/": "inspector",
    }
    for prefix, role in expected_roles.items():
        if path.startswith(prefix) and user["role"] != role:
            from fastapi.responses import JSONResponse

            return JSONResponse({"detail": "You do not have permission"}, status_code=403)

    request.state.user = user
    return await call_next(request)


@app.post("/api/auth/login")
def login(payload: dict):
    username = str(payload.get("username", "")).strip()
    password = payload.get("password", "")
    if not username or not isinstance(password, str):
        raise HTTPException(400, "Username and password are required")

    with closing(connect_db()) as db:
        user = db.execute(
            "SELECT id, username, password_hash, role, admin_id FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    if user is None or not password_matches(password, user["password_hash"]):
        raise HTTPException(401, "Incorrect username or password")

    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc).timestamp() + SESSION_LIFETIME_SECONDS
    with closing(connect_db()) as db:
        db.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (hashlib.sha256(token.encode("utf-8")).hexdigest(), user["id"], expires_at),
        )
        db.commit()

    return {
        "token": token,
        "user": {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"],
            "admin_id": user["admin_id"],
        },
    }


@app.get("/api/auth/me")
def current_user(request: Request):
    return request.state.user


@app.post("/api/auth/logout")
def logout(request: Request):
    authorization = request.headers.get("authorization", "")
    token = authorization.partition(" ")[2]
    with closing(connect_db()) as db:
        db.execute(
            "DELETE FROM sessions WHERE token_hash = ?",
            (hashlib.sha256(token.encode("utf-8")).hexdigest(),),
        )
        db.commit()
    return {"status": "success"}


@app.get("/api/superadmin/users")
def list_users():
    with closing(connect_db()) as db:
        rows = db.execute(
            """
            SELECT users.id, users.username, users.role, users.admin_id,
                   admins.username AS admin_username
            FROM users LEFT JOIN users AS admins ON admins.id = users.admin_id
            WHERE users.role != 'superadmin'
            ORDER BY users.role, users.username
            """
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/superadmin/users")
def create_user(payload: dict):
    username_value = payload.get("username")
    password = payload.get("password", "")
    role = payload.get("role")
    admin_id = payload.get("admin_id")
    if not isinstance(username_value, str) or not username_value.strip():
        raise HTTPException(400, "Enter a username")
    username = username_value.strip()
    if not isinstance(password, str) or len(password) < 8:
        raise HTTPException(400, "Enter a username and a password of at least 8 characters")
    if not isinstance(role, str) or role not in {"admin", "driver", "inspector"}:
        raise HTTPException(400, "Choose an admin, driver, or inspector role")

    with closing(connect_db()) as db:
        if role == "admin":
            admin_id = None
        else:
            try:
                admin_id = int(admin_id)
            except (TypeError, ValueError):
                raise HTTPException(400, "Select an admin for this user")
            admin = db.execute(
                "SELECT id FROM users WHERE id = ? AND role = 'admin'",
                (admin_id,),
            ).fetchone()
            if admin is None:
                raise HTTPException(400, "Selected admin does not exist")

        try:
            cursor = db.execute(
                """
                INSERT INTO users (username, password_hash, role, admin_id, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (username, hash_password(password), role, admin_id, datetime.now(timezone.utc).isoformat()),
            )
            db.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(409, "That username is already in use")

        user_id = cursor.lastrowid
        created = db.execute(
            """
            SELECT users.id, users.username, users.role, users.admin_id,
                   admins.username AS admin_username
            FROM users LEFT JOIN users AS admins ON admins.id = users.admin_id
            WHERE users.id = ?
            """,
            (user_id,),
        ).fetchone()
    return dict(created)


# --------------------------------------------------
# 2. BASIC ROUTES
# --------------------------------------------------

@app.get("/")
def home():
    return {"message": "Berkenbusch API is running!"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}


# --------------------------------------------------
# 3. VALIDATION HELPERS
# --------------------------------------------------

def validate_geojson(content, filename):
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        raise HTTPException(400, f"{filename}: Invalid JSON")

    if data.get("type") != "FeatureCollection":
        raise HTTPException(
            400,
            f"{filename}: Expected a GeoJSON FeatureCollection"
        )

    if not isinstance(data.get("features"), list):
        raise HTTPException(
            400,
            f"{filename}: Missing features array"
        )

    return data


def validate_materials(content):
    try:
        reader = csv.DictReader(io.StringIO(content))

        required = {
            "material_id",
            "material_name",
            "category"
        }

        if not required.issubset(set(reader.fieldnames or [])):
            raise HTTPException(
                400,
                "materials.csv: Missing required columns"
            )

        rows = list(reader)

        if not rows:
            raise HTTPException(
                400,
                "materials.csv: No records found"
            )

        return rows

    except csv.Error:
        raise HTTPException(400, "Invalid materials CSV")


# --------------------------------------------------
# 4. ADMIN: UPLOAD MASTER DATA
# --------------------------------------------------

@app.post("/api/admin/master-data/upload")
async def upload_master_data(
    request: Request,
    areas_file: UploadFile = File(...),
    pipelines_file: UploadFile = File(...),
    materials_file: UploadFile = File(...),
    installations_file: UploadFile = File(...)
):

    files = {
        "areas": areas_file,
        "pipelines": pipelines_file,
        "materials": materials_file,
        "installations": installations_file
    }

    allowed_extensions = {
        "areas": ".geojson",
        "pipelines": ".geojson",
        "materials": ".csv",
        "installations": ".geojson"
    }

    contents = {}

    for name, file in files.items():

        extension = Path(file.filename or "").suffix.lower()

        if extension != allowed_extensions[name]:
            raise HTTPException(
                400,
                f"{name}: Expected {allowed_extensions[name]} file"
            )

        raw = await file.read()

        if not raw:
            raise HTTPException(
                400,
                f"{name}: File is empty"
            )

        try:
            contents[name] = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(
                400,
                f"{name}: File must be UTF-8 encoded"
            )

    # Validate GeoJSON files
    areas = validate_geojson(contents["areas"], "areas.geojson")

    pipelines = validate_geojson(
        contents["pipelines"],
        "pipelines.geojson"
    )

    installations = validate_geojson(
        contents["installations"],
        "gas_installations.geojson"
    )

    materials = validate_materials(contents["materials"])

    # Validate GeoJSON features
    for name, collection in [
        ("areas", areas),
        ("pipelines", pipelines),
        ("installations", installations)
    ]:

        for feature in collection["features"]:

            if feature.get("type") != "Feature":
                raise HTTPException(400, f"{name}: Invalid feature")

            if not isinstance(feature.get("properties"), dict):
                raise HTTPException(400, f"{name}: Invalid properties")

            if not isinstance(feature.get("geometry"), dict):
                raise HTTPException(400, f"{name}: Missing geometry")

    # Validate relationships
    area_ids = {
        f["properties"].get("area_id")
        for f in areas["features"]
    }

    material_ids = {
        row["material_id"]
        for row in materials
    }

    for feature in pipelines["features"]:

        props = feature["properties"]

        if props.get("area_id") not in area_ids:
            raise HTTPException(
                400,
                "Pipeline references an unknown area_id"
            )

        if props.get("material_id") not in material_ids:
            raise HTTPException(
                400,
                "Pipeline references an unknown material_id"
            )

    for feature in installations["features"]:

        if feature["properties"].get("area_id") not in area_ids:
            raise HTTPException(
                400,
                "Installation references an unknown area_id"
            )

    # Save validated files
    save_files = {
        "areas.geojson": contents["areas"],
        "pipelines.geojson": contents["pipelines"],
        "materials.csv": contents["materials"],
        "gas_installations.geojson": contents["installations"]
    }

    data_directory = master_data_dir(owner_admin_id(request.state.user))
    for filename, content in save_files.items():
        destination = data_directory / filename
        destination.write_text(content, encoding="utf-8")

    return {
        "status": "success",
        "message": "Master data uploaded and validated",
        "summary": {
            "areas": len(areas["features"]),
            "pipelines": len(pipelines["features"]),
            "materials": len(materials),
            "installations": len(installations["features"])
        }
    }


def generate_synthetic_files(output_directory, driver_id="USR_002", area_ids=None):
    command = [
        sys.executable,
        str(GENERATOR_PATH),
        "--output",
        str(output_directory),
        "--driver-id",
        driver_id,
        "--measurements",
        "180",
        "--points-per-area",
        "32",
    ]
    for area_id in area_ids or []:
        command.extend(["--area-id", area_id])

    try:
        result = subprocess.run(
            command,
            cwd=BACKEND_DIR,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise HTTPException(500, f"Could not generate synthetic data: {error}")
    if result.returncode:
        detail = result.stderr.strip() or "Synthetic-data generator failed"
        raise HTTPException(500, detail)


@app.post("/api/admin/master-data/use-synthetic")
def use_synthetic_master_data(request: Request):
    admin_id = request.state.user["id"]
    admin_directory = admin_upload_dir(admin_id)
    with tempfile.TemporaryDirectory(dir=admin_directory) as generated:
        generated_directory = Path(generated)
        generate_synthetic_files(generated_directory)
        source = generated_directory / "02_master_data"
        destination = master_data_dir(admin_id)
        filenames = (
            "areas.geojson",
            "pipelines.geojson",
            "materials.csv",
            "gas_installations.geojson",
        )
        for filename in filenames:
            shutil.copyfile(source / filename, destination / filename)

    with (destination / "areas.geojson").open(encoding="utf-8") as file:
        area_count = len(json.load(file)["features"])
    with (destination / "pipelines.geojson").open(encoding="utf-8") as file:
        pipeline_count = len(json.load(file)["features"])
    with (destination / "gas_installations.geojson").open(encoding="utf-8") as file:
        installation_count = len(json.load(file)["features"])
    with (destination / "materials.csv").open(encoding="utf-8-sig") as file:
        material_count = max(sum(1 for _ in file) - 1, 0)

    return {
        "status": "success",
        "message": "Synthetic master data generated and loaded",
        "summary": {
            "areas": area_count,
            "pipelines": pipeline_count,
            "materials": material_count,
            "installations": installation_count,
        },
    }


@app.get("/api/admin/users")
def list_admin_users(request: Request):
    with closing(connect_db()) as db:
        rows = db.execute(
            """
            SELECT id, username, role
            FROM users
            WHERE admin_id = ? AND role IN ('driver', 'inspector')
            ORDER BY role, username
            """,
            (request.state.user["id"],),
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/admin/areas/assignments")
def get_area_assignments(request: Request):
    admin_id = request.state.user["id"]
    directory = master_data_dir(admin_id)
    areas_path = directory / "areas.geojson"
    if not areas_path.exists():
        raise HTTPException(404, "Upload or generate master data first")

    with areas_path.open(encoding="utf-8") as file:
        areas = json.load(file)
    users = list_admin_users(request)
    with closing(connect_db()) as db:
        rows = db.execute(
            """
            SELECT area_assignments.area_id, area_assignments.driver_id,
                   users.username AS driver_username
            FROM area_assignments JOIN users ON users.id = area_assignments.driver_id
            WHERE area_assignments.admin_id = ?
            ORDER BY area_assignments.area_id
            """,
            (admin_id,),
        ).fetchall()
    return {"areas": areas, "users": users, "assignments": [dict(row) for row in rows]}


@app.get("/api/admin/areas/{area_id}/pipelines")
def get_admin_area_pipelines(request: Request, area_id: str):
    pipelines_path = master_data_dir(request.state.user["id"]) / "pipelines.geojson"
    if not pipelines_path.exists():
        raise HTTPException(404, "Pipeline data has not been uploaded yet")
    with pipelines_path.open(encoding="utf-8") as file:
        pipelines = json.load(file)
    return {
        "type": "FeatureCollection",
        "features": [
            feature for feature in pipelines.get("features", [])
            if str(feature.get("properties", {}).get("area_id")) == area_id
        ],
    }


@app.post("/api/admin/areas/assignments")
def assign_area(request: Request, payload: dict):
    admin_id = request.state.user["id"]
    area_id = str(payload.get("area_id", "")).strip()
    try:
        driver_id = int(payload.get("driver_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Select a driver")
    if not area_id:
        raise HTTPException(400, "Select an area")

    with closing(connect_db()) as db:
        driver = db.execute(
            "SELECT id FROM users WHERE id = ? AND admin_id = ? AND role = 'driver'",
            (driver_id, admin_id),
        ).fetchone()
        if driver is None:
            raise HTTPException(400, "Selected driver is not assigned to this admin")

        areas_path = master_data_dir(admin_id) / "areas.geojson"
        if not areas_path.exists():
            raise HTTPException(404, "Upload or generate master data first")
        with areas_path.open(encoding="utf-8") as file:
            areas = json.load(file)
        known_area_ids = {
            str(feature.get("properties", {}).get("area_id"))
            for feature in areas.get("features", [])
        }
        if area_id not in known_area_ids:
            raise HTTPException(400, "Selected area does not exist")

        db.execute(
            """
            INSERT INTO area_assignments (admin_id, area_id, driver_id)
            VALUES (?, ?, ?)
            ON CONFLICT(admin_id, area_id) DO UPDATE SET driver_id = excluded.driver_id
            """,
            (admin_id, area_id, driver_id),
        )
        db.commit()
    return {"status": "success", "area_id": area_id, "driver_id": driver_id}


@app.get("/api/admin/runs")
def list_measurement_runs(request: Request):
    run_root = admin_upload_dir(request.state.user["id"]) / "measurement_runs"
    runs = []
    if run_root.exists():
        for run_directory in run_root.iterdir():
            result_path = run_directory / "run.json"
            if not run_directory.is_dir() or not result_path.exists():
                continue
            with result_path.open(encoding="utf-8") as file:
                run = json.load(file)
            runs.append({
                "run_id": run["run_id"],
                "driver_id": run["driver_id"],
                "created_at": run["created_at"],
                "summary": run["summary"],
            })
    return sorted(runs, key=lambda run: run["created_at"], reverse=True)


@app.get("/api/admin/runs/{run_id}")
def get_measurement_run(request: Request, run_id: str):
    try:
        safe_run_id = str(uuid.UUID(run_id))
    except ValueError:
        raise HTTPException(404, "Measurement run not found")
    result_path = (
        admin_upload_dir(request.state.user["id"])
        / "measurement_runs"
        / safe_run_id
        / "run.json"
    )
    if not result_path.exists():
        raise HTTPException(404, "Measurement run not found")
    with result_path.open(encoding="utf-8") as file:
        return json.load(file)


# --------------------------------------------------
# 5. DRIVER: GET AREAS
# --------------------------------------------------

@app.get("/api/driver/areas")
def get_areas(request: Request):

    admin_id = owner_admin_id(request.state.user)
    areas_path = master_data_dir(admin_id) / "areas.geojson"

    if not areas_path.exists():
        raise HTTPException(
            404,
            "Areas have not been uploaded yet"
        )

    with open(areas_path, "r", encoding="utf-8") as file:
        areas_data = json.load(file)

    with closing(connect_db()) as db:
        assigned_ids = {
            row["area_id"]
            for row in db.execute(
                "SELECT area_id FROM area_assignments WHERE admin_id = ? AND driver_id = ?",
                (admin_id, request.state.user["id"]),
            ).fetchall()
        }
    return {
        "type": "FeatureCollection",
        "features": [
            feature for feature in areas_data.get("features", [])
            if str(feature.get("properties", {}).get("area_id")) in assigned_ids
        ],
    }


# --------------------------------------------------
# 6. DRIVER: GET PIPELINES FOR AN AREA
# --------------------------------------------------

@app.get("/api/driver/areas/{area_id}/pipelines")
def get_area_pipelines(request: Request, area_id: str):

    admin_id = owner_admin_id(request.state.user)
    with closing(connect_db()) as db:
        assigned = db.execute(
            "SELECT 1 FROM area_assignments WHERE admin_id = ? AND driver_id = ? AND area_id = ?",
            (admin_id, request.state.user["id"], area_id),
        ).fetchone()
    if assigned is None:
        raise HTTPException(403, "This area is not assigned to you")

    pipelines_path = master_data_dir(admin_id) / "pipelines.geojson"

    if not pipelines_path.exists():
        raise HTTPException(
            404,
            "Pipeline data has not been uploaded yet"
        )

    with open(pipelines_path, "r", encoding="utf-8") as file:
        pipelines_data = json.load(file)

    filtered_features = [
        feature
        for feature in pipelines_data["features"]
        if str(feature.get("properties", {}).get("area_id")) == area_id
    ]

    return {
        "type": "FeatureCollection",
        "features": filtered_features
    }


# --------------------------------------------------
# 7. DRIVER: UPLOAD MEASUREMENTS AND KMZ
# --------------------------------------------------

@app.post("/api/driver/measurements/upload")
async def upload_measurements(
    request: Request,
    measurements_file: UploadFile = File(...),
    route_file: UploadFile = File(...)
):

    # STEP 1: Check file extensions

    if not (measurements_file.filename or "").lower().endswith(".csv"):
        raise HTTPException(400, "Measurement file must be CSV")

    if not (route_file.filename or "").lower().endswith(".kmz"):
        raise HTTPException(400, "Route file must be KMZ")

    # STEP 2: Read uploaded files

    csv_bytes = await measurements_file.read()
    kmz_bytes = await route_file.read()

    if not csv_bytes or not kmz_bytes:
        raise HTTPException(400, "Uploaded files cannot be empty")

    if len(csv_bytes) > 20 * 1024 * 1024:
        raise HTTPException(413, "CSV file is too large")

    if len(kmz_bytes) > 20 * 1024 * 1024:
        raise HTTPException(413, "KMZ file is too large")

    # STEP 3: Load available area IDs

    user = request.state.user
    admin_id = owner_admin_id(user)
    areas_path = master_data_dir(admin_id) / "areas.geojson"

    if not areas_path.exists():
        raise HTTPException(
            404,
            "Upload master areas before measurements"
        )

    with open(areas_path, "r", encoding="utf-8") as file:
        areas_data = json.load(file)

    valid_area_ids = {
        str(feature.get("properties", {}).get("area_id"))
        for feature in areas_data.get("features", [])
    }
    with closing(connect_db()) as db:
        assigned_area_ids = {
            row["area_id"]
            for row in db.execute(
                "SELECT area_id FROM area_assignments WHERE admin_id = ? AND driver_id = ?",
                (admin_id, user["id"]),
            ).fetchall()
        }

    # STEP 4: Validate measurement CSV

    required_columns = {
        "measurement_id",
        "timestamp",
        "latitude",
        "longitude",
        "methane_ppm",
        "ethane_ppm",
        "wind_speed",
        "wind_direction",
        "driver_id",
        "area_id"
    }

    try:
        csv_text = csv_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(csv_text))

        if not reader.fieldnames:
            raise HTTPException(400, "CSV is empty")
        if (
            any(not isinstance(name, str) or not name.strip() for name in reader.fieldnames)
            or len(set(reader.fieldnames)) != len(reader.fieldnames)
        ):
            raise HTTPException(400, "CSV headers must be non-empty and unique")

        missing_columns = required_columns - set(reader.fieldnames)

        if missing_columns:
            raise HTTPException(
                400,
                f"Missing CSV columns: {sorted(missing_columns)}"
            )

        valid_rows = []
        errors = []
        seen_ids = set()
        area_counts = {}
        anomaly_count = 0

        for row_number, row in enumerate(reader, start=2):

            try:
                measurement_id = (row.get("measurement_id") or "").strip()
                area_id = (row.get("area_id") or "").strip()

                if not measurement_id:
                    raise ValueError("Missing measurement ID")

                if measurement_id in seen_ids:
                    raise ValueError("Duplicate measurement ID")

                # Validate timestamp
                timestamp = (row.get("timestamp") or "").strip()

                datetime.fromisoformat(
                    timestamp.replace("Z", "+00:00")
                )

                # Convert numeric values
                latitude = float(row["latitude"])
                longitude = float(row["longitude"])
                methane = float(row["methane_ppm"])
                ethane = float(row["ethane_ppm"])
                wind_speed = float(row["wind_speed"])
                wind_direction = float(row["wind_direction"])

                numeric_values = [
                    latitude,
                    longitude,
                    methane,
                    ethane,
                    wind_speed,
                    wind_direction
                ]

                if not all(math.isfinite(value) for value in numeric_values):
                    raise ValueError("Numeric values must be finite")

                # Validate coordinates
                if not -90 <= latitude <= 90:
                    raise ValueError("Latitude out of range")

                if not -180 <= longitude <= 180:
                    raise ValueError("Longitude out of range")

                # Validate gas readings
                if methane < 0 or ethane < 0:
                    raise ValueError("Gas values cannot be negative")

                # Validate wind values
                if wind_speed < 0:
                    raise ValueError("Wind speed cannot be negative")

                if not 0 <= wind_direction <= 359:
                    raise ValueError("Wind direction must be 0-359")

                # Validate area reference
                if area_id not in valid_area_ids:
                    raise ValueError(f"Unknown area ID: {area_id}")

                if area_id not in assigned_area_ids:
                    raise ValueError(f"Area is not assigned to this driver: {area_id}")

                # Attribute uploaded readings to the authenticated driver.
                row["driver_id"] = user["username"]
                seen_ids.add(measurement_id)
                valid_rows.append(row)

                area_counts[area_id] = (
                    area_counts.get(area_id, 0) + 1
                )

                # Demo anomaly threshold
                if methane >= 5:
                    anomaly_count += 1

            except (ValueError, TypeError, KeyError) as error:

                errors.append({
                    "row": row_number,
                    "measurement_id": row.get("measurement_id"),
                    "reason": str(error)
                })

    except UnicodeDecodeError:
        raise HTTPException(400, "CSV must use UTF-8 encoding")

    if not valid_rows:
        raise HTTPException(
            400,
            {
                "message": "No valid measurement rows found",
                "errors": errors[:20]
            }
        )

    # STEP 5: Validate KMZ and extract route points

    try:
        with zipfile.ZipFile(io.BytesIO(kmz_bytes)) as kmz:

            kml_files = [
                name
                for name in kmz.namelist()
                if name.lower().endswith(".kml")
            ]

            if not kml_files:
                raise ValueError("KMZ does not contain a KML file")

            kml_content = kmz.read(kml_files[0])
            root = ET.fromstring(kml_content)

            line_string = root.find(".//{*}LineString")

            if line_string is None:
                raise ValueError("KML does not contain a LineString route")

            coordinates_element = line_string.find(
                ".//{*}coordinates"
            )

            if (
                coordinates_element is None
                or not coordinates_element.text
            ):
                raise ValueError("Route coordinates are missing")

            route_coordinates = coordinates_element.text.split()

            if len(route_coordinates) < 2:
                raise ValueError("Route must contain at least two points")

            for coordinate in route_coordinates:

                parts = coordinate.split(",")

                if len(parts) < 2:
                    raise ValueError("Invalid route coordinate")

                longitude = float(parts[0])
                latitude = float(parts[1])

                if not math.isfinite(longitude) or not math.isfinite(latitude):
                    raise ValueError("Route coordinates must be finite")

                if not -180 <= longitude <= 180:
                    raise ValueError("Route longitude out of range")

                if not -90 <= latitude <= 90:
                    raise ValueError("Route latitude out of range")

            route_point_count = len(route_coordinates)

    except (
        zipfile.BadZipFile,
        ET.ParseError,
        ValueError,
        KeyError
    ) as error:

        raise HTTPException(
            400,
            f"Invalid KMZ route: {error}"
        )

    # STEP 6: Save upload in a separate processing run

    run_id = str(uuid.uuid4())

    run_dir = admin_upload_dir(admin_id) / "measurement_runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    with (run_dir / "measurements.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file, fieldnames=reader.fieldnames, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(valid_rows)

    (run_dir / "measurement_route.kmz").write_bytes(kmz_bytes)

    # STEP 7: CREATE MEASUREMENT POINTS
    # IMPORTANT: This must happen BEFORE the return statement.

    measurement_points = []

    for row in valid_rows:

        methane = float(row["methane_ppm"])

        measurement_points.append({
            "measurement_id": row["measurement_id"],
            "timestamp": row["timestamp"],
            "latitude": float(row["latitude"]),
            "longitude": float(row["longitude"]),
            "methane_ppm": methane,
            "ethane_ppm": float(row["ethane_ppm"]),
            "wind_speed": float(row["wind_speed"]),
            "wind_direction": float(row["wind_direction"]),
            "driver_id": row["driver_id"],
            "area_id": row["area_id"],
            "is_anomaly": methane >= 5
        })

    # STEP 8: RETURN SUMMARY AND MEASUREMENTS

    result = {
        "status": "success",
        "run_id": run_id,
        "message": "Measurement data uploaded and validated",

        "summary": {
            "total_rows": len(valid_rows) + len(errors),
            "valid_measurements": len(valid_rows),
            "rejected_measurements": len(errors),
            "methane_anomalies": anomaly_count,
            "route_points": route_point_count,
            "measurements_by_area": area_counts
        },

        "errors": errors[:20],

        "measurements": measurement_points
    }
    persisted_result = {
        "run_id": run_id,
        "driver_id": user["username"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "summary": result["summary"],
        "errors": result["errors"],
        "measurements": measurement_points,
    }
    (run_dir / "run.json").write_text(
        json.dumps(persisted_result), encoding="utf-8"
    )
    return result


@app.post("/api/driver/measurements/use-synthetic")
async def use_synthetic_measurements(request: Request):
    user = request.state.user
    admin_id = owner_admin_id(user)
    with closing(connect_db()) as db:
        assigned_area_ids = [
            row["area_id"]
            for row in db.execute(
                "SELECT area_id FROM area_assignments WHERE admin_id = ? AND driver_id = ?",
                (admin_id, user["id"]),
            ).fetchall()
        ]
    if not assigned_area_ids:
        raise HTTPException(400, "Ask your admin to assign you an area first")

    admin_directory = admin_upload_dir(admin_id)
    with tempfile.TemporaryDirectory(dir=admin_directory) as generated:
        generated_directory = Path(generated)
        generate_synthetic_files(
            generated_directory,
            driver_id=user["username"],
            area_ids=assigned_area_ids,
        )
        measurement_path = generated_directory / "03_measurements" / "measurements.csv"
        route_path = generated_directory / "03_measurements" / "measurement_route.kmz"
        csv_upload = UploadFile(
            filename="measurements.csv",
            file=io.BytesIO(measurement_path.read_bytes()),
        )
        route_upload = UploadFile(
            filename="measurement_route.kmz",
            file=io.BytesIO(route_path.read_bytes()),
        )
        return await upload_measurements(request, csv_upload, route_upload)
