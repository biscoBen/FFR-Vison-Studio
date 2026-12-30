# Restore the original transferable MR rewards

The complete-kit audit previously counted 25 original MR active skills as covered because they were learned in awakening. Those skills were not transferable MR rewards. The revised layout restores all 25 as MR rewards without increasing the number of rewards at any rank. 49 of the 50 original passive MR rewards remain transferable; the requested Lunera Wind Immunity replaces Speed +5%. The [reproducible coverage report](SEPHIRA_MR_COVERAGE.md) records 74/75 and that one explicit omission.

Each restored active has its stock native mechanics, equip cost, MP cost, general-command membership and animation. Acquisition families match the originals except the requested Relm Mimic reward at the Shantotto challenge. Minfilia’s Throw is now MR3 instead of the original MR1, as explicitly requested alongside Libra at MR1. Saved acquisition overrides remain user choices. Rikku retains the Zidane gate.

| Original vision | Reward | MR | New MR teacher |
|---|---|---:|---|
| Tronn | Focus Magic (400630) | 5 | Christine |
| Wilhelm | Chakra (400440) | 3 | Barusa |
| Wilhelm | Guard (400640) | 5 | Barusa |
| Warrior of Light | Multi-Cover (400390) | 3 | Lenneth |
| Firion | Bladeblitz (400310) | 3 | Lila |
| Firion | Arms Akimbo (400650) | 9 | Lila |
| Onion Knight | Throw (400240) | 3 | Minfilia |
| Cecil | Darkness (400490) | 1 | Snow White |
| Cecil | Cover (400380) | 3 | Lilith |
| Bartz | Wait (400760) | 1 | Lunera |
| Bartz | Mimic (400330) | 9 | Relm |
| Cloud | Deathblow (400530) | 3 | Nalu |
| Cloud | Fill Gauge (400770) | 5 | Jade |
| Squall | Gut Rip (400690) | 3 | A2 |
| Squall | Double Action (400710) | 9 | A2 |
| Zidane | Steal (400260) | 1 | Rikku (FFX-2) |
| Zidane | Mug (400270) | 5 | Rikku (FFX-2) |
| Zidane | Misfortune (400750) | 9 | Rikku (FFX-2) |
| Tidus | Focus (400460) | 1 | Moogle of Narshe Mog |
| Tidus | Reckless Abandonment (400700) | 5 | Elza |
| Shantotto | Dualcast (400730) | 9 | Trance Terra |
| Vaan | Gil Farmer (400400) | 1 | Aerith |
| Vaan | Gil Toss (400250) | 5 | Oracle Maiden Lunafreya |
| Noctis | Barrage (400300) | 9 | Dragon Knight Freya |
| Clive | Mirage (400670) | 7 | Reberta (JP) |

## Balance and migration

Twelve original MR passive placements move to another compatible slot, retaining their native MR rank and acquisition family. Except the explicitly retired Speed +5%, original MR passives stay MR rewards. 129 of 131 excluded-original passives remain learned across the kits after the approved Rikku and Lunera replacements. The new swaps remove one passive each from Minfilia and Barusa and add one each to Primm and Trance Terra, preserving the collection total. Each remains within 20% of its native passive AP budget except Lunera’s explicitly requested native-cost Wind Immunity swap (340 AP total versus Bartz’s 270). The historical restoration plan and the later requested swaps are recorded separately in `scripts/fixtures/sephira_mr_restoration_plan.json` and `scripts/sephira_mr_layout.py`.

Trance Terra’s Fire Eater moves to awakening tier 3 and Primm MR9. Primm’s Boundless Flames moves to awakening tier4, and Terra’s Trance Apocalypse moves from tier 3 to tier 4 to keep every tier within eight slots. Relm now teaches MP Stroll at MR5 and native Mimic at MR9; Fill LB on Stagger and Stagger Power +20% move to awakening tier 4. Her total passive count and AP budget are unchanged. Lunera now teaches native Auto-Haste (1074, 30 AP) at MR9 instead of duplicating Mimic; her AP +8 and Spirit are unchanged. Her MR5 is now Wind Immunity (1364, 30 AP), replacing Speed +5%. Barusa MR9 is Earth Eater (1346, 50 AP), replacing Critical Counter, which Lilith still teaches at MR7. Relm remains the Mimic teacher at her existing Shantotto gate. Folka now teaches Water Immunity at MR7 and Water Eater at MR9, preserving her permanent AP and Spirit. Original MR rewards other than the requested Speed +5% removal remain transferable. Crystal Fina and Aria are unchanged. Private recipes, artwork, stats, permanent rewards, allocated IDs and acquisition choices are preserved.

Studio backs up and migrates untouched saved reward layouts once on loading. The build also applies the same staged migration to older configs. Previously learned Barusa Earth-imbue IDs remain defined. Edited affected MR slots or full awakening tiers are left intact and reported before building; use **Apply MR and acquisition update** after resolving the conflict. Later edits to migrated units remain user edits.

## Already-earned elemental MR rewards

Studio updates the roster separately from learned skills in a game save. After a load, the UE4SS runtime waits until the player moves with field control. It checks ownership with `HasVision` and reads each available permanent party member’s rank for the relevant owned, enabled visions using `GetSynchroMasteryLevel(ID, UnitId)`. The first argument identifies the vision. The second identifies the party member. A disabled or deliberately replaced reward does not trigger this update.

- At Lunera MR5, learn Wind Immunity. Remove Speed +5% and clear its equipped slot only if the character has no other earned MR source for Speed. Studio checks the serialized mastery rewards for the current build, including Bartz MR5 and custom teachers.
- At Barusa MR9, learn Earth Eater and retain Critical Counter. Mastery of Crystal Fina does not count toward Barusa.
- Learned passives remain available to equip at their usual 30 and 50 AP costs. No automatic equipment changes occur beyond clearing a retired Speed slot. Unmastered ranks grant nothing.

Loading a save or map only schedules the check for the next eligible movement. Unavailable party members wait until a later load when they are usable. The runtime snapshots learned and equipped skill IDs, checks that the same save and IDs are still active, updates integer entries and verifies them by reading back the party. If the learned list must shrink, the runtime refills that list from the revised snapshot. If a write fails, it attempts to restore the original lists and verifies the result. If the log warns that rollback could not be verified, reload without saving. The game persists changes when you save normally. The runtime does not edit save files or poll every frame. Live-save confirmation is pending.

Native table writing/readback checks verify all 30 collection kits plus an independent Fina, Spirit owner bindings and all 25 stock active rows. Live-game equipment and balance still need playtesting.
