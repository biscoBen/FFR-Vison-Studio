import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../design/theme.dart';
import '../design/widgets.dart';
import '../services/crystal_fina.dart';
import '../state/app_state.dart';
import 'character_config_buttons.dart';
import 'native_vision_dialog.dart';
import 'party_portrait.dart';
import 'remove_unit_dialog.dart';
import 'unit_anim_pane.dart';
import 'overworld_anim_pane.dart';
import '../services/overworld_appearance.dart';
import '../services/battle_voice.dart';
import 'battle_voice_dialog.dart';

class PartyCharacterScreen extends StatelessWidget {
  const PartyCharacterScreen({super.key, required this.unit});
  final Map<String, dynamic> unit;
  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    final intro = CrystalFina.isPartyIntro(unit);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Band('${unit['en']} · appearance', color: Guide.blue),
        Expanded(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (intro)
                  const FinaIntroPreview()
                else if (unit['ffbe'] != null)
                  SizedBox(
                    width: 360,
                    child: UnitAnimPane(unit: unit, height: 260),
                  )
                else
                  Padding(
                    padding: const EdgeInsets.all(30),
                    child: PartyPortrait(characterId: unit['id'] as int, width: 96, height: 96),
                  ),
                const SizedBox(height: 16),
                if (!intro) ...[
                  Text(
                    unit['ffbe'] == null
                        ? 'Original battle model'
                        : 'Replacement battle model · FFBE ${unit['ffbe']['id']}',
                    style: Guide.h2(),
                  ),
                  const SizedBox(height: 12),
                ],
                Text(
                  'Choose battle and walking appearances independently. Walking choices include field idle; cutscenes use the original character. Abilities, equipment and progression keep ${unit['en']}’s original configuration.',
                  style: Guide.text(),
                ),
                const SizedBox(height: 16),
                Wrap(
                  spacing: 12,
                  runSpacing: 12,
                  children: [
                    GuideButton(
                      'Change battle model',
                      onPressed: app.building
                          ? null
                          : () => showPartyModel(context, unit['id'] as int),
                    ),
                    if (unit['id'] == CrystalFina.partyId && !intro)
                      GuideButton(
                        'Use ${CrystalFina.introName}',
                        onPressed: app.building ? null : () async {
                          try {
                            await app.editPartyCharacter(CrystalFina.partyId,
                                appearance: const {'ffbe': CrystalFina.introSprite});
                          } catch (e) {
                            app.showNotice('Could not change Fina’s battle model: $e');
                          }
                        },
                      ),
                    GuideButton(
                      'Revert to original',
                      danger: true,
                      onPressed: app.building
                          ? null
                          : () => confirmRemove(context, app, unit),
                    ),
                  ],
                ),
                const SizedBox(height: 20),
                Text('Battle voice · ${BattleVoice.name(unit)}', style: Guide.h2()),
                const SizedBox(height: 12),
                Wrap(spacing: 12, runSpacing: 12, children: [
                  GuideButton('Change battle voice', onPressed: app.building ? null : () => showBattleVoice(context, unit)),
                  if (unit['battleVoice'] != null) GuideButton('Revert battle voice', danger: true,
                    onPressed: app.building ? null : () async {
                      try { await app.editPartyCharacter(unit['id'] as int, clearVoice: true); }
                      catch (e) { app.showNotice('Could not revert battle voice: $e'); }
                    }),
                ]),
                const SizedBox(height: 20),
                Text('Overworld appearance', style: Guide.h2()),
                const SizedBox(height: 12),
                if (unit['overworld'] != null) ...[
                  SizedBox(width: 360, child: OverworldAppearance.nativeId(unit['overworld']['model'] as String) != null
                    ? NativeOverworldPreview(model: unit['overworld']['model'] as String)
                    : OverworldAnimPane(model: unit['overworld']['model'] as String)),
                  const SizedBox(height: 12),
                  Text(OverworldAppearance.data(unit['overworld']['model'] as String)['name'] as String, style: Guide.text()),
                ] else Text('Original walking model', style: Guide.text()),
                const SizedBox(height: 12),
                Wrap(spacing: 12, runSpacing: 12, children: [
                  GuideButton('Edit overworld appearance', onPressed: app.building ? null : () => showOverworldModel(context, unit['id'] as int)),
                  if (unit['overworld'] != null) GuideButton('Revert overworld appearance', danger: true,
                    onPressed: app.building ? null : () async {
                      try { await app.editPartyCharacter(unit['id'] as int, clearOverworld: true); }
                      catch (e) { app.showNotice('Could not revert overworld appearance: $e'); }
                    }),
                ]),
                const SizedBox(height: 20),
                Text(
                  'Install from the main page to apply your choice to the game.',
                  style: Guide.small(),
                ),
              ],
            ),
          ),
        ),
        const CharacterConfigButtons(),
      ],
    );
  }
}
