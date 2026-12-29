import 'dart:io';

import 'package:ffr_vision_studio/design/anim_viewer.dart';
import 'package:ffr_vision_studio/design/theme.dart';
import 'package:ffr_vision_studio/screens/add_unit_dialog.dart';
import 'package:ffr_vision_studio/screens/home_screen.dart';
import 'package:ffr_vision_studio/screens/party_portrait.dart';
import 'package:ffr_vision_studio/screens/unit_screen.dart';
import 'package:ffr_vision_studio/services/acquisition.dart';
import 'package:ffr_vision_studio/services/bundled_features.dart';
import 'package:ffr_vision_studio/services/character_config.dart';
import 'package:ffr_vision_studio/services/crystal_fina.dart';
import 'package:ffr_vision_studio/services/paths.dart';
import 'package:ffr_vision_studio/state/app_state.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'character_config_test.dart' show ConfigApi, profile, clone;

const fina = <String, dynamic>{
  'id': 1003,
  'party': {'version': 1, 'id': 1003},
  'key': 'party_1003',
  'en': 'Fina',
  'jp': 'フィーナ',
};
const saved = <String, dynamic>{
  ...fina,
  'battleVoice': 1008,
  'overworld': {'version': 1, 'model': 'native_party_1002'},
};
const intro = <String, dynamic>{...saved, 'ffbe': CrystalFina.introSprite};

class FinaApi extends ConfigApi {
  FinaApi(super.roster);

  @override
  Future<JsonMap> partyCharacter(int id) async {
    expect(id, 1003);
    return CharacterConfig.copy(fina);
  }

  @override
  Future<List<dynamic>> ffbeUnits() async => [];

  @override
  Future<void> saveCrystalCave(bool value) async => expect(value, isFalse);
}

void main() {
  late FinaApi api;
  late AppState app;
  late Directory temp;

  setUp(() {
    temp = Directory.systemTemp.createTempSync('party-fina-');
    api = FinaApi([clone(saved)]);
    app =
        AppState(
            hostBase: 'http://unused',
            appPaths: AppPaths.at(temp.path),
            bundledFeatures: BundledFeatures(
              readAsset: (path) async => File(path).readAsBytesSync(),
            ),
          )
          ..api = api
          ..units = clone(api.roster) as List
          ..selectedKey = 'party_1003';
  });

  tearDown(() {
    app.dispose();
    temp.deleteSync(recursive: true);
  });

  test('only a marked Fina party override selects the intro look', () {
    final legacy = {...saved, 'ffbe': profile()['ffbe']};
    expect(CrystalFina.introSprite, {
      ...profile()['ffbe'] as Map,
      'partyLook': 'fina_intro',
    });
    expect(CrystalFina.isPartyIntro(legacy), isFalse);
    expect(CharacterConfig.decode(CharacterConfig.encode(legacy)), legacy);
    final roster = [profile(), intro];
    final loaded = CharacterConfig.decodeAll(CharacterConfig.encodeAll(roster));
    final targets = CharacterConfig.targets(loaded, [legacy, profile()]);
    expect(targets.last, legacy);
    expect(
      CharacterConfig.restoreAll(loaded, [legacy, profile()], targets).last,
      intro,
    );
    expect(CrystalFina.instantiate(profile(), [intro])['id'], 13503);
    expect(CrystalFina.isPartyIntro(profile()), isFalse);

    for (final patch in [
      {'partyLook': null},
      {'partyLook': 'unexpected'},
      {'id': '7'},
      {'base': '7'},
      {'source': 'FFBE'},
      {'dir': 'units/custom/other'},
      {'baseForm': CrystalFina.spriteId},
      {'baseDir': null},
    ]) {
      expect(
        () => CharacterConfig.validate({
          ...saved,
          'ffbe': {...CrystalFina.introSprite, ...patch},
        }),
        throwsFormatException,
        reason: patch.toString(),
      );
    }
    for (final other in [
      profile(),
      {
        'id': 1006,
        'key': 'party_1006',
        'party': {'version': 1, 'id': 1006},
        'en': 'Dark Fina',
        'jp': '魔人フィーナ',
      },
    ]) {
      expect(
        () => CharacterConfig.validate({
          ...other,
          'ffbe': CrystalFina.introSprite,
        }),
        throwsFormatException,
      );
    }
  });

  test(
    'legacy cave edits do not assign an acquisition to party Fina',
    () async {
      api.roster = [profile(), clone(intro)];
      app.units = clone(api.roster) as List;
      app.crystalCave = true;
      await app.updateAcquisitionCave(
        app.acquisitionLocations.cave('crystal_cave')!,
      );
      expect(api.roster.first[Acquisition.field]['location'], 'crystal_cave');
      expect(api.roster.last, intro);
      expect(
        CharacterConfig.decode(
          CharacterConfig.encode(api.roster.last as JsonMap),
        ),
        intro,
      );
    },
  );

  Future<void> show(WidgetTester tester, Widget page) async {
    tester.view.physicalSize = const Size(1400, 1040);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      ChangeNotifierProvider.value(
        value: app,
        child: MaterialApp(
          theme: Guide.theme(),
          home: Scaffold(body: page),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  Future<void> choose(WidgetTester tester, String label) async {
    final previous = api.saves;
    await tester.tap(find.text(label));
    for (var i = 0; i < 100 && api.saves == previous; i++) {
      await tester.pump();
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 10)),
      );
    }
    await tester.pumpAndSettle();
    expect(api.saves, previous + 1, reason: app.notice);
    expect(api.preparations, isEmpty);
    expect(tester.takeException(), isNull);
  }

  testWidgets(
    'Fina picker offers both looks, keeps voice and walking, reverts battle only',
    (tester) async {
      await show(tester, const UnitScreen());
      await tester.tap(find.text('Change battle model'));
      await tester.pumpAndSettle();
      expect(find.text('Crystal Fina'), findsOneWidget);
      await tester.tap(find.text(CrystalFina.introName));
      await tester.pumpAndSettle();
      expect(find.byType(FinaIntroPreview), findsOneWidget);
      expect(
        find.textContaining(
          'At low HP, she sits and breathes gently. When knocked out, she falls and lies still.',
        ),
        findsOneWidget,
      );
      expect(find.byType(AnimViewer), findsNothing);
      expect(api.saves, 0);
      await choose(tester, 'USE THIS MODEL');
      expect(find.byType(AddUnitDialog), findsNothing);
      expect(find.byType(FinaIntroPreview), findsOneWidget);
      expect(find.byType(AnimViewer), findsNothing);
      expect(api.roster.single, intro);
      expect(app.hasCrystalFina, isFalse);

      await tester.tap(find.text('Revert to original'));
      await tester.pumpAndSettle();
      await choose(tester, 'Revert battle only');
      expect(api.roster.single, saved);
      expect(find.byType(FinaIntroPreview), findsNothing);
      await choose(tester, 'Use ${CrystalFina.introName}');
      expect(api.roster.single, intro);

      await show(tester, const HomeScreen());
      expect(find.text(CrystalFina.introName), findsOneWidget);
      expect(
        tester.widget<PartyPortrait>(find.byType(PartyPortrait)).characterId,
        1003,
      );
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'the party choice stays out of other slots and the vision picker',
    (tester) async {
      app.hostIndex = {'units': <JsonMap>[]};
      for (final dialog in [
        const AddUnitDialog(),
        const AddUnitDialog(replaceVisionId: 13110),
        const AddUnitDialog(replacePartyId: 1006),
        const AddUnitDialog(replacePartyId: 1003),
      ]) {
        await show(tester, KeyedSubtree(key: UniqueKey(), child: dialog));
        expect(
          find.text(CrystalFina.introName),
          dialog.replacePartyId == 1003 ? findsOneWidget : findsNothing,
        );
        expect(find.text('Crystal Fina'), findsOneWidget);
      }
      expect(api.saves, 0);
    },
  );
}
