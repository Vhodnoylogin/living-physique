# HIMBO NeverNude comparison

Use a private Morphbench workspace with a locally built HIMBO 5.8 high-weight body,
matching boxers and matching TRI. Keep the game profile unchanged. The test uses
the workbench's own 27-output HIMBO profile in place of the standard profile
in the preview configuration. Keep the reference at day zero on the left.

Read each case in scenarios.json from a fresh state. Select its nutrition mode.
Repeat the steps of each phase in order, then sample the preview at the specified
day. Continue the second phase from the first phase's state. Wait quantities are
minutes. Food quantities are portions. Compare the two arms at Z 95.1 and 83.1
and chest depth at Z 98.1 in the same model pose. These are geometry measures.
The strong profile exaggerates changes and has yet to be calibrated for outfits.

The source for the dependency is [HIMBO by Kreiste and Novelyst](https://www.nexusmods.com/skyrimspecialedition/mods/46311).
Its author instructions identify the main body mesh and underwear under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
This fixture supplies only our own parameters and input sequences. Build and
provide all body assets locally. Do not infer broader rights to redistribute TRI
or slider data from the mesh terms.

Run `python -B development/src/test/python/demo_resources.py GAME.zip EDITOR.zip` for this
pair of development packages. The reviewed member lists pertain to the runtime
without MCM and the separate editor ZIP. Review any changes before updating them.
The check detects wrong inventories and common file signatures. It cannot
determine the ownership of data embedded in compiled code.
