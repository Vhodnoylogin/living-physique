/* Geometry diagnostics for actual public previews.geometry snapshots.
 * These are review aids, not an anatomy or visual-quality acceptance oracle.
 */
"use strict";

const assert = require("node:assert/strict");

const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const point = (values, index) => values.slice(index * 3, index * 3 + 3);
const cross = (a, b, c) => {
  const u = b.map((v, i) => v - a[i]), v = c.map((n, i) => n - a[i]);
  return [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
};
const range = values => values.length ? values.reduce((result, value) => ({
  minimum: Math.min(result.minimum, value), maximum: Math.max(result.maximum, value),
}), {minimum: Infinity, maximum: -Infinity}) : null;
const summarize = values => {
  if (!values.length) return null;
  const sorted = values.slice().sort((a, b) => a - b);
  return {minimum: sorted[0], median: sorted[Math.floor((sorted.length - 1) * .5)],
    p95: sorted[Math.floor((sorted.length - 1) * .95)], maximum: sorted[sorted.length - 1]};
};

function inspectGeometry(data) {
  assert.ok(data && Array.isArray(data.vertices) && Array.isArray(data.baseVertices) && Array.isArray(data.triangles));
  const {vertices, baseVertices: base, triangles} = data;
  assert.equal(vertices.length, base.length, "Current/rest coordinate counts differ");
  assert.equal(vertices.length % 3, 0, "Coordinates must be flat XYZ");
  assert.equal(triangles.length % 3, 0, "Indices must be flat triangles");
  assert.ok(vertices.every(Number.isFinite) && base.every(Number.isFinite), "Non-finite geometry");
  const count = vertices.length / 3;
  assert.ok(triangles.every(index => Number.isSafeInteger(index) && index >= 0 && index < count), "Invalid triangle index");
  const displacement = [], minimum = [Infinity, Infinity, Infinity], maximum = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < count; i++) {
    displacement.push(distance(point(base, i), point(vertices, i)));
    for (let axis = 0; axis < 3; axis++) {
      minimum[axis] = Math.min(minimum[axis], base[i * 3 + axis]);
      maximum[axis] = Math.max(maximum[axis], base[i * 3 + axis]);
    }
  }
  const edges = new Map(), areaRatios = [], normalCosines = [];
  let restDegenerate = 0, currentDegenerate = 0, newlyDegenerate = 0, opposedNormals = 0;
  const opposedExamples = [];
  for (let offset = 0; offset < triangles.length; offset += 3) {
    const ids = triangles.slice(offset, offset + 3);
    const before = cross(...ids.map(i => point(base, i)));
    const after = cross(...ids.map(i => point(vertices, i)));
    const beforeArea = Math.hypot(...before), afterArea = Math.hypot(...after);
    if (beforeArea === 0) restDegenerate++;
    if (afterArea === 0) currentDegenerate++;
    if (beforeArea > 0 && afterArea === 0) newlyDegenerate++;
    if (beforeArea > 0) areaRatios.push(afterArea / beforeArea);
    if (beforeArea > 0 && afterArea > 0) {
      const cosine = Math.max(-1, Math.min(1, before.reduce((s, value, axis) => s + value * after[axis], 0) / beforeArea / afterArea));
      normalCosines.push(cosine);
      if (cosine < 0) {
        opposedNormals++;
        if (opposedExamples.length < 8) opposedExamples.push({triangle: offset / 3, vertices: ids, cosine});
      }
    }
    for (let i = 0; i < 3; i++) {
      const a = Math.min(ids[i], ids[(i + 1) % 3]), b = Math.max(ids[i], ids[(i + 1) % 3]);
      const key = a + ":" + b, existing = edges.get(key);
      if (existing) existing.uses++;
      else edges.set(key, {a, b, uses: 1});
    }
  }
  const ratios = [], boundary = new Set(), neighbors = new Map();
  let restZeroLengthEdges = 0, newlyZeroLengthEdges = 0, nonManifoldEdges = 0;
  const link = (a, b) => {
    if (!neighbors.has(a)) neighbors.set(a, new Set());
    neighbors.get(a).add(b);
  };
  for (const edge of edges.values()) {
    const before = distance(point(base, edge.a), point(base, edge.b));
    const after = distance(point(vertices, edge.a), point(vertices, edge.b));
    if (before === 0) restZeroLengthEdges++;
    else {
      ratios.push(after / before);
      if (after === 0) newlyZeroLengthEdges++;
    }
    if (edge.uses > 2) nonManifoldEdges++;
    if (edge.uses === 1) {
      boundary.add(edge.a); boundary.add(edge.b);
      link(edge.a, edge.b); link(edge.b, edge.a);
    }
  }
  const remaining = new Set(boundary), components = [];
  while (remaining.size) {
    const first = remaining.values().next().value, indices = [], pending = [first];
    remaining.delete(first);
    while (pending.length) {
      const i = pending.pop(); indices.push(i);
      for (const next of neighbors.get(i) || []) if (remaining.delete(next)) pending.push(next);
    }
    const centre = [0, 1, 2].map(axis => indices.reduce((sum, i) => sum + base[i * 3 + axis], 0) / indices.length);
    components.push({vertices: indices.length, restCentre: centre,
      displacement: summarize(indices.map(i => displacement[i]))});
  }
  const diagonal = count ? distance(minimum, maximum) : 0;
  const displacementSummary = summarize(displacement);
  return {
    name: data.name || null, vertices: count, triangles: triangles.length / 3, finite: true,
    restBounds: count ? {minimum, maximum, diagonal} : null,
    displacement: {...displacementSummary,
      changedVertices: displacement.filter(value => value > 0).length,
      maximumAsRestDiagonalFraction: diagonal ? displacementSummary.maximum / diagonal : null},
    trianglesReview: {restDegenerate, currentDegenerate, newlyDegenerate, opposedNormals,
      opposedExamples, areaRatio: summarize(areaRatios), normalCosine: range(normalCosines)},
    edgesReview: {unique: edges.size, nonManifold: nonManifoldEdges, restZeroLengthEdges,
      newlyZeroLengthEdges, lengthRatio: summarize(ratios)},
    boundaryReview: {vertices: boundary.size, components},
    limitations: [
      "Opposed rest/current normals flag large local changes, not a proof of self-intersection or topology reversal.",
      "Boundary components are geometric boundaries without neck/wrist/ankle labels; movement can reveal attachment risk but not prove a seam gap against absent adjoining meshes.",
      "No self-intersection, outfit, animation, physics or textured-skin analysis is performed.",
    ],
  };
}

function inspectShapes(shapes) {
  assert.ok(Array.isArray(shapes));
  const result = shapes.map(inspectGeometry);
  // Exact coincident rest positions across shapes/UV splits only. This deliberately
  // avoids merging merely nearby vertices, which could be unrelated surfaces.
  const groups = new Map();
  shapes.forEach((shape, shapeIndex) => {
    for (let vertex = 0; vertex < shape.baseVertices.length / 3; vertex++) {
      const rest = point(shape.baseVertices, vertex), key = rest.join(",");
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push({shapeIndex, vertex, current: point(shape.vertices, vertex)});
    }
  });
  let coincidentRestGroups = 0, openedGroups = 0, maximumSeparation = 0;
  const worst = [];
  for (const group of groups.values()) {
    if (group.length < 2) continue;
    coincidentRestGroups++;
    let separation = 0;
    for (let i = 0; i < group.length; i++) for (let j = i + 1; j < group.length; j++)
      separation = Math.max(separation, distance(group[i].current, group[j].current));
    if (separation > 0) openedGroups++;
    maximumSeparation = Math.max(maximumSeparation, separation);
    if (separation > 0) worst.push({separation, vertices: group.map(({shapeIndex, vertex}) => ({shapeIndex, vertex}))});
  }
  worst.sort((a, b) => b.separation - a.separation);
  return {shapes: result, coincidentRestReview: {coincidentRestGroups, openedGroups,
    maximumSeparation, worst: worst.slice(0, 8),
    limitation: "Exact coincident rest positions are diagnostic candidates, not verified anatomical seams; nearly coincident seams and absent head/hands/feet are not checked."}};
}

module.exports = {inspectGeometry, inspectShapes};
