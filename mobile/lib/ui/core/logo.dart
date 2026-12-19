import 'package:flutter/material.dart';

/// The Looprun mark: the hexagon runner of the app icon, on transparency. Decorative; the word LOOPRUN next to
/// it carries the name for screen readers.
class LooprunLogo extends StatelessWidget {
  const LooprunLogo({super.key, required this.size});

  final double size;

  static const asset = 'branding/app/logo.png';

  @override
  Widget build(BuildContext context) => Image.asset(
        asset,
        key: const Key('looprun_logo'),
        width: size,
        height: size,
        filterQuality: FilterQuality.medium,
        excludeFromSemantics: true,
      );
}
