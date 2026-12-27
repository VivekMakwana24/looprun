import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/routes.dart';
import '../../core/theme.dart';
import '../battles/battles_view_model.dart';
import '../core/widgets.dart';
import '../leaderboard/leaderboard_screen.dart';

/// Dock tab BOARD (design board 06): THE BOARD title, a banner into rivals and battles, the lane-up card and
/// the ranking. The feed has its own dock tab now; rivals open as their own page from the banner.
class BoardScreen extends StatelessWidget {
  const BoardScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return const LeaderboardScreen(banner: RivalsBanner());
  }
}

/// "3 rivals took cells from you / See the battles and take them back", opening the battles page.
class RivalsBanner extends ConsumerWidget {
  const RivalsBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final c = context.lr;
    final overview = ref.watch(battlesViewModelProvider.select((s) => s.overview));
    final takers = overview?.rivalry.rivals.where((r) => r.lost > 0).length ?? 0;
    final title = takers == 0
        ? 'Rivals and battles'
        : (takers == 1 ? '1 rival took cells from you' : '$takers rivals took cells from you');
    final subtitle = takers == 0 ? 'Cells taken and lost in the last 7 days' : 'See the battles and take them back';
    return LrBox(
      key: const Key('rivals_banner'),
      onTap: () => context.push(battlesPath),
      semanticLabel: '$title. $subtitle',
      color: c.surface,
      borderColor: c.line,
      radius: 20,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      alignment: null,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 40),
        child: Row(
          children: [
            Container(
              width: 36,
              height: 36,
              decoration: BoxDecoration(color: c.rival, borderRadius: BorderRadius.circular(12)),
              child: Icon(Icons.swap_horiz, size: 22, color: c.onAccent),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(title, style: LrText.body(15, weight: FontWeight.w600, color: c.text)),
                  const SizedBox(height: 2),
                  Text(subtitle, style: LrText.body(13, color: c.muted)),
                ],
              ),
            ),
            Icon(Icons.chevron_right, size: 20, color: c.muted),
          ],
        ),
      ),
    );
  }
}
