// Installed only in the test tab, before the first viewer module. Keep a real timer for readback.
function installProbe(config) {
  const wall = performance.now.bind(performance);
  let seed = config.seed;
  Math.random = function seeded() {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  performance.now = () => config.ticks * 10;
  Date.now = () => 1700000000000 + performance.now();
  localStorage.clear();
  localStorage.setItem('rov.quality', config.quality);
  addEventListener('webglcontextlost', event => console.error('WebGL context lost', event.statusMessage), true);
  addEventListener('webglcontextcreationerror', event => console.error('WebGL creation', event.statusMessage), true);
  if (globalThis.GPUAdapter) {
    const request = GPUAdapter.prototype.requestDevice;
    GPUAdapter.prototype.requestDevice = async function monitoredDevice(...args) {
      const device = await request.apply(this, args);
      device.addEventListener('uncapturederror', event => console.error('WebGPU', event.error.message));
      device.lost.then(info => {
        if (info.reason !== 'destroyed') console.error('WebGPU device lost', info.message);
      });
      return device;
    };
  }

  function checkGL(gl) {
    if (gl.isContextLost()) throw Error('WebGL context lost');
    for (let code = gl.getError(); code !== gl.NO_ERROR; code = gl.getError()) {
      console.error('WebGL error 0x' + code.toString(16));
    }
  }

  async function prepare({site, view}) {
    // A separate stream for the queued scene build keeps async activity from shifting
    // the sequence or reissuing three.js UUIDs from page startup.
    seed = config.seed ^ 0x9e3779b9;
    const v = window.__viewer;
    const {scene, camera, THREE} = v;
    if (v.W.scenario.key !== site || v.W.scenario.seed !== config.seed ||
        Math.abs(v.S.t - config.ticks / 100) > 1e-8 || v.performance().mode !== config.quality) {
      throw Error('Unexpected checkpoint ' + JSON.stringify([v.W.scenario, v.S.t, v.performance()]));
    }
    // Run the viewer's queued habitat build and lighting update on the replay frame.
    window.__skipRender = true;
    v.rep.playing = false;
    // Same fixed-pose technique as browser_daylight_shots, so LOD and lighting use this camera too.
    const ned = ([n, e, d]) => new THREE.Vector3(-e, -d, n);
    camera.position.copy(ned(view[0]));
    camera.lookAt(ned(view[1]));
    function lock(object, keys) {
      for (const key of keys) {
        const value = object[key];
        Object.defineProperty(object, key, {get: () => value, set: () => {}});
      }
    }
    lock(camera.position, ['x', 'y', 'z']);
    lock(camera.quaternion, ['_x', '_y', '_z', '_w']);
    window.__advance(0);
    const kit = await import('/fish_kit.js');
    const schools = v.W.habitat?.fish_schools || [];
    await Promise.all(schools.map(school => {
      const species = kit.KIT_SPECIES[school.species] ? school.species : kit.schoolKitSpecies(v.W, school.id);
      return kit.loadKitSpecies(species);
    }));
    if (document.querySelector('#replayFailure')) throw Error('Replay failed');
    camera.updateMatrixWorld();
    scene.updateMatrixWorld(true);
    scene.traverse(object => {
      if (object.name === 'SceneModelLOD') object.update(camera);
    });
  }

  // Apply water lighting after asynchronous models have actually joined the scene.
  function finish() {
    const v = window.__viewer;
    const {renderer, camera, scene} = v;
    window.__advance(0);
    if (document.querySelector('#replayFailure')) throw Error('Replay failed');
    renderer.setPixelRatio(1);
    renderer.setSize(config.width, config.height, false);
    camera.aspect = config.width / config.height;
    camera.fov = config.fov;
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    for (const aid of v.aids) if (aid) aid.visible = false;
    scene.traverse(object => {
      if (object.isGridHelper || object.material?.wireframe) object.visible = false;
    });
    renderer.info.autoReset = false;
    checkGL(renderer.getContext());
  }

  function ready() {
    const models = window.__viewer.W.obstacles.filter(o => o.type === 'model');
    let loaded = models.every(model => window.__rovGlbLoads.some(entry =>
      entry.url.replace(/_lod[0-9]+\.glb$/, '.glb') === model.model));
    window.__viewer.scene.traverse(object => {
      if (object.name === 'SceneModelLOD' && !object.levels.length) loaded = false;
    });
    return loaded;
  }

  function sample({frames, capture}) {
    const {renderer, scene, camera} = window.__viewer;
    const gl = renderer.getContext();
    if (gl.drawingBufferWidth !== config.width || gl.drawingBufferHeight !== config.height) {
      throw Error('Drawing buffer changed size');
    }
    const exposure = renderer.userData?.underwaterPipeline?.exposurePass;
    if (exposure) exposure.reset = true;
    const pixel = new Uint8Array(4);
    const samples = [];
    for (let i = 0; i < frames; i++) {
      renderer.info.reset();
      const start = wall();
      renderer.render(scene, camera);
      gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
      const ms = wall() - start;
      const {calls, triangles} = renderer.info.render;
      if (!calls || !triangles || !(ms > 0)) throw Error('Empty frame or invalid timer');
      samples.push({ms: Number(ms.toFixed(3)), calls, triangles});
      checkGL(gl);
    }
    const png = capture ? renderer.domElement.toDataURL('image/png') : null;
    return {samples, png};
  }
  window.probe = {prepare, ready, finish, sample};
}
