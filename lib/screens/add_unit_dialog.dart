import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'dart:typed_data';

import '../design/anim_viewer.dart';
import '../design/theme.dart';
import '../design/widgets.dart';
import '../state/app_state.dart';
import '../state/catalog_helpers.dart';
import '../services/crystal_fina.dart';
import '../services/sephira_visions.dart';
import '../services/overworld_appearance.dart';
import 'overworld_anim_pane.dart';
import 'party_portrait.dart';

Future<void> showAddUnit(BuildContext context) => showDialog<void>(context: context, builder: (_) => const AddUnitDialog());

/// Pick a Brave Exvius unit. Picking one fetches its sprites (a small download) so the look can be previewed here.
class AddUnitDialog extends StatefulWidget {
  const AddUnitDialog({super.key, this.replaceVisionId, this.replacePartyId, this.replaceOverworldId});
  final int? replaceVisionId;
  final int? replacePartyId;
  final int? replaceOverworldId;
  bool get overworld => replaceOverworldId != null;
  bool get replacing => replaceVisionId != null || replacePartyId != null || overworld;
  @override
  State<AddUnitDialog> createState() => _AddUnitDialogState();
}

class _AddUnitDialogState extends State<AddUnitDialog> {
  // A local choice, never a catalog ID to fetch or a vision to add.
  static const _intro = <String, dynamic>{
    'id': 'party.fina_intro', 'name': CrystalFina.introName,
    'packs': [CrystalFina.spriteId],
  };
  List<Map<String, dynamic>> list = [];
  Map<String, dynamic>? sel;
  Map<String, dynamic>? detail;
  String q = '';
  String form = '';
  final name = TextEditingController();
  bool busy = false;
  bool loadingAssets = false;
  String? step;
  String? err;
  int _pickSeq = 0;

  @override
  void initState() {
    super.initState();
    if (widget.overworld) { list = OverworldAppearance.entries; return; }
    final bundled = [
      if (widget.replacePartyId == CrystalFina.partyId) _intro,
      Map<String, dynamic>.from(CrystalFina.entry),
    ];
    final app = context.read<AppState>();
    final hosted = (app.hostIndex?['units'] as List?)?.cast<Map<String, dynamic>>();
    if (hosted != null) {
      final named = hosted.where((u) => (u['name'] ?? '').toString().isNotEmpty).toList()
        ..sort((x, y) { final a = x['hasSprites'] == true ? 0 : 1, b = y['hasSprites'] == true ? 0 : 1; return a != b ? a - b : x['name'].toString().toLowerCase().compareTo(y['name'].toString().toLowerCase()); });
      list = [...bundled, ...named];
    } else {
      list = bundled;
      app.api!.ffbeUnits().then((l) { if (mounted) { setState(() => list = [...bundled, ...l.cast<Map<String, dynamic>>()]); } }).catchError((e) { if (mounted) { setState(() => err = e.toString()); } });
    }
  }

  /// Select a unit: read its record, pick the best look that has a sprite pack, fetch that pack, then show the animations.
  Future<void> pick(Map<String, dynamic> u) async {
    final seq = ++_pickSeq;
    setState(() { sel = u; detail = null; err = null; loadingAssets = true; });
    final app = context.read<AppState>();
    try {
      if (widget.overworld) {
        final d = OverworldAppearance.detailFor(u['id'] as String);
        setState(() { detail = d; form = d['maxForm'] as String; name.text = d['name'] as String; });
        return;
      }
      if (u == _intro) {
        setState(() { detail = u; form = CrystalFina.spriteId; });
        return;
      }
      if (u['bundledPreset'] == CrystalFina.presetId) {
        await app.features.ensureUnitAssets(app.paths);
        final d = await app.features.detail();
        if (!mounted || seq != _pickSeq) { return; }
        final saved = app.units.cast<Map<String, dynamic>>().where((unit) =>
            unit['native'] == null && unit['party'] == null && CrystalFina.matches(unit) &&
            !SephiraVisions.included(unit)).firstOrNull;
        if (!widget.replacing && saved != null) {
          d['name'] = saved['en'];
          d['ffrStats'] = saved['stats'];
        }
        setState(() { detail = d; form = CrystalFina.spriteId; name.text = d['name'] as String; });
        return;
      }
      var d = await app.api!.ffbeUnit(u['id'] as String);
      if (!mounted || seq != _pickSeq) return;
      final forms = (d['forms'] as Map?)?.keys.map((k) => k.toString()).toList() ?? [];
      final packs = ((u['packs'] as List?) ?? []).map((e) => e.toString()).toSet();
      final prefer = forms.where(packs.contains).toList();
      final plain = prefer.where((x) => ((d['forms'] as Map?)?[x] as Map?)?['shift'] == null).toList(); // the base look first; Brave Shift / SLB are a choice
      final f = plain.isNotEmpty ? plain.last : prefer.isNotEmpty ? prefer.last : (d['maxForm']?.toString() ?? u['id'] as String);
      setState(() { detail = d; form = f; name.text = (d['name'] as String?) ?? (u['name'] as String? ?? ''); });
      if (packs.contains(f)) {
        await app.prepareUnitPreview(u['id'] as String, f);
        if (!mounted || seq != _pickSeq) return;
        final base = ((d['forms'] as Map?)?[f] as Map?)?['shift']?['base']?.toString();
        if (base != null && packs.contains(base)) await app.prepareUnitPreview(u['id'] as String, base); // a shifted look borrows its victory from the base form
        if (!mounted || seq != _pickSeq) return;
        d = await app.api!.ffbeUnit(u['id'] as String); // now with the animation list for the fetched look
        if (!mounted || seq != _pickSeq) return;
        setState(() => detail = d);
      }
    } catch (e) {
      if (mounted && seq == _pickSeq) setState(() => err = e.toString());
    } finally {
      if (seq == _pickSeq && mounted) setState(() => loadingAssets = false);
    }
  }

  /// Switching the look fetches that look's sprites too.
  Future<void> setForm(String f) async {
    if (widget.overworld) { return; }
    final app = context.read<AppState>();
    final picked = sel!;
    if (picked['bundledPreset'] == CrystalFina.presetId) return;
    final packs = ((picked['packs'] as List?) ?? []).map((e) => e.toString()).toSet();
    final seq = ++_pickSeq;
    setState(() { form = f; loadingAssets = packs.contains(f); });
    if (!packs.contains(f)) return;
    try {
      await app.prepareUnitPreview(picked['id'] as String, f);
      if (!mounted || seq != _pickSeq) return;
      final base = ((detail?['forms'] as Map?)?[f] as Map?)?['shift']?['base']?.toString();
      if (base != null && packs.contains(base)) await app.prepareUnitPreview(picked['id'] as String, base);
      if (!mounted || seq != _pickSeq) return;
      final d = await app.api!.ffbeUnit(picked['id'] as String);
      if (mounted && seq == _pickSeq) setState(() => detail = d);
    } catch (e) {
      if (mounted && seq == _pickSeq) setState(() => err = e.toString());
    } finally {
      if (seq == _pickSeq && mounted) setState(() => loadingAssets = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    final s = q.trim().toLowerCase();
    final shown = s.isEmpty ? list : list.where((u) => (u['name'] ?? '').toString().toLowerCase().contains(s) || (u['jpname'] ?? '').toString().contains(s) || (u['id'] ?? '').toString().startsWith(s) || (u['ffbeId'] ?? '').toString().startsWith(s)).toList();
    final inMod = app.units.cast<Map>().where(SephiraVisions.included).map((u) => u['ffbe']?['base']?.toString()).toSet();
    final packs = sel == null ? <String>{} : ((sel!['packs'] as List?) ?? []).map((e) => e.toString()).toSet();
    final hasPack = packs.contains(form);
    final bundled = sel?['bundledPreset'] == CrystalFina.presetId;
    final alreadyIncluded = bundled ? app.hasCrystalFina : sel != null && inMod.contains(sel!['id']?.toString());
    return Dialog(
      backgroundColor: Colors.transparent,
      insetPadding: const EdgeInsets.all(32),
      child: Paper(
        width: 940,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Band(widget.overworld ? 'Choose an overworld appearance' : !widget.replacing ? 'Add a unit' : 'Choose a replacement model'),
          Padding(
            padding: const EdgeInsets.all(16),
            child: SizedBox(
              height: 560,
              child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    TextField(autofocus: true, decoration: InputDecoration(hintText: 'Search by name', suffixText: '${list.length} units'), onChanged: (v) => setState(() => q = v), onSubmitted: (_) { if (shown.isNotEmpty) pick(shown.first); }),
                    const SizedBox(height: 8),
                    Expanded(
                      child: Box(
                        padding: EdgeInsets.zero,
                        child: ListView.builder(
                          itemCount: shown.length,
                          itemBuilder: (_, i) {
                            final u = shown[i];
                            final has = u['hasSprites'] == true || ((u['packs'] as List?)?.isNotEmpty ?? false);
                            final here = u == _intro ? app.units.cast<Map>().any(CrystalFina.isPartyIntro)
                                : u['bundledPreset'] == CrystalFina.presetId ? app.hasCrystalFina : inMod.contains(u['id']?.toString());
                            final active = sel?['id'] == u['id'];
                            return Material(
                              color: active ? Guide.paper3 : (i.isOdd ? Guide.paper2 : Guide.paper),
                              child: InkWell(
                                key: widget.overworld ? ValueKey('field-choice-${u['id']}') : null,
                                onTap: () => pick(u),
                                child: Padding(
                                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
                                  child: Row(children: [
                                    Frame(padding: 1, width: 1, child: SizedBox(width: 44, height: 30, child: u == _intro
                                        ? const PartyPortrait(characterId: CrystalFina.partyId, width: 44, height: 30)
                                        : widget.overworld ? _fieldIcon(u['id'] as String) : u['iconForm'] != null ? _icon(app, u['iconForm'].toString()) : const SizedBox.shrink())),
                                    const SizedBox(width: 8),
                                    Expanded(
                                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                                        Text((u['name'] ?? u['jpname'] ?? u['id']).toString(), style: Guide.strong(has ? Guide.ink : Guide.inkFaint), maxLines: 1, overflow: TextOverflow.ellipsis),
                                        Text(u == _intro ? 'Opening scene · Battle only' : widget.overworld ? '${OverworldAppearance.nativeId(u['id'] as String) != null ? 'Resonance' : 'FFBE'} · ${u['directions']}-way' : '${u['bundledPreset'] == CrystalFina.presetId ? 'Bundled custom · NV' : rarityRange(u['rarity_min'], u['rarity_max'])} · ${((u['roles'] as List?) ?? []).join(', ')}', style: Guide.small(Guide.inkFaint), maxLines: 1, overflow: TextOverflow.ellipsis),
                                      ]),
                                    ),
                                    if (here) _chip('in mod', Guide.blue) else if (!has) _chip('no sprites yet', Guide.inkFaint),
                                  ]),
                                ),
                              ),
                            );
                          },
                        ),
                      ),
                    ),
                  ]),
                ),
                const SizedBox(width: 16),
                SizedBox(
                  width: 360,
                  child: sel == null
                      ? Center(child: Text('Pick a unit on the left.', style: Guide.small()))
                      : detail == null && err == null
                          ? Center(child: Row(mainAxisSize: MainAxisSize.min, children: [
                              SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2, color: Guide.ink)),
                              const SizedBox(width: 10),
                              Text('loading the assets', style: Guide.small()),
                            ]))
                          : detail == null
                              ? Center(child: Text(err!, style: Guide.small(Guide.red)))
                              : _detail(app, hasPack, packs),
                ),
              ]),
            ),
          ),
          Container(
            decoration: BoxDecoration(border: Border(top: BorderSide(color: Guide.hairline))),
            padding: const EdgeInsets.all(12),
            child: Row(children: [
              if (err != null && detail != null) Expanded(child: Text(err!, style: Guide.small(Guide.red))) else if (step != null && busy) Expanded(child: Text(step!, style: Guide.small())) else const Spacer(),
              GuideButton('Cancel', onPressed: busy ? null : () => Navigator.of(context).pop()),
              const SizedBox(width: 8),
              GoButton(widget.replacing ? (busy ? 'Applying' : 'Use this model') : busy ? 'Adding' : bundled && alreadyIncluded ? 'Already in mod' : alreadyIncluded ? 'Add another' : 'Add unit', color: Guide.blue, busy: busy, onPressed: detail == null || !hasPack || busy || loadingAssets || (!widget.replacing && bundled && alreadyIncluded) ? null : () async {
                setState(() { busy = true; err = null; });
                try {
                  if (widget.replacing) {
                    Map<String, dynamic> appearance;
                    if (widget.overworld) {
                      await app.editPartyCharacter(widget.replaceOverworldId!, overworld: OverworldAppearance.profileFor(sel!['id'] as String));
                      if (context.mounted) Navigator.of(context).pop();
                      return;
                    }
                    if (sel == _intro) { appearance = const {'ffbe': CrystalFina.introSprite}; }
                    else if (bundled) { appearance = await app.features.profile(); }
                    else { await app.prepareUnitPreview(sel!['id'] as String, form); appearance = await app.api!.nativeModel(sel!['id'] as String, form); }
                    if (widget.replacePartyId != null) {
                      await app.editPartyCharacter(widget.replacePartyId!, appearance: appearance);
                    } else {
                      await app.editNativeVision(widget.replaceVisionId!, appearance: {...appearance, 'en': name.text});
                    }
                  } else if (bundled) {
                    await app.addBundledUnit(onStep: (s) { if (mounted) { setState(() => step = s); } });
                  } else {
                    await app.addUnit(sel!['id'] as String, form, name.text, onStep: (s) { if (mounted) { setState(() => step = s); } });
                  }
                  if (context.mounted) Navigator.of(context).pop();
                } catch (e) {
                  setState(() { err = e.toString(); busy = false; });
                }
              }),
            ]),
          ),
        ]),
      ),
    );
  }

  /// The face icon: from the icons pack on disk, else from the engine (downloaded sprites). Never from the host per row.
  Widget _icon(AppState app, String form) {
    if (form == CrystalFina.spriteId) { return Image.asset(CrystalFina.iconAsset, width: 44, height: 30, fit: BoxFit.contain, filterQuality: FilterQuality.none); }
    final f = app.iconFile(form);
    if (f.existsSync()) return Image.file(f, width: 44, height: 30, fit: BoxFit.cover, filterQuality: FilterQuality.none, gaplessPlayback: true);
    if (app.api == null) return Center(child: Text('?', style: Guide.small(Guide.inkFaint)));
    return Image.network(app.api!.ffbeIcon(form), width: 44, height: 30, fit: BoxFit.cover, filterQuality: FilterQuality.none, gaplessPlayback: true,
        errorBuilder: (c, e, s) => Center(child: Text('?', style: Guide.small(Guide.inkFaint))));
  }

  Widget _chip(String t, Color c) => Container(
        margin: const EdgeInsets.only(left: 6),
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
        decoration: BoxDecoration(border: Border.all(color: c)),
        child: Text(t.toUpperCase(), style: Guide.label(c).copyWith(fontSize: 11)),
      );

  Widget _fieldIcon(String model) {
    final id = OverworldAppearance.nativeId(model);
    return id != null ? NativeOverworldIcon(model:model, width: 44, height: 30)
    : FutureBuilder<Uint8List>(
    key: ValueKey('field-icon-$model'), future: OverworldAppearance.assetBytes(model, 'icon'),
    builder: (_, snapshot) => snapshot.hasData
        ? Image.memory(snapshot.data!, fit: BoxFit.contain, filterQuality: FilterQuality.none, gaplessPlayback: true)
        : const SizedBox.shrink(),
  );
  }

  Widget _detail(AppState app, bool hasPack, Set<String> packs) {
    final d = detail!;
    if (d == _intro) return const Center(child: FinaIntroPreview());
    final forms = ((d['forms'] as Map?) ?? {}).map((k, v) => MapEntry(k.toString(), v as Map));
    final st = (d['ffrStats'] as Map?) ?? {};
    final anims = ((forms[form]?['sprites'] as List?) ?? []).map((e) => e.toString()).toList();
    final ordered = orderAnims(anims);
    Widget stat(String l, dynamic v) => Expanded(child: Row(children: [Expanded(child: Text(l, style: Guide.small(), maxLines: 1, overflow: TextOverflow.ellipsis)), const SizedBox(width: 4), Text('${v ?? '-'}', style: Guide.num())]));
    Widget row(List<Widget> cells, {bool zebra = false}) => Container(
          color: zebra ? Guide.paper2 : Guide.paper,
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
          child: Row(children: [cells[0], const SizedBox(width: 18), cells[1]]),
        );
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(children: [
        Frame(padding: 2, child: SizedBox(width: 56, height: 38, child: widget.overworld ? _fieldIcon(sel!['id'] as String) : _icon(app, form))),
        const SizedBox(width: 10),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text((d['name'] ?? '').toString().toUpperCase(), style: Guide.h2(), maxLines: 1, overflow: TextOverflow.ellipsis),
          if ((d['jpname'] ?? '').toString().isNotEmpty) Text((d['jpname'] ?? '').toString(), style: Guide.small()),
        ])),
      ]),
      const SizedBox(height: 10),
      Row(children: [
        Expanded(flex: 3, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(!widget.replacing ? 'NAME IN THE GAME' : 'REPLACEMENT MODEL', style: Guide.label()),
          const SizedBox(height: 4),
          TextField(controller: name, readOnly: widget.replacing || sel?['bundledPreset'] == CrystalFina.presetId),
        ])),
        const SizedBox(width: 10),
        Expanded(flex: 2, child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('LOOK', style: Guide.label()),
          const SizedBox(height: 4),
          if (widget.overworld) Text('${sel!['directions']}-way', style: Guide.text()) else DropdownButtonFormField<String>(
            key: ValueKey('form$form'), initialValue: forms.containsKey(form) ? form : null, isExpanded: true,
            items: [for (final e in forms.entries) DropdownMenuItem(value: e.key, child: Text('${rarityLabel(e.value['rarity'])}${shiftLabel(e.value['shift'])}${packs.contains(e.key) ? '' : ' (no sprites)'}', style: Guide.text(), overflow: TextOverflow.ellipsis))],
            onChanged: (v) { if (v != null) setForm(v); },
          ),
        ])),
      ]),
      const SizedBox(height: 10),
      if (widget.overworld && OverworldAppearance.nativeId(sel!['id'] as String) != null)
        NativeOverworldPreview(model: sel!['id'] as String)
      else if (widget.overworld) OverworldAnimPane(key: ValueKey('field-viewer-${sel!['id']}'), model: sel!['id'] as String) else AnimViewer(
        key: ValueKey('viewer$form'),
        anims: hasPack ? ordered : const [],
        url: (a) => app.api!.animUrl(form, a, nativePreview: widget.replacePartyId == null),
        initial: 'idle',
        caption: form == CrystalFina.spriteId && widget.replacePartyId == null ? CrystalFina.previewCaption : null,
        labels: form == CrystalFina.spriteId && widget.replacePartyId == null ? const {'limitatk': 'Resonance'} : const {},
        height: 210,
        loading: loadingAssets,
        emptyText: hasPack ? 'No animations for this look.' : 'No sprite pack for this look is on the host yet.',
      ),
      const SizedBox(height: 10),
      if (!widget.overworld) Box(
        padding: EdgeInsets.zero,
        child: Column(children: [
          row([stat('HP', st['MaxHitPoint']), stat('Attack', st['Attack'])]),
          row([stat('MP', st['MaxMagicPoint']), stat('Defence', st['Defence'])], zebra: true),
          row([stat('Intelligence', st['Intelligence']), stat('Mind', st['Mind'])]),
        ]),
      ),
      const SizedBox(height: 6),
      Text(widget.overworld ? 'Replaces field idle, walking and running in the world and towns. Cutscenes use the original character, then your walking choice returns. Your battle model is chosen separately.' : widget.replacePartyId != null ? 'This model replaces the character only during battles. Their name, abilities, equipment and story appearance stay original.' : widget.replacing ? 'Uses this model and its name. The vision keeps its abilities, stats, MR and Resonance.' : sel?['bundledPreset'] == CrystalFina.presetId ? 'Your saved Crystal Fina preset, including Crystal Restoration.' : 'Level 1 values for FINAL FANTASY RESONANCE, scaled from the Brave Exvius maximums.', style: Guide.small(Guide.inkFaint)),
      if (!hasPack) ...[const SizedBox(height: 8), Box(fill: Guide.warn, child: Text('No sprite pack for this look is on the host yet, so it cannot be added. Pick another look, or ask for it to be added.', style: Guide.small(Guide.ink)))],
    ]);
  }

  @override
  void dispose() { name.dispose(); super.dispose(); }
}
