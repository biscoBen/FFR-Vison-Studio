import 'package:flutter/material.dart';

import '../design/theme.dart';
import '../services/crystal_fina.dart';

/// Classic FFBE forms matched to the original party, independent of replacement
/// battle models. These small portraits work without downloading sprite packs.
const partyPortraitForms = <int, String>{
  1001: '100000107', // Rain
  1002: '100000207', // Lasswell
  1003: '100000307', // Fina
  1004: '100000507', // Lid
  1005: '100000407', // Nichol
  1006: '100000317', // Dark Fina
  1007: '100000707', // Jake
  1008: '100000607', // Sakura
};

class PartyPortrait extends StatelessWidget {
  const PartyPortrait({
    super.key,
    required this.characterId,
    required this.width,
    required this.height,
  });
  final int characterId;
  final double width;
  final double height;

  @override
  Widget build(BuildContext context) => Image.asset(
    'assets/party_portraits/${partyPortraitForms[characterId]}.png',
    width: width,
    height: height,
    fit: BoxFit.contain,
    filterQuality: FilterQuality.none,
  );
}

/// The intro model is assembled from the prepared game at build time.
/// The bundled Crystal Fina animation would show a different battle model.
class FinaIntroPreview extends StatelessWidget {
  const FinaIntroPreview({super.key});

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    mainAxisSize: MainAxisSize.min,
    children: [
      const PartyPortrait(characterId: CrystalFina.partyId, width: 96, height: 96),
      const SizedBox(height: 16),
      Text(CrystalFina.introName, style: Guide.h2()),
      const SizedBox(height: 8),
      Text('Fina fights without the crystal shell and uses her casting gestures to attack. At low HP, she sits and breathes gently. When knocked out, she falls and lies still.', style: Guide.text()),
      const SizedBox(height: 8),
      Text('Fina’s portrait is shown here. Build and install to see the battle animations in game.', style: Guide.small()),
    ],
  );
}
