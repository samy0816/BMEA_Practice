import { useState } from "react";
import { API_URL } from "../api";
import "./AdminDashboard.css";

const fileConfig = [
  {
    key: "areas_file",
    label: "Geographical Areas",
    filename: "areas.geojson",
    accept: ".geojson",
  },
  {
    key: "pipelines_file",
    label: "Pipeline Network",
    filename: "pipelines.geojson",
    accept: ".geojson",
  },
  {
    key: "materials_file",
    label: "Materials",
    filename: "materials.csv",
    accept: ".csv",
  },
  {
    key: "installations_file",
    label: "Gas Installations",
    filename: "gas_installations.geojson",
    accept: ".geojson",
  },
] as const;

type FileKey = (typeof fileConfig)[number]["key"];

type UploadResult = {
  status: string;
  message: string;
  summary: Record<string, number>;
};

function AdminDashboard() {
  const [files, setFiles] = useState<Partial<Record<FileKey, File>>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<UploadResult | null>(null);

  const selectedCount = Object.values(files).filter(Boolean).length;

  function handleFileChange(key: FileKey, file?: File) {
    setFiles((previous) => ({
      ...previous,
      [key]: file,
    }));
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

      const response = await fetch(
        `${API_URL}/api/admin/master-data/upload`,
        {
          method: "POST",
          body: formData,
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Upload failed");
      }

      setResult(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Something went wrong"
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <section className="page-heading">
        <div>
          <p className="eyebrow">CITY CONFIGURATION</p>
          <h1>Master Data Management</h1>
          <p>Upload and manage your city's infrastructure data.</p>
        </div>
        <span className="active-badge">● Active City</span>
      </section>

      <section className="city-card">
        <div>
          <span className="muted">Selected city</span>
          <h2>Demo Stadt</h2>
          <p>Germany · CITY_001 · EPSG:4326</p>
        </div>
        <div className="city-icon">⌖</div>
      </section>

      <section className="admin-panel">
        <div className="section-heading">
          <div>
            <h2>Upload Master Data</h2>
            <p>Upload all four required files to initialize the network.</p>
          </div>
          <span className="file-count">
            {selectedCount}/{fileConfig.length} selected
          </span>
        </div>

        <div className="upload-grid">
          {fileConfig.map((item, index) => (
            <div className="upload-card" key={item.key}>
              <div className="card-top">
                <span className="file-icon">
                  {item.accept === ".csv" ? "CSV" : "GEO"}
                </span>
                <span className="step-number">0{index + 1}</span>
              </div>

              <h3>{item.label}</h3>
              <p>{item.filename}</p>

              <label className="file-picker">
                {files[item.key] ? "Change file" : "Choose file"}
                <input
                  type="file"
                  accept={item.accept}
                  onChange={(e) =>
                    handleFileChange(item.key, e.target.files?.[0])
                  }
                />
              </label>

              {files[item.key] && (
                <div className="selected-file">
                  <span>✓</span>
                  <span>{files[item.key]?.name}</span>
                </div>
              )}
            </div>
          ))}
        </div>

        {error && <div className="error-message">{error}</div>}

        <button
          className="primary-button"
          onClick={handleUpload}
          disabled={loading || selectedCount < fileConfig.length}
        >
          {loading ? "Uploading and validating..." : "Upload Master Data →"}
        </button>

        {result && (
          <section className="master-result">
            <h2>✓ Master Data Uploaded Successfully</h2>
            <p>{result.message}</p>

            <div className="summary-grid">
              {Object.entries(result.summary).map(([key, value]) => (
                <div className="summary-item" key={key}>
                  <strong>{value}</strong>
                  <span>{key}</span>
                </div>
              ))}
            </div>
          </section>
        )}
      </section>
    </>
  );
}

export default AdminDashboard;
