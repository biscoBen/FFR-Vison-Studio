import 'dart:convert';
import 'dart:io';
import 'package:ffr_vision_studio/services/character_config.dart';
import 'package:ffr_vision_studio/services/sephira_visions.dart';
import 'package:flutter_test/flutter_test.dart';

Map<String,dynamic> oldUnit(Map<String,dynamic> p) {
  final u=CharacterConfig.copy(p['profile'] as Map<String,dynamic>);
  u.addAll(CharacterConfig.copy(p['mrRestoration']['before'] as Map<String,dynamic>));
  u.remove('sephiraMrRevision');
  u[SephiraVisions.field]={'version':1,'preset':p['id'],'enabled':true};
  return u;
}
List<List<String>> signature(Map u,String f)=>[for(final t in u[f] as List)
  [for(final g in t as List) json.encode(g)]..sort()];

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('shipped elemental MR layouts migrate once and preserve custom edits and all other rewards', () async {
    final presets = await SephiraVisions.bundled;
    final fixture = json.decode(File('scripts/fixtures/sephira_elemental_mr_before.json').readAsStringSync()) as Map;
    for (final choice in [('lunera', 5, 1364), ('barusa', 9, 1346)]) {
      final unit = CharacterConfig.copy(Map<String, dynamic>.from(fixture['profiles'][choice.$1] as Map));
      unit[SephiraVisions.field] = {'version': 1, 'preset': choice.$1, 'enabled': true};
      unit['stats']['Attack'] = 83;
      unit['studioAcquisition'] = {'version': 1, 'location': 'mitra_shop', 'random': false, 'hideSpoilers': false};
      final before = CharacterConfig.copy(unit);
      final next = SephiraVisions.repairEquipableMr(unit, presets, strict: true);
      final expected = CharacterConfig.copy(unit);
      expected['synchro'][choice.$2][0] = ['PassiveSkill', choice.$3, -1];
      expected['sephiraMrRevision'] = 3;
      expect(next, expected);
      expect(unit, before);
      expect(identical(SephiraVisions.repairEquipableMr(next, presets, strict: true), next), isTrue);
      CharacterConfig.decode(CharacterConfig.encode(next));
      unit['synchro'][choice.$2][0] = ['PassiveSkill', 1009, -1];
      final edited = CharacterConfig.copy(unit);
      expect(() => SephiraVisions.repairEquipableMr(unit, presets, strict: true), throwsStateError);
      expect(unit, edited);
      next['synchro'][choice.$2][0] = ['PassiveSkill', 1009, -1];
      expect(identical(SephiraVisions.repairEquipableMr(next, presets, strict: true), next), isTrue);
    }
  });
  test('all original MR equipables are available through MR and retain their rank',() async {
    final presets=await SephiraVisions.bundled;
    final plan=json.decode(File('scripts/fixtures/sephira_mr_restoration_plan.json').readAsStringSync()) as Map;
    for(final row in plan['placements'] as List) {
      final teacher=row[2]==400330?'relm':row[0];
      final u=presets.singleWhere((p)=>p['id']==teacher)['profile'];
      final rank=row[0]=='minfilia' && row[2]==400240?3:row[1];
      expect(u['synchro'][rank][0],['ActiveSkill',row[2],-1]);
    }
  });
  test('remapped saved rosters migrate once while preserving stats, private recipes and acquisition',() async {
    final presets=await SephiraVisions.bundled;
    for(final current in presets.where((p)=>p['mrRestoration'] is Map)) {
      // Exercise the earlier MR-restoration migration separately from the
      // later reviewed Eiko/Mog/Mystea kit revision.
      final preset=CharacterConfig.copy(current);
      if (preset['esperKitBefore'] is Map<String,dynamic>) {
        preset['profile']=CharacterConfig.copy(preset['esperKitBefore'] as Map<String,dynamic>);
        preset.remove('kitUpdate');
      }
      if (preset['pharmacologyKitBefore'] is Map<String,dynamic>) {
        preset['profile']=CharacterConfig.copy(preset['pharmacologyKitBefore'] as Map<String,dynamic>);
        preset.remove('kitUpdate');
      }
      // Reproduce an allocation made by an older Studio. New imports must not
      // renumber tagged presets; loading an already-remapped legacy save must
      // still migrate its kit without changing that historical identity.
      final legacy=oldUnit(preset)..remove(SephiraVisions.field);
      final u=CharacterConfig.restore(legacy,presets.map((p)=>p['profile']).toList());
      u[SephiraVisions.field]={'version':1,'preset':preset['id'],'enabled':true};
      u['stats']['Attack']=77;u['studioAcquisition']={'version':1,'location':'mitra_shop','random':false,'hideSpoilers':false};
      (u['skills'] as Map).values.first['set']['Cost']=17;
      final before=CharacterConfig.copy(u);
      expect(SephiraVisions.hasRecipeUpdate(u,presets),isTrue);
      final next=SephiraVisions.repairEquipableMr(u,presets,strict:true);
      final target=CharacterConfig.restore(preset['profile'] as Map<String,dynamic>,[],replacing:u);
      for(final f in ['awakening','synchro']) {
        expect(signature(next,f),signature(target,f),reason:'${preset['id']} $f');
      }
      for(final f in before.keys.where((k)=>!['awakening','synchro','sephiraPassiveText'].contains(k))) {
        expect(next[f],before[f],reason:'${preset['id']} $f');
      }
      expect(u,before);
      expect(SephiraVisions.hasRecipeUpdate(next,[preset]),isFalse);
      if (current['kitUpdate'] is Map) {
        expect(SephiraVisions.hasRecipeUpdate(next,presets),isTrue,
            reason:'The later reviewed kit remains a separate available update.');
      }
      expect(identical(SephiraVisions.repairEquipableMr(next,presets),next),isTrue);
      next['synchro'][1][0]=['PassiveSkill',1009,-1];
      expect(identical(SephiraVisions.repairEquipableMr(next,presets),next),isTrue);
      CharacterConfig.decode(CharacterConfig.encode(next));
    }
  });
  test('edited MR and overfilled awakening tiers remain intact with clear conflicts',() async {
    final presets=await SephiraVisions.bundled;
    final p=presets.singleWhere((p)=>p['id']=='christine');final u=oldUnit(p);
    u['synchro'][5][0]=['PassiveSkill',1009,-1];
    expect(identical(SephiraVisions.repairEquipableMr(u,presets),u),isTrue);
    expect(()=>SephiraVisions.repairEquipableMr(u,presets,strict:true),throwsA(isA<StateError>().having((e)=>e.message,'message',contains('MR5 was edited'))));
    final full=oldUnit(presets.singleWhere((p)=>p['id']=='barusa'));
    var id=220010;
    for(final t in full['awakening'] as List) {
      while((t as List).length<8) { t.add(['ActiveSkill',id,-1]);id+=10; }
    }
    final before=CharacterConfig.copy(full);
    expect(identical(SephiraVisions.repairEquipableMr(full,presets),full),isTrue);
    expect(()=>SephiraVisions.repairEquipableMr(full,presets,strict:true),throwsA(isA<StateError>().having((e)=>e.message,'message',contains('awakening slot'))));
    expect(full,before);
  });
  test('an older awakening revision receives its old bonuses before the MR restoration',() async {
    final presets=await SephiraVisions.bundled;final p=presets.singleWhere((p)=>p['id']=='christine');
    final old=oldUnit(p);old['sephiraRecipe']=6;
    old['awakening']=[for(final tier in old['awakening'] as List) [for(final g in tier as List) if(g[0]!='PassiveSkill') g]];
    old['synchro'][2][0][2]=77;
    final next=SephiraVisions.updateProgression(old,p);
    expect(next['sephiraRecipe'],7);expect(next['sephiraMrRevision'],1);
    expect(next['synchro'][5][0],['ActiveSkill',400630,-1]);
    expect(next['synchro'][2][0][2],77);
  });
  test('Libra swaps migrate the shipped roster and retain remapped custom skill IDs',() async {
    final presets=await SephiraVisions.bundled;
    final fixture=json.decode(File('scripts/fixtures/sephira_mr_layout_before.json').readAsStringSync()) as Map;
    for (final entry in fixture.entries) {
      final p=presets.singleWhere((p)=>p['id']==entry.key);
      final u=CharacterConfig.copy(Map<String,dynamic>.from(entry.value['profile'] as Map));
      u[SephiraVisions.field]={'version':1,'preset':entry.key,'enabled':true};
      u['stats']['Attack']=79;
      u['studioAcquisition']={'version':1,'location':'mitra_shop','random':false,'hideSpoilers':false};
      if (entry.key=='trance_terra') {
        final source=(u['skills'] as Map).entries.singleWhere((s)=>s.value['from']==505540).key;
        final remapped=CharacterConfig.skillBase(u['id'] as int)+99;
        u['skills'][remapped.toString()]=(u['skills'] as Map).remove(source);
        u['skills'][remapped.toString()]['set']['Cost']=19;
        for (final g in u['awakening'][2] as List) {
          if (g[0]=='ActiveSkill' && g[1].toString()==source) g[1]=remapped;
        }
      }
      final before=CharacterConfig.copy(u);
      final next=SephiraVisions.repairEquipableMr(u,presets,strict:true);
      for (final f in before.keys.where((k)=>!['awakening','synchro','sephiraMrRevision','sephiraPassiveText'].contains(k))) {
        expect(next[f],before[f],reason:'${entry.key} $f');
      }
      expect(signature(next,'synchro'),signature(p['profile'],'synchro'));
      if (entry.key=='trance_terra') expect(next['awakening'][3],contains(equals(['ActiveSkill',CharacterConfig.skillBase(u['id'] as int)+99,-1])));
      if (entry.key=='primm') expect(next['sephiraPassiveText']['1526']['name'],'Imbue Earth');
      expect(u,before);
      final again=SephiraVisions.repairEquipableMr(next,presets,strict:true);
      expect(identical(again,next),isTrue);
    }
  });
  test('a full Terra target tier cannot partially apply either MR migration step',() async {
    final presets=await SephiraVisions.bundled;
    final p=presets.singleWhere((p)=>p['id']=='trance_terra');
    final u=oldUnit(p);
    while ((u['awakening'][3] as List).length<8) {
      (u['awakening'][3] as List).add(['ActiveSkill',210220,-1]);
    }
    final before=CharacterConfig.copy(u);
    expect(identical(SephiraVisions.repairEquipableMr(u,presets),u),isTrue);
    expect(()=>SephiraVisions.repairEquipableMr(u,presets,strict:true),throwsStateError);
    expect(u,before);
  });

  test('Folka swaps MR7 and MR9 atomically without changing permanent AP or Spirit',() async {
    final presets=await SephiraVisions.bundled;
    final preset=presets.singleWhere((p)=>p['id']=='folka');
    final unit=oldUnit(preset);
    unit['synchro'][9][1][2]=73;
    final before=CharacterConfig.copy(unit);
    final expected=CharacterConfig.copy(unit);
    expected['synchro'][7][0]=['PassiveSkill',1367,-1];
    expected['synchro'][9][0]=['PassiveSkill',1348,-1];
    expected['sephiraMrRevision']=1;
    final next=SephiraVisions.repairEquipableMr(unit,presets,strict:true);
    expect(next,expected);
    expect(unit,before);
    CharacterConfig.decode(CharacterConfig.encode(next));
    for (final rank in [7,9]) {
      final changed=oldUnit(preset);
      changed['synchro'][rank][0]=['PassiveSkill',1009,-1];
      final snapshot=CharacterConfig.copy(changed);
      expect(identical(SephiraVisions.repairEquipableMr(changed,presets),changed),isTrue);
      expect(()=>SephiraVisions.repairEquipableMr(changed,presets,strict:true),throwsA(
          isA<StateError>().having((e)=>e.message,'message',contains('MR$rank was edited'))));
      expect(changed,snapshot);
    }
    next['synchro'][7][0]=['PassiveSkill',1009,-1];
    expect(identical(SephiraVisions.repairEquipableMr(next,presets,strict:true),next),isTrue);
  });
  test('Relm swaps MP Stroll and Mimic into MR while retaining both awakening bonuses',() async {
    final presets=await SephiraVisions.bundled;
    final p=presets.singleWhere((p)=>p['id']=='relm');
    final legacy=oldUnit(p)..remove(SephiraVisions.field);
    final u=CharacterConfig.restore(legacy,presets.map((p)=>p['profile']).toList());
    u[SephiraVisions.field]={'version':1,'preset':'relm','enabled':true};
    u['stats']['Magic']=91;
    (u['skills'] as Map).values.first['set']['Cost']=23;
    final before=CharacterConfig.copy(u);
    final next=SephiraVisions.repairEquipableMr(u,presets,strict:true);
    expect(next['synchro'][5],[['PassiveSkill',1307,-1]]);
    expect(next['synchro'][9],[['ActiveSkill',400330,-1],
      ['BaseParameter',11,8],['MasterSkill',u['master']['id'],-1]]);
    expect(next['awakening'][3],[['ActiveSkill',220330,-1],
      ['ActiveSkill',CharacterConfig.skillBase(u['id'] as int)+21,-1],
      ['PassiveSkill',1280,-1],['PassiveSkill',1279,-1]]);
    for(final f in before.keys.where((k)=>!['awakening','synchro','sephiraMrRevision'].contains(k))) {
      expect(next[f],before[f],reason:f);
    }
    expect(u,before);
    expect(SephiraVisions.hasRecipeUpdate(next,presets),isFalse);
    expect(identical(SephiraVisions.repairEquipableMr(next,presets),next),isTrue);
    CharacterConfig.decode(CharacterConfig.encode(next));
  });
  test('Relm edited MR5 or MR9 cannot partially apply the swap',() async {
    final presets=await SephiraVisions.bundled;
    final p=presets.singleWhere((p)=>p['id']=='relm');
    for(final rank in [5,9]) {
      final u=oldUnit(p);
      u['synchro'][rank][0]=['PassiveSkill',1009,-1];
      final before=CharacterConfig.copy(u);
      expect(identical(SephiraVisions.repairEquipableMr(u,presets),u),isTrue);
      expect(()=>SephiraVisions.repairEquipableMr(u,presets,strict:true),
        throwsA(isA<StateError>().having((e)=>e.message,'message',contains('MR$rank was edited'))));
      expect(u,before);
    }
  });
  test('Lunera replaces MR9 Mimic with Auto-Haste once, retaining edits, AP and Spirit',() async {
    final presets=await SephiraVisions.bundled;
    final fixture=json.decode(File('scripts/fixtures/sephira_mr_layout_before.json').readAsStringSync()) as Map;
    final u=CharacterConfig.copy(Map<String,dynamic>.from(fixture['lunera']['profile'] as Map));
    u[SephiraVisions.field]={'version':1,'preset':'lunera','enabled':true};
    u['stats']['Attack']=87;
    (u['skills'] as Map).values.first['set']['Cost']=19;
    final before=CharacterConfig.copy(u);
    final next=SephiraVisions.repairEquipableMr(u,presets,strict:true);
    expect(next['synchro'][9],[['PassiveSkill',1074,-1],
      ['BaseParameter',11,8],['MasterSkill',u['master']['id'],-1]]);
    for(final f in before.keys.where((k)=>!['synchro','sephiraMrRevision'].contains(k))) {
      expect(next[f],before[f],reason:f);
    }
    expect(u,before);
    expect(SephiraVisions.hasRecipeUpdate(next,presets),isFalse);
    expect(identical(SephiraVisions.repairEquipableMr(next,presets),next),isTrue);
    CharacterConfig.decode(CharacterConfig.encode(next));
    u['synchro'][9][0]=['PassiveSkill',1009,-1];
    final edited=CharacterConfig.copy(u);
    expect(identical(SephiraVisions.repairEquipableMr(u,presets),u),isTrue);
    expect(()=>SephiraVisions.repairEquipableMr(u,presets,strict:true),throwsStateError);
    expect(u,edited);
  });
}
