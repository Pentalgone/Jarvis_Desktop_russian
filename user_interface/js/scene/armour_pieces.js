// Делит броню на куски, которые по отдельности летают в заставке.
// Видеокарта срезает лишнее точно по границе, поэтому края кусков ровные.

// Вид детали: целую не режем, а у шлема и плеч свои границы.
export const CUTS = { none: 0, helmet: 1, shoulders: 2 };

// Какой детали и какому номеру соответствует каждый кусок.
export const PIECES = {
  mask: { source: "helmet", cut: CUTS.helmet, number: 0 },
  crown: { source: "helmet", cut: CUTS.helmet, number: 1 },
  back: { source: "helmet", cut: CUTS.helmet, number: 2 },
  left_side: { source: "helmet", cut: CUTS.helmet, number: 3 },
  right_side: { source: "helmet", cut: CUTS.helmet, number: 4 },
  neck: { source: "neck", cut: CUTS.none, number: 0 },
  left_shoulder: { source: "collar", cut: CUTS.shoulders, number: 0 },
  right_shoulder: { source: "collar", cut: CUTS.shoulders, number: 1 },
  chest: { source: "collar", cut: CUTS.shoulders, number: 2 },
  nape: { source: "collar", cut: CUTS.shoulders, number: 3 },
};

// Эти границы повторяет findPiece в шейдере ниже. Меняйте их только вместе.
function findPiece(cut, x, y, z) {
  if (cut === CUTS.helmet) {
    if (z > 0.16) return 0;
    if (y > 0.5) return 1;
    if (z < -0.34) return 2;
    return x < 0 ? 3 : 4;
  }
  if (Math.abs(x) > 1.2) return x < 0 ? 0 : 1;
  return z > 0 ? 2 : 3;
}

export const PIECE_SHADER = `
  uniform float piece, pieceCut, heat;
  float findPiece(vec3 point) {
    float side = point.x < 0.0 ? 0.0 : 1.0;
    float helmet = point.z > 0.16 ? 0.0 : point.y > 0.5 ? 1.0 : point.z < -0.34 ? 2.0 : 3.0 + side;
    float shoulders = abs(point.x) > 1.2 ? side : point.z > 0.0 ? 2.0 : 3.0;
    return pieceCut < 1.5 ? helmet : shoulders;
  }
  // Насколько близко соседний кусок. Рядом с ним край раскалён.
  float findPieceEdge(vec3 point) {
    float edge = 0.0;
    for (int ring = 1; ring <= 3; ring++) {
      float reach = float(ring) * 0.014;
      for (int axis = 0; axis < 3; axis++) {
        vec3 shift = vec3(axis == 0, axis == 1, axis == 2) * reach;
        float other = step(0.5, abs(findPiece(point + shift) - piece))
          + step(0.5, abs(findPiece(point - shift) - piece));
        edge = max(edge, min(1.0, other) * (1.0 - float(ring - 1) * 0.36));
      }
    }
    return edge;
  }
`;

// Оставляет только треугольники, которые хотя бы одним углом попадают в кусок.
// Остальное видеокарте не нужно, а точную границу проведёт шейдер.
export function cutGeometry(geometry, { cut, number }) {
  const result = geometry.clone();
  if (cut !== CUTS.none) {
    const { position } = geometry.attributes;
    const isInside = new Uint8Array(position.count);
    for (let point = 0; point < position.count; point += 1) {
      const found = findPiece(
        cut, position.getX(point), position.getY(point), position.getZ(point));
      isInside[point] = Number(found === number);
    }
    const indices = [];
    const { array } = geometry.index;
    for (let start = 0; start < array.length; start += 3) {
      const corners = [array[start], array[start + 1], array[start + 2]];
      if (corners.some((corner) => isInside[corner])) indices.push(...corners);
    }
    result.setIndex(indices);
  }
  return result;
}

// Середина куска. Вокруг неё он вращается в полёте.
export function findCenter(geometry, target) {
  const { position } = geometry.attributes;
  const low = [Infinity, Infinity, Infinity];
  const high = [-Infinity, -Infinity, -Infinity];
  for (const point of geometry.index.array) {
    for (let axis = 0; axis < 3; axis += 1) {
      const value = position.getComponent(point, axis);
      low[axis] = Math.min(low[axis], value);
      high[axis] = Math.max(high[axis], value);
    }
  }
  return target.set(...low.map((value, axis) => (value + high[axis]) / 2));
}
