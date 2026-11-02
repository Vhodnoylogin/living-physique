# Morph profiles

The shipped JSON files map six condition regions to structural muscle morphs.
Identifiers were read from installed BodySlide slider sets and independently
confirmed in the indicated packed body TRI files on 2026-11-02. No third-party
body assets are included in this repository. This source inspection establishes
identifier availability in those files; it does not establish game compatibility,
visual quality, deformation direction, outfit coverage, or appropriate tuning.

Every coefficient is provisional authored tuning. Positive contributions are
intended to express training and negative contributions to express detraining;
the extrapolated negative shapes require visual qualification. A profile marked
`supported: true` means its mapped identifiers have source evidence, not that a
particular user's body and outfits have been tested.

## Mapping and limits

`below` is the signed contribution at condition -1, multiplied by the absolute
negative condition; `above` is the contribution at condition +1. Zero condition
produces zero contribution. Only the profile's named regions contribute, and the
result is clamped to each rule's `minimum` and `maximum`. The names `arms`,
`shoulders`, `chest`, `core`, `back`, and `legs` match `Core.hpp` exactly.

| Profile | Arms | Shoulders | Chest | Core | Back | Legs |
| --- | --- | --- | --- | --- | --- | --- |
| `himbo` | `ArmsBiceps`, `ArmsFore` | `ArmsDelts`, `ArmsShoulders` | `PecsMass` | `TorsoVLine`, `TorsoBackObliques` | `TorsoBackDefinition` | `LegsThigh`, `LegsCalfSize` |
| `cbbe` | `MuscleArms` | `ShoulderWidth` | `MusclePecs` | `MuscleAbs` | Unmapped | `MuscleLegs` |
| `3ba` | `MuscleArms` | `ShoulderWidth` | `MusclePecs` | `MuscleAbs` | `MuscleBack_v2` | `MuscleLegs` |
| `bhunp` | `Biceps`, `Triceps`, `Brachioradialis` | `Deltoid`, `ShoulderWidth` | `MusclePecs` | `RectusAbdominis`, `RectusOuterDetail` | `BackTrapezius` | `RectusFemoris`, `VastusLateralis`, `VastusMedialis`, `Hamstrings`, `Soleus` |
| `unp` | Unsupported | Unsupported | Unsupported | Unsupported | Unsupported | Unsupported |

Definition and muscle rules use finite bounds of -0.35 to +0.35. The largest
authored positive coefficient is 0.20 and the largest negative magnitude is 0.12.
`ShoulderWidth` uses bounds of -0.06 to +0.06 and authored coefficients no larger
than +0.04/-0.025. HIMBO's `ArmsShoulders` uses bounds of -0.10 to +0.10 and
coefficients of +0.06/-0.03. These are per-morph bounds; overlapping morphs can
combine geometrically, so the bounds are not a guarantee against clipping.

The profiles do not map whole-body weight/fat sliders, ActorBase weight, breast
sliders, or buttock sliders. The inspected CBBE OSP lists extended `MuscleMore*`
and `MuscleBack_v2` sliders, but its bundled TRI has only 97 morphs and lacks
those extended identifiers. The basic CBBE profile therefore uses only verified
basic names and leaves back unmapped; the verified `Back`/`BackArch` shape sliders
are not substitutes for a dedicated muscle definition. BHUNP back coverage is
limited to the upper trapezius rather than the complete back.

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

RaceMenu's `HasBodyMorphName` checks stored actor contributions, not the
identifiers available in an equipped mesh. It must not be used as a mesh-support
probe. Profile selection is explicit, and a supported profile does not imply
automatic body or outfit detection.

Only the `LivingPhysique.esp` contribution key belongs to this plugin. Runtime
code must leave all other keys intact and refresh an actor once after a batch
of changes. RaceMenu's configured morph aggregation can affect the combined
appearance even when each mod keeps its own values isolated.
