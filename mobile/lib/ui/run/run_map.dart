import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:maplibre_gl/maplibre_gl.dart';

import '../../core/config.dart';
import '../../core/theme.dart';
import '../../data/models/models.dart';
import '../../domain/recorder/geo.dart';
import '../core/theme_view_model.dart';
import '../map/cell_geojson.dart';
import '../map/map_view_model.dart';

const String _cellSource = 'run-cells';
const String _routeSource = 'run-route';
const String _gapSource = 'run-gap';
const String _startSource = 'run-start';
const String _meSource = 'run-me';

/// The live run on real streets: the cells around (faint, so the route stays readable), the route so far,
/// a dashed line to the nearest earlier point (how far to close the loop), the start as a ringed dot and the
/// runner as a dot. While [follow] is on the camera keeps the runner in the middle; touching the map turns it
/// off ([onUserMoved]) until the runner taps "follow" again.
class RunMap extends ConsumerStatefulWidget {
  const RunMap({
    super.key,
    required this.path,
    required this.gapTarget,
    required this.follow,
    required this.onUserMoved,
  });

  final List<PathPoint> path;

  /// Nearest earlier point of the path while the loop is open, else null.
  final PathPoint? gapTarget;
  final bool follow;
  final VoidCallback onUserMoved;

  @override
  ConsumerState<RunMap> createState() => _RunMapState();
}

class _RunMapState extends ConsumerState<RunMap> {
  MapLibreMapController? _controller;
  bool _ready = false;
  AppThemeId? _themeId;
  bool _useFallback = false;
  bool _styleLoaded = false;
  Timer? _styleTimer;
  static const Duration _styleTimeout = Duration(seconds: 20);
  static final _start = parseMapStartCenter(AppConfig.mapStartCenter);

  @override
  void dispose() {
    _styleTimer?.cancel();
    super.dispose();
  }

  @override
  void didUpdateWidget(covariant RunMap old) {
    super.didUpdateWidget(old);
    if (!identical(old.path, widget.path) || old.gapTarget != widget.gapTarget) unawaited(_drawRun());
    if (widget.follow && (!old.follow || !identical(old.path, widget.path))) unawaited(_followMe(animate: old.follow));
  }

  Future<void> _onStyleLoaded() async {
    final c = _controller;
    if (c == null || !mounted) return;
    _styleTimer?.cancel();
    _styleLoaded = true;
    final colors = context.lr;
    final accent = hexOf(colors.accent);
    try {
      for (final s in [_cellSource, _routeSource, _gapSource, _startSource, _meSource]) {
        await c.addGeoJsonSource(s, emptyFeatureCollection);
      }
      await c.addFillLayer(
        _cellSource,
        'run-hex-rival',
        FillLayerProperties(fillColor: hexOf(colors.rival), fillOpacity: 0.35),
        filter: _kindIs(CellKind.rival),
      );
      await c.addFillLayer(
        _cellSource,
        'run-hex-mine',
        FillLayerProperties(fillColor: accent, fillOpacity: 0.3),
        filter: <Object>[
          'in',
          <Object>['get', 'kind'],
          <Object>[
            'literal',
            <String>[CellKind.mine.name, CellKind.fading.name]
          ],
        ],
      );
      // A dark casing under the route keeps it readable over any street or cell.
      await c.addLineLayer(
        _routeSource,
        'run-route-casing',
        LineLayerProperties(lineColor: hexOf(colors.bg), lineWidth: 9, lineJoin: 'round', lineCap: 'round'),
      );
      await c.addLineLayer(
        _routeSource,
        'run-route',
        LineLayerProperties(lineColor: accent, lineWidth: 5, lineJoin: 'round', lineCap: 'round'),
      );
      await c.addLineLayer(
        _gapSource,
        'run-gap',
        LineLayerProperties(lineColor: hexOf(colors.text), lineWidth: 2, lineDasharray: <double>[2, 2]),
      );
      await c.addCircleLayer(
        _startSource,
        'run-start',
        CircleLayerProperties(
          circleRadius: 7,
          circleColor: hexOf(colors.bg),
          circleStrokeColor: accent,
          circleStrokeWidth: 3,
        ),
      );
      await c.addCircleLayer(
        _meSource,
        'run-me-halo',
        CircleLayerProperties(circleRadius: 16, circleColor: accent, circleOpacity: 0.25),
      );
      await c.addCircleLayer(
        _meSource,
        'run-me',
        CircleLayerProperties(
          circleRadius: 8,
          circleColor: hexOf(colors.dot),
          circleStrokeColor: hexOf(colors.dotRing),
          circleStrokeWidth: 3,
        ),
      );
      _ready = true;
      await _drawCells(ref.read(mapViewModelProvider).cells);
      await _drawRun();
      await _followMe(animate: false);
    } catch (_) {
      // A style that failed half-way: the next theme change or rebuild tries again.
    }
  }

  static List<Object> _kindIs(CellKind kind) => <Object>[
        '==',
        <Object>['get', 'kind'],
        kind.name
      ];

  Future<void> _drawCells(List<Cell> cells) async {
    final c = _controller;
    if (c == null || !_ready) return;
    try {
      await c.setGeoJsonSource(_cellSource, cellPolygonsGeoJson(cells));
    } catch (_) {}
  }

  Future<void> _drawRun() async {
    final c = _controller;
    if (c == null || !_ready) return;
    final path = widget.path;
    try {
      await c.setGeoJsonSource(_routeSource, _line(path));
      await c.setGeoJsonSource(
        _gapSource,
        path.isEmpty || widget.gapTarget == null ? emptyFeatureCollection : _line([path.last, widget.gapTarget!]),
      );
      await c.setGeoJsonSource(
        _startSource,
        path.isEmpty ? emptyFeatureCollection : pointGeoJson(path.first.lat, path.first.lng),
      );
      await c.setGeoJsonSource(
        _meSource,
        path.isEmpty ? emptyFeatureCollection : pointGeoJson(path.last.lat, path.last.lng),
      );
    } catch (_) {}
  }

  Future<void> _followMe({required bool animate}) async {
    final c = _controller;
    if (c == null || widget.path.isEmpty) return;
    final me = widget.path.last;
    final zoom = c.cameraPosition?.zoom ?? 16;
    final update = CameraUpdate.newLatLngZoom(LatLng(me.lat, me.lng), zoom < 14 ? 16 : zoom);
    try {
      if (animate && !MediaQuery.of(context).disableAnimations) {
        await c.animateCamera(update, duration: const Duration(milliseconds: 600));
      } else {
        await c.moveCamera(update);
      }
    } catch (_) {}
  }

  static Map<String, dynamic> _line(List<PathPoint> pts) {
    if (pts.length < 2) return emptyFeatureCollection;
    return <String, dynamic>{
      'type': 'FeatureCollection',
      'features': <Map<String, dynamic>>[
        <String, dynamic>{
          'type': 'Feature',
          'properties': <String, dynamic>{},
          'geometry': <String, dynamic>{
            'type': 'LineString',
            'coordinates': <List<double>>[
              for (final p in pts) <double>[p.lng, p.lat]
            ],
          },
        },
      ],
    };
  }

  @override
  Widget build(BuildContext context) {
    final themeId = ref.watch(themeViewModelProvider);
    final colors = context.lr;
    if (_themeId != themeId) {
      _themeId = themeId;
      _controller = null;
      _ready = false;
      _useFallback = false;
      _styleLoaded = false;
      _styleTimer?.cancel();
      _styleTimer = Timer(_styleTimeout, () {
        if (!mounted || _styleLoaded || _useFallback) return;
        setState(() {
          _controller = null;
          _ready = false;
          _useFallback = true;
        });
      });
    }
    ref.listen<List<Cell>>(mapViewModelProvider.select((s) => s.cells), (previous, next) => _drawCells(next));
    final last = widget.path.isEmpty ? null : widget.path.last;
    return Listener(
      // Any touch on the map means the runner wants to look around: stop following.
      onPointerDown: (_) {
        if (widget.follow) widget.onUserMoved();
      },
      child: MapLibreMap(
        key: ValueKey<String>('run_map_${themeId.name}${_useFallback ? '_offline' : ''}'),
        styleString: mapStyleFor(
          theme: themeId,
          styleUrl: AppConfig.mapStyleUrl,
          backgroundHex: hexOf(colors.map),
          useFallback: _useFallback,
        ),
        initialCameraPosition: CameraPosition(
          target: LatLng(last?.lat ?? _start.lat, last?.lng ?? _start.lng),
          zoom: last == null ? 13 : 16,
        ),
        onMapCreated: (c) => _controller = c,
        onStyleLoadedCallback: _onStyleLoaded,
        trackCameraPosition: true,
        compassEnabled: false,
        rotateGesturesEnabled: false,
        tiltGesturesEnabled: false,
        attributionEnabled: true,
        attributionButtonPosition: AttributionButtonPosition.bottomLeft,
      ),
    );
  }
}
