import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../core/theme.dart';

/// A shared route drawn as a line on the map colour, without map tiles: the shape of the run, already trimmed and
/// cut around home zones by the server.
class RouteSketch extends StatelessWidget {
  const RouteSketch({super.key, required this.points});

  /// [lat, lng] pairs.
  final List<(double, double)> points;

  @override
  Widget build(BuildContext context) {
    final c = context.lr;
    return Semantics(
      label: 'The route of this run',
      excludeSemantics: true,
      child: Container(
        key: const Key('run_route_sketch'),
        height: 180,
        decoration: BoxDecoration(
          color: c.map,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: c.line),
        ),
        child: CustomPaint(painter: _RoutePainter(points, c.accent, c.bg)),
      ),
    );
  }
}

class _RoutePainter extends CustomPainter {
  _RoutePainter(this.points, this.line, this.casing);
  final List<(double, double)> points;
  final Color line;
  final Color casing;

  @override
  void paint(Canvas canvas, Size size) {
    if (points.length < 2) return;
    // Equirectangular around the middle latitude: fine at running scale.
    final midLat = points.map((p) => p.$1).reduce((a, b) => a + b) / points.length;
    final k = math.cos(midLat * math.pi / 180);
    final xs = points.map((p) => p.$2 * k).toList();
    final ys = points.map((p) => -p.$1).toList();
    final minX = xs.reduce(math.min), maxX = xs.reduce(math.max);
    final minY = ys.reduce(math.min), maxY = ys.reduce(math.max);
    const pad = 20.0;
    final w = math.max(maxX - minX, 1e-9), h = math.max(maxY - minY, 1e-9);
    final scale = math.min((size.width - 2 * pad) / w, (size.height - 2 * pad) / h);
    final ox = (size.width - w * scale) / 2, oy = (size.height - h * scale) / 2;
    final path = Path();
    for (var i = 0; i < points.length; i++) {
      final o = Offset(ox + (xs[i] - minX) * scale, oy + (ys[i] - minY) * scale);
      i == 0 ? path.moveTo(o.dx, o.dy) : path.lineTo(o.dx, o.dy);
    }
    Paint stroke(Color c, double width) => Paint()
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..strokeWidth = width
      ..color = c;
    canvas.drawPath(path, stroke(casing, 8));
    canvas.drawPath(path, stroke(line, 4));
  }

  @override
  bool shouldRepaint(covariant _RoutePainter old) => old.points != points || old.line != line || old.casing != casing;
}
