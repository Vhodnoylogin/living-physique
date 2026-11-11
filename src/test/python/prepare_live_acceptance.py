"""Prepare bounded LP scenarios and explicit configuration overlays without installing or launching."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src/main/python"))
from build import output_path

LP_KEY = "LivingPhysique.Morphs"
FIXTURE_PLUGIN = "test_CLAWLPRegression.esp"


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


class Scenario:
    def __init__(self, template: dict, references: list[str], bases: list[str]):
        self.data = {key: copy.deepcopy(value) for key, value in template.items() if key != "steps"}
        self.data["steps"] = []
        self.references = references
        self.bases = bases

    def step(self, name: str, tool: str, args: dict, checks: list | None = None,
             *, poll: bool = False, timeout: int = 30) -> None:
        row = dict(name=name, tool=tool, args=args, timeout=timeout)
        if checks is None:
            row["observe"] = True
        else:
            row["assert"] = checks
        if poll:
            row["poll"] = True
        self.data["steps"].append(row)

    def pap(self, name: str, script: str, function: str, arguments: list,
            checks: list | None = None, *, actor: int | None = None,
            self_form: str | None = None, poll: bool = False, timeout: int = 30) -> None:
        if poll:
            # The qualified executor's Papyrus polling allowlist is narrower
            # than these public read calls. Settle once, then assert one read.
            self.settle(name + "-settle")
        request = dict(action="call", script=script, function=function, args=arguments, timeoutMs=8000)
        if actor is not None:
            request["self"] = self.form(actor)
        if self_form:
            request["self"] = dict(form=self_form)
        self.step(name, "papyrus", request, checks, timeout=timeout)

    def form(self, actor: int) -> dict:
        return dict(form=self.references[actor])

    def lp(self, name: str, function: str, actor: int, arguments: list | None = None,
           checks: list | None = None, *, poll: bool = False, timeout: int = 30) -> None:
        self.pap(name, "LivingPhysique", function, [self.form(actor), *(arguments or [])], checks,
                 poll=poll, timeout=timeout)

    def begin(self) -> None:
        self.step("world-ready", "platform", dict(operation="state.read"), [equal("world.ready", True)])
        self.pap("lp-ready", "LivingPhysique", "IsReady", [], [equal("returned", True)], poll=True)
        self.pap("freeze-calendar", "GlobalVariable", "SetValue", [0.0], self_form="0x0000003A")
        self.pap("calendar-frozen", "GlobalVariable", "GetValue", [], [equal("returned", 0.0)], self_form="0x0000003A")
        for actor in (0, 1):
            prefix = f"actor-{actor}"
            # The platform actor domain requires an enabled incarnation. Verify
            # a disabled fixture reference through the native observer first.
            self.step(prefix + "-source-identity", "inspect", dict(kind="world_observer", refs=[self.references[actor]]),
                [equal("ok", True), equal("refs.0.identity.form", self.references[actor]),
                 equal("refs.0.identity.sourcePlugin", FIXTURE_PLUGIN),
                 equal("refs.0.baseForm", self.bases[actor]), equal("refs.0.disabled", True),
                 equal("refs.0.deleted", False)])
            self.lp(prefix + "-fresh-state", "HasStateFor", actor, checks=[equal("returned", False)])
            self.pap(prefix + "-enable", "ObjectReference", "Enable", [False], actor=actor)
            self.step(prefix + "-identity", "platform", dict(operation="world.read", request=dict(
                quantity="actor-base-weight", actor=dict(reference=self.references[actor], base=self.bases[actor]))),
                [equal("actor.loaded3D", True), equal("actor.sex", "male")], poll=True, timeout=45)
            self.pap(prefix + "-stop-combat", "Actor", "StopCombat", [], actor=actor)
            self.pap(prefix + "-disable-ai", "Actor", "EnableAI", [False], actor=actor)
            self.pap(prefix + "-restrain", "Actor", "SetRestrained", [True], actor=actor)
            self.pap(prefix + "-immobile", "Actor", "SetDontMove", [True], actor=actor)
            self.lp(prefix + "-tracked", "HasStateFor", actor, checks=[equal("returned", True)], poll=True)
            self.lp(prefix + "-arms-neutral", "GetConditionFor", actor, [0], [equal("returned", 0.0)])

    def settle(self, name: str) -> None:
        self.pap(name, "Utility", "Wait", [8.0], timeout=15)
        self.data["steps"][-1]["args"]["timeoutMs"] = 12000

    def morph(self, name: str, actor: int, morph: str, expected: float) -> None:
        self.pap(name, "NiOverride", "GetBodyMorph", [self.form(actor), morph, LP_KEY],
                 near(expected), poll=True, timeout=45)


def equal(path: str, value: object) -> dict:
    return dict(path=path, equals=value)


def near(value: float, tolerance: float = 1e-6) -> list:
    return [dict(path="returned", min=value - tolerance), dict(path="returned", max=value + tolerance)]


def oracle(cli: Path, config: dict, operations: list[tuple[str, dict]]) -> list[dict]:
    responses = []
    for operation, values in operations:
        request = dict(schema=1, op=operation, config=config, profile="himbo", **values)
        if operation != "initial":
            request["state"] = responses[-1]["state"]
        process = subprocess.run([str(cli)], input=json.dumps(request) + "\n", capture_output=True,
                                 text=True, check=True)
        result = json.loads(process.stdout)
        if not result.get("ok"):
            raise ValueError(result.get("error", "Native workbench refused the fixture"))
        responses.append(result)
    return responses


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, required=True, help="Current owned fixture scenario with immutable save hashes")
    parser.add_argument("--output", required=True)
    parser.add_argument("--native-cli", type=Path, default=ROOT / "target/native/Release/living-physique-workbench-cli.exe")
    parser.add_argument("--references", nargs=2, default=["0x0D000900", "0x0D000901"])
    parser.add_argument("--bases", nargs=2, default=["0x0D000800", "0x0D000801"])
    arguments = parser.parse_args()
    output = output_path(arguments.output)
    if output.exists():
        raise ValueError("Use a fresh preparation output directory")
    template = json.loads(arguments.template.read_bytes())
    if template.get("schemaVersion") != 1 or not all(template.get("fixture", {}).get(key) for key in (
        "saveStem", "essSha256", "skseSha256")):
        raise ValueError("The current fixture must declare exact original save inputs")
    settings = json.loads((ROOT / "src/main/resources/settings.json").read_bytes())
    settings["actors"] = dict(player=False, companions=False, allNPCs=True)
    profiles = [json.loads(path.read_bytes()) for path in sorted((ROOT / "src/main/resources/profiles").glob("*.json"))]
    profiles = [profile for profile in profiles if profile["supported"]]
    config = dict(settings=settings, profiles=profiles)
    nutrition = copy.deepcopy(config)
    nutrition["settings"]["nutrition"]["mode"] = "standalone"
    smithing = ("activity", dict(day=0, activity="smithing", units=10000))
    muscle_expected = oracle(arguments.native_cli, config, [("initial", dict(day=0)), smithing])
    nutrition_expected = oracle(arguments.native_cli, nutrition, [
        ("initial", dict(day=0)), smithing, smithing, ("feed", dict(day=0, portions=1.0))])

    scenarios = {}
    combat = Scenario(template, arguments.references, arguments.bases)
    combat.begin()
    for actor in (0, 1):
        combat.pap(f"combat-{actor}-health", "Actor", "SetActorValue", ["Health", 10000.0], actor=actor)
        combat.pap(f"combat-{actor}-full-health", "Actor", "RestoreActorValue", ["Health", 10000.0], actor=actor)
    combat.pap("combat-target-health-before", "Actor", "GetActorValue", ["Health"], near(10000.0, 0.01), actor=1)
    combat.pap("combat-attacker-position", "ObjectReference", "SetPosition", [-1770.0, 1650.0, 6976.0], actor=0)
    combat.pap("combat-target-position", "ObjectReference", "SetPosition", [-1680.0, 1650.0, 6976.0], actor=1)
    combat.pap("combat-attacker-confidence", "Actor", "SetActorValue", ["Confidence", 4.0], actor=0)
    combat.pap("combat-attacker-movement", "Actor", "SetDontMove", [False], actor=0)
    combat.pap("combat-attacker-unrestrained", "Actor", "SetRestrained", [False], actor=0)
    combat.pap("combat-attacker-ai", "Actor", "EnableAI", [True], actor=0)
    combat.pap("combat-start", "Actor", "StartCombat", [combat.form(1)], actor=0)
    combat.pap("combat-engine-active", "Actor", "IsInCombat", [], [equal("returned", True)], actor=0, poll=True)
    combat.pap("combat-real-damage", "Actor", "GetActorValue", ["Health"],
               [dict(path="returned", min=1), dict(path="returned", max=9999.99)], actor=1, poll=True, timeout=60)
    combat.lp("combat-real-arms-training", "GetConditionFor", 0, [0],
              [dict(path="returned", min=1e-5), dict(path="returned", max=1.0)], poll=True, timeout=60)
    for actor in (0, 1):
        combat.pap(f"combat-{actor}-stop", "Actor", "StopCombatAlarm", [], actor=actor)
        combat.pap(f"combat-{actor}-freeze", "Actor", "EnableAI", [False], actor=actor)
        combat.pap(f"combat-{actor}-restrain-again", "Actor", "SetRestrained", [True], actor=actor)
    combat.settle("combat-drain-admitted-hits")
    combat.lp("combat-restrained-target-arms", "GetConditionFor", 1, [0], [equal("returned", 0.0)])
    combat.pap("combat-source-weapon-observation", "Actor", "GetEquippedWeapon", [False], actor=0)
    combat.pap("combat-owned-arm-write", "NiOverride", "GetBodyMorph", [combat.form(0), "ArmsBiceps", LP_KEY],
               [dict(path="returned", min=1e-5), dict(path="returned", max=0.2)], poll=True, timeout=45)
    scenarios["combat-capture"] = combat.data

    exclusion = Scenario(template, arguments.references, arguments.bases)
    exclusion.begin()
    exclusion.pap("none-actor-rejected", "LivingPhysique", "SubmitActivityFor", [None, "smithing", 1.0], [equal("returned", False)])
    exclusion.pap("disabled-player-rejected", "LivingPhysique", "SubmitActivityFor", [dict(form="0x00000014"), "smithing", 1.0], [equal("returned", False)])
    exclusion.pap("scripted-displacement", "ObjectReference", "SetPosition", [-1200.0, 1650.0, 6976.0], actor=0)
    exclusion.settle("observe-immobile-teleport")
    exclusion.lp("teleport-no-leg-training", "GetConditionFor", 0, [5], [equal("returned", 0.0)])
    exclusion.lp("teleport-no-core-training", "GetConditionFor", 0, [3], [equal("returned", 0.0)])
    exclusion.lp("eligible-human-action", "SubmitActivityFor", 1, ["smithing", 10000.0], [equal("returned", True)])
    trained = muscle_expected[-1]
    exclusion.morph("eligible-human-arm-value", 1, "ArmsBiceps", trained["morphs"]["ArmsBiceps"])
    exclusion.step("temporary-wolf", "platform", dict(operation="object.perform", request=dict(
        action="set-race", actor=dict(reference=arguments.references[1], base=arguments.bases[1]), race="0x000CDD84")),
        [equal("actor.race", "0x000CDD84")])
    exclusion.lp("beast-api-receipt-queued", "SubmitActivityFor", 1, ["smithing", 10000.0], [equal("returned", True)])
    exclusion.settle("beast-receipt-drained")
    exclusion.lp("beast-no-extra-training", "GetConditionFor", 1, [0], near(trained["regions"]["arms"]["condition"]))
    exclusion.morph("beast-retains-human-source", 1, "ArmsBiceps", trained["morphs"]["ArmsBiceps"])
    exclusion.lp("untrained-control-stays-neutral", "GetConditionFor", 0, [0], [equal("returned", 0.0)])
    scenarios["eligibility-and-displacement"] = exclusion.data

    food = Scenario(template, arguments.references, arguments.bases)
    food.begin()
    for actor in (0, 1):
        food.lp(f"nutrition-{actor}-standalone", "GetNutritionSourceFor", actor, checks=[equal("returned", "standalone")], poll=True)
        food.lp(f"nutrition-{actor}-baseline", "GetNutritionReserveFor", actor, checks=[equal("returned", 0.0)])
    for index, expected in enumerate(nutrition_expected[1:3], 1):
        food.lp(f"nutrition-action-{index}", "SubmitActivityFor", 0, ["smithing", 10000.0], [equal("returned", True)])
        food.lp(f"nutrition-reserve-after-action-{index}", "GetNutritionReserveFor", 0,
                checks=near(expected["nutrition"]["reserve"]), poll=True, timeout=45)
        food.lp(f"nutrition-capped-arms-{index}", "GetConditionFor", 0, [0], near(expected["regions"]["arms"]["condition"]))
    apple = dict(form="0x00064B2E")
    food.pap("food-add-one-apple", "ObjectReference", "AddItem", [apple, 1, True], actor=0)
    food.pap("food-count-before", "ObjectReference", "GetItemCount", [apple], [equal("returned", 1)], actor=0)
    food.pap("food-actual-equip-consume", "Actor", "EquipItem", [apple, False, True], actor=0)
    food.pap("food-item-consumed", "ObjectReference", "GetItemCount", [apple], [equal("returned", 0)], actor=0, poll=True)
    fed = nutrition_expected[-1]
    food.lp("food-reserve-after-real-event", "GetNutritionReserveFor", 0,
            checks=near(fed["nutrition"]["reserve"]), poll=True, timeout=45)
    potion = dict(form="0x0003EADD")
    food.pap("nonfood-allow-healing", "Actor", "DamageActorValue", ["Health", 5.0], actor=0)
    food.pap("nonfood-add-potion", "ObjectReference", "AddItem", [potion, 1, True], actor=0)
    food.pap("nonfood-actual-equip-consume", "Actor", "EquipItem", [potion, False, True], actor=0)
    food.pap("nonfood-item-consumed", "ObjectReference", "GetItemCount", [potion], [equal("returned", 0)], actor=0, poll=True)
    food.settle("nonfood-event-drained")
    food.lp("nonfood-no-reserve-credit", "GetNutritionReserveFor", 0, checks=near(fed["nutrition"]["reserve"]))
    food.lp("nutrition-control-unchanged", "GetNutritionReserveFor", 1, checks=[equal("returned", 0.0)])
    scenarios["nutrition-cap-and-food"] = food.data

    for name, scenario in scenarios.items():
        write(output / name / "scenario.json", scenario)
        selected = nutrition if name == "nutrition-cap-and-food" else config
        destination = output / name / "configuration"
        write(destination / "settings.json", selected["settings"])
        for profile in profiles:
            write(destination / "profiles" / (profile["id"] + ".json"), profile)
    write(output / "compiled-oracles.json", dict(muscle=muscle_expected, nutrition=nutrition_expected))
    write(output / "preparation.json", dict(prepared=True, installed=False, gameLaunched=False,
        sourceTemplate=str(arguments.template), templateSha256=hashlib.sha256(arguments.template.read_bytes()).hexdigest(),
        nativeCli=str(arguments.native_cli), nativeCliSha256=hashlib.sha256(arguments.native_cli.read_bytes()).hexdigest(),
        stockSettingsSha256=hashlib.sha256((ROOT / "src/main/resources/settings.json").read_bytes()).hexdigest(),
        explicitOverrides=dict(actors=dict(player=False, companions=False, allNPCs=True),
                               nutritionModeForFoodScenario="standalone"),
        scenarios={name: dict(steps=len(data["steps"]), maximumMinutes=5) for name, data in scenarios.items()},
        reviewRequired=["Verify the two current actor reference/base identities and fresh inactive fixture records",
                        "Use separately copied profile and staged stock-derived configuration, never the arms-only zero fixture",
                        "Verify configured DevBench 1.36 Papyrus signatures and execute existing schema validation",
                        "Combat needs actual AI/collision enabled, a landed damaging hit and automatic training; API injection does not qualify hit capture",
                        "Food and potion must actually leave inventory; a failed consumption is unavailable evidence, not event rejection",
                        "No chronological age parameter or fabricated age source is introduced"]))
    print(json.dumps(dict(prepared=True, output=str(output), cases=list(scenarios)), indent=2))


if __name__ == "__main__":
    main()
