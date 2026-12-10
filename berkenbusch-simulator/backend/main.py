
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

import json
import csv
import io
import uuid
import zipfile
import math
import xml.etree.ElementTree as ET

from datetime import datetime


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
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path("uploads/master_data")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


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

    for filename, content in save_files.items():
        destination = UPLOAD_DIR / filename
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


# --------------------------------------------------
# 5. DRIVER: GET AREAS
# --------------------------------------------------

@app.get("/api/driver/areas")
def get_areas():

    areas_path = UPLOAD_DIR / "areas.geojson"

    if not areas_path.exists():
        raise HTTPException(
            404,
            "Areas have not been uploaded yet"
        )

    with open(areas_path, "r", encoding="utf-8") as file:
        areas_data = json.load(file)

    return areas_data


# --------------------------------------------------
# 6. DRIVER: GET PIPELINES FOR AN AREA
# --------------------------------------------------

@app.get("/api/driver/areas/{area_id}/pipelines")
def get_area_pipelines(area_id: str):

    pipelines_path = UPLOAD_DIR / "pipelines.geojson"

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

    areas_path = UPLOAD_DIR / "areas.geojson"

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

    run_dir = Path("uploads/measurement_runs") / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    (run_dir / "measurements.csv").write_bytes(csv_bytes)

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

    return {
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
