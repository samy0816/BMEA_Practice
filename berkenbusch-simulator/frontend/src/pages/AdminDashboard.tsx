import { useEffect, useState } from "react";
import type { Feature, FeatureCollection, Geometry } from "geojson";
import { apiFetch, readApiError } from "../api";
import MeasurementMap, { type Measurement } from "../components/MeasurementMap";
import "./AdminDashboard.css";

const fileConfig = [
  { key: "areas_file", label: "Geographical Areas", filename: "areas.geojson", accept: ".geojson" },
  { key: "pipelines_file", label: "Pipeline Network", filename: "pipelines.geojson", accept: ".geojson" },
  { key: "materials_file", label: "Materials", filename: "materials.csv", accept: ".csv" },
  { key: "installations_file", label: "Gas Installations", filename: "gas_installations.geojson", accept: ".geojson" },
] as const;

type FileKey = (typeof fileConfig)[number]["key"];
type UploadResult = { status: string; message: string; summary: Record<string, number> };
type TeamMember = { id: number; username: string; role: "driver" | "inspector" };
type AreaProperties = { area_id: string; area_name?: string };
type AreaFeature = Feature<Geometry, AreaProperties>;
type Assignment = { area_id: string; driver_id: number; driver_username: string };
type RunSummary = {
  run_id: string;
  driver_id: string;
  created_at: string;
  summary: RunCounts;
};
type RunCounts = {
  total_rows: number;
  valid_measurements: number;
  rejected_measurements: number;
  methane_anomalies: number;
  route_points: number;
  measurements_by_area: Record<string, number>;
};
type RunDetail = {
  run_id: string;
  driver_id: string;
  created_at: string;
  summary: RunCounts;
  measurements: Measurement[];
};
type AreaResponse = {
  areas: FeatureCollection<Geometry, AreaProperties>;
  users: TeamMember[];
  assignments: Assignment[];
};

const adminSections = [
  { id: "master-data", label: "Master Data", description: "Upload or generate city data" },
  { id: "assignments", label: "Area Assignments", description: "Assign work to drivers" },
  { id: "runs", label: "Driver Runs", description: "Review uploaded measurements" },
] as const;

type AdminSectionId = (typeof adminSections)[number]["id"];

function AdminDashboard() {
  const [activeSection, setActiveSection] = useState<AdminSectionId>("master-data");
  const [files, setFiles] = useState<Partial<Record<FileKey, File>>>({});
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<UploadResult | null>(null);

  const [areas, setAreas] = useState<AreaFeature[]>([]);
  const [team, setTeam] = useState<TeamMember[]>([]);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [selectedArea, setSelectedArea] = useState("");
  const [selectedDriver, setSelectedDriver] = useState("");
  const [assignmentMessage, setAssignmentMessage] = useState("");
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [selectedRun, setSelectedRun] = useState<RunDetail | null>(null);
  const [mapArea, setMapArea] = useState("");
  const [mapData, setMapData] = useState<{
    area: FeatureCollection;
    pipelines: FeatureCollection;
  } | null>(null);
  const [loadingRun, setLoadingRun] = useState(false);

  const driverOptions = team.filter((member) => member.role === "driver");
  const inspectorOptions = team.filter((member) => member.role === "inspector");
  const selectedCount = Object.values(files).filter(Boolean).length;
  async function loadAdminData() {
    const [areaResponse, runsResponse] = await Promise.all([
      apiFetch("/api/admin/areas/assignments"),
      apiFetch("/api/admin/runs"),
    ]);
    if (!areaResponse.ok) {
      throw new Error(await readApiError(areaResponse, "Could not load area assignments."));
    }
    if (!runsResponse.ok) {
      throw new Error(await readApiError(runsResponse, "Could not load driver runs."));
    }
    const areaResult: AreaResponse = await areaResponse.json();
    setAreas(areaResult.areas.features);
    setTeam(areaResult.users);
    setAssignments(areaResult.assignments);
    setRuns(await runsResponse.json());
  }

  useEffect(() => {
    Promise.resolve()
      .then(loadAdminData)
      .catch((loadError: unknown) => {
        setError(loadError instanceof Error ? loadError.message : "Could not load admin data.");
      });
  }, []);

  useEffect(() => {
    if (!selectedRun || !mapArea) return;

    let active = true;
    apiFetch(`/api/admin/areas/${encodeURIComponent(mapArea)}/pipelines`)
      .then(async (pipelineResponse) => {
        if (!pipelineResponse.ok) {
          throw new Error(await readApiError(pipelineResponse, "Could not load the pipeline map."));
        }
        const area = areas.find((feature) => feature.properties.area_id === mapArea);
        if (!area) {
          throw new Error("The selected area is not in the current master data.");
        }
        if (active) {
          setMapData({
            area: { type: "FeatureCollection", features: [area] },
            pipelines: await pipelineResponse.json(),
          });
        }
      })
      .catch((mapError: unknown) => {
        if (active) {
          setError(mapError instanceof Error ? mapError.message : "Could not load the map.");
        }
      });

    return () => { active = false; };
  }, [selectedRun, mapArea, areas]);

  function handleFileChange(key: FileKey, file?: File) {
    setFiles((previous) => ({ ...previous, [key]: file }));
    setError("");
    setResult(null);
  }

  async function handleUpload() {
    setError("");
    setResult(null);
    const missing = fileConfig.filter((item) => !files[item.key]);
    if (missing.length > 0) {
      setError("Please select all four master-data files.");
      return;
    }

    const formData = new FormData();
    fileConfig.forEach((item) => {
      const file = files[item.key];
      if (file) formData.append(item.key, file);
    });

    try {
      setLoading(true);
      const response = await apiFetch("/api/admin/master-data/upload", {
        method: "POST",
        body: formData,
      });
      if (!response.ok) {
        throw new Error(await readApiError(response, "Upload failed."));
      }
      setResult(await response.json());
      await loadAdminData();
    } catch (uploadError) {
      setError(uploadError instanceof Error ? uploadError.message : "Upload failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleGenerateSynthetic() {
    setError("");
    setResult(null);
    setGenerating(true);
    try {
      const response = await apiFetch("/api/admin/master-data/use-synthetic", { method: "POST" });
      if (!response.ok) {
        throw new Error(await readApiError(response, "Could not generate synthetic master data."));
      }
      setResult(await response.json());
      await loadAdminData();
    } catch (generationError) {
      setError(generationError instanceof Error ? generationError.message : "Generation failed.");
    } finally {
      setGenerating(false);
    }
  }

  async function handleAssignment() {
    setError("");
    setAssignmentMessage("");
    try {
      const response = await apiFetch("/api/admin/areas/assignments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ area_id: selectedArea, driver_id: selectedDriver }),
      });
      if (!response.ok) {
        throw new Error(await readApiError(response, "Could not assign area."));
      }
      setAssignmentMessage("Area assignment saved.");
      await loadAdminData();
    } catch (assignmentError) {
      setError(assignmentError instanceof Error ? assignmentError.message : "Could not assign area.");
    }
  }

  async function handleSelectRun(runId: string) {
    setError("");
    setSelectedRun(null);
    setMapData(null);
    setLoadingRun(true);
    try {
      const response = await apiFetch(`/api/admin/runs/${encodeURIComponent(runId)}`);
      if (!response.ok) {
        throw new Error(await readApiError(response, "Could not load the selected run."));
      }
      const run: RunDetail = await response.json();
      setSelectedRun(run);
      setMapArea(run.measurements[0]?.area_id ?? "");
    } catch (runError) {
      setError(runError instanceof Error ? runError.message : "Could not load the selected run.");
    } finally {
      setLoadingRun(false);
    }
  }

  function handleMapAreaChange(areaId: string) {
    setMapData(null);
    setMapArea(areaId);
  }

  const measurementsInMapArea = selectedRun?.measurements.filter(
    (measurement) => measurement.area_id === mapArea,
  ) ?? [];
  const anomalyCount = measurementsInMapArea.filter((measurement) => measurement.is_anomaly).length;
  const currentSection = adminSections.find((section) => section.id === activeSection);

  return (
    <div className="admin-page">
      <section className="page-heading">
        <div>
          <p className="eyebrow">ADMIN WORKSPACE</p>
          <h1>City operations</h1>
          <p>{currentSection?.label} · Manage your city's infrastructure and driver work.</p>
        </div>
        <span className="active-badge">● Active City</span>
      </section>

      <div className="admin-layout">
        <nav className="admin-menu" aria-label="Admin pages">
          <p className="admin-menu-title">Workspace</p>
          {adminSections.map((section, index) => {
            const count = section.id === "assignments"
              ? areas.length
              : section.id === "runs"
                ? runs.length
                : null;

            return (
              <button
                type="button"
                key={section.id}
                className={activeSection === section.id ? "admin-menu-item is-active" : "admin-menu-item"}
                aria-current={activeSection === section.id ? "page" : undefined}
                onClick={() => setActiveSection(section.id)}
              >
                <span className="admin-menu-number">0{index + 1}</span>
                <span className="admin-menu-copy">
                  <strong>{section.label}</strong>
                  <small>{section.description}</small>
                </span>
                {count !== null && <span className="admin-menu-count">{count}</span>}
              </button>
            );
          })}
        </nav>

        <div className="admin-content">
          {activeSection === "master-data" && (
            <div className="admin-view">
              <div className="admin-view-heading">
                <div>
                  <h2>Master Data</h2>
                  <p>Upload infrastructure files or generate a connected synthetic dataset.</p>
                </div>
                <span className="file-count">{selectedCount}/{fileConfig.length} selected</span>
              </div>

              <section className="city-card">
                <div>
                  <span className="muted">Selected city</span>
                  <h2>Demo Stadt</h2>
                  <p>Germany · CITY_001 · EPSG:4326</p>
                </div>
                <div className="city-icon" aria-hidden="true">⌖</div>
              </section>

              <section className="admin-panel">
                <div className="upload-grid">
                  {fileConfig.map((item, index) => (
                    <div className="upload-card" key={item.key}>
                      <div className="card-top">
                        <span className="file-icon">{item.accept === ".csv" ? "CSV" : "GEO"}</span>
                        <span className="step-number">0{index + 1}</span>
                      </div>
                      <h3>{item.label}</h3>
                      <p>{item.filename}</p>
                      <label className="file-picker">
                        {files[item.key] ? "Change file" : "Choose file"}
                        <input
                          type="file"
                          accept={item.accept}
                          onChange={(event) => handleFileChange(item.key, event.target.files?.[0])}
                        />
                      </label>
                      {files[item.key] && (
                        <div className="selected-file"><span>✓</span><span>{files[item.key]?.name}</span></div>
                      )}
                    </div>
                  ))}
                </div>

                <div className="admin-actions">
                  <button className="primary-button" onClick={handleUpload} disabled={loading || selectedCount < fileConfig.length}>
                    {loading ? "Uploading and validating…" : "Upload master data"}
                  </button>
                  <button className="secondary-button" onClick={handleGenerateSynthetic} disabled={generating}>
                    {generating ? "Generating…" : "Generate synthetic master data"}
                  </button>
                </div>

                {result && (
                  <section className="master-result">
                    <h2>✓ Master data ready</h2>
                    <p>{result.message}</p>
                    <div className="summary-grid">
                      {Object.entries(result.summary).map(([key, value]) => (
                        <div className="summary-item" key={key}><strong>{value}</strong><span>{key}</span></div>
                      ))}
                    </div>
                  </section>
                )}
              </section>
            </div>
          )}

          {activeSection === "assignments" && (
            <div className="admin-view">
              <div className="admin-view-heading">
                <div>
                  <h2>Area Assignments</h2>
                  <p>Assign each area to one of your available drivers.</p>
                </div>
                <span className="file-count">{areas.length} areas</span>
              </div>

              <section className="admin-panel">
                {team.length === 0 ? (
                  <p>No team members are assigned to your admin account yet. Ask the super admin to add drivers.</p>
                ) : driverOptions.length === 0 ? (
                  <p>No drivers are assigned to your admin account yet. Ask the super admin to add drivers.</p>
                ) : areas.length === 0 ? (
                  <p>Upload or generate master data before assigning areas.</p>
                ) : (
                  <>
                    <div className="assignment-form">
                      <label>
                        Area
                        <select value={selectedArea} onChange={(event) => setSelectedArea(event.target.value)}>
                          <option value="">Choose an area</option>
                          {areas.map((area) => (
                            <option key={area.properties.area_id} value={area.properties.area_id}>
                              {area.properties.area_name ?? area.properties.area_id}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label>
                        Driver
                        <select value={selectedDriver} onChange={(event) => setSelectedDriver(event.target.value)}>
                          <option value="">Choose a driver</option>
                          {driverOptions.map((driver) => (
                            <option key={driver.id} value={driver.id}>{driver.username}</option>
                          ))}
                        </select>
                      </label>
                      <button
                        className="secondary-button"
                        onClick={handleAssignment}
                        disabled={!selectedArea || !selectedDriver || driverOptions.length === 0}
                      >
                        Assign area
                      </button>
                    </div>
                    {assignmentMessage && <p className="success-message" role="status">{assignmentMessage}</p>}
                    <div className="assignment-list">
                      {areas.map((area) => {
                        const id = area.properties.area_id;
                        const assigned = assignments.find((item) => item.area_id === id);
                        return (
                          <div className="assignment-row" key={id}>
                            <span>{area.properties.area_name ?? id}</span>
                            <strong>{assigned?.driver_username ?? "Unassigned"}</strong>
                          </div>
                        );
                      })}
                    </div>
                  </>
                )}
                {inspectorOptions.length > 0 && (
                  <p className="team-note">
                    Inspectors assigned to you: {inspectorOptions.map((member) => member.username).join(", ")}.
                    Inspector workflows are not configured yet.
                  </p>
                )}
              </section>
            </div>
          )}

          {activeSection === "runs" && (
            <div className="admin-view">
              <div className="admin-view-heading">
                <div>
                  <h2>Driver Runs</h2>
                  <p>Select a run to review its readings and map.</p>
                </div>
                <span className="file-count">{runs.length} run{runs.length === 1 ? "" : "s"}</span>
              </div>

              <section className="admin-panel">
                {runs.length === 0 ? (
                  <p>No driver runs have been uploaded yet.</p>
                ) : (
                  <div className="run-list">
                    {runs.map((run) => (
                      <button
                        className={selectedRun?.run_id === run.run_id ? "run-row is-selected" : "run-row"}
                        key={run.run_id}
                        onClick={() => handleSelectRun(run.run_id)}
                      >
                        <span><strong>{run.driver_id}</strong><small>{new Date(run.created_at).toLocaleString()}</small></span>
                        <span>{run.summary.valid_measurements} readings</span>
                        <span className="driver-anomaly">{run.summary.methane_anomalies} anomalies</span>
                      </button>
                    ))}
                  </div>
                )}

                {loadingRun && <p>Loading run…</p>}
                {selectedRun && (
                  <>
                    <div className="run-summary">
                      <label>
                        Area to visualize
                        <select value={mapArea} onChange={(event) => handleMapAreaChange(event.target.value)}>
                          {[...new Set(selectedRun.measurements.map((measurement) => measurement.area_id))].map((id) => (
                            <option key={id} value={id}>{id}</option>
                          ))}
                        </select>
                      </label>
                      <div><span>Measurements in area</span><strong>{measurementsInMapArea.length}</strong></div>
                      <div><span>Methane anomalies</span><strong className="driver-anomaly">{anomalyCount}</strong></div>
                    </div>
                    {mapData && (
                      <MeasurementMap
                        areaData={mapData.area}
                        pipelineData={mapData.pipelines}
                        measurements={measurementsInMapArea}
                        selectedArea={mapArea}
                      />
                    )}
                  </>
                )}
              </section>
            </div>
          )}

          {error && <div className="error-message" role="alert">{error}</div>}
        </div>
      </div>
    </div>
  );
}

export default AdminDashboard;
