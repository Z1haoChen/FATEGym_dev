#!/usr/bin/env python
"""Generate v03 tasks with exact evo_0 SeedFamily slug quotas."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym_taskgen.paths import TASK_ROOT
from fategym_taskgen.rule_synthesizer import synthesize_v03_task_bundle_by_quota
from fategym_taskgen.seeds.catalog import quota_for_domain, slugs_for_domain
from fategym_taskgen.synthesize import write_jsonl
from fategym_taskgen.weakness_map import write_weakness_map_json


def build_full_quota_v2() -> dict[str, int]:
    """1206 tasks: 50 slugs/domain with even split (655 retail / 201 airline / 350 telecom)."""
    quota: dict[str, int] = {}
    quota.update(quota_for_domain("retail", 655))
    quota.update(quota_for_domain("airline", 201))
    quota.update(quota_for_domain("telecom", 350))
    return quota


def build_smoke_quota(domain: str | None = None) -> dict[str, int]:
    if domain:
        return {slug: 1 for slug in slugs_for_domain(domain)}
    quota: dict[str, int] = {}
    for dom, total in (("retail", 16), ("airline", 5), ("telecom", 9)):
        slugs = slugs_for_domain(dom)
        for i, slug in enumerate(slugs[:total]):
            quota[slug] = quota.get(slug, 0) + 1
    return quota


def _matches_any(slug: str, needles: tuple[str, ...]) -> bool:
    return any(needle in slug for needle in needles)


def _distribute(slugs: list[str], total: int, *, max_per_slug: int = 6) -> dict[str, int]:
    if total <= 0 or not slugs:
        return {}
    quota = {slug: 0 for slug in slugs}
    remaining = total
    cursor = 0
    while remaining > 0:
        slug = slugs[cursor % len(slugs)]
        if quota[slug] < max_per_slug:
            quota[slug] += 1
            remaining -= 1
        cursor += 1
        if cursor > len(slugs) * max_per_slug + len(slugs):
            raise ValueError(f"cannot_distribute_quota:total={total}:slugs={len(slugs)}:max={max_per_slug}")
    return {slug: count for slug, count in quota.items() if count > 0}


def _merge_quota(*parts: dict[str, int]) -> dict[str, int]:
    out: dict[str, int] = {}
    for part in parts:
        for slug, count in part.items():
            out[slug] = out.get(slug, 0) + count
    return out


def build_smoke300_quota() -> dict[str, int]:
    """300-task quality smoke: every catalog slug appears twice.

    This keeps the smoke set broad enough to catch per-family regressions while
    preventing a small number of failure_pattern slugs from dominating the
    quality gate before a larger 1.2k synthesis.
    """
    quota = _merge_quota(
        _distribute(slugs_for_domain("retail"), 100, max_per_slug=2),
        _distribute(slugs_for_domain("airline"), 100, max_per_slug=2),
        _distribute(slugs_for_domain("telecom"), 100, max_per_slug=2),
    )
    if sum(quota.values()) != 300:
        raise ValueError(f"smoke300_quota_sum:{sum(quota.values())}")
    return quota


def _domain_weight(domain: str, slug: str) -> int:
    if domain == "retail":
        if _matches_any(slug, ("multi", "split", "full_pending", "product_modify", "pending_items", "item_binding")):
            return 5
        if _matches_any(slug, ("payment", "gift", "calculate", "policy", "transfer", "blocker")):
            return 4
        if _matches_any(slug, ("return", "exchange", "cancel", "address", "profile")):
            return 3
        if _matches_any(slug, ("auth", "readonly", "read_stop")):
            return 1
        return 2
    if domain == "airline":
        if _matches_any(slug, ("cabin", "split_payment", "cancel_window", "origin_destination", "member_compensation")):
            return 6
        if _matches_any(slug, ("book", "update", "change", "cancel", "baggage", "certificate", "passenger")):
            return 4
        if _matches_any(slug, ("refusal", "false_claim", "policy_stop", "transfer_human")):
            return 1
        if _matches_any(slug, ("search", "flight_status", "read_stop")):
            return 2
        return 3
    if domain == "telecom":
        if _matches_any(slug, ("mms", "data_cap", "data_toggle", "airplane", "roaming", "mobile_data")):
            return 5
        if _matches_any(slug, ("vpn", "apn", "data_saver", "network", "sim")):
            return 4
        if _matches_any(slug, ("transfer", "billing", "service", "t2")):
            return 3
        return 2
    return 1


def _weighted_quota(domain: str, total: int, *, max_per_slug: int, required: tuple[str, ...] = ()) -> dict[str, int]:
    slugs = slugs_for_domain(domain)
    quota = {slug: 0 for slug in slugs}
    required_slugs = [slug for slug in slugs if _matches_any(slug, required)]
    for slug in required_slugs:
        if sum(quota.values()) < total:
            quota[slug] = 1
    remaining = total - sum(quota.values())
    weights = {slug: _domain_weight(domain, slug) for slug in slugs}
    exact = {slug: remaining * weights[slug] / max(1, sum(weights.values())) for slug in slugs}
    for slug in slugs:
        add = min(max_per_slug - quota[slug], int(exact[slug]))
        quota[slug] += max(0, add)
    while sum(quota.values()) < total:
        candidates = [slug for slug in slugs if quota[slug] < max_per_slug]
        if not candidates:
            raise ValueError(f"cannot_distribute_weighted_quota:{domain}:{total}:{max_per_slug}")
        slug = max(candidates, key=lambda item: (exact[item] - int(exact[item]), weights[item], -quota[item]))
        quota[slug] += 1
    while sum(quota.values()) > total:
        candidates = [slug for slug, count in quota.items() if count > (1 if slug in required_slugs else 0)]
        slug = min(candidates, key=lambda item: (weights[item], quota[item]))
        quota[slug] -= 1
    return {slug: count for slug, count in quota.items() if count > 0}


def build_pilot120_quota() -> dict[str, int]:
    """Pilot set: 40 per domain with required high-risk capability coverage."""
    return _merge_quota(
        _weighted_quota("retail", 40, max_per_slug=2, required=("multi", "gift", "payment", "transfer", "exchange", "return")),
        _weighted_quota("airline", 40, max_per_slug=2, required=("cabin", "split_payment", "cancel_window", "origin_destination", "baggage", "certificate", "book")),
        _weighted_quota("telecom", 40, max_per_slug=2, required=("mms", "data_cap", "data_toggle", "airplane", "roaming", "transfer")),
    )


def build_full1200_quota_v3() -> dict[str, int]:
    """1200 weighted tasks with no single slug dominating training."""
    quota = _merge_quota(
        _weighted_quota("retail", 420, max_per_slug=12),
        _weighted_quota("airline", 360, max_per_slug=10),
        _weighted_quota("telecom", 420, max_per_slug=12),
    )
    if sum(quota.values()) != 1200:
        raise ValueError(f"full1200_v3_quota_sum:{sum(quota.values())}")
    return quota


def build_full1600_quota_v1() -> dict[str, int]:
    """1600 weighted tasks using the same evo0 pressure weights as full1200_v3."""
    quota = _merge_quota(
        _weighted_quota("retail", 560, max_per_slug=15),
        _weighted_quota("airline", 480, max_per_slug=14),
        _weighted_quota("telecom", 560, max_per_slug=15),
    )
    if sum(quota.values()) != 1600:
        raise ValueError(f"full1600_v1_quota_sum:{sum(quota.values())}")
    return quota


def filter_quota_by_domain(quota: dict[str, int], domain: str) -> dict[str, int]:
    allowed = set(slugs_for_domain(domain))
    return {slug: count for slug, count in quota.items() if slug in allowed}

# Plan §2.3 @1200
QUOTA_1200: dict[str, int] = {
    # retail 655
    "evo0_multi_item_binding_before_write": 92,
    "evo0_split_delivered_order_writes": 78,
    "evo0_multi_write_pending_order": 72,
    "evo0_calculate_before_write": 68,
    "evo0_target_binding_then_write": 62,
    "evo0_payment_binding_before_write": 55,
    "evo0_pending_item_binding": 50,
    "evo0_option_filtering_no_loop": 48,
    "evo0_order_vs_profile_address": 42,
    "evo0_refusal_transfer_boundary": 38,
    "evo0_pending_write_stop": 28,
    "evo0_missing_tool_family": 28,
    # airline 203
    "evo0_long_post_change_service_chain": 38,
    "evo0_long_booking_payload_multi_passenger": 36,
    "evo0_long_change_then_compensation": 32,
    "evo0_search_onestop_then_update": 22,
    "evo0_write_after_evidence": 18,
    "evo0_real_booking_payload": 16,
    "evo0_passenger_payload_update": 14,
    "evo0_compensation_tool_family": 11,
    "evo0_refusal_communicate_only": 6,
    "evo0_short_path_direct_update": 5,
    "evo0_terminal_write_stop": 5,
    # telecom 342
    "evo0_agent_user_world_mixed_flow": 50,
    "evo0_device_troubleshooting_world_model": 48,
    "evo0_mms_user_world_assertion": 40,
    "evo0_app_permission_world_model": 34,
    "evo0_account_write_with_precondition": 30,
    "evo0_multifault_user_world_chain": 73,
    "evo0_deep_device_diagnostic_chain": 67,
}

# v2: fewer ultra-long airline chains; more write-after-evidence / short-path; +2 retail calculate (sum≈1200).
QUOTA_1200_V2: dict[str, int] = dict(QUOTA_1200)
QUOTA_1200_V2.update(
    {
        "evo0_long_booking_payload_multi_passenger": 30,
        "evo0_long_change_then_compensation": 28,
        "evo0_write_after_evidence": 22,
        "evo0_short_path_direct_update": 9,
        "evo0_calculate_before_write": 70,
    }
)


def scale_quota(quota: dict[str, int], target: int) -> dict[str, int]:
    total = sum(quota.values())
    if total <= 0:
        return {}
    scaled = {slug: max(1, int(count * target / total)) for slug, count in quota.items()}
    while sum(scaled.values()) > target:
        slug = max(scaled, key=scaled.get)
        scaled[slug] -= 1
    while sum(scaled.values()) < target:
        slug = max(quota, key=lambda s: quota[s])
        scaled[slug] += 1
    return scaled

# Plan §0.5 smoke @30 — retail 16 / airline 5 / telecom 9
QUOTA_SMOKE_30: dict[str, int] = {
    "evo0_multi_item_binding_before_write": 3,
    "evo0_split_delivered_order_writes": 3,
    "evo0_multi_write_pending_order": 2,
    "evo0_calculate_before_write": 2,
    "evo0_target_binding_then_write": 2,
    "evo0_payment_binding_before_write": 2,
    "evo0_pending_item_binding": 1,
    "evo0_option_filtering_no_loop": 1,
    "evo0_long_post_change_service_chain": 2,
    "evo0_long_booking_payload_multi_passenger": 2,
    "evo0_long_change_then_compensation": 1,
    "evo0_multifault_user_world_chain": 3,
    "evo0_deep_device_diagnostic_chain": 2,
    "evo0_agent_user_world_mixed_flow": 2,
    "evo0_device_troubleshooting_world_model": 2,
}


def _scale_quota(quota: dict[str, int], factor: float) -> dict[str, int]:
    if factor == 1.0:
        return dict(quota)
    scaled: dict[str, int] = {}
    remainders: list[tuple[str, float]] = []
    total = 0
    for slug, count in quota.items():
        exact = count * factor
        base = int(exact)
        scaled[slug] = base
        remainders.append((slug, exact - base))
        total += base
    target = int(round(sum(quota.values()) * factor))
    for slug, frac in sorted(remainders, key=lambda item: -item[1]):
        if total >= target:
            break
        scaled[slug] += 1
        total += 1
    return scaled


def _batch_quota(batch_index: int) -> dict[str, int]:
    return _scale_quota(QUOTA_1200, 0.25)


def _summarize(manifests: list[dict]) -> dict:
    by_domain: dict[str, int] = {}
    by_slug: dict[str, int] = {}
    for row in manifests:
        by_domain[row["domain"]] = by_domain.get(row["domain"], 0) + 1
        slug = row.get("failure_pattern") or "unknown"
        by_slug[slug] = by_slug.get(slug, 0) + 1
    return {"by_domain": by_domain, "by_slug": by_slug, "count": len(manifests)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--preset",
        choices=[
            "smoke30",
            "smoke300",
            "pilot100",
            "pilot120",
            "batch300",
            "full1200",
            "full1200_v2",
            "full1200_v3",
            "full1600_v1",
        ],
        default="full1200",
    )
    parser.add_argument(
        "--domain",
        choices=["retail", "airline", "telecom"],
        default=None,
        help="Synthesize only this domain (uses 50-slug catalog)",
    )
    parser.add_argument("--version-prefix", default=None, help="Task id prefix (default v04 for v2 presets)")
    parser.add_argument("--batch-index", type=int, default=1, help="1-4 for batch300 preset")
    parser.add_argument("--start-index", type=int, default=1)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument(
        "--weakness-map",
        type=Path,
        default=None,
        help="Write an auditable weakness_tag/domain/family/eval_variant/quota map",
    )
    parser.add_argument("--merge-inputs", nargs="*", type=Path, help="Merge task+manifest jsonl shards into one pair")
    parser.add_argument("--merge-output", type=Path, default=TASK_ROOT / "v03_native_tasks_1200_evo0.jsonl")
    parser.add_argument("--merge-manifest", type=Path, default=TASK_ROOT / "v03_internal_manifest_1200_evo0.jsonl")
    args = parser.parse_args()

    if args.merge_inputs:
        tasks: list[dict] = []
        manifests: list[dict] = []
        for path in args.merge_inputs:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    tasks.append(json.loads(line))
        manifest_paths = [Path(str(p).replace("_tasks_", "_manifest_")) for p in args.merge_inputs]
        for path in manifest_paths:
            if path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        manifests.append(json.loads(line))
        write_jsonl(args.merge_output, tasks)
        write_jsonl(args.merge_manifest, manifests)
        print(
            json.dumps(
                {
                    "merged_tasks": str(args.merge_output),
                    "merged_manifest": str(args.merge_manifest),
                    "count": len(tasks),
                    **_summarize(manifests),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    version_prefix = args.version_prefix
    if args.preset == "smoke30":
        quota = build_smoke_quota(args.domain)
        version_prefix = version_prefix or "v04"
        suffix = f"_{args.domain}" if args.domain else ""
        default_out = TASK_ROOT / f"v04_smoke_tasks_30{suffix}.jsonl"
        default_manifest = TASK_ROOT / f"v04_smoke_manifest_30{suffix}.jsonl"
    elif args.preset == "smoke300":
        quota = build_smoke300_quota()
        version_prefix = version_prefix or "v05"
        default_out = TASK_ROOT / "v05_smoke_tasks_300.jsonl"
        default_manifest = TASK_ROOT / "v05_smoke_manifest_300.jsonl"
    elif args.preset == "pilot100":
        quota = scale_quota(build_full_quota_v2(), 100)
        version_prefix = version_prefix or "v04"
        default_out = TASK_ROOT / "v04_pilot_tasks_100.jsonl"
        default_manifest = TASK_ROOT / "v04_pilot_manifest_100.jsonl"
    elif args.preset == "pilot120":
        quota = build_pilot120_quota()
        version_prefix = version_prefix or "v06"
        default_out = TASK_ROOT / "v06_pilot_tasks_120.jsonl"
        default_manifest = TASK_ROOT / "v06_pilot_manifest_120.jsonl"
    elif args.preset == "full1200_v2":
        quota = build_full_quota_v2()
        version_prefix = version_prefix or "v04"
        default_out = TASK_ROOT / "v04_native_tasks_1200_evo0.jsonl"
        default_manifest = TASK_ROOT / "v04_internal_manifest_1200_evo0.jsonl"
    elif args.preset == "full1200_v3":
        quota = build_full1200_quota_v3()
        version_prefix = version_prefix or "v06"
        default_out = TASK_ROOT / "v06_native_tasks_1200_evo0.jsonl"
        default_manifest = TASK_ROOT / "v06_internal_manifest_1200_evo0.jsonl"
    elif args.preset == "full1600_v1":
        quota = build_full1600_quota_v1()
        version_prefix = version_prefix or "v06"
        default_out = TASK_ROOT / "v06_native_tasks_1600_evo0.jsonl"
        default_manifest = TASK_ROOT / "v06_internal_manifest_1600_evo0.jsonl"
    elif args.preset == "batch300":
        quota = _batch_quota(args.batch_index)
        default_out = TASK_ROOT / f"v03_batch{args.batch_index:02d}_tasks_300.jsonl"
        default_manifest = TASK_ROOT / f"v03_batch{args.batch_index:02d}_manifest_300.jsonl"
    else:
        quota = QUOTA_1200
        version_prefix = version_prefix or "v03"
        default_out = TASK_ROOT / "v03_native_tasks_1200_evo0.jsonl"
        default_manifest = TASK_ROOT / "v03_internal_manifest_1200_evo0.jsonl"

    if args.domain:
        quota = filter_quota_by_domain(quota, args.domain)
        if not args.output:
            default_out = TASK_ROOT / f"v04_{args.domain}_{args.preset}_tasks.jsonl"
            default_manifest = TASK_ROOT / f"v04_{args.domain}_{args.preset}_manifest.jsonl"

    output = args.output or default_out
    manifest_path = args.manifest or default_manifest
    weakness_map_path = args.weakness_map or output.with_name(
        output.stem.replace("_tasks", "_weakness_map") + ".json"
    )
    tasks, manifests = synthesize_v03_task_bundle_by_quota(
        quota,
        start_index=args.start_index,
        include_auxiliary=False,
        version_prefix=version_prefix or "v03",
    )
    write_jsonl(output, tasks)
    write_jsonl(manifest_path, manifests)
    weakness_payload = write_weakness_map_json(weakness_map_path, quota_by_slug=quota)
    print(
        json.dumps(
            {
                "preset": args.preset,
                "output": str(output),
                "manifest": str(manifest_path),
                "weakness_map": str(weakness_map_path),
                "quota_sum": sum(quota.values()),
                "weakness_summary": weakness_payload["summary"],
                **_summarize(manifests),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
