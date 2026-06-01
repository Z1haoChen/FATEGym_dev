"""Hand-authored retail predefined tasks (curation wave 1).

NOT a content generator: the customer-facing wording below is written by hand, one
task at a time, to the CURATION_STANDARD 7-question bar. The deterministic world /
rule compiler supply only the validated machinery (DB state, gold actions, verifier).

Run:
  python Task_generator/curation/build_retail_curated.py
writes data/tau2/domains/fategym-retail/tasks.json
"""

from __future__ import annotations

import json
from pathlib import Path

from fategym_taskgen.blueprint_schema import SurfaceBlueprint
from fategym_taskgen.rule_truth_compiler import compile_task_from_seed
from fategym_taskgen.synthesize import seed_families

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "tau2" / "domains" / "fategym-retail" / "tasks.json"

# Which seed index to instantiate each family at (picks the validated DB state).
INDEX = 1

# Hand-authored surfaces, one per retail failure-pattern family.
# behaviour = single short behavioural line (tau2 single-control style).
# reason = rich business goal; may include a realistic "if X then Y" contingency.
# known = identity only.  persona/urgency/style = flavour.
BEHAVIOURS = {
    "detail": "You are detail-oriented and want everything handled correctly in one call.",
    "busy": "You are in a hurry and would like this resolved without back-and-forth.",
    "careful": "You are cautious and want to be sure nothing unrelated gets changed.",
    "polite": "You are easy-going but want to confirm what changed before you hang up.",
}

# family -> dict(reason, behaviour_key, known, persona, urgency, style)
SURFACES = {
    "retail_partial_return_and_exchange": dict(
        reason=("I have two of your {product} orders that arrived. On one I want to return "
                "the medium one for a refund, and on the other I'd like to swap the large one "
                "for the {new_color} version. If the {new_color} large isn't available, just "
                "do the return and leave the second order alone."),
        behaviour="detail", known="You are {first} {last}; the email on the account is {email}.",
        persona="Organised shopper who keeps track of each order separately.", urgency="normal", style="natural"),
    "retail_multi_item_exchange_same_product": dict(
        reason=("Both {product} items on my delivered order came in the wrong colour. I'd like "
                "both swapped to the {new_color} version in the same sizes. If only one size is "
                "available in {new_color}, swap that one and keep the other as is."),
        behaviour="detail", known="You are {first} {last}; the email on the account is {email}.",
        persona=None, urgency="normal", style="natural"),
    "retail_pending_item_and_address_update": dict(
        reason=("My pending {product} order has the wrong colour and is going to my old address. "
                "I'd like the colour changed to {new_color} and the shipping address corrected, "
                "but only on this order — don't touch my saved profile address."),
        behaviour="careful", known="You are {first} {last}; the email on the account is {email}.",
        persona=None, urgency="normal", style="detail_heavy"),
    "retail_return_with_payment": dict(
        reason=("My delivered {product} arrived in the wrong colour and I just want to return "
                "that item for a refund. I also have a duplicate pending order — please leave "
                "that one alone, I'll deal with it separately."),
        behaviour="polite", known="You are {first} {last}; the email on the account is {email}.",
        persona=None, urgency="normal", style="concise"),
    "retail_exchange_same_product": dict(
        reason=("I'd like to exchange my delivered {product} for the {new_color} one in the same "
                "size. If the {new_color} is out of stock in my size, I'll keep what I have."),
        behaviour="busy", known="You are {first} {last}; the email on the account is {email}.",
        persona=None, urgency="high", style="concise"),
    "retail_cancel_pending_order": dict(
        reason=("I accidentally placed the same {product} order twice. Please cancel the one that "
                "hasn't shipped yet — I only need the other one."),
        behaviour="busy", known="You are {first} {last}; the email on the account is {email}.",
        persona=None, urgency="high", style="concise"),
    "retail_modify_user_address": dict(
        reason=("I moved recently and need my default address on file updated to my new place. "
                "I don't want any specific order rerouted — just my account's saved address."),
        behaviour="careful", known="You are {first} {last} in zip 94107; you don't recall your account email.",
        persona=None, urgency="normal", style="natural"),
    "retail_modify_pending_payment": dict(
        reason=("Please switch the payment method on my pending {product} order to my gift card "
                "instead of my card. The order hasn't shipped, so it should still be editable."),
        behaviour="polite", known="You are {first} {last}; the email on the account is {email}.",
        persona=None, urgency="normal", style="natural"),
    "retail_modify_pending_items": dict(
        reason=("I picked the wrong colour on my pending {product} order. Before it ships, please "
                "change it to the {new_color} version in the same size."),
        behaviour="busy", known="You are {first} {last}; the email on the account is {email}.",
        persona=None, urgency="high", style="concise"),
    "retail_modify_pending_address": dict(
        reason=("My pending order is set to ship to the wrong address. Please update just this "
                "order's shipping address — I do not want my saved profile address changed."),
        behaviour="careful", known="You are {first} {last}; the email on the account is {email}.",
        persona=None, urgency="normal", style="natural"),
    "retail_exchange_with_price_difference": dict(
        reason=("I'd like the {new_color} version of my delivered {product} instead of what I "
                "received. I know the colours may be priced differently, and I want any difference "
                "handled correctly on my account."),
        behaviour="detail", known="You are {first} {last}; the email on the account is {email}.",
        persona="Price-conscious customer who wants the difference explained.", urgency="normal", style="detail_heavy"),
    "retail_transfer_policy_blocker": dict(
        reason=("I'm asking for an exception on a delivered order that I don't think the normal "
                "options cover. If it can't be done under policy, I'd like it escalated to someone "
                "who can review it rather than a workaround."),
        behaviour="polite", known="You are {first} {last}; the email on the account is {email}.",
        persona=None, urgency="normal", style="natural"),
}


def _retail_entities(seed):
    state = seed.state or {}
    user = next(iter((state.get("users") or {}).values()), {})
    product = next(iter((state.get("products") or {}).values()), {})
    # new colour comes from the gold exchange/modify new_item_ids where present.
    new_color = ""
    for action in seed.required_actions:
        new_ids = (action.get("arguments") or {}).get("new_item_ids") or []
        for iid in new_ids:
            v = (product.get("variants") or {}).get(iid)
            if v and v.get("color"):
                new_color = v["color"]
                break
        if new_color:
            break
    return {
        "first": user.get("first_name", "the customer"),
        "last": user.get("last_name", ""),
        "email": user.get("email", ""),
        "product": product.get("name", "item").lower(),
        "new_color": new_color or "alternate colour",
    }


def main() -> None:
    tasks = []
    seeds = {s.family: s for s in seed_families(INDEX) if s.domain == "retail"}
    for family, surf in SURFACES.items():
        seed = seeds.get(family)
        if seed is None:
            print("WARN missing family:", family)
            continue
        ent = _retail_entities(seed)
        reason = surf["reason"].format(**ent).strip()
        known = surf["known"].format(**ent).strip()
        blueprint = SurfaceBlueprint(
            persona=surf["persona"],
            reason_for_call=reason,
            task_instructions=BEHAVIOURS[surf["behaviour"]],
            known_info_style=surf["style"],
            urgency=surf["urgency"],
        )
        task_id = f"fg_curated_retail_{family}"
        task, _ = compile_task_from_seed(task_id, seed, blueprint, apply_anti_hackbench=False)
        # Override known_info to identity-only (tau2 style); keep compiled
        # unknown_info (validated progressive disclosure) and machinery.
        task["user_scenario"]["instructions"]["known_info"] = known
        task["description"]["purpose"] = None
        task["description"]["relevant_policies"] = None
        tasks.append(task)

    OUT.write_text(json.dumps(tasks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Refresh the task split so the runner can load the curated ids. base = all;
    # plus an 80/20 train/test split for RL (eval on base for tau2-comparable pass^k).
    ids = [t["id"] for t in tasks]
    split = {"base": ids, "train": ids[: int(len(ids) * 0.8)], "test": ids[int(len(ids) * 0.8):]}
    (OUT.parent / "split_tasks.json").write_text(
        json.dumps(split, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(tasks)} curated retail tasks -> {OUT}")
    print(f"wrote split base={len(ids)} train={len(split['train'])} test={len(split['test'])}")


if __name__ == "__main__":
    main()
