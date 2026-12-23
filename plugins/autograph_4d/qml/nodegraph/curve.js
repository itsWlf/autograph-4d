// The shape of a wire: a Bezier curve from a = [x, y] to b. A picture's wire goes straight down for
// most of its way and turns to its target late, so that it stays clear of the nodes beside it; one
// for data (`side`) leaves to the right and arrives from the left.
.pragma library

// The two control points: [x, y, x, y]
function controls(side, a, b) {
    var dx = Math.max(30, Math.abs(b[0] - a[0]) * 0.5), dy = b[1] - a[1]
    if (side)
        return [a[0] + dx, a[1], b[0] - dx, b[1]]
    return [a[0], a[1] + Math.max(20, dy > 0 ? dy * 0.8 : -dy * 0.45),
            b[0], b[1] - Math.max(20, dy > 0 ? dy * 0.35 : -dy * 0.45)]
}

// Points along the curve, its ends included
function points(side, a, b) {
    var c = controls(side, a, b), out = []
    for (var k = 0; k <= 24; ++k) {
        var t = k / 24, s = 1 - t
        var f = [s * s * s, 3 * s * s * t, 3 * s * t * t, t * t * t]
        out.push([f[0] * a[0] + f[1] * c[0] + f[2] * c[2] + f[3] * b[0], f[0] * a[1] + f[1] * c[1] + f[2] * c[3] + f[3] * b[1]])
    }
    return out
}

// How far the point (x, y) is from the curve
function distance(side, a, b, x, y) {
    var p = points(side, a, b), near = 1e9
    for (var k = 1; k < p.length; ++k) {
        var dx = p[k][0] - p[k - 1][0], dy = p[k][1] - p[k - 1][1], l = dx * dx + dy * dy
        var t = l > 0 ? Math.max(0, Math.min(1, ((x - p[k - 1][0]) * dx + (y - p[k - 1][1]) * dy) / l)) : 0
        near = Math.min(near, Math.hypot(x - p[k - 1][0] - t * dx, y - p[k - 1][1] - t * dy))
    }
    return near
}
