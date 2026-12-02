// Голографическая разметка сборки: на месте каждой детали светится её контур, а по нему
// снизу вверх проходит луч сканера. Деталь прилетает и встаёт точно в свой контур.

import * as THREE from "three";
import { PIECE_SHADER } from "./armour_pieces.js";

const VERTEX = `
  varying vec3 bodyPoint;
  varying vec3 viewNormal;
  varying vec3 viewPoint;
  void main() {
    bodyPoint = position;
    viewNormal = normalize(normalMatrix * normal);
    vec4 place = modelViewMatrix * vec4(position, 1.0);
    viewPoint = place.xyz;
    gl_Position = projectionMatrix * place;
  }
`;

const FRAGMENT = `
  uniform vec3 color;
  uniform float strength, scan, time;
  varying vec3 bodyPoint;
  varying vec3 viewNormal;
  varying vec3 viewPoint;
  ${PIECE_SHADER}
  void main() {
    if (pieceCut > 0.5 && abs(findPiece(bodyPoint) - piece) > 0.5) discard;
    // Края формы светятся сильнее середины, как у голограммы.
    float rim = pow(1.0 - abs(dot(normalize(-viewPoint), normalize(viewNormal))), 2.2);
    float lines = smoothstep(0.82, 1.0, abs(sin(bodyPoint.y * 70.0)));
    float grid = smoothstep(0.94, 1.0, abs(sin(atan(bodyPoint.x, bodyPoint.z) * 24.0)));
    float band = exp(-pow((bodyPoint.y - scan) * 9.0, 2.0));
    float shimmer = 0.85 + 0.15 * sin(time * 30.0 + bodyPoint.y * 12.0);
    float light = (rim * 0.9 + lines * 0.22 + grid * 0.3 + band * 1.6) * shimmer;
    if (bodyPoint.y > scan + 0.05) light *= 0.25;
    gl_FragColor = vec4(color * light * strength, 1.0);
  }
`;

export class Blueprint {
  // pieces — куски брони из createPieces, color — цвет голограммы.
  constructor(pieces, color) {
    this.group = new THREE.Group();
    this.ghosts = Object.entries(pieces).map(([name, { pivot, uniforms }]) => {
      const material = new THREE.ShaderMaterial({
        vertexShader: VERTEX, fragmentShader: FRAGMENT, transparent: true, depthWrite: false,
        blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
        uniforms: {
          color: { value: new THREE.Color(color) }, strength: { value: 0 }, scan: { value: -3 },
          time: { value: 0 }, piece: uniforms.piece, pieceCut: uniforms.pieceCut, heat: uniforms.heat,
        },
      });
      const ghost = new THREE.Mesh(pivot.children[0].geometry, material);
      this.group.add(ghost);
      return { name, ghost, material };
    });
    // Кольцо сканера опоясывает фигуру и ползёт вверх.
    this.ring = new THREE.Mesh(
      new THREE.TorusGeometry(1.5, 0.006, 6, 160),
      new THREE.MeshBasicMaterial({ color, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
    this.ring.rotation.x = Math.PI / 2;
    this.disc = new THREE.Mesh(
      new THREE.RingGeometry(0.4, 1.5, 96),
      new THREE.MeshBasicMaterial({
        color, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
        side: THREE.DoubleSide, opacity: 0,
      }));
    this.disc.rotation.x = -Math.PI / 2;
    this.group.add(this.ring, this.disc);
  }

  // strengths — яркость контура каждой детали по имени, scan — высота луча.
  update(time, strengths, scan, scanPower) {
    for (const { name, ghost, material } of this.ghosts) {
      const strength = strengths[name] ?? 0;
      ghost.visible = strength > 0.01;
      material.uniforms.strength.value = strength;
      material.uniforms.scan.value = scan;
      material.uniforms.time.value = time;
    }
    this.ring.visible = scanPower > 0.01;
    this.disc.visible = this.ring.visible;
    this.ring.position.y = scan;
    this.disc.position.y = scan;
    this.ring.material.opacity = scanPower;
    this.disc.material.opacity = scanPower * 0.08;
  }
}
