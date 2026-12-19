import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/routes.dart';
import '../../core/theme.dart';
import '../../data/models/social_models.dart';
import '../auth/auth_view_model.dart';
import '../../core/format.dart';
import '../core/dock.dart';
import '../core/hex_cluster.dart';
import '../core/paged_list_view.dart';
import '../core/report_dialog.dart';
import '../core/social_actions_view_model.dart';
import '../core/widgets.dart';
import 'feed_view_model.dart';
import 'run_card_text.dart';
import 'run_card_view.dart';

/// Report / block flow for a run card, shared by the feed and the run detail. Returns true when the
/// runner was blocked (their cards are gone from the feed then).
Future<bool> runCardMenuAction(
  BuildContext context,
  WidgetRef ref,
  RunCard card,
  RunCardAction action,
) async {
  final actions = ref.read(socialActionsProvider.notifier);
  if (action == RunCardAction.report) {
    final reason = await askReportReason(context, title: 'Report this run');
    if (reason == null || !context.mounted) return false;
    final out = await actions.report(ReportKind.runCard, card.id, reason);
    tellUser(context, out.error ?? 'Report sent. Thank you.');
    return false;
  }
  final ok = await askConfirm(
    context,
    title: 'Block ${card.user.name}?',
    text: blockExplanation,
    confirmLabel: 'Block',
    confirmKey: const Key('confirm_block'),
    danger: true,
  );
  if (!ok || !context.mounted) return false;
  final out = await actions.block(card.user.id);
  tellUser(context, out.error ?? '${card.user.name} is blocked.');
  return out.ok;
}

/// How the feed is shown.
enum FeedMode { discover, list }

/// Dock tab FEED (design board 08): runs of the people you follow and your own, newest first, either as a
/// DISCOVER wall of tiles you drag around in every direction or as a LIST of cards. The switch is a pair of
/// icons in the top-right corner.
class FeedScreen extends ConsumerStatefulWidget {
  const FeedScreen({super.key, this.initialMode = FeedMode.discover});

  /// The wall by default, as in the design.
  final FeedMode initialMode;

  @override
  ConsumerState<FeedScreen> createState() => _FeedScreenState();
}

class _FeedScreenState extends ConsumerState<FeedScreen> {
  late FeedMode _mode = widget.initialMode;

  void _open(RunCard card) => context.push(boardRunPath(card.id), extra: card);

  @override
  Widget build(BuildContext context) {
    // Discover has its own source (followers plus runs shared with everybody); the list is the feed.
    final provider = _mode == FeedMode.discover ? discoverViewModelProvider : feedViewModelProvider;
    final state = ref.watch(provider);
    final vm = ref.read(provider.notifier);
    final myId = ref.watch(authViewModelProvider.select((s) => s.user?.id));
    final c = context.lr;
    final clearance = dockClearance(context);

    final list = PagedListView<RunCard>(
      key: const Key('feed_list'),
      state: state,
      onRefresh: vm.refresh,
      onLoadMore: vm.loadMore,
      onRetry: vm.retry,
      padding: EdgeInsets.fromLTRB(16, 72, 16, clearance + 16),
      separator: 16,
      emptyTitle: 'Nothing here yet',
      emptyText: 'Your runs show up at once. Runs of people you follow show up about half an hour after they finish.',
      emptyAction: LrBox(
        key: const Key('feed_find_runners'),
        onTap: () => context.push(searchPath),
        color: c.raised,
        borderColor: c.line,
        height: 50,
        padding: const EdgeInsets.symmetric(horizontal: 22),
        child: Text('Find runners to follow', style: LrText.body(16, weight: FontWeight.w600, color: c.text)),
      ),
      itemBuilder: (context, card) {
        final mine = card.user.id == myId;
        return RunCardView(
          key: Key('feed_card_${card.id}'),
          card: card,
          isMine: mine,
          onOpen: () => _open(card),
          onComments: () => _open(card),
          onProfile: () => context.push(userProfilePath(card.user.id)),
          onKudos: () async => tellUser(context, await vm.toggleKudos(card)),
          onMenu: (action) async {
            final blocked = await runCardMenuAction(context, ref, card, action);
            if (blocked) await vm.refresh();
          },
        );
      },
    );

    // The wall needs cards; while loading, empty or failed, the list draws those states.
    final showWall = _mode == FeedMode.discover && state.items.isNotEmpty;

    return SafeArea(
      bottom: false,
      child: Stack(
        children: [
          Positioned.fill(
            child: showWall
                ? _DiscoverWall(
                    key: const Key('feed_wall'),
                    cards: state.items,
                    myId: myId,
                    hasMore: state.hasMore && state.error == null,
                    onLoadMore: vm.loadMore,
                    onOpen: _open,
                  )
                : list,
          ),
          Positioned(
            top: 12,
            right: 12,
            child: _ModeSwitch(mode: _mode, onChanged: (m) => setState(() => _mode = m)),
          ),
        ],
      ),
    );
  }
}

/// Two icon buttons in the top-right corner: the discover wall and the list.
class _ModeSwitch extends StatelessWidget {
  const _ModeSwitch({required this.mode, required this.onChanged});

  final FeedMode mode;
  final ValueChanged<FeedMode> onChanged;

  @override
  Widget build(BuildContext context) {
    final c = context.lr;
    Widget button(FeedMode m, String label, IconData icon) {
      final on = m == mode;
      return Semantics(
        button: true,
        selected: on,
        label: label,
        excludeSemantics: true,
        child: InkWell(
          key: Key('feed_mode_${m.name}'),
          onTap: () => onChanged(m),
          borderRadius: BorderRadius.circular(14),
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 160),
            width: 44,
            height: 44,
            decoration: BoxDecoration(
              color: on ? c.accent : Colors.transparent,
              borderRadius: BorderRadius.circular(14),
            ),
            child: Icon(icon, size: 22, color: on ? c.onAccent : c.text),
          ),
        ),
      );
    }

    return Container(
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: c.surface,
        borderRadius: BorderRadius.circular(17),
        border: Border.all(color: c.line),
        boxShadow: [BoxShadow(color: c.shadow.withValues(alpha: 0.35), blurRadius: 24, offset: const Offset(0, 8))],
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          button(FeedMode.discover, 'Discover', Icons.grid_view_rounded),
          const SizedBox(width: 2),
          button(FeedMode.list, 'List', Icons.view_agenda_outlined),
        ],
      ),
    );
  }
}

// ------------------------------------------------------------------------------------------ discover wall

/// The design's packed mosaic: 15 tiles on an 8 x 9 grid of 120 x 150 px units (x, y, w, h in units). It
/// repeats downwards, one block per 15 runs.
const List<List<int>> _mosaic = [
  [0, 0, 2, 2],
  [0, 2, 2, 3],
  [0, 5, 2, 2],
  [0, 7, 2, 2],
  [2, 0, 3, 3],
  [2, 3, 2, 2],
  [4, 3, 1, 2],
  [2, 5, 3, 2],
  [2, 7, 3, 2],
  [5, 0, 2, 3],
  [7, 0, 1, 3],
  [5, 3, 3, 2],
  [5, 5, 1, 2],
  [6, 5, 2, 2],
  [5, 7, 3, 2],
];
const double _unitW = 120, _unitH = 150, _gap = 3;
const int _blockRows = 9;

/// Where the [i]th run sits on the wall.
Rect _tileRect(int i) {
  final u = _mosaic[i % _mosaic.length];
  final block = i ~/ _mosaic.length;
  final y = (u[1] + block * _blockRows) * _unitH;
  return Rect.fromLTWH(u[0] * _unitW + _gap, y + _gap, u[2] * _unitW - 2 * _gap, u[3] * _unitH - 2 * _gap);
}

/// A wall of tiles that pans in both directions. When a drag ends the nearest tile glides to the middle; tiles
/// tilt and fade a little with their distance from the middle (not with reduced motion). A minimap shows
/// where you are.
class _DiscoverWall extends StatefulWidget {
  const _DiscoverWall({
    super.key,
    required this.cards,
    required this.myId,
    required this.hasMore,
    required this.onLoadMore,
    required this.onOpen,
  });

  final List<RunCard> cards;
  final String? myId;
  final bool hasMore;
  final VoidCallback onLoadMore;
  final ValueChanged<RunCard> onOpen;

  @override
  State<_DiscoverWall> createState() => _DiscoverWallState();
}

class _DiscoverWallState extends State<_DiscoverWall> with SingleTickerProviderStateMixin {
  final TransformationController _tc = TransformationController();
  late final AnimationController _glide = AnimationController(vsync: this, duration: const Duration(milliseconds: 380));
  Animation<Matrix4>? _glideAnim;
  Size _viewport = Size.zero;
  bool _placed = false;

  @override
  void initState() {
    super.initState();
    _tc.addListener(_onMove);
    _glide.addListener(() {
      if (_glideAnim != null) _tc.value = _glideAnim!.value;
    });
  }

  @override
  void dispose() {
    _tc.removeListener(_onMove);
    _tc.dispose();
    _glide.dispose();
    super.dispose();
  }

  Size get _field {
    final n = widget.cards.length;
    var w = 0.0, h = 0.0;
    for (var i = 0; i < n; i++) {
      final r = _tileRect(i);
      w = math.max(w, r.right + _gap);
      h = math.max(h, r.bottom + _gap);
    }
    // Never smaller than the screen, so a short feed still sits in the middle.
    return Size(math.max(w, _viewport.width), math.max(h + 80, _viewport.height));
  }

  /// Offset that centres the tile area horizontally when it is narrower than the screen.
  double get _inset {
    final n = widget.cards.length;
    var w = 0.0;
    for (var i = 0; i < n; i++) {
      w = math.max(w, _tileRect(i).right + _gap);
    }
    return math.max(0, (_viewport.width - w) / 2);
  }

  Offset get _scroll {
    final t = _tc.value.getTranslation();
    return Offset(-t.x, -t.y);
  }

  void _onMove() {
    setState(() {});
    if (!widget.hasMore) return;
    final bottom = _scroll.dy + _viewport.height;
    if (_field.height - bottom < 600) widget.onLoadMore();
  }

  Matrix4 _matrixFor(Offset scroll) {
    final f = _field;
    final x = scroll.dx.clamp(0.0, math.max(0.0, f.width - _viewport.width)).toDouble();
    final y = scroll.dy.clamp(0.0, math.max(0.0, f.height - _viewport.height)).toDouble();
    return Matrix4.translationValues(-x, -y, 0);
  }

  /// Centres the tile nearest the middle of the screen.
  void _snap({required bool animate}) {
    if (widget.cards.isEmpty || _viewport == Size.zero) return;
    final mid = _scroll + Offset(_viewport.width / 2, _viewport.height / 2);
    var best = 0;
    var bestD = double.infinity;
    for (var i = 0; i < widget.cards.length; i++) {
      final d = (_tileRect(i).shift(Offset(_inset, 0)).center - mid).distance;
      if (d < bestD) {
        bestD = d;
        best = i;
      }
    }
    final target =
        _matrixFor(_tileRect(best).shift(Offset(_inset, 0)).center - Offset(_viewport.width / 2, _viewport.height / 2));
    if (!animate || MediaQuery.of(context).disableAnimations) {
      _tc.value = target;
      return;
    }
    _glideAnim = Matrix4Tween(begin: _tc.value, end: target)
        .animate(CurvedAnimation(parent: _glide, curve: Curves.easeOutCubic));
    _glide.forward(from: 0);
  }

  @override
  Widget build(BuildContext context) {
    final c = context.lr;
    final reduce = MediaQuery.of(context).disableAnimations;
    return LayoutBuilder(
      builder: (context, box) {
        _viewport = Size(box.maxWidth, box.maxHeight);
        if (!_placed) {
          _placed = true;
          // Opens on the newest run (the first tile), centred.
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (!mounted) return;
            final r = _tileRect(0).shift(Offset(_inset, 0));
            _tc.value = _matrixFor(r.center - Offset(_viewport.width / 2, _viewport.height / 2));
          });
        }
        final field = _field;
        final inset = _inset;
        final scroll = _scroll;
        final mid = scroll + Offset(_viewport.width / 2, _viewport.height / 2);

        final tiles = <Widget>[];
        for (var i = 0; i < widget.cards.length; i++) {
          final card = widget.cards[i];
          final r = _tileRect(i).shift(Offset(inset, 0));
          var tile = _Tile(
            key: Key('feed_tile_${card.id}'),
            card: card,
            index: i,
            size: r.size,
            mine: card.user.id == widget.myId,
            onTap: () => widget.onOpen(card),
          ) as Widget;
          if (!reduce) {
            final dx = r.center.dx - mid.dx, dy = r.center.dy - mid.dy;
            final dist = math.sqrt(dx * dx + dy * dy);
            final ry = (-dx / 60).clamp(-6.0, 6.0).toDouble() * math.pi / 180;
            final rx = (dy / 90).clamp(-4.0, 4.0).toDouble() * math.pi / 180;
            tile = Opacity(
              opacity: 1 - math.min(dist / 1900, 0.35),
              child: Transform(
                alignment: Alignment.center,
                transform: Matrix4.identity()
                  ..setEntry(3, 2, 1 / 800)
                  ..rotateY(ry)
                  ..rotateX(rx),
                child: tile,
              ),
            );
          }
          tiles.add(Positioned.fromRect(rect: r, child: tile));
        }

        const mmW = 58.0;
        final mmH = mmW * field.height / field.width;
        return Stack(
          children: [
            Positioned.fill(
              child: InteractiveViewer(
                transformationController: _tc,
                constrained: false,
                scaleEnabled: false,
                panAxis: PanAxis.free,
                onInteractionStart: (_) => _glide.stop(),
                onInteractionEnd: (_) => Future<void>.delayed(const Duration(milliseconds: 140), () {
                  if (mounted) _snap(animate: true);
                }),
                child: SizedBox(width: field.width, height: field.height, child: Stack(children: tiles)),
              ),
            ),
            // Fade at the bottom, under the switch and the dock.
            Positioned(
              left: 0,
              right: 0,
              bottom: 0,
              height: 110,
              child: IgnorePointer(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [c.bg.withValues(alpha: 0), c.bg.withValues(alpha: 0.85)],
                    ),
                  ),
                ),
              ),
            ),
            // The minimap only helps when there is somewhere to pan to.
            if (field.width > _viewport.width + 1 || field.height > _viewport.height + 1)
              Positioned(
                left: 12,
                top: 12,
                child: IgnorePointer(
                  child: ExcludeSemantics(
                    child: Opacity(
                      opacity: 0.92,
                      child: Container(
                        key: const Key('feed_minimap'),
                        width: mmW,
                        height: mmH,
                        decoration: BoxDecoration(
                          color: c.surface,
                          borderRadius: BorderRadius.circular(6),
                          border: Border.all(color: c.line),
                        ),
                        child: Stack(
                          children: [
                            Positioned(
                              left: scroll.dx / field.width * mmW,
                              top: scroll.dy / field.height * mmH,
                              width: _viewport.width / field.width * mmW,
                              height: _viewport.height / field.height * mmH,
                              child: Container(
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(3),
                                  border: Border.all(color: c.accent, width: 1.5),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}

/// What a tile says about a run, from the numbers the server sends (no places, no route).
({String title, String desc}) _tileText(RunCard card) {
  final status = statusText(card);
  final km = card.distanceM == null ? null : '${(card.distanceM! / 1000).toStringAsFixed(1)} km';
  String title;
  if (status != null) {
    title = status;
  } else if (card.cellsTaken > 0) {
    final from = card.takenFrom.isNotEmpty ? card.takenFrom.first.user.name : '';
    title = from.isEmpty
        ? 'Took ${card.cellsTaken} ${card.cellsTaken == 1 ? 'cell' : 'cells'}'
        : 'Took ${card.cellsTaken} ${card.cellsTaken == 1 ? 'cell' : 'cells'} from $from';
  } else if (card.loopCount > 0) {
    title = card.loopCount == 1 ? 'Closed a loop' : 'Closed ${card.loopCount} loops';
  } else if (card.cellsClaimed > 0) {
    title = '${card.cellsClaimed} new ${card.cellsClaimed == 1 ? 'cell' : 'cells'}';
  } else {
    title = km == null ? 'A run' : 'Ran $km';
  }
  final when = formatAgo(DateTime.fromMillisecondsSinceEpoch(card.startedAt));
  // The owner's own words win; the numbers stay in the description when there is none.
  if (status == null && card.title != null) title = card.title!;
  return (title: title, desc: card.description ?? '${claimedText(card)}, $when.');
}

class _Tile extends StatelessWidget {
  const _Tile({
    super.key,
    required this.card,
    required this.index,
    required this.size,
    required this.mine,
    required this.onTap,
  });

  final RunCard card;
  final int index;
  final Size size;
  final bool mine;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final c = context.lr;
    final big = size.width >= 200;
    final text = _tileText(card);
    final name = mine ? 'You' : (card.user.name.isEmpty ? 'A runner' : card.user.name);
    final fill = mine ? c.accent : c.rival;
    final tcolor = mine ? c.accentText : c.text2;
    final km = card.distanceM == null ? noValue : (card.distanceM! / 1000).toStringAsFixed(1);
    final pace = formatPaceSeconds(card.paceSecPerKm);
    // Every fourth tile shows the pace instead of the cells, when there is one.
    final stats = index % 4 == 3 && pace != noValue;

    return Semantics(
      button: true,
      label: '${text.title} by $name, $km kilometres. Opens the run.',
      excludeSemantics: true,
      child: Material(
        color: c.surface,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18), side: BorderSide(color: c.line)),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: ColoredBox(
                  color: c.map,
                  child: stats
                      ? Column(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            FittedBox(
                              child: Text(pace, style: LrText.display(big ? 60 : 40, color: tcolor, height: 0.9)),
                            ),
                            const SizedBox(height: 4),
                            Text('MIN / KM', style: LrText.label(12, color: c.muted, tracking: 0.14)),
                          ],
                        )
                      : HexCluster(card: card, fill: fill, seed: card.id.hashCode ^ index),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 9, 12, 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      text.title,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: LrText.display(big ? 26 : 19, color: c.text, tracking: 0.01, height: 1),
                    ),
                    if (big) ...[
                      const SizedBox(height: 4),
                      Text(
                        text.desc,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: LrText.body(13, color: c.text2, height: 1.35),
                      ),
                    ],
                    const SizedBox(height: 5),
                    Text.rich(
                      TextSpan(children: [
                        TextSpan(text: name, style: LrText.body(12, weight: FontWeight.w600, color: tcolor)),
                        TextSpan(text: ' · $km km', style: LrText.body(12, color: c.muted)),
                      ]),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
