# Morph profiles

The current source uses the prospective [two-layer schema](matrix-layers.md)
with signedSmoothstep responses. The coefficients/bounds below are retained
endpoint tuning, not qualification of the new intermediate response. Historical
calibration and RC7 evidence refer to the earlier linear profile format.

The shipped JSON files map six condition regions to whole-body muscle mass and
restrained definition, with independent reserve-fat and emaciation contributions.
Identifiers were read from installed BodySlide slider sets and independently
confirmed in the indicated packed body TRI files on 2026-11-02. No third-party
body assets are included in this repository. This source inspection establishes
identifier availability in those files; it does not establish game compatibility,
outfit coverage or runtime compatibility. The four supported profiles received
an initial static Morphbench calibration on these exact high-weight fixtures on
2026-11-02. This does not qualify other presets, weight endpoints, outfits,
textures, animation, physics or RaceMenu's combined contributions.

Coefficients are authored tuning, not anatomical measurements or a percentage of
body volume. Training and detraining use independently selected signed targets;
a positive slider is not necessarily growth. In CBBE and 3BA, `Arms` has inverse
polarity: negative adds upper-arm mass and positive reduces it. A profile marked
`supported: true` means its identifiers have source evidence, not that a particular
user's body and outfits have been tested.

## Mapping and limits

`below` is the signed contribution at condition -1; `above` is the contribution
at condition +1. Each layer/row chooses the response magnitude between endpoints
(legacy schema 1 is linear). Zero condition
produces zero contribution. Only the profile's named regions contribute, and the
result is clamped to each rule's `minimum` and `maximum`. The names `arms`,
`shoulders`, `chest`, `core`, `back`, and `legs` match `Core.hpp` exactly.
In legacy schema 1, `nutritionAbove`/`nutritionBelow` are the signed contributions
at reserve +1/-1. Schema 2 authors them as the nutrition matrix's reserve column.
Missing nutrition coefficients mean zero. These scalar columns share the
same final per-morph limits as the regional columns. Food reserve is independent
of muscle condition: surplus can soften a trained body, and prolonged underfeeding
can thin an inactive body without changing its skeleton or ActorBase weight.

| Profile | Arms | Shoulders | Chest | Core | Back | Legs |
| --- | --- | --- | --- | --- | --- | --- |
| `himbo` | `ArmsBiceps`, `ArmsBicepsBack`, `ArmsFore` | `ArmsDelts` | `PecsMass`, shared `TorsoMass` | `TorsoVLine`, `TorsoBackObliques`, shared `TorsoMass` | `TorsoBackSize`, `TorsoBackDefinition`, shared `TorsoMass` | `LegsThigh`, `LegsCalfSize`, `LegsGlutes` (also core) |
| `cbbe` | `Arms`, `ForearmSize`, `MuscleArms` | Shared `MuscleArms` | `MusclePecs`, shared `BigTorso` | `MuscleAbs`, shared `BigTorso`, shared `MuscleButt` | `Back` thickness, shared `BigTorso` | `Thighs`, `CalfSize`, `MuscleLegs`, `MuscleButt`, `Butt` |
| `3ba` | `Arms`, `ForearmSize`, `MuscleArms` | Shared `MuscleArms` | `MusclePecs`, shared `BigTorso` | `MuscleAbs`, shared `BigTorso`, shared `MuscleButt` | `MuscleBack_v2`, `BackWing_v2`, shared `BigTorso` | `Thighs`, `CalfSize`, `MuscleLegs`, `MuscleButt`, `Butt` |
| `bhunp` | `Biceps`, `Triceps`, `Brachioradialis`, `ForearmSize` | `Deltoid` | `MusclePecs`, shared `BigTorso` | `RectusAbdominis`, `RectusOuterDetail`, shared `BigTorso`, shared `MuscleButt` | `BackTrapezius`, `BackWing`, shared `BigTorso` | `RectusFemoris`, `VastusLateralis`, `VastusMedialis`, `Hamstrings`, `Soleus`, `MuscleButt`, `Butt` |
| `unp` | Unsupported | Unsupported | Unsupported | Unsupported | Unsupported | Unsupported |

The whole-body revision adds explicit glute muscle/mass, torso thickness and
back coverage to the previously calibrated limbs and pectorals. `TorsoMass` and
`BigTorso` are shared chest/core/back volume targets: they are modest broad shape
approximations, not an anatomically isolated muscle. CBBE `Back` changes back
thickness without using `BackArch` to force posture. 3BA/BHUNP wing targets expand
back volume while keeping the existing muscle-detail limits. `LegsGlutes`,
`MuscleButt` and conservative `Butt` contributions supply glute development and
loss in proportion to the thighs; no breast, genital or posture slider is added.

The preceding calibration increased limb and chest mass contributions visibly,
with independently enlarged reverse contributions for loss of form. It preserves
the body frame and limb lengths; restrained abdominal detail avoids replacing
volume changes with sharp carved ridges. `ShoulderWidth` and HIMBO `ArmsShoulders` were removed to avoid changing
the shoulder frame as a substitute for muscle growth. CBBE/3BA share their broad
`MuscleArms` target between arms and shoulders; these regions cannot be perfectly
isolated by that body family. The largest absolute authored contribution is 1.30
(CBBE/3BA `Arms`, with inverse polarity); `MuscleArms` combines to 1.00 when both
arms and shoulders are fully trained. Individual rules have explicit finite
bounds; overlapping targets can still combine geometrically. These coefficients
are slider contributions, not percentages of muscle size.

HIMBO `TorsoVLine` and BHUNP `RectusOuterDetail` have zero `below`: reversing these
carving targets is not used to simulate atrophy. Original HIMBO muscle definition
remains visible even after mass loss; this mod does not change its normal maps.
3BA `MuscleBack_v2` retains an upper limit of 0.20. A trial at 0.35 opposed a small
upper-back triangle's rest normal; isolation against the actual browser geometry
identified this target, and the stronger trial was rejected. HIMBO `ArmsBiceps`
was capped at 0.50: the stronger 1.10 trial reversed upper-arm triangles, and
range isolation showed reversals starting around 0.65. HIMBO uses larger
`ArmsBicepsBack`, forearm and deltoid contributions to retain visible arm growth.
The combined torso/fat revision reduces this single biceps target further to
0.20 because its overlap with torso volume and fat could reverse armpit triangles.
CBBE `Thighs` growth is limited to 0.28. The NeverNude `Panty` centre strip
crossed its centreline at larger combined training and reserve inputs. The
revised limit preserves the measured day-21 athletic morph values. CBBE still
uses `MuscleLegs`, `CalfSize`, `MuscleButt` and `Butt` for leg and glute growth.
3BA NeverNude showed 11 opposed triangle normals on the underwear after
30 days of swimming with the previous 0.50 Thighs endpoint. At maximum
training and full reserve the count reached 16. The positive endpoints
for Thighs, ChubbyLegs and ChubbyButt are now 0.14, 0.04 and 0.20.
Scaling the positive coefficients as well as the limits preserves a smooth
response through intermediate states. Negative endpoints are unchanged.

BHUNP deliberately excludes the broad `Arms`, `Thighs`, `Legs` and `CalfSize`
targets. In the inspected NeverNude output they move a wrist or ankle cut ring,
or separate originally coincident internal pelvic vertices. Individual arm and
leg muscles give useful volume without that broad-target mismatch. This is a
profile correction; the third-party mesh/TRI assets are not modified.

## Nutritional reserve appearance

| Family | Surplus reserve | Negative reserve |
| --- | --- | --- |
| HIMBO | Restrained `Chubby`, regional `TorsoBellyChub`, `TorsoWaistSize`, `LegsChubby`, `TorsoMassSmooth`, `BellySmooth` | `Lean` |
| CBBE | `ChubbyArms`, inverse `LegsThin` and `SlimThighs`, `ChubbyWaist`, `Butt`, `Belly`, restrained `BigTorso` | Reverse regional fat, `LegsThin`, restrained `RibsProminance`, calf and torso reduction |
| 3BA | `ChubbyArms`, bounded `ChubbyLegs`, `ChubbyWaist`, `ChubbyButt`, `Belly`, restrained `BigTorso` | Reverse regional fat, `LegsThin`, restrained `RibsProminance`, calf and torso reduction |
| BHUNP | `ChubbyArms`, `ChubbyWaist`, `Belly`, restrained `BigTorso`, `ThighThicker`, `Butt` | Reverse regional fat/volume, `LegsThin`, restrained `RibsProminance`, soleus and torso reduction |

Nutritional coefficients are body-shape tuning rather than a calorie or medical
model. They change soft volume and definition, not limb length, skeletal width,
breast shape controls or chronological age. The original high-weight bodies and
their normal maps remain the base; an emaciated HIMBO can retain authored muscle
definition. Maximum reserve is a visible, bounded softening and belly/waist gain,
not an obesity preset. Maximal loss remains recognisably the same body.

Positive waist coefficients are family-specific: CBBE 0.80, 3BA 0.55 and BHUNP
0.65. Larger waist/torso/abdominal combinations folded a few body or BHUNP
accessory triangles and were rejected. HIMBO's global `Chubby` is limited to
0.10, with most extra reserve assigned to belly/waist softness and thigh fat;
larger global fat overlapped the upper arm. `LegsChubby` is capped at 0.30 after
an isolated 0.60 trial reversed triangles. CBBE uses `LegsThin` down to -0.20,
`SlimThighs` down to -0.18 and adds up to 0.64 of `Butt` from positive reserve.
These targets reproduce the earlier distribution across calves, thighs and
glutes while avoiding the folds seen with positive `ChubbyLegs` and `ChubbyButt`
on NeverNude. The 3BA reserve leg-fat limit is 0.10.

BHUNP additionally excludes `ChubbyLegs`: at +0.50 it separates 52 exactly
coincident internal pelvic groups by up to 0.02210 game units. `ChubbyButt` also
separates those source groups, though much less. The verified `ThighThicker` and
`Butt` alternatives retain exact coincidence in the final probes. They supply
general soft volume, rather than using unsafe broad leg sliders. No source asset
is patched to hide these differences.

The external calibration evidence retains original and trial configurations,
actual front/side/back renders, shared-C++ generated states, camera/lighting data,
and geometry diagnostics. The plugin's `development/src/test/browser/calibration-capture.cjs`
and `calibration-gallery.cjs` reproduce the comparison on a private Morphbench
host. Diagnostics can reveal local folds or coincident-vertex separation; visual
inspection still decides whether the silhouette looks appropriate. The stronger
calibration has actual shared-C++ scenario renders and an additional static
coefficient-corner probe. The whole-body/nutrition revision extends this to all
64 combinations of six regional positive/negative endpoints, each at reserve
-1, 0 and +1, for 192 cases per family and 768 in total. The final static probes
have no newly degenerate triangles or normals opposed to the rest surface.
The diagnostic reconstruction matches captured public-SDK
vertices exactly on the tested source fixtures; it is not a second temporal
simulation. Exact coincident-vertex diagnostics still show small source-delta
differences for CBBE/3BA (maxima 0.0006861 and 0.00004474 game units respectively;
HIMBO/BHUNP zero), so this does not certify seamless outfits or
attached hands/feet. No animation, self-intersection or physiology proof is
implied by the triangle checks.

The profiles do not change ActorBase weight or map breast or genital controls.
Reserve-fat and conservative glute mass are explicit columns of the profile,
rather than substitutions for the regional training state. The inspected CBBE OSP lists extended `MuscleMore*`
and `MuscleBack_v2` sliders, but its bundled TRI has only 97 morphs and lacks
those extended identifiers. The basic CBBE profile therefore uses only verified
basic names. Its verified `Back` and shared torso volume now provide limited
back-shape coverage; they do not supply the missing dedicated back muscle detail.
BHUNP uses back-wing volume alongside the upper trapezius, rather than treating
the trapezius as complete back coverage.

Plain UNP Female Body Renewal 4.6 supplies meshes and textures but no verified
BodySlide slider set or body morph TRI in the inspected package. Its profile is
explicitly unsupported with an empty morph list. BHUNP's `UNP High`/`UNP Low`
shape sliders do not establish morph support in a plain UNP installation.

## Source provenance

All paths below are read-only evidence from this workstation, not runtime
dependencies or portable installation paths. Package versions and Nexus IDs
were read from the corresponding `meta.ini`; no claim is made about the latest
upstream release. SHA-256 hashes identify the exact inspected files.

| Family | Installed package version | Nexus Skyrim SE ID | Slider set | Inspected body TRI |
| --- | --- | --- | --- | --- |
| HIMBO | 5.8.0.0 | 46311 | [HIMBO.osp](<D:/Skyrim VR Modding/MO2 SE/mods/HIMBO/CalienteTools/BodySlide/SliderSets/HIMBO.osp>) | [malebody.tri](<D:/Skyrim VR Modding/MO2 SE/mods/HIMBO/meshes/actors/character/character assets/malebody.tri>) |
| CBBE | 2.0.3.0 | 198 | [CBBE.osp](<D:/Skyrim VR Modding/MO2 SE/mods/Caliente's Beautiful Bodies Enhancer - CBBE/CalienteTools/BodySlide/SliderSets/CBBE.osp>) | [femalebody.tri](<D:/Skyrim VR Modding/MO2 SE/mods/Caliente's Beautiful Bodies Enhancer - CBBE/meshes/actors/character/character assets/femalebody.tri>) |
| CBBE 3BA | 2.48.0.0 | 30174 | [SE 3BBB Amazing.osp](<D:/Skyrim VR Modding/MO2 SE/mods/CBBE 3BA (3BBB)/CalienteTools/BodySlide/SliderSets/SE 3BBB Amazing.osp>) | [femalebody.tri](<D:/Skyrim VR Modding/MO2 SE/mods/CBBE 3BA (3BBB)/meshes/actors/character/character assets/femalebody.tri>) |
| BHUNP | 3.34.0.0 | 31126 | [BHUNP 3BBB Advanced.osp](<D:/Skyrim VR Modding/MO2 SE/mods/BHUNP (UUNP Next Generation) SSE/CalienteTools/BodySlide/SliderSets/BHUNP 3BBB Advanced.osp>) | [existing NeverNude output femalebody.tri](<D:/Skyrim VR Modding/MO2 SE/mods/BodySlide Output - BHUNP NeverNude/meshes/actors/character/character assets/femalebody.tri>) |
| UNP Renewal | 4.6.0.0 | 1699 | None observed | None observed; [package metadata](<D:/Skyrim VR Modding/MO2 SE/mods/UNP Female Body Renewal - A female face and body replacer/meta.ini>) |

| Evidence file | SHA-256 |
| --- | --- |
| HIMBO slider set | `8DB06C1C3B617CEAA9EAB525948C8E2750A415C967B325035191220DB4D78E9B` |
| HIMBO body TRI | `3C4D393E70F8EE86160B5571B69E8F894D1F67F0ED2D7D1067F72B1939A5DF7F` |
| CBBE slider set | `80573CCBC04F99D7AFA2E441F02857CDB9248F1F9445CAB538BDB4F781EC9BA2` |
| CBBE body TRI | `CF520CD3247BF7FF00CD4704082B689E180D72D10BDDE0A70D42896385C8CA13` |
| 3BA slider set | `F1811E36F31494D8444E1BC86FFD321BF4185AE3DF6A9130242A35D15C1AE745` |
| 3BA body TRI | `ACA30596A49DB064001933B213F8192DE114656AFBB7CB23BFF3949E9779C615` |
| BHUNP slider set | `769171B9AF3DD0EC2D5077568B3B192B391A0B1E1402AA3045B611E1A22BCDC1` |
| BHUNP existing output TRI | `950691DD65BD6B2E74DEBD6437391CB4F6CE6556A4E037957AA0E0268F81C2EB` |

Category display names were cross-checked in the matching
`CalienteTools/BodySlide/SliderCategories` files. The existing BHUNP output was
inspected rather than rebuilt. No mesh or TRI was generated during this work.

## Runtime prerequisites and visible coverage

Use the matching body family, RaceMenu/SKEE body morph support, and meshes with
the required morph TRI references. Where meshes are generated in BodySlide,
enable **Build Morphs** for the body and each relevant outfit; a body-family
label alone does not prove an outfit contains every identifier. Building or
installing those meshes is a separate user workflow. This project ships profiles
only and does not rebuild or alter installed body assets.

The first-person TRI files inspected alongside the bodies have narrower
coverage. HIMBO's `1stpersonmalebody.tri` contains the mapped upper-arm, shoulder,
and pectoral names, but not these mapped core, back, or leg names. Basic CBBE's
`1stpersonfemalebody.tri` confirms the mapped `MuscleArms` and `ShoulderWidth`;
3BA's also confirms mapped `MusclePecs` and `MuscleBack_v2`. BHUNP first-person
coverage was not independently verified. The actual visible geometry also
depends on the equipped first-person/VR mesh and any body-rendering mod.
These prior name checks are not a complete inventory of the calibrated profile:
the added volume targets have not received a first-person/VR visual fixture check.

RaceMenu's `HasBodyMorphName` checks stored actor contributions, not the
identifiers available in an equipped mesh. It must not be used as a mesh-support
probe. Profile selection is explicit, and a supported profile does not imply
automatic body or outfit detection.

Living Physique writes under the `LivingPhysique.Morphs` contribution key. Runtime
code clears its historical key during migration, preserves other mods' keys and refreshes an actor once after a batch
of changes. RaceMenu's configured morph aggregation can affect the combined
appearance even when each mod keeps its own values isolated.
