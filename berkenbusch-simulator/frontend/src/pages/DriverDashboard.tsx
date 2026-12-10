import { useEffect, useRef, useState } from "react";
import {
  MapContainer,
  TileLayer,
  GeoJSON,
  CircleMarker,
  Popup,
} from "react-leaflet";

import type { FeatureCollection } from "geojson";

import "leaflet/dist/leaflet.css";
import { API_URL } from "../api";
import "./DriverDashboard.css";

type Area = {
  type: string;
  properties: {
    area_id: string;
    area_name?: string;
    [key: string]: unknown;
  };
  geometry: unknown;
};

type Measurement = {
  measurement_id: string;
  timestamp: string;
  latitude: number;
  longitude: number;
  methane_ppm: number;
  ethane_ppm: number;
  wind_speed: number;
  wind_direction: number;
  driver_id: string;
  area_id: string;
  is_anomaly: boolean;
};

type UploadResponse = {
  status: string;
  run_id: string;
  message: string;
  summary: {
    total_rows: number;
    valid_measurements: number;
    rejected_measurements: number;
    methane_anomalies: number;
    route_points: number;
    measurements_by_area: Record<string, number>;
  };
  errors: {
    row: number;
    measurement_id?: string;
    reason: string;
  }[];
  measurements: Measurement[];
};

function DriverDashboard() {
  const [areas, setAreas] = useState<Area[]>([]);
  const [selectedArea, setSelectedArea] = useState("");

  const [areaData, setAreaData] =
    useState<FeatureCollection | null>(null);

  const [pipelineData, setPipelineData] =
    useState<FeatureCollection | null>(null);

  const [measurementsFile, setMeasurementsFile] =
    useState<File | null>(null);

  const [routeFile, setRouteFile] =
    useState<File | null>(null);

  const [uploadResult, setUploadResult] =
    useState<UploadResponse | null>(null);

  const [loadingAreas, setLoadingAreas] = useState(false);
  const [loadingMap, setLoadingMap] = useState(false);
  const [uploading, setUploading] = useState(false);

  const [error, setError] = useState("");

  const measurementsInputRef = useRef<HTMLInputElement>(null);
  const routeInputRef = useRef<HTMLInputElement>(null);

  // 1. Fetch available areas
  useEffect(() => {
    async function fetchAreas() {
      setLoadingAreas(true);

      try {
        const response = await fetch(
          `${API_URL}/api/driver/areas`
        );

        if (!response.ok) {
          throw new Error("Could not retrieve areas");
        }

        const data: FeatureCollection = await response.json();

        const loadedAreas = data.features as Area[];

        setAreas(loadedAreas);

        if (loadedAreas.length > 0) {
          setSelectedArea(
            String(loadedAreas[0].properties.area_id)
          );
        }
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "Could not load areas"
        );
      } finally {
        setLoadingAreas(false);
      }
    }

    fetchAreas();
  }, []);

  // 2. Fetch selected area and its pipelines
  useEffect(() => {
    if (!selectedArea) return;

    async function fetchAreaData() {
      setLoadingMap(true);
      setError("");

      try {
        const [areasResponse, pipelinesResponse] =
          await Promise.all([
            fetch(`${API_URL}/api/driver/areas`),

            fetch(
              `${API_URL}/api/driver/areas/${encodeURIComponent(
                selectedArea
              )}/pipelines`
            ),
          ]);

        if (!areasResponse.ok || !pipelinesResponse.ok) {
          throw new Error("Could not load map data");
        }

        const areasJson: FeatureCollection =
          await areasResponse.json();

        const pipelinesJson: FeatureCollection =
          await pipelinesResponse.json();

        const selectedFeature = areasJson.features.find(
          (feature) =>
            String(feature.properties?.area_id) === selectedArea
        );

        setAreaData(
          selectedFeature
            ? {
                type: "FeatureCollection",
                features: [selectedFeature],
              }
            : null
        );

        setPipelineData(pipelinesJson);
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "Could not load map data"
        );
      } finally {
        setLoadingMap(false);
      }
    }

    fetchAreaData();
  }, [selectedArea]);

  // 3. Upload CSV and KMZ files
  async function handleMeasurementUpload() {
    if (!measurementsFile || !routeFile) {
      setError("Please select both CSV and KMZ files.");
      return;
    }

    setUploading(true);
    setError("");
    setUploadResult(null);

    try {
      const formData = new FormData();

      formData.append("measurements_file", measurementsFile);
      formData.append("route_file", routeFile);

      const response = await fetch(
        `${API_URL}/api/driver/measurements/upload`,
        {
          method: "POST",
          body: formData,
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          typeof data.detail === "string"
            ? data.detail
            : JSON.stringify(data.detail || data)
        );
      }

      setUploadResult(data);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Measurement upload failed"
      );
    } finally {
      setUploading(false);
    }
  }

  function handleClearFiles() {
    setMeasurementsFile(null);
    setRouteFile(null);
    setUploadResult(null);
    setError("");

    if (measurementsInputRef.current) {
      measurementsInputRef.current.value = "";
    }

    if (routeInputRef.current) {
      routeInputRef.current.value = "";
    }
  }

  // 4. Show measurements belonging to selected area
  const visibleMeasurements =
    uploadResult?.measurements.filter(
      (measurement) => measurement.area_id === selectedArea
    ) || [];

  const normalCount = visibleMeasurements.filter(
    (measurement) => !measurement.is_anomaly
  ).length;

  const anomalyCount = visibleMeasurements.filter(
    (measurement) => measurement.is_anomaly
  ).length;

  const selectedAreaName =
    areas.find(
      (area) => String(area.properties.area_id) === selectedArea
    )?.properties.area_name || selectedArea;

  return (
    <div className="driver-page">
      <section className="driver-header">
        <div>
          <p className="eyebrow">DRIVER PORTAL</p>
          <h1>Measurement Run</h1>
          <p>View pipeline networks and upload measurements</p>
        </div>

        <span className="driver-status">
          {loadingAreas ? "Loading areas..." : `${areas.length} areas`}
        </span>
      </section>

      {/* AREA SELECTION */}
      <section className="driver-controls">
        <div className="driver-control-field">
          <label htmlFor="area-select">
            Working area
          </label>

          <select
            id="area-select"
            value={selectedArea}
            onChange={(e) => setSelectedArea(e.target.value)}
            disabled={loadingAreas || areas.length === 0}
          >
            {areas.map((area) => {
              const id = String(area.properties.area_id);

              return (
                <option key={id} value={id}>
                  {area.properties.area_name || id}
                </option>
              );
            })}
          </select>
        </div>

        <div className="area-count">
          Available areas: <strong>{areas.length}</strong>
        </div>
      </section>

      {/* MEASUREMENT UPLOAD */}
      <section className="driver-panel">
        <div className="driver-section-heading">
          <div>
            <h2>Upload measurement data</h2>
            <p>Upload the driver's measurement CSV and route KMZ.</p>
          </div>
        </div>

        <div className="driver-upload-fields">
          <div className="driver-file-field">
            <label htmlFor="measurement-csv">
              Measurement data (.csv)
            </label>

            <input
              id="measurement-csv"
              ref={measurementsInputRef}
              type="file"
              accept=".csv"
              onChange={(e) =>
                setMeasurementsFile(e.target.files?.[0] || null)
              }
            />
          </div>

          <div className="driver-file-field">
            <label htmlFor="route-kmz">
              Driver route (.kmz)
            </label>

            <input
              id="route-kmz"
              ref={routeInputRef}
              type="file"
              accept=".kmz"
              onChange={(e) =>
                setRouteFile(e.target.files?.[0] || null)
              }
            />
          </div>
        </div>

        <div className="driver-actions">
          <button
            className="driver-upload-button"
            onClick={handleMeasurementUpload}
            disabled={uploading || !measurementsFile || !routeFile}
          >
            {uploading
              ? "Processing measurements..."
              : "Upload and process"}
          </button>

          {(measurementsFile || routeFile) && !uploading && (
            <button
              type="button"
              className="driver-secondary-button"
              onClick={handleClearFiles}
            >
              Clear selection
            </button>
          )}
        </div>
      </section>

      {/* ERROR MESSAGE */}
      {error && <div className="driver-error">{error}</div>}

      {/* PROCESSING SUMMARY */}
      {uploadResult && (
        <section className="driver-panel">
          <div className="driver-section-heading">
            <div>
              <h2>Processing results</h2>
              <p>Run ID: {uploadResult.run_id}</p>
            </div>

            <span className="driver-success">
              Processing successful
            </span>
          </div>

          <div className="driver-results-grid">
            <div className="driver-result-card">
              <span>Total records</span>
              <strong>{uploadResult.summary.total_rows}</strong>
            </div>

            <div className="driver-result-card">
              <span>Valid records</span>
              <strong className="driver-normal">
                {uploadResult.summary.valid_measurements}
              </strong>
            </div>

            <div className="driver-result-card">
              <span>Rejected records</span>
              <strong>
                {uploadResult.summary.rejected_measurements}
              </strong>
            </div>

            <div className="driver-result-card">
              <span>Methane anomalies</span>
              <strong className="driver-anomaly">
                {uploadResult.summary.methane_anomalies}
              </strong>
            </div>

            <div className="driver-result-card">
              <span>Route points</span>
              <strong>{uploadResult.summary.route_points}</strong>
            </div>
          </div>

          <div className="driver-area-result">
            Measurements in selected area:{" "}
            <strong>{visibleMeasurements.length}</strong> ({normalCount}{" "}
            normal, {anomalyCount} anomalies)
          </div>

          {uploadResult.errors.length > 0 && (
            <div className="driver-validation-errors">
              <h3>Rejected records</h3>

              {uploadResult.errors.map((item, index) => (
                <p key={`${item.row}-${index}`}>
                  Row {item.row}: {item.reason}
                </p>
              ))}

              <small>Showing up to 20 validation errors.</small>
            </div>
          )}
        </section>
      )}

      {/* MAP */}
      <section className="map-panel">
        <div className="driver-map-heading">
          <div>
            <h2>Pipeline and measurement map</h2>
            <p>Selected area: {selectedAreaName || "None"}</p>
          </div>

          {loadingMap && <span>Loading map...</span>}
        </div>

        <MapContainer
          center={[49.205, 7.005]}
          zoom={14}
          className="driver-map"
        >
          <TileLayer
            attribution='&copy; OpenStreetMap contributors'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />

          {/* AREA BOUNDARY */}
          {areaData && (
            <GeoJSON
              key={`area-${selectedArea}`}
              data={areaData}
              style={{
                color: "#2563eb",
                weight: 3,
                fillOpacity: 0.08,
              }}
            />
          )}

          {/* PIPELINES */}
          {pipelineData && (
            <GeoJSON
              key={`pipelines-${selectedArea}`}
              data={pipelineData}
              style={{
                color: "#e76f00",
                weight: 4,
              }}
            />
          )}

          {/* MEASUREMENT POINTS */}
          {visibleMeasurements.map((measurement) => {
            const anomaly = measurement.is_anomaly;

            return (
              <CircleMarker
                key={measurement.measurement_id}
                center={[
                  measurement.latitude,
                  measurement.longitude,
                ]}
                radius={anomaly ? 7 : 5}
                pathOptions={{
                  color: anomaly ? "#dc2626" : "#15803d",
                  fillColor: anomaly ? "#ef4444" : "#22c55e",
                  fillOpacity: 0.85,
                  weight: 1,
                }}
              >
                <Popup>
                  <div className="driver-popup">
                    <strong>{measurement.measurement_id}</strong>

                    <p>Methane: {measurement.methane_ppm} ppm</p>

                    <p>Ethane: {measurement.ethane_ppm} ppm</p>

                    <p>Timestamp: {measurement.timestamp}</p>

                    <p>Driver: {measurement.driver_id}</p>

                    <p>Area: {measurement.area_id}</p>

                    <strong
                      className={
                        anomaly ? "driver-anomaly" : "driver-normal"
                      }
                    >
                      {anomaly
                        ? "High methane reading"
                        : "Normal reading"}
                    </strong>
                  </div>
                </Popup>
              </CircleMarker>
            );
          })}
        </MapContainer>

        <div className="driver-map-legend">
          <span>
            <i className="driver-area-legend" />
            Area boundary
          </span>

          <span>
            <i className="driver-pipeline-legend" />
            Pipeline network
          </span>

          <span>
            <i className="driver-normal-legend" />
            Normal reading
          </span>

          <span>
            <i className="driver-anomaly-legend" />
            High methane reading
          </span>
        </div>
      </section>
    </div>
  );
}

export default DriverDashboard;
