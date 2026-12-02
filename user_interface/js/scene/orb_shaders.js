// Программы для видеокарты, которые рисуют сферу: частицы, ядро и свечение.

// Плавный шум. Из него получаются пламя ядра и живая поверхность.
const NOISE = `
  vec3 hash(vec3 point) {
    point = vec3(dot(point, vec3(127.1, 311.7, 74.7)), dot(point, vec3(269.5, 183.3, 246.1)),
      dot(point, vec3(113.5, 271.9, 124.6)));
    return fract(sin(point) * 43758.5453) * 2.0 - 1.0;
  }
  float noise(vec3 point) {
    vec3 cell = floor(point);
    vec3 part = fract(point);
    vec3 blend = part * part * (3.0 - 2.0 * part);
    #define CORNER(x, y, z) dot(hash(cell + vec3(x, y, z)), part - vec3(x, y, z))
    return mix(
      mix(mix(CORNER(0, 0, 0), CORNER(1, 0, 0), blend.x),
        mix(CORNER(0, 1, 0), CORNER(1, 1, 0), blend.x), blend.y),
      mix(mix(CORNER(0, 0, 1), CORNER(1, 0, 1), blend.x),
        mix(CORNER(0, 1, 1), CORNER(1, 1, 1), blend.x), blend.y), blend.z);
  }
`;

// Поворот и наклон такие же, как у звёзд в memory_map.js.
export const PARTICLE_VERTEX = `
  attribute vec3 scattered;
  attribute float seed;
  uniform float time, rotation, level, waves, assembly, size;
  uniform float listening, thinking, speaking, beat, hover;
  varying float brightness, heat;
  const float TURN = 6.2831853;

  void main() {
    float other = fract(seed * 57.31);
    vec3 point = position;
    float wave = sin(point.x * 3.1 + time * 0.9) + sin(point.y * 4.3 - time * 0.7)
      + sin(point.z * 5.2 + time * 1.1 + point.x * 2.0);
    float radius = 1.0 + wave * (waves + hover * 0.05) * 0.33;
    // Удар сердца: поверхность коротко вздрагивает.
    radius += beat * 0.035 * sin(point.y * 9.0 - time * 4.0);

    // Часть частиц летает снаружи, как тонкая корона.
    float isCorona = step(0.9, seed);
    radius += isCorona * (0.05 + other * 0.22 + 0.03 * sin(time * 1.3 + seed * 90.0));

    // Слушает: кольцевые волны бегут от полюсов к середине.
    float polar = acos(clamp(point.y, -1.0, 1.0));
    float ripple = sin(abs(polar - 1.5708) * 15.0 + time * 6.5);
    radius += listening * ripple * (0.012 + level * 0.15);

    // Говорит: голос выталкивает лучи энергии.
    float longitude = atan(point.z, point.x);
    float rays = sin(longitude * 6.0 + time * 1.7) * sin(polar * 7.0 - time * 2.3);
    float burst = pow(max(rays, 0.0), 3.0);
    radius += speaking * level * (0.07 + burst * 0.62);
    point *= radius;

    // Думает: частицы закручиваются в два встречных вихря.
    float direction = other > 0.5 ? 1.0 : -1.0;
    float around = seed * TURN * 9.0 + time * 1.5 * direction;
    float across = fract(seed * 191.7) * TURN + time * 2.3;
    float tube = 0.05 + 0.2 * fract(seed * 73.9);
    float ring = 0.86 + tube * cos(across);
    vec3 vortex = vec3(cos(around) * ring, tube * sin(across), sin(around) * ring);
    float tilt = direction * 0.72;
    vortex.yz = mat2(cos(tilt), -sin(tilt), sin(tilt), cos(tilt)) * vortex.yz;
    point = mix(point, vortex, thinking * step(0.28, fract(seed * 17.3)));

    float progress = smoothstep(0.0, 1.0, clamp(assembly * 1.6 - seed * 0.6, 0.0, 1.0));
    point = mix(scattered, point, progress);
    float angle = rotation + (1.0 - progress) * 2.5;
    point.xz = mat2(cos(angle), -sin(angle), sin(angle), cos(angle)) * point.xz;
    point.yz = mat2(0.94, -0.34, 0.34, 0.94) * point.yz;

    vec4 inView = modelViewMatrix * vec4(point, 1.0);
    gl_Position = projectionMatrix * inView;
    float front = clamp((point.z + 1.1) / 2.2, 0.0, 1.0);
    gl_PointSize = size * (0.55 + other * 1.15 + burst * speaking * level) * (0.6 + front * 0.6);
    brightness = (0.05 + front * front * 0.75) * mix(0.35, 1.0, progress)
      + level * 0.22 * (listening + speaking) + beat * 0.35 * front + hover * 0.08;
    heat = clamp(0.1 + wave * 0.12 + burst * speaking * level * 2.4
      + listening * max(ripple, 0.0) * level + thinking * 0.35 * other, 0.0, 1.0);
  }
`;

export const PARTICLE_FRAGMENT = `
  uniform vec3 color, spark;
  varying float brightness, heat;
  void main() {
    float glow = smoothstep(0.5, 0.0, length(gl_PointCoord - 0.5));
    vec3 result = mix(color, spark, heat) * brightness * glow * glow * 1.5;
    gl_FragColor = vec4(result, 0.0);
  }
`;

export const CORE_VERTEX = `
  ${NOISE}
  uniform float time, level, thinking;
  varying vec3 surface, normalInView, viewDirection;
  void main() {
    surface = normalize(position);
    float speed = 0.35 + thinking * 0.9;
    float bump = noise(surface * 2.2 + time * speed);
    vec3 point = position * (1.0 + bump * (0.22 + level * 0.5) + level * 0.22);
    vec4 inView = modelViewMatrix * vec4(point, 1.0);
    normalInView = normalize(normalMatrix * normal);
    viewDirection = normalize(-inView.xyz);
    gl_Position = projectionMatrix * inView;
  }
`;

export const CORE_FRAGMENT = `
  ${NOISE}
  uniform vec3 color, spark;
  uniform float time, level, thinking, power, beat, hover;
  varying vec3 surface, normalInView, viewDirection;
  float layered(vec3 point) {
    return noise(point) * 0.55 + noise(point * 2.1 + 3.1) * 0.3 + noise(point * 4.3 - 1.7) * 0.15;
  }
  void main() {
    float speed = 0.22 + thinking * 0.7;
    // Плазма закручивается вокруг оси, как газ в звезде.
    float swirl = time * (0.25 + thinking * 0.6);
    vec3 point = surface * 2.6;
    point.xz = mat2(cos(swirl + point.y), -sin(swirl + point.y), sin(swirl + point.y), cos(swirl + point.y)) * point.xz;
    vec3 flow = vec3(layered(point + time * speed), layered(point.yzx - time * speed),
      layered(point.zxy + time * speed * 0.8));
    // Тонкие прожилки появляются там, где шум проходит через ноль.
    float veins = 1.0 - smoothstep(0.0, 0.14, abs(layered(point * 1.4 + flow * 2.2)));
    float fine = 1.0 - smoothstep(0.0, 0.08, abs(noise(point * 4.2 - flow * 2.6 + time * 0.3)));
    float facing = max(dot(normalize(normalInView), normalize(viewDirection)), 0.0);
    float rim = pow(1.0 - facing, 2.2);
    // Сердцевина раскалена добела, к краю цвет темы густеет.
    float centre = pow(facing, 5.0);
    float light = veins * 1.05 + fine * 0.4 + rim * 0.8 + 0.14 + centre * 0.9;
    light *= 0.8 + level * 1.6 + thinking * 0.35 + beat * 0.8 + hover * 0.25;
    vec3 hot = mix(spark, vec3(1.0), 0.55);
    vec3 result = mix(color, spark, clamp(veins * 0.6 + level * 0.5, 0.0, 1.0)) * light;
    result = mix(result, hot * light, centre * 0.7);
    gl_FragColor = vec4(result * power, 0.0);
  }
`;

export const HALO_VERTEX = `
  varying vec2 place;
  void main() {
    place = uv * 2.0 - 1.0;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

export const HALO_FRAGMENT = `
  uniform vec3 color;
  uniform float level, power;
  varying vec2 place;
  void main() {
    float distance = length(place);
    float glow = exp(-distance * 5.2) * (0.5 + level * 0.8) + exp(-distance * 2.3) * 0.1;
    // Небольшой шум убирает полосы на плавном переходе.
    float grain = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) / 255.0;
    float light = glow * smoothstep(1.0, 0.4, distance) * power;
    gl_FragColor = vec4(color * light + grain * light, 0.0);
  }
`;
