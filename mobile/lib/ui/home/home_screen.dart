import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/routes.dart';
import '../../core/theme.dart';
import '../../domain/recorder/run_recorder.dart';
import '../core/dock.dart';
import '../inbox/inbox_view_model.dart';
import '../leaderboard/leaderboard_view_model.dart';
import '../run/run_view_model.dart';
import 'home_view_model.dart';

/// The frame around the four dock tabs (map, feed, board, you): the Start dock with its RUN button, crash
/// recovery, the upload ticker, and opening the result when a run finished (also after the notification's
/// Stop button).
class HomeShell extends ConsumerStatefulWidget {
  const HomeShell({super.key, required this.lane, required this.onSelectLane, required this.child});

  /// 0 map, 1 feed, 2 board, 3 you.
  final int lane;
  final ValueChanged<int> onSelectLane;
  final Widget child;

  @override
  ConsumerState<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends ConsumerState<HomeShell> {
  bool _starting = false;

  /// RUN: asks for permission and starts recording, then opens the live run screen. While a run is active
  /// the same button leads back to it.
  Future<void> _startOrOpenRun() async {
    final run = ref.read(runViewModelProvider);
    if (run.isActive || run.status == RecorderStatus.stopping) {
      context.push(recordPath);
      return;
    }
    if (_starting) return;
    setState(() => _starting = true);
    try {
      await ref.read(runViewModelProvider.notifier).start();
    } finally {
      if (mounted) setState(() => _starting = false);
    }
    if (!mounted) return;
    final after = ref.read(runViewModelProvider);
    if (after.isActive) {
      context.push(recordPath);
    } else if (after.error != null) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(after.error!)));
    }
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _checkRecovery());
  }

  /// Crash recovery: a run that was still "recording" when the app started was interrupted.
  Future<void> _checkRecovery() async {
    final vm = ref.read(homeViewModelProvider.notifier);
    final run = await vm.findUnfinishedRun();
    if (run == null || !mounted) return;
    final finish = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (ctx) => AlertDialog(
        title: const Text('Unfinished run found'),
        content: const Text(
            'Looprun stopped while you were recording. Finish this run and upload what was recorded, or discard it?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Discard')),
          FilledButton(
            key: const Key('recover_finish_button'),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Finish and upload'),
          ),
        ],
      ),
    );
    if (finish == true) {
      final queued = await vm.finishRecovered(run.id);
      if (!mounted) return;
      if (queued) {
        context.go(runResultPath(run.id));
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('That run was too short to keep.')),
        );
      }
    } else {
      await vm.discard(run.id);
    }
  }

  @override
  Widget build(BuildContext context) {
    ref.watch(uploadSyncProvider);
    ref.watch(boardRefreshProvider);
    ref.listen<String?>(runViewModelProvider.select((s) => s.finishedRunId), (previous, next) {
      if (next != null && next != previous) {
        ref.read(runViewModelProvider.notifier).acknowledge();
        // Replaces the live run screen (if open) with the result; back leads to the map.
        context.go(runResultPath(next));
      }
    });
    final run = ref.watch(runViewModelProvider);
    return Scaffold(
      backgroundColor: context.lr.bg,
      // The lanes run under the floating dock; each ends its content with dockClearance().
      extendBody: true,
      body: widget.child,
      bottomNavigationBar: LrDock(
        current: widget.lane,
        runActive: run.isActive || run.status == RecorderStatus.stopping,
        runBusy: _starting,
        onRun: _startOrOpenRun,
        onSelect: (i) {
          // Opening the board asks the server again (review B1); the other tabs keep their state.
          if (i == 2) ref.invalidate(weeklyLeaderboardProvider);
          // Back on the map: ask whether something new arrived for the bell (there is no push in Phase 1a).
          if (i == 0 && ref.exists(unreadCountProvider)) unawaited(ref.read(unreadCountProvider.notifier).refresh());
          if (i != widget.lane) widget.onSelectLane(i);
        },
      ),
    );
  }
}
