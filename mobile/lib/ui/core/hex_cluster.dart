import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../core/theme.dart';
import '../../data/models/social_models.dart';

/// A run's territory as hexagons: its real shape when the card has one, else a picture of the haul's size.
class HexCluster extends StatelessWidget {
  const HexCluster({super.key, required this.card, required this.fill, this.seed});

  final RunCard card;
  final Color fill;
  final int? seed;

  @override
  Widget build(BuildContext context) => CustomPaint(
        painter: HexClusterPainter(
          seed: seed ?? card.id.hashCode,
          count: (card.cellsClaimed + card.cellsTaken).clamp(1, 26),
          shape: card.shape,
          fill: fill,
          ring: context.lr.hidLine,
        ),
      );
}

/// The run's claimed cells from [shape] (relative offsets, no place), or, when the server sends none, a cluster
/// of [count] hexagons grown from a seed, as on the design's territory tiles: the first 65 % solid,
/// the rest faint, and a dashed ring of neighbours. A picture of the size of the run's haul, not of its place.
class HexClusterPainter extends CustomPainter {
  HexClusterPainter(
      {required this.seed, required this.count, required this.fill, required this.ring, this.shape = const []});

  final int seed;
  final int count;

  /// The run's real cells as axial offsets; when given, drawn as they are (all solid) instead of a grown cluster.
  final List<(int, int)> shape;
  final Color fill;
  final Color ring;

  static const List<List<int>> _dirs = [
    [1, 0],
    [1, -1],
    [0, -1],
    [-1, 0],
    [-1, 1],
    [0, 1]
  ];

  @override
  void paint(Canvas canvas, Size size) {
    var s = (seed.abs() % 233280) * 7919 + 13;
    double rnd() {
      s = (s * 9301 + 49297) % 233280;
      return s / 233280;
    }

    final real = shape.isNotEmpty;
    final cells = real
        ? <List<int>>[
            for (final (q, r) in shape) [q, r]
          ]
        : <List<int>>[
            [0, 0]
          ];
    final keys = <String>{for (final c in cells) '${c[0]},${c[1]}'};
    var guard = 0;
    while (!real && cells.length < count && guard++ < 2000) {
      final b = cells[(rnd() * cells.length).floor()];
      final d = _dirs[(rnd() * 6).floor()];
      final q = b[0] + d[0], r = b[1] + d[1];
      if (keys.add('$q,$r')) cells.add([q, r]);
    }
    final rings = <List<int>>[];
    final ringKeys = <String>{};
    for (final cell in cells) {
      for (final d in _dirs) {
        final q = cell[0] + d[0], r = cell[1] + d[1];
        final k = '$q,$r';
        if (!keys.contains(k) && ringKeys.add(k)) rings.add([q, r]);
      }
    }
    Offset px(List<int> h) => Offset(math.sqrt(3) * (h[0] + h[1] / 2), 1.5 * h[1]);
    final p = cells.map(px).toList();
    final q = rings.map(px).toList();
    final cx = p.fold<double>(0, (a, o) => a + o.dx) / p.length;
    final cy = p.fold<double>(0, (a, o) => a + o.dy) / p.length;
    var ext = 0.0;
    for (final o in [...p, ...q]) {
      ext = math.max(ext, math.max((o.dx - cx).abs(), (o.dy - cy).abs()));
    }
    ext += 1;
    // The design draws in a 100 x 100 box; scale to the tile and keep it centred.
    final unit = math.min(size.width, size.height) / 100;
    final k = math.min(11.0, 47 / ext) * unit;
    final centre = Offset(size.width / 2, size.height / 2);

    Path hexes(Iterable<Offset> pts) {
      final path = Path();
      for (final o in pts) {
        final x = (o.dx - cx) * k + centre.dx, y = (o.dy - cy) * k + centre.dy;
        for (var i = 0; i < 6; i++) {
          final a = math.pi / 180 * (60 * i - 30);
          final v = Offset(x + k * 0.92 * math.cos(a), y + k * 0.92 * math.sin(a));
          i == 0 ? path.moveTo(v.dx, v.dy) : path.lineTo(v.dx, v.dy);
        }
        path.close();
      }
      return path;
    }

    final cut = real ? p.length : (p.length * 0.65).ceil();
    final ringPaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 0.7 * unit
      ..color = ring.withValues(alpha: 0.7);
    canvas.drawPath(hexes(q), ringPaint);
    canvas.drawPath(hexes(p.skip(cut)), Paint()..color = fill.withValues(alpha: 0.4));
    canvas.drawPath(hexes(p.take(cut)), Paint()..color = fill);
  }

  @override
  bool shouldRepaint(covariant HexClusterPainter old) =>
      old.seed != seed || old.count != count || old.fill != fill || old.ring != ring || old.shape != shape;
}
