SYNTHETIC DATASET - NOT REAL INFRASTRUCTURE

Files:
- 01_configuration/city_config.json
- 01_configuration/users_roles.json
- 02_master_data/areas.geojson
- 02_master_data/pipelines.geojson
- 02_master_data/materials.csv
- 02_master_data/gas_installations.geojson
- 03_measurements/measurements.csv
- 03_measurements/measurement_route.kmz

Coordinates use EPSG:4326 and [longitude, latitude] order. KMZ contains doc.kml.
IDs connect pipeline.area_id to areas.area_id; pipeline.material_id to materials.material_id;
installation.area_id and measurement.area_id to areas.area_id; measurement.driver_id to users.user_id.

These are proposed example schemas, not verified Berkenbusch vendor import formats.
