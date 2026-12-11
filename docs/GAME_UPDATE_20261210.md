# December 10 game-update compatibility

Studio candidate **1.2.174** repairs its prepared mapping for the captured native
skill-table layout. This is an app-delivered compatibility change, not a manual
source edit on an individual PC. Game startup and gameplay still need validation.

## Verified evidence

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
