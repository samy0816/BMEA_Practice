#!/usr/bin/env python3
'''Generate connected synthetic input files for a Berkenbusch-style workflow.
Python 3.9+, standard library only.
'''
import argparse, csv, json, math, random, zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

CITY_CENTER = (7.005, 49.205)  # longitude, latitude; fictional demo location
AREA_SIZE = 0.010

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

def feature(fid, props, geometry):
    return {"type":"Feature","id":fid,"properties":props,"geometry":geometry}

def polygon(x1,y1,x2,y2):
    return {"type":"Polygon","coordinates":[[[x1,y1],[x2,y1],[x2,y2],[x1,y2],[x1,y1]]]}

def make_areas():
    lon,lat = CITY_CENTER
    defs = [
      ("AREA_001","West",lon-AREA_SIZE,lat-AREA_SIZE/2,lon-AREA_SIZE/3,lat+AREA_SIZE/2),
      ("AREA_002","Central",lon-AREA_SIZE/3,lat-AREA_SIZE/2,lon+AREA_SIZE/3,lat+AREA_SIZE/2),
      ("AREA_003","East",lon+AREA_SIZE/3,lat-AREA_SIZE/2,lon+AREA_SIZE,lat+AREA_SIZE/2)]
    bounds, feats = {}, []
    for aid,name,x1,y1,x2,y2 in defs:
        bounds[aid]=(x1,y1,x2,y2)
        feats.append(feature(aid,{"area_id":aid,"area_name":name,"city_id":"CITY_001"},polygon(x1,y1,x2,y2)))
    return {"type":"FeatureCollection","name":"areas","features":feats},bounds

def make_pipelines(bounds,count,rng):
    feats=[]; area_ids=list(bounds); mats=["MAT_001","MAT_002","MAT_003"]
    for i in range(1,count+1):
        aid=area_ids[(i-1)%len(area_ids)]; x1,y1,x2,y2=bounds[aid]
        start=[rng.uniform(x1+.0004,x2-.0004),rng.uniform(y1+.0004,y2-.0004)]
        end=[rng.uniform(x1+.0004,x2-.0004),rng.uniform(y1+.0004,y2-.0004)]
        mid=[(start[0]+end[0])/2+rng.uniform(-.0002,.0002),(start[1]+end[1])/2+rng.uniform(-.0002,.0002)]
        pid=f"PIPE_{i:03d}"
        props={"pipeline_id":pid,"city_id":"CITY_001","area_id":aid,"material_id":rng.choice(mats),
               "diameter_mm":rng.choice([80,100,150,200]),"pressure_level":rng.choice(["LOW","MEDIUM"]),"status":"ACTIVE"}
        feats.append(feature(pid,props,{"type":"LineString","coordinates":[start,mid,end]}))
    return {"type":"FeatureCollection","name":"pipelines","features":feats}

def make_installations(bounds,count,rng):
    feats=[]; area_ids=list(bounds); kinds=["VALVE","REGULATOR_STATION","METERING_POINT"]
    for i in range(1,count+1):
        aid=area_ids[(i-1)%len(area_ids)]; x1,y1,x2,y2=bounds[aid]; gid=f"GAS_{i:03d}"
        props={"installation_id":gid,"city_id":"CITY_001","area_id":aid,
               "installation_type":rng.choice(kinds),"status":"ACTIVE"}
        geom={"type":"Point","coordinates":[rng.uniform(x1+.0005,x2-.0005),rng.uniform(y1+.0005,y2-.0005)]}
        feats.append(feature(gid,props,geom))
    return {"type":"FeatureCollection","name":"gas_installations","features":feats}

def make_route(bounds,n,rng,area_ids=None):
    route=[]
    selected_areas = area_ids if area_ids is not None else bounds
    for aid in selected_areas:
        if aid not in bounds:
            raise ValueError(f"Unknown area ID: {aid}")
        x1,y1,x2,y2=bounds[aid]
        for j in range(n):
            t=j/max(n-1,1); lon=x1+t*(x2-x1); lat=(y1+y2)/2+.0012*math.sin(t*math.pi*2)
            route.append((lon+rng.uniform(-.00008,.00008),lat+rng.uniform(-.00008,.00008),aid))
    return route

def write_measurements(path,route,count,rng,driver_id="USR_002"):
    path.parent.mkdir(parents=True,exist_ok=True); start=datetime(2026,6,1,8,0,0,tzinfo=timezone.utc)
    anomalies={int(count*.28),int(count*.63),int(count*.82)}
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f)
        w.writerow(["measurement_id","timestamp","latitude","longitude","methane_ppm","ethane_ppm",
                    "wind_speed","wind_direction","driver_id","area_id"])
        for i in range(count):
            idx=round(i*(len(route)-1)/max(count-1,1)); lon,lat,aid=route[idx]
            lon+=rng.uniform(-.000025,.000025); lat+=rng.uniform(-.000025,.000025)
            methane,ethane=rng.uniform(.2,2.5),rng.uniform(0,.25)
            if i in anomalies: methane,ethane=rng.uniform(7,15),rng.uniform(.8,2.2)
            ts=(start+timedelta(seconds=i)).isoformat().replace("+00:00","Z")
            w.writerow([f"M_{i+1:05d}",ts,f"{lat:.6f}",f"{lon:.6f}",f"{methane:.2f}",f"{ethane:.2f}",
                        f"{rng.uniform(.5,6):.2f}",rng.randint(0,359),driver_id,aid])

def write_kmz(path,route):
    coords=" ".join(f"{lon:.6f},{lat:.6f},0" for lon,lat,_ in route)
    kml=f'''<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
<name>Synthetic driver measurement route</name><Placemark><name>Route - Driver One</name>
<description>Synthetic route for CITY_001</description>
<LineString><tessellate>1</tessellate><coordinates>{escape(coords)}</coordinates></LineString>
</Placemark></Document></kml>'''
    path.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(path,"w",zipfile.ZIP_DEFLATED) as zf: zf.writestr("doc.kml",kml)

def generate(output,pipelines=30,installations=10,measurements=2000,points_per_area=80,seed=42,
             area_ids=None,driver_id="USR_002"):
    rng=random.Random(seed); root=Path(output)
    config,master,measured=root/"01_configuration",root/"02_master_data",root/"03_measurements"
    for folder in (config,master,measured): folder.mkdir(parents=True,exist_ok=True)
    write_json(config/"city_config.json",{"city_id":"CITY_001","city_name":"Demo Stadt","country":"Germany",
      "coordinate_system":"EPSG:4326","status":"active","inspection_cycle_days":365,
      "note":"Synthetic demonstration data; not real infrastructure."})
    write_json(config/"users_roles.json",[
      {"user_id":"USR_001","name":"Alex Admin","role":"ADMIN"},
      {"user_id":"USR_002","name":"Robin Driver","role":"DRIVER"},
      {"user_id":"USR_003","name":"Taylor Inspector","role":"GAS_INSPECTOR"}])
    areas,bounds=make_areas()
    write_json(master/"areas.geojson",areas)
    write_json(master/"pipelines.geojson",make_pipelines(bounds,pipelines,rng))
    write_json(master/"gas_installations.geojson",make_installations(bounds,installations,rng))
    with (master/"materials.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=["material_id","material_name","category"]); w.writeheader()
        w.writerows([{"material_id":"MAT_001","material_name":"PE","category":"PLASTIC"},
                     {"material_id":"MAT_002","material_name":"Steel","category":"METAL"},
                     {"material_id":"MAT_003","material_name":"Cast Iron","category":"METAL"}])
    route=make_route(bounds,points_per_area,rng,area_ids)
    write_measurements(measured/"measurements.csv",route,measurements,rng,driver_id)
    write_kmz(measured/"measurement_route.kmz",route)
    readme = (
      "SYNTHETIC DATASET - NOT REAL INFRASTRUCTURE\n\n"
      "Files:\n- 01_configuration/city_config.json\n- 01_configuration/users_roles.json\n"
      "- 02_master_data/areas.geojson\n- 02_master_data/pipelines.geojson\n"
      "- 02_master_data/materials.csv\n- 02_master_data/gas_installations.geojson\n"
      "- 03_measurements/measurements.csv\n- 03_measurements/measurement_route.kmz\n\n"
      "Coordinates use EPSG:4326 and [longitude, latitude] order. KMZ contains doc.kml.\n"
      "IDs connect pipeline.area_id to areas.area_id; pipeline.material_id to materials.material_id;\n"
      "installation.area_id and measurement.area_id to areas.area_id; measurement.driver_id to users.user_id.\n\n"
      "These are proposed example schemas, not verified Berkenbusch vendor import formats.\n")
    (root/"README.txt").write_text(readme,encoding="utf-8")
    print(f"Dataset created: {root.resolve()}")
    print(f"Pipelines: {pipelines} | Installations: {installations} | Measurements: {measurements} | Route points: {len(route)}")

if __name__=="__main__":
    p=argparse.ArgumentParser(description="Generate Berkenbusch-style synthetic input files.")
    p.add_argument("--output",default="berkenbusch_synthetic_data")
    p.add_argument("--pipelines",type=int,default=30)
    p.add_argument("--installations",type=int,default=10)
    p.add_argument("--measurements",type=int,default=2000)
    p.add_argument("--points-per-area",type=int,default=80)
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--area-id",action="append",dest="area_ids")
    p.add_argument("--driver-id",default="USR_002")
    a=p.parse_args()
    generate(a.output,a.pipelines,a.installations,a.measurements,a.points_per_area,a.seed,
             a.area_ids,a.driver_id)
