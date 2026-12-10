import {
  CircleMarker,
  GeoJSON,
  MapContainer,
  Popup,
  TileLayer,
} from "react-leaflet";
import type { FeatureCollection } from "geojson";
import "leaflet/dist/leaflet.css";

export type Measurement = {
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

type Props = {
  areaData: FeatureCollection | null;
  pipelineData: FeatureCollection | null;
  measurements: Measurement[];
  selectedArea: string;
};

function MeasurementMap({
  areaData,
  pipelineData,
  measurements,
  selectedArea,
}: Props) {
  return (
    <div className="map-panel">
      <div className="driver-map-heading">
        <div>
          <h2>Pipeline and measurement map</h2>
          <p>Selected area: {selectedArea || "None"}</p>
        </div>
      </div>

      <MapContainer center={[49.205, 7.005]} zoom={14} className="driver-map">
        <TileLayer
          attribution="&copy; OpenStreetMap contributors"
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {areaData && (
          <GeoJSON
            key={`area-${selectedArea}`}
            data={areaData}
            style={{ color: "#2563eb", weight: 3, fillOpacity: 0.08 }}
          />
        )}
        {pipelineData && (
          <GeoJSON
            key={`pipelines-${selectedArea}`}
            data={pipelineData}
            style={{ color: "#e76f00", weight: 4 }}
          />
        )}
        {measurements.map((measurement) => (
          <CircleMarker
            key={measurement.measurement_id}
            center={[measurement.latitude, measurement.longitude]}
            radius={measurement.is_anomaly ? 7 : 5}
            pathOptions={{
              color: measurement.is_anomaly ? "#dc2626" : "#15803d",
              fillColor: measurement.is_anomaly ? "#ef4444" : "#22c55e",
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
                <strong className={measurement.is_anomaly ? "driver-anomaly" : "driver-normal"}>
                  {measurement.is_anomaly ? "High methane reading" : "Normal reading"}
                </strong>
              </div>
            </Popup>
          </CircleMarker>
        ))}
      </MapContainer>

      <div className="driver-map-legend">
        <span><i className="driver-area-legend" />Area boundary</span>
        <span><i className="driver-pipeline-legend" />Pipeline network</span>
        <span><i className="driver-normal-legend" />Normal reading</span>
        <span><i className="driver-anomaly-legend" />High methane reading</span>
      </div>
    </div>
  );
}

export default MeasurementMap;
