# Y7 crew review

The twelve `*-full.jpg` / `*-work.jpg` files are 1600×900 medium shots on the production workboat.
The review page uses `placeWorkBoat`, the production daylight/sea shaders, `Humanoid`, `spawnCrew`,
and the same named actions as the game. It uses the medium tier (one daylight colour pass, no shadow-map
pass), fixed daylight at 12 seconds, and the same camera for both versions. There are no face close-ups.
The boat and camera turn together so the existing sun illuminates the face instead of concealing it in shade.

`before/` renders the six original PR #166 GLBs (commit `bd145b1f`) in that identical scene and pose.
These are reconstructed same-angle baseline captures, not the old pedestal screenshots.
Each `*-comparison.jpg` places the baseline on the left and the revision on the right.
[Contact sheet](contact-sheet.jpg) collects all twelve comparisons.

| Person | Standby | Working | Comparison |
|---|---|---|---|
| 林岑 | [deck](lin_cen-full.jpg) | [radio](lin_cen-work.jpg) | [before / after](lin_cen-work-comparison.jpg) |
| 周楷 | [deck](zhou_kai-full.jpg) | [tether](zhou_kai-work.jpg) | [before / after](zhou_kai-work-comparison.jpg) |
| 方晴 | [deck](fang_qing-full.jpg) | [vehicle frame](fang_qing-work.jpg) | [before / after](fang_qing-work-comparison.jpg) |
| 馬力 | [deck](ma_li-full.jpg) | [console](ma_li-work.jpg) | [before / after](ma_li-work-comparison.jpg) |
| 葉理 | [deck](yeh_li-full.jpg) | [direction](yeh_li-work.jpg) | [before / after](yeh_li-work-comparison.jpg) |
| 翁慈 | [deck](weng_ci-full.jpg) | [radio](weng_ci-work.jpg) | [before / after](weng_ci-work-comparison.jpg) |

The working fixture includes the production observation ROV on a service cradle, an unmarked handheld
radio and the tether. Ma Li sits at the actual production pilot console and stool. The other characters’
screen-action checks use a fixed console and stool with the same contact heights; the furniture does not
move to fit the hands. The radio helper is also used by the production cast.
The six named actions have explicit hand/elbow targets and controlled finger flexion. The idle animation's
base transforms are preserved before procedural IK, including when the mixer holds an unchanged frame.

## Reproduce

```sh
ROV_CHROMIUM=/usr/bin/chromium \
ROV_BROWSER_EXTRA_ARGS='--no-sandbox --disable-dev-shm-usage' \
python simulator/tools/run_browser_checks.py browser_crew_portraits
```

For a same-camera baseline, extract the original six GLBs into an external directory and run the portrait
script against a running local server with `--before-dir <directory>`. Normal runs preserve that baseline.

The check evaluates all six characters in all six actions at nine phases over a complete tether cycle:
324 posed frames. It also samples the actual `DeployIntro` at eight times, including the deep crouch,
vehicle lift and hand-over-hand tether release, for all four crew (32 more frames). It checks finite skinned vertices, 25,000 LOD0 triangles, texture edges ≤1024 pixels,
zero arm/shoulder influences on the vest, bounded vest edge stretch, grounded soles, lowered standby
hands, repeatable held animation (including the raw clip without IK), actual deck-mesh contact under the soles,
finger clearance over the fixed console keyboard, and a seated support gap of at most 1 cm without
intersecting the fixed stool. The screen pose holds its animation base to prevent standing hip sway
from carrying the seated figure through the chair. These numerical checks
complement the front/side/back visual review; they are not a general cloth collision solver.

[validation.json](validation.json) contains the measured frames.
[Live application launch](live-app-launch.jpg) is also captured through the actual game application;
[launch 0.85 s](launch-0.85.jpg), [2.2 s](launch-2.2.jpg), and [4.2 s](launch-4.2.jpg) show the production
launch controller in the review fixture. [Four-crew deck](four-crew-deck.jpg) shows
four full-resolution skinned characters simultaneously, with the production boat and daylight. Its WebGL
probe includes the entire scene and compares draws, triangles and allocated texture memory with the existing
`dive:open_water:medium:third` budget; it does not count only the character meshes or substitute flat figures.
The runtime uses shared 512² cloth normal and finish maps. During a dive the boat crew are the skinned lower-detail meshes; the detailed characters load only at medium quality or above when the camera stands on the deck within 10 m (`crew/distance.js`). The deployment intro uses the detailed characters.

The story bible specifies roles, age ranges and personalities, not measured body dimensions or garment
colours. The clothing palette and appearance are art-direction assumptions. No logos or product marks
appear on the crew or their equipment. Asset provenance and rebuild instructions are in
[`models/CREDITS.md`](../../../simulator/viewer/models/CREDITS.md).

The exact local commands, results, performance evidence and candid documentary-realism assessment
are recorded in [verification.md](verification.md).
