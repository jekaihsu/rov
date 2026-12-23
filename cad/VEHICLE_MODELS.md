# ROV model provenance and rebuilding

The X1 is the project's own concept shape, drawn from its own CAD assembly (see below). The first generic Falcon approximation has been superseded by `build_falcon_reference.py`, reconstructed against official Saab photographs of the Falcon with a five-function manipulator skid. Its distinguishing geometry includes white polypropylene side plates with three upper slots, sculpted twin yellow shoulders with vent bores, red deck castings and bumpers, black thruster shrouds with red propellers, a high central camera, two lower LED lamps, an equipment skid and a scanning-sonar cage. This is still a photograph-based reconstruction; factory dimensional CAD has not been supplied. BlueROV2 Heavy currently remains an estimated study model pending replacement with verified manufacturer geometry.

The Falcon arm is now an articulated GLB hierarchy containing pantograph plates, hydraulic cylinders, hoses and hooked jaws. The viewer animates the authored joints rather than drawing a generic arm. Joint distances and mount coordinates are checked against the server mechanics. Link motion, loads and internal equipment dimensions remain simulation estimates.

Authoritative topology references:

- [Blue Robotics Heavy configuration](https://bluerobotics.com/introducing-bluerov2-heavy/): four horizontal vectored and four vertical thrusters, six controlled degrees of freedom.
- [BlueROV2 technical specifications](https://bluerobotics.com/store/rov/bluerov2/): base platform dimensions and component construction. The 13.5 kg Heavy weight here is a configured estimate, not the base vehicle specification.
- [Saab Seaeye Falcon specifications](https://www.saabseaeye.com/solutions/underwater-vehicles/falcon): five thrusters, approximately 1.0 × 0.6 × 0.5 m, 60 kg, depth/heading automation. Four horizontal thrusters and one vertical provide surge, sway, heave and yaw control; this simulator does not add active roll or pitch authority.
- Official photograph reference set: [port quarter](https://www.saabseaeye.com/uploads/falcon2.jpg), [starboard quarter](https://www.saabseaeye.com/uploads/falcon1_%281%29.jpg), [front](https://www.saabseaeye.com/uploads/falcon-front-on.jpg), [skid and manipulator](https://www.saabseaeye.com/uploads/seaeye-falcon-with-skid-and-manip_%281%29.jpg). Photographs are reference-only and are not embedded in the distributed models.

Mass/size for Falcon and propulsion topology are grounded in those references. Individual thruster placement/force, inertia, added mass, drag, flotation offset, collision proxies, camera/light/arm anchors and controller response are estimates for simulation. Matching motor counts does not imply validated real-vehicle handling. X1 coefficients remain compatible with the existing project tests.

Run from repository root:

```powershell
& 'C:/Users/asus/AppData/Local/Programs/Blender/blender-4.5.9-windows-x64/blender.exe' --background --factory-startup --python cad/build_vehicle_fleet.py -- (Get-Location).Path
```

Outputs: `cad/bluerov2_heavy.blend`, `cad/falcon.blend`, and matching `simulator/viewer/models/*.glb`. The reproducible source is `build_vehicle_fleet.py`, with physical definitions in `simulator/qysim/vehicles.py`. No manufacturer logos or downloaded proprietary CAD are included. Coordinates originate at the defined centre of gravity; GLB +Z is forward and +Y is up. `thruster_index` extras provide stable rotor-to-motor mapping. The visual dimensions are approximations and should be refined against approved orthographic references before claiming replica fidelity.

## Generic asset set (Steam edition)

`?assets=generic` swaps the X1 visual for an original, unbranded observation-class ROV that uses the same
`x1` physics definition. Its three LODs are made from the project's own CAD by
`cad/pack_detailed_models.py rov` (hidden bodies removed, simplified, PBR maps baked). The earlier Blender
version (`cad/build_observation_rov.py`, `cad/pack_observation_rov.py`) is no longer shipped. Design notes, the asset report and
side-by-side renders against the X1 are in `docs/design/vehicle/README.md`.

## X1 training model

`rov.glb`, `rov_lod1.glb` and `rov_lod2.glb` are made from the project's own CAD assembly of the X1 by
`cad/pack_detailed_models.py x1` (`cad/detailed_x1.py`). Bodies that cannot be seen are left out, screws and cables
are drawn again from their axes, the rest is simplified. There are no textures: each part has one colour, and the
shade is baked into the vertices. Still parts are joined by material (draw calls ≤ 40), while the six `role: rotor`
propeller empties stay independent. The three files feed a `THREE.LOD` in `vehicle_models.js`; peer vehicles start
at LOD1.

```bash
python cad/pack_detailed_models.py x1 --sources <folder with x1.npz>
```

Report: `docs/design/vehicle/x1-lod-report.json`. LOD0 exceeds 2 MB: its six thrusters carry their guards, propellers
and screw heads as geometry.

The shape is a concept of our own. Outer dimensions, covers and fittings are not measured on the real vehicle, and the
thrusters, lamps and camera follow the `x1` definition in `simulator/qysim/vehicles.py`. The earlier reconstruction and
its packer (`cad/pack_x1_rov.py`, `simulator/tools/render_x1_lod_compare.py`) are kept for reference and no longer
produce a shipped file.
