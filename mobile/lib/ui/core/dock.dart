import 'package:flutter/material.dart';

import '../../core/theme.dart';

/// Height the dock covers at the bottom of a lane, above the system inset. Lane content scrolls under the
/// dock, so scroll views and bottom sheets in a lane end with at least this much padding (see [dockClearance]).
const double dockHeight = 116;

/// Bottom padding for content in a lane so the last item can scroll clear of the dock.
double dockClearance(BuildContext context) => 104 + MediaQuery.of(context).padding.bottom;

/// One tab of the dock.
class DockTab {
  const DockTab(this.label, this.icon);
  final String label;
  final IconData icon;
}

/// The Start dock (design board "Nav dock (shared)"): a floating bar with MAP and FEED on the left, BOARD and
/// YOU on the right, and the hexagonal RUN button raised in the middle. It replaces the old lane bar.
class LrDock extends StatelessWidget {
  const LrDock({
    super.key,
    required this.current,
    required this.onSelect,
    required this.onRun,
    this.runActive = false,
    this.runBusy = false,
  });

  /// 0 map, 1 feed, 2 board, 3 you.
  final int current;
  final ValueChanged<int> onSelect;

  /// The RUN button: starts a run, or opens the one being recorded.
  final VoidCallback onRun;

  /// A run is being recorded: the button leads back to it.
  final bool runActive;

  /// The run is being started (permission prompt, first fix).
  final bool runBusy;

  static const List<DockTab> tabs = [
    DockTab('MAP', Icons.place_outlined),
    DockTab('FEED', Icons.dashboard_outlined),
    DockTab('BOARD', Icons.bar_chart_rounded),
    DockTab('YOU', Icons.person_outline),
  ];

  @override
  Widget build(BuildContext context) {
    final c = context.lr;
    final bottom = MediaQuery.of(context).padding.bottom;

    Widget tab(int i) => Expanded(
          child: _DockTabButton(
            key: Key('dock_${tabs[i].label.toLowerCase()}'),
            tab: tabs[i],
            active: i == current,
            onTap: () => onSelect(i),
          ),
        );

    return SizedBox(
      height: dockHeight + bottom,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          // Fade into the background so the content under the dock does not fight with it.
          Positioned.fill(
            child: IgnorePointer(
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment.topCenter,
                    end: Alignment.bottomCenter,
                    colors: [c.bg.withValues(alpha: 0), c.bg],
                    stops: const [0, 0.7],
                  ),
                ),
              ),
            ),
          ),
          Positioned(
            left: 12,
            right: 12,
            bottom: 16 + bottom,
            height: 66,
            child: Container(
              decoration: BoxDecoration(
                color: c.surface,
                borderRadius: BorderRadius.circular(26),
                border: Border.all(color: c.line),
                boxShadow: [
                  BoxShadow(color: c.shadow.withValues(alpha: 0.45), blurRadius: 32, offset: const Offset(0, 12))
                ],
              ),
              child: Row(
                children: [tab(0), tab(1), const SizedBox(width: 84), tab(2), tab(3)],
              ),
            ),
          ),
          Positioned(
            left: 0,
            right: 0,
            // The design raises the hexagon 30 px above the bar: its top is at bar top + 30.
            bottom: 16 + bottom + 66 + 30 - 88,
            height: 88,
            child: Center(
              child: _RunHex(active: runActive, busy: runBusy, onTap: onRun),
            ),
          ),
        ],
      ),
    );
  }
}

class _DockTabButton extends StatelessWidget {
  const _DockTabButton({super.key, required this.tab, required this.active, required this.onTap});

  final DockTab tab;
  final bool active;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.lr;
    return Semantics(
      button: true,
      selected: active,
      label: tab.label[0] + tab.label.substring(1).toLowerCase(),
      excludeSemantics: true,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(22),
        // The whole height of the bar is the tap target.
        child: Stack(
          fit: StackFit.expand,
          alignment: Alignment.center,
          children: [
            // The active tab's lit bar.
            Positioned(
              top: 7,
              child: AnimatedOpacity(
                opacity: active ? 1 : 0,
                duration: const Duration(milliseconds: 160),
                child: Container(
                  width: 16,
                  height: 3,
                  decoration: BoxDecoration(
                    color: c.accent,
                    borderRadius: BorderRadius.circular(2),
                    boxShadow: [BoxShadow(color: c.accent, blurRadius: 10)],
                  ),
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(tab.icon, size: 22, color: active ? c.accentText : c.muted),
                  const SizedBox(height: 4),
                  Text(tab.label, style: LrText.label(14, color: active ? c.text : c.muted, tracking: 0.1, height: 1)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The raised hexagon: accent fill with a surface-coloured rim, and a ring that pulses out of it
/// (stopped when the system asks for reduced motion).
class _RunHex extends StatefulWidget {
  const _RunHex({required this.active, required this.busy, required this.onTap});

  final bool active;
  final bool busy;
  final VoidCallback onTap;

  @override
  State<_RunHex> createState() => _RunHexState();
}

class _RunHexState extends State<_RunHex> with SingleTickerProviderStateMixin {
  late final AnimationController _ring = AnimationController(vsync: this, duration: const Duration(milliseconds: 2400));

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final reduce = MediaQuery.of(context).disableAnimations;
    if (reduce) {
      _ring.stop();
      _ring.value = 1; // fully faded out
    } else if (!_ring.isAnimating) {
      _ring.repeat();
    }
  }

  @override
  void dispose() {
    _ring.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = context.lr;
    final label = widget.active ? 'LIVE' : 'RUN';
    return Semantics(
      button: true,
      label: widget.active ? 'Back to your run' : 'Start run',
      excludeSemantics: true,
      child: GestureDetector(
        key: const Key('start_run_button'),
        behavior: HitTestBehavior.opaque,
        onTap: widget.busy ? null : widget.onTap,
        child: SizedBox(
          width: 80,
          height: 88,
          child: Stack(
            alignment: Alignment.center,
            children: [
              AnimatedBuilder(
                animation: _ring,
                builder: (context, _) {
                  final t = Curves.easeOut.transform(_ring.value);
                  return Transform.scale(
                    scale: 1 + 0.5 * t,
                    child: CustomPaint(
                      size: const Size(80, 88),
                      painter: _HexPainter(stroke: c.accent.withValues(alpha: 0.5 * (1 - t)), strokeWidth: 2),
                    ),
                  );
                },
              ),
              CustomPaint(
                size: const Size(80, 88),
                painter: _HexPainter(fill: c.accent, stroke: c.surface, strokeWidth: 9),
              ),
              if (widget.busy)
                SizedBox(
                  width: 26,
                  height: 26,
                  child: CircularProgressIndicator(strokeWidth: 3, color: c.onAccent),
                )
              else
                Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(widget.active ? Icons.directions_run : Icons.arrow_forward, size: 24, color: c.onAccent),
                    const SizedBox(height: 3),
                    Text(label, style: LrText.display(14, color: c.onAccent, tracking: 0.1, height: 1)),
                  ],
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A pointy-top hexagon inset 4 px into an 80 x 88 box (the design's polygon 40,4 74,23 74,65 40,84 6,65 6,23).
class _HexPainter extends CustomPainter {
  _HexPainter({this.fill, required this.stroke, required this.strokeWidth});

  final Color? fill;
  final Color stroke;
  final double strokeWidth;

  @override
  void paint(Canvas canvas, Size size) {
    final sx = size.width / 80, sy = size.height / 88;
    const pts = [
      [40.0, 4.0],
      [74.0, 23.0],
      [74.0, 65.0],
      [40.0, 84.0],
      [6.0, 65.0],
      [6.0, 23.0],
    ];
    final path = Path()..moveTo(pts[0][0] * sx, pts[0][1] * sy);
    for (final p in pts.skip(1)) {
      path.lineTo(p[0] * sx, p[1] * sy);
    }
    path.close();
    final strokePaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = strokeWidth
      ..strokeJoin = StrokeJoin.round
      ..color = stroke;
    // paint-order: stroke, then the fill on top, so only the outer half of the rim shows.
    if (stroke.a > 0) canvas.drawPath(path, strokePaint);
    if (fill != null) canvas.drawPath(path, Paint()..color = fill!);
  }

  @override
  bool shouldRepaint(covariant _HexPainter old) =>
      old.fill != fill || old.stroke != stroke || old.strokeWidth != strokeWidth;
}
