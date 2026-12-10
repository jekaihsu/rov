// Ship-side plating as an ROV sees it from one to four metres, for the `hull` structure material (HULL_PLATE).
// The hull mesh carries metre UVs (x along the ship, y down the side, or across the flat bottom). From them the
// shader builds a small height field, used only for lighting:
//   strake seams every 1.8 m and staggered butts every 6 m as raised weld beads (about 3 mm)
//   plate dishing between frames 0.8 m apart (the plating sinks a few millimetres between its stiffeners)
//   barnacle cones (pale wall plates, dark opening, contact shadow), dense near the waterline and along welds
// and a colour layer on top of the antifouling paint:
//   peeled patches down to grey primer with rust spots, rust bleeding down the side below welds
//   brown slime film everywhere wet, green weed in the light zone just under the waterline
// Spacings and growth bands are presentation assumptions (docs/design/hull-pen-r6/README.md). Nothing here
// changes the collider or the server geometry.

// Declared in the fragment prelude when HULL_PLATE is defined; uses foulNoise / foulHash and vFoulPos.
export const HULL_SURFACE_GLSL = `
  float hullBead(float d, float w, out float slope) {
    float t = d / w;
    if (abs(t) >= 1.0) {
      slope = 0.0;
      return 0.0;
    }
    slope = -2.0 * t / w;
    return 1.0 - t * t;
  }
  vec3 hullSurface(vec2 m, float shade, float scanRust, vec3 scanColour, out vec2 slope) {
    const float PI = 3.14159265;
    float depth = max(0.0, -vFoulPos.y);
    slope = vec2(0.0);
    // weld beads: strake seams and staggered butts
    float strake = floor(m.y / 1.8);
    float fy = m.y / 1.8 - strake;
    float bx = m.x + mod(strake, 3.0) * 2.0;
    float dy = (fract(m.y / 1.8 + 0.5) - 0.5) * 1.8;
    float dx = (fract(bx / 6.0 + 0.5) - 0.5) * 6.0;
    float sy;
    float sx;
    float seamY = hullBead(dy, 0.014, sy);
    float seamX = hullBead(dx, 0.014, sx);
    if (seamY > seamX) slope.y += 0.003 * sy;
    else slope.x += 0.003 * sx;
    float weld = max(seamY, seamX);
    float nearWeld = 1.0 - smoothstep(0.0, 0.09, min(abs(dx), abs(dy)));
    // plate dishing between frames
    float ff = fract(m.x / 0.8);
    float dish = 0.014;
    slope.x -= dish * PI / 0.8 * cos(PI * ff) * sin(PI * fy);
    slope.y -= dish * PI / 1.8 * sin(PI * ff) * cos(PI * fy);
    // paint, peel and rust
    // The scanned paint luminance steps where its rust mask starts; only a trace of it is kept.
    // Each plate weathers on its own (repaint patches, polishing by fenders): a tone step per strake and butt is
    // the plate pattern that still reads through three to four metres of water once the camera has metered.
    float plateTone = 0.7 + 0.6 * foulHash(strake * 3.1 + floor(bx / 6.0) * 17.3);
    vec3 colour = vec3(0.27, 0.075, 0.046) * mix(1.0, shade, 0.2) * plateTone;
    colour *= 1.0 - 0.18 * weld;
    // the toes of each bead hold a dark line of trapped silt and shadow on both sides
    float toeY = 1.0 - smoothstep(0.0, 0.01, abs(abs(dy) - 0.018));
    float toeX = 1.0 - smoothstep(0.0, 0.01, abs(abs(dx) - 0.018));
    float toe = toeY + toeX;
    colour *= 1.0 - 0.45 * clamp(toe, 0.0, 1.0);
    float peelNoise = foulNoise(vec3(m * 0.85, 13.0)) * 0.55 + foulNoise(vec3(m * 3.3, 17.0)) * 0.3
      + foulNoise(vec3(m * 12.0, 19.0)) * 0.15;
    float peel = smoothstep(0.7, 0.71, peelNoise + 0.05 * nearWeld);
    float rim = smoothstep(0.67, 0.7, peelNoise + 0.05 * nearWeld) * (1.0 - peel);
    vec3 primer = vec3(0.19, 0.195, 0.185) * (0.85 + 0.3 * foulNoise(vec3(m * 9.0, 3.0)));
    colour = mix(colour, primer, peel);
    colour *= 1.0 - 0.35 * rim;
    vec3 rustColour = mix(scanColour, vec3(0.44, 0.2, 0.08), 0.55);
    float spots = smoothstep(0.62, 0.74, foulNoise(vec3(m * 5.0, 21.0)));
    // The scanned rust mask is too coarse at one metre; only the procedural spots and streaks are used.
    float rust = spots * clamp(peel + nearWeld * 0.8, 0.0, 1.0);
    colour = mix(colour, rustColour, rust);
    float streak = smoothstep(0.6, 0.86, foulNoise(vec3(m.x * 13.0, m.y * 0.4, 23.0)));
    streak *= smoothstep(0.5, 0.72, foulNoise(vec3(m.x * 0.9, m.y * 0.3, 29.0)));
    colour = mix(colour, rustColour * 0.8, streak * 0.75);
    // slime film and weed from the waterline down
    float wet = smoothstep(-0.1, 0.4, depth);
    // Slime and silt film: broad pale-brown patches that still read at three to four metres.
    float filmNoise = foulNoise(vec3(m * 0.35, 9.0)) * 0.55 + foulNoise(vec3(m * 1.4, 11.0)) * 0.3
      + foulNoise(vec3(m * 5.0, 12.0)) * 0.15;
    float film = smoothstep(0.35, 0.8, filmNoise) * 0.6 * wet;
    colour = mix(colour, vec3(0.22, 0.2, 0.13) * (0.8 + 0.4 * foulNoise(vec3(m * 9.0, 14.0))), film);
    float light = 1.0 - smoothstep(0.4, 3.2, depth);
    float weedPatch = foulNoise(vec3(m * 2.1, 5.0)) * 0.7 + foulNoise(vec3(m * 7.0, 6.0)) * 0.3
      + 0.35 * light + 0.15 * nearWeld;
    float weed = smoothstep(0.62, 1.0, weedPatch) * wet * (0.2 + 0.55 * light);
    float strands = 0.65 + 0.35 * sin(m.x * 70.0 + foulNoise(vec3(m * 6.0, 1.0)) * 9.0);
    colour = mix(colour, vec3(0.1, 0.15, 0.05) * strands, weed);
    // barnacles: at most one cone per 3 cm cell, in colonies and along welds, larger where they crowd
    vec2 cell = floor(m / 0.03);
    vec2 local = m - cell * 0.03;
    float pick = foulHash(cell.x * 7.13 + cell.y * 131.7);
    float colony = smoothstep(0.5, 0.75, foulNoise(vec3(m * 1.6, 2.0)) * 0.7 + foulNoise(vec3(m * 5.0, 4.0)) * 0.3);
    float density = min(0.9, (mix(1.2, 0.05, smoothstep(0.6, 7.5, depth)) + 0.4 * nearWeld) * colony) * wet;
    // Below about two pixels a barnacle is drawn as its colony's average tone (pale plates, dark openings and
    // shadows mixed), so a distant colony reads as a grey crust instead of sparkling dots.
    float footprint = length(fwidth(m));
    float resolve = 1.0 - smoothstep(0.002, 0.006, footprint);
    colour = mix(colour, vec3(0.36, 0.35, 0.3), density * 0.75 * (1.0 - resolve));
    if (pick < density && resolve > 0.0) {
      float radius = (0.003 + 0.006 * foulHash(pick * 91.0)) * (0.8 + 0.4 * colony);
      float reach = radius * 1.45;
      vec2 centre = vec2(reach) + max(0.0, 0.03 - 2.0 * reach) * vec2(foulHash(pick * 37.0), foulHash(pick * 53.0));
      vec2 offset = local - centre;
      float angle = atan(offset.y, offset.x);
      float phase = pick * 40.0;
      // six wall plates make an uneven crown rather than a circle
      float crown = 1.0 + 0.06 * cos(6.0 * angle + phase) + 0.08 * cos(2.0 * angle + phase * 1.7);
      float r = length(offset) / (radius * crown);
      vec2 radial = offset / max(length(offset), 1e-5);
      // m.y grows down the side: the upper flank (radial.y < 0) faces the daylight
      float up = clamp(-radial.y, -1.0, 1.0);
      if (r < 1.0) {
        float flank = smoothstep(0.3, 0.45, r);
        float crater = 1.0 - smoothstep(0.24, 0.36, r);
        slope -= radial * (0.35 * flank - 0.25 * crater);
        float grooves = 0.75 + 0.25 * smoothstep(0.1, 0.9, abs(cos(3.0 * angle + phase)));
        vec3 plates = mix(vec3(0.3, 0.29, 0.25), vec3(0.42, 0.4, 0.35), foulHash(pick * 13.0)) * grooves;
        plates = mix(plates, plates * vec3(0.65, 0.66, 0.52), 0.6 * film);
        plates *= mix(0.55, 1.15, 0.5 + 0.5 * up * flank) * (1.0 - 0.25 * smoothstep(0.75, 1.0, r));
        // the opening: a dark rhombic slit (the closed operculum) inside a shaded crater wall
        vec2 slit = mat2(cos(phase), sin(phase), -sin(phase), cos(phase)) * offset / radius;
        float opening = 1.0 - smoothstep(0.85, 1.0, abs(slit.x) / 0.26 + abs(slit.y) / 0.12);
        vec3 shell = mix(plates, plates * 0.45, crater);
        shell = mix(shell, vec3(0.025, 0.025, 0.022), opening);
        colour = mix(colour, shell, (1.0 - smoothstep(0.9, 1.0, r)) * resolve);
      } else {
        // contact shadow on the plate, thrown down the side under the cone
        float shadow = length(offset - vec2(0.0, 0.3 * radius)) / (radius * crown);
        colour *= 1.0 - 0.5 * (1.0 - smoothstep(0.95, 1.35, shadow)) * resolve;
      }
    }
    return colour;
  }
`;

// Replaces `#include <normal_fragment_maps>`: perturbs the view-space normal by the height-field slope.
// The slope is exaggerated so a few millimetres of relief read at working range under diffuse daylight.
export const HULL_BUMP_GLSL = `#include <normal_fragment_maps>
  #ifdef HULL_PLATE
  {
    vec2 metresX = dFdx(hullMetres);
    vec2 metresY = dFdy(hullMetres);
    float heightX = dot(hullSlope, metresX) * 2.5;
    float heightY = dot(hullSlope, metresY) * 2.5;
    vec3 q0 = dFdx(-vViewPosition);
    vec3 q1 = dFdy(-vViewPosition);
    vec3 r1 = cross(q1, normal);
    vec3 r2 = cross(normal, q0);
    float determinant = dot(q0, r1);
    vec3 gradient = sign(determinant) * (heightX * r1 + heightY * r2);
    normal = normalize(abs(determinant) * normal - gradient);
  }
  #endif`;
