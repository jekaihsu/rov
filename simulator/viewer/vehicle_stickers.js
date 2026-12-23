import * as THREE from 'three';
import {DecalGeometry} from 'three/addons/geometries/DecalGeometry.js';
// yx_logo and yx_stripe are YX equipment-department cosmetics (career/equipment.json); the hangar lists them once
// bought. The in-game company YX is the owner-approved fictional employer, not a vendor brand.
export const STICKERS={none:'不貼',hazard:'警示斜紋',dive:'潛水旗',number:'巡檢編號 07',yx_logo:'YX 標誌',yx_stripe:'YX 橘白條紋'};
// Cosine of the slope (0.8 degrees) below which a top counts as level.
const LEVEL=.9999;
function drawYxLogo(c){
  c.fillStyle='#f4f5ed';c.fillRect(0,0,512,192);
  c.fillStyle='#e8762b';c.fillRect(0,0,140,192);
  c.fillStyle='#172b32';c.font='bold 120px sans-serif';c.textAlign='center';c.fillText('YX',330,140);
}
function drawYxStripe(c){
  c.fillStyle='#f4f5ed';c.fillRect(0,0,512,192);
  c.fillStyle='#e8762b';
  for(const x of [-40,150,340]){c.beginPath();c.moveTo(x,192);c.lineTo(x+90,0);c.lineTo(x+170,0);c.lineTo(x+80,192);c.closePath();c.fill();}
}
function textureFor(preset){
  const canvas=document.createElement('canvas');canvas.width=512;canvas.height=192;
  const c=canvas.getContext('2d');
  if(preset==='hazard'){
    c.fillStyle='#f2cb47';c.fillRect(0,0,512,192);c.fillStyle='#101c22';
    for(let x=-192;x<650;x+=128){c.beginPath();c.moveTo(x,0);c.lineTo(x+65,0);c.lineTo(x-127,192);c.lineTo(x-192,192);c.closePath();c.fill();}
  }else if(preset==='yx_logo'){
    drawYxLogo(c);
  }else if(preset==='yx_stripe'){
    drawYxStripe(c);
  }else if(preset==='dive'){
    c.fillStyle='#d83132';c.fillRect(0,0,512,192);c.strokeStyle='#f4f5ed';c.lineWidth=60;c.beginPath();c.moveTo(0,0);c.lineTo(512,192);c.stroke();
  }else{
    c.fillStyle='#edf3e8';c.fillRect(0,0,512,192);c.fillStyle='#172b32';c.font='bold 125px monospace';c.textAlign='center';c.fillText('ROV 07',256,140);
  }
  const t=new THREE.CanvasTexture(canvas);t.colorSpace=THREE.SRGBColorSpace;return t;
}
// The finest hull that has arrived; the levels of a vehicle load one by one. Its surface lies up to a millimetre
// outside the coarser ones, so a sticker that was put on one of those would sink into it.
function finestHull(vehicle){
  if(vehicle.hullLevels===undefined){
    vehicle.hullLevels=null;
    vehicle.model.traverse(function findLevels(object){
      if(object.isLOD)vehicle.hullLevels??=object;
    });
  }
  return vehicle.hullLevels?.levels[0]?.object||vehicle.model;
}
// The triangles of a mesh within reach of a point, as a mesh of their own. DecalGeometry clips every triangle it is
// given, and a hull has two hundred thousand of them.
function patchAround(mesh,point,reach){
  const {position,normal}=mesh.geometry.attributes,index=mesh.geometry.index;
  const corners=index?index.count:position.count,near=[],at=new THREE.Vector3(),box=new THREE.Box3();
  const around=new THREE.Sphere(point,reach);
  for(let i=0;i<corners;i+=3){
    const triangle=index?[index.getX(i),index.getX(i+1),index.getX(i+2)]:[i,i+1,i+2];
    box.makeEmpty();
    for(const corner of triangle){
      at.fromBufferAttribute(position,corner).applyMatrix4(mesh.matrixWorld);
      box.expandByPoint(at);
    }
    if(box.intersectsSphere(around))near.push(...triangle);
  }
  const patch=new THREE.Mesh(new THREE.BufferGeometry().setIndex(near));
  patch.geometry.setAttribute('position',position).setAttribute('normal',normal);
  patch.matrixWorld.copy(mesh.matrixWorld);
  return patch;
}
/** Put the pair of stickers on a vehicle. Call it again at any time: it only works when there is something new. */
export function applyVehicleSticker(vehicle,preset='none'){
  if(!vehicle)return;
  const hull=finestHull(vehicle);
  if(vehicle.stickerPreset===preset&&vehicle.stickerHull===hull)return;
  const previous=vehicle.stickerGroup;
  if(previous){previous.traverse(o=>o.geometry?.dispose());previous.userData.material?.map?.dispose();previous.userData.material?.dispose();previous.removeFromParent();}
  vehicle.stickerPreset=preset;
  vehicle.stickerHull=hull;
  vehicle.stickerGroup=null;
  if(!STICKERS[preset]||preset==='none')return;
  vehicle.root.updateWorldMatrix(true,true);
  const group=new THREE.Group();group.name='Vehicle stickers';
  const material=new THREE.MeshStandardMaterial({map:textureFor(preset),transparent:true,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-4,roughness:.55,metalness:.05});
  group.userData.material=material;
  const id=vehicle.definition.id,large=id==='falcon';
  const width=large?.21:.14,height=width*192/512;
  const inverse=vehicle.model.matrixWorld.clone().invert();
  for(const side of [-1,1]){
    const start=vehicle.root.localToWorld(new THREE.Vector3(side*(large?.17:.11),1.4,large?.17:.06));
    const direction=new THREE.Vector3(0,-1,0).transformDirection(vehicle.root.matrixWorld);
    const ray=new THREE.Raycaster(start,direction,0,3);
    const hit=ray.intersectObject(hull,true).find(h=>h.object.isMesh&&h.face);
    if(!hit)continue;
    const normal=hit.face.normal.clone().applyNormalMatrix(new THREE.Matrix3().getNormalMatrix(hit.object.matrixWorld)).normalize();
    const projector=new THREE.Object3D();
    projector.position.copy(hit.point);
    // The slope of a level top does not say which way up the sticker goes: there it lies across the hull.
    if(normal.dot(direction)<-LEVEL)projector.up.set(0,0,-1).transformDirection(vehicle.root.matrixWorld);
    projector.lookAt(hit.point.clone().add(normal));
    const size=new THREE.Vector3(width,height,.06);
    const patch=patchAround(hit.object,hit.point,size.length()/2);
    const geometry=new DecalGeometry(patch,hit.point,projector.rotation,size);
    geometry.applyMatrix4(inverse);
    if(!geometry.attributes.position.count){geometry.dispose();continue;}
    const mesh=new THREE.Mesh(geometry,material);mesh.renderOrder=3;group.add(mesh);
  }
  if(!group.children.length){material.map.dispose();material.dispose();return;}
  vehicle.model.add(group);vehicle.stickerGroup=group;
}
