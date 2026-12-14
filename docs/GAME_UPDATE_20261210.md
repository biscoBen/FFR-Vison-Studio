# December 10 game-update compatibility

Studio **1.2.174** repairs its prepared mapping for the captured native
skill-table layout. This is an app-delivered compatibility change, not a manual
source edit on an individual PC. Game startup and gameplay still need validation.

## Follow-up: missing native sprite templates

After 1.2.174, Ben's preparation passes the skill table and catalog but reports
`still missing: the template sprites`, keeping Studio on the setup screen.
The current game's direct retoc inventory contains the battle project and its
textures under `FFRS/Content/Chara/Summon/summon13110/`; the menu remains under
`Chara/menu/summon13110/`. The SDK extracts `Chara/summon/`, a case-sensitive
filter mismatch, and also treats an existing directory as a complete extraction.

Candidate **1.2.175** retries both battle spellings and validates the projects'
headers/sidecars and Cloud texture donors before table decoding. Derived disk
paths keep the SDK spelling; native package names inside the files remain intact.
Matching failed preparation can retain already extracted native tables even when
sprites or the inventory are missing. The current game identity, captured skill
header/export pair, supported mapping and required-table checks still gate reuse.

Native sprite/texture and clone commands add a full source-prefix alias before
the generic donor-ID rename. This matters when the native `Ss6Builder.Rename`
uses case-sensitive replacement and the generated destination is outside the
original Chara hierarchy. The old-prefix control misses that remapping; the
corrected command maps both source spellings, texture references, object names
and folder name to the declared destination and retains unrelated references.
Source recipes are preserved; owned derived copies and cache identity cover the
adapter. This is path compatibility, not an animation or artwork substitution.

Tests exercise the actual checksum-pinned SDK's missing-template check and native
rename method. Live preparation and game startup remain unverified. Preserve
**Studio Test Data**, update the app, and retry **Prepare and continue** before
building/installing. No roster reset or user-side source-code edit is needed.

## Follow-up: unchanged routes rejected by binding fingerprints

After successful preparation with 1.2.175, Ben's build stops before installing
at A2 / Grand Slash with an original player/enemy-family audit error. This log
does not show an installed-game or UE4SS failure. Grand Slash's captured current
bindings 501311 and 501312 retain the exact five audited fields. Their old-layout
digests remain `148f4c3dfdf3a69da50a89dde694809e37025436c17b7801d5bb07da684788d3`
and `7d2f93a20e7aeb1abb3e4046bf9bc35576a8765f83960037af665765b42b13d1`.
Both additional references are explicitly `None`; including those empty fields
in the whole-row digest causes the old compatibility guard to reject the rows.

Candidate **1.2.176** introduces a binding-only comparison projection for exactly
those two fields when both are the native string `None`. Full raw digests and
serialized rows remain untouched. A populated new reference, a partial pair,
another null representation or any unknown field stays in the audited digest,
as do the ID, original sequence/sound paths and camera values. Use the same
comparison for Sephira donor/origin and native-repair builder/verifier checks.
Definition, direction-point and timeline-file guards remain unchanged. The
three captured bindings with populated added references are not normalized.

The regression reproduces the old origin guard failure, then reaches cloning
with the complete seven-field donor intact. Rebuild/install after updating;
already successful preparation does not need repeating solely for this fix.
Live build completion and launch remain unconfirmed.

## Original table-format evidence

The restored original game launches. Installing the prior mod crashes. The
original uploaded XML identifies `FAsyncLoadingThread` as the faulting thread;
UE4SS appears on another thread, which does not establish a loader fault.

Fresh preparation failed on `Asset/Skill/DT_SkillAsset`, then continued into
catalog generation and raised `error: 'rows'`. The native tool identifies the
export as `RawExport`, class `DataTable`. Explicitly reading that export with the
pinned UAssetAPI reveals the swallowed exception: no property at schema index 5
in `SKILL_ASSET_DATA`. A successful raw binary round-trip is not decoded rows.

Captured reference ZIP SHA-256:
`0d9d0889d62f61a2876a8edcbe11aa8c79c787746115c16f30f6f916c35bf9d1`.
Private game assets are retained in the cloud investigation, not committed here.

| Input | SHA-256 |
| --- | --- |
| Original canonical mappings | `a92da150edba465ba9d9fcfbbae88b081097541a83dda78e5c7b2264b12f11e1` |
| Captured table header | `c42ea22ab8f96600ef86125c0c624919300b006828da5a787ac73d956a8a32ba` |
| Captured table export | `ec8b9b7ab24ba016b523a3e176a2b308dbbe9be7f3127c748ff41e5d874667d7` |
| Repaired mappings | `89be73d983e138216232a9d12d8691cebf89bce62363da73204beb4e1bed5ac0` |

The original mapping matches the public, checksum-pinned `Mappings.usmap` in
`base-1.0.0.15.zip` (archive SHA-256
`f12b5865691caf310a088ffaf73c86fc59d8c9e38f435757871fa19d993344c0`).
The native reader remains the existing pinned engine's tool; no replacement
native executable or moving upstream reader is introduced.

## Wire layout and preservation

The captured table has seven fields: ID, original level sequence, original sound
sequence, two additional soft-object references, the camera boolean and camera
float. The added references occupy indices 3 and 4, shifting the camera fields to
5 and 6. Native decoding and full binary equality establish this wire layout.

`_StudioPreservedSkillSequence3` and `_StudioPreservedSkillSound4` are internal
mapping aliases. They do not claim the original reflected property names or
interpret the game's new skip-movie behavior. Their source values are preserved,
including nonempty references; the repair does not substitute animations/audio.

The seven bounded mapping edits append only those aliases, extend the one schema,
shift its existing camera fields and retain the property-flag metadata. Every
input, changed byte range and output hash is checked. The inverse reconstructs
the exact original mapping. Unknown/custom mapping bytes are never overwritten.
`scripts/build_skill_schema_update.py` regenerates the checked delta from the
public canonical mapping; Windows CI verifies the result matches the bundle.

The patch is selected only for the captured header/export hash pair. It changes
Studio's derived `extracted/Mappings.usmap`, not the installed game's original
files. The base data pack remains untouched. Changing the owned mapping removes
old build/export verification so an older compiled package cannot be installed
as if it used the repaired schema.

## Validation and recovery

With the pinned native assemblies, all 430 captured rows decode and the original
header/export reproduce byte for byte. A clone with nonempty added references
and declared sequence/sound changes is written and re-read successfully. All 430
original rows remain equal except two declared camera-field edits on one row;
the added row preserves both additional references. The output has 431 rows.

Automated coverage includes forward/inverse mapping ownership, unknown sources,
custom maps, stale build records, required-row failures, native-update guards and
safe retry of this specific completed extraction. Windows CI also exercises a
synthetic seven-field record through the real native serializer, verifies both
new references and camera fields, and reproduces the old mapping failure. No
captured game table is needed in the public test fixture.

On each PC, preserve **Studio Test Data**, update Studio, then complete **Refresh
game data** under **Game tools & snapshots**, or **Prepare and continue** if the
failed refresh left Studio on its setup screen. The recognized failed refresh
can reuse its completed extraction only when the selected game identity and
required source files still match. Build/install afterward. A new Steam update
may need fresh data; ordinary Studio updates do not automatically re-extract it.

These offline checks do not prove live startup, every feature combination or the
new game setting's behavior with custom cinematics. No Multi-Cover duration fix
is included in this candidate.

## December 14 startup follow-up: a missing casing preload

Ben confirms 1.2.176 prepares, builds and installs, but launch still fails. A
loader-disabled crash contains no UE4SS frame and retains the same
`FAsyncLoadingThread` signature and stack hash. Turning treasure radar off and
then disabling all testing toggles and reinstalling do not restore launch.
These observations narrow the investigation; they do not identify the native
faulting function from its unsymbolized executable offset.

The returned native-load capture includes all built asset headers, the current
official package indexes, native script-object metadata and paired table files.
All 126 captured table files decode and reproduce their bytes through the pinned
native reader; no captured table falls back to `RawExport`. Every original row
name remains in the paired built tables. The original 430 shared skill rows and
942 production skill rows retain their values.

Checking built header imports against the current game identifies one absent
package: `/Game/Map/StudioCrystalCave/Test/MI_Studio_CrystalFinaTest`, retained by
`Chara/StudioCrystalFinaBattle/13503/SM_Studio_CrystalFina`. This is a cooked
preload, not only a leftover name. Its captured import -12 points through package
import -11 to the absent material. The mesh's serialized create-before-serialize
list is `[-5, 1, 2, -12]`; the visible material was independently reassigned to
import -14 in the correctly packaged battle material. The casing generator had
appended that new reference without retargeting the existing preload import.

Candidate 1.2.177 renames the existing test-material import to the private battle
material before assigning the material slot. The existing index and dependencies
then resolve to the same packaged material. Do not prune/reindex native imports,
change mesh render/bulk bytes or substitute another appearance. Test the normal,
reassigned and boss vision IDs, preserving source metadata and glass parameters.
The presentation cache already includes this builder's source identity.

This establishes and corrects a missing hard dependency. It does not establish
that the dependency caused the reported startup crash, or that every updated
native asset format is compatible. Build/install after updating; successful
preparation does not need repeating solely for this change. Live launch is the
remaining validation.

### Original Zen dependency comparison — December 14

The subsequent native-dependency capture contains both official container
headers and nine original Zen packages. The two original vision tables survive
legacy extraction and repacking byte for byte, including their dependency
records. All 46,707 current runtime package IDs form a closed import graph. The
only absent hard package among the captured built headers is still the separate
Crystal Fina cave-test material documented above. Fourteen object import hashes
whose native targets are in the capture also match their actual exports.

The UI comparison establishes another concrete defect: retoc v0.1.5 drops
explicit self create-before-serialize dependencies. The native status list has
eight, and the native parameter widget has fifteen. Restoring the source lists
reproduces the status list's current native dependency bytes exactly. This is
consistent with retoc's source condition excluding dependencies on the same
export; retain its existing create-before-serialize sorting edge and export
command order instead of changing the sort graph.

Candidate 1.2.177 routes the SDK's build_mod invocation through a scoped wrapper.
It reads only cooked header preload metadata, runs the unchanged SDK packer,
restores explicit source self edges in raw Zen chunks, and uses retoc pack-raw
and verify to recreate valid container metadata and checksums before install.
The companion PAK, property/render/bulk payload bytes, native object indices and
command order are preserved. Temporary raw chunks are deleted, including after
failure. The new reader matches every preload list/export record in the 1,029
captured headers; 8,615 exports have the source edge. Native evasion packaging
restores 23 entries with opaque payloads unchanged. This proves preservation of
the original metadata, not live game recovery.

The unrelated prepackaged treasure radar/counter bypass this main build and
remain under investigation; leave them off for the first check of this update.
Do not broaden this into work on the optional 1,000 Needles experiment. Rebuild
and install to regenerate affected packages after updating; Install last build
would reuse the old package. Preparation that already passed need not repeat.
