"""v03 synthesis entry point with surface-blueprint and rule-truth layering."""

from __future__ import annotations

from collections import defaultdict

from fategym_taskgen.blueprint_generator import deterministic_surface_blueprint
from fategym_taskgen.rule_truth_compiler import compile_task_from_seed
from fategym_taskgen.spec import CRM_AUXILIARY_TAG
from fategym_taskgen.synthesize import SeedFamily, seed_families, _weighted_seed


def _interleave_pairs(pairs: list[tuple[dict, dict]], key_fn) -> list[tuple[dict, dict]]:
    buckets: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    for pair in pairs:
        buckets[str(key_fn(pair[1]))].append(pair)
    ordered: list[tuple[dict, dict]] = []
    last_key: str | None = None
    while any(buckets.values()):
        candidates = sorted(
            (key for key, bucket in buckets.items() if bucket),
            key=lambda key: (-len(buckets[key]), key),
        )
        picked = next((key for key in candidates if key != last_key), candidates[0])
        ordered.append(buckets[picked].pop(0))
        if not buckets[picked]:
            del buckets[picked]
        last_key = picked
    return ordered


def interleave_tasks_by_domain(
    tasks: list[dict],
    manifests: list[dict],
    *,
    domain_order: tuple[str, ...] = ("telecom", "retail", "airline"),
) -> tuple[list[dict], list[dict]]:
    """Round-robin across domains; within each domain, round-robin across failure_pattern slugs."""
    buckets: dict[str, list[tuple[dict, dict]]] = {domain: [] for domain in domain_order}
    for task, manifest in zip(tasks, manifests):
        domain = str(
            ((task.get("user_scenario") or {}).get("instructions") or {}).get("domain")
            or task.get("domain")
            or "unknown"
        )
        buckets.setdefault(domain, []).append((task, manifest))
    for domain, bucket in list(buckets.items()):
        buckets[domain] = _interleave_pairs(bucket, lambda manifest: manifest.get("failure_pattern") or "unknown")
    out_tasks: list[dict] = []
    out_manifests: list[dict] = []
    pending = {domain: list(bucket) for domain, bucket in buckets.items()}
    while any(pending.values()):
        for domain in domain_order:
            bucket = pending.get(domain) or []
            if not bucket:
                continue
            task, manifest = bucket.pop(0)
            out_tasks.append(task)
            out_manifests.append(manifest)
    return out_tasks, out_manifests


def _seeds_for_slug(index: int, slug: str) -> list[SeedFamily]:
    return [seed for seed in seed_families(index) if seed.failure_pattern == slug]


def _validate_quota_seeds(quota_by_slug: dict[str, int], index: int) -> None:
    missing = [slug for slug in quota_by_slug if not _seeds_for_slug(index, slug)]
    if missing:
        raise ValueError(f"quota_missing_seed_for_slugs:{missing[:10]}:count={len(missing)}")


def synthesize_v03_task_bundle_by_quota(
    quota_by_slug: dict[str, int],
    *,
    start_index: int = 1,
    include_auxiliary: bool = False,
    version_prefix: str = "v03",
    max_tasks_per_seed: int = 15,
) -> tuple[list[dict], list[dict]]:
    """Generate tasks with exact counts per SeedFamily.failure_pattern slug."""
    remaining = {slug: max(0, int(count)) for slug, count in quota_by_slug.items() if int(count) > 0}
    if not remaining:
        return [], []
    _validate_quota_seeds(remaining, start_index)
    tasks: list[dict] = []
    manifests: list[dict] = []
    index = start_index
    slug_positions: dict[str, int] = defaultdict(int)
    seed_use_count: dict[str, int] = defaultdict(int)
    for slug in sorted(remaining):
        need = remaining[slug]
        slug_attempts = 0
        max_slug_attempts = max(need * 40, 80)
        while need > 0 and slug_attempts < max_slug_attempts:
            slug_attempts += 1
            index += 1
            candidates = _seeds_for_slug(index, slug)
            if not candidates:
                continue
            seed = candidates[slug_positions[slug] % len(candidates)]
            slug_positions[slug] += 1
            per_seed_cap = max_tasks_per_seed
            if len(candidates) == 1:
                per_seed_cap = max(per_seed_cap, need)
            if seed_use_count[seed.family] >= per_seed_cap:
                continue
            seed_use_count[seed.family] += 1
            if seed.mode == CRM_AUXILIARY_TAG and not include_auxiliary:
                continue
            task_id = f"fgiso_{version_prefix}_{len(tasks) + 1:06d}_{seed.domain}_{seed.family}"
            blueprint = deterministic_surface_blueprint(seed, index)
            task, manifest = compile_task_from_seed(
                task_id, seed, blueprint, apply_anti_hackbench=True
            )
            if not manifest.get("anti_hackbench", {}).get("ok", True):
                continue
            tasks.append(task)
            manifests.append(manifest)
            need -= 1
        if need > 0:
            raise ValueError(f"quota_not_filled:{slug}:{need}")
    return interleave_tasks_by_domain(tasks, manifests)


def synthesize_v03_task_bundle(
    count: int,
    domains: list[str] | None = None,
    start_index: int = 1,
    *,
    include_auxiliary: bool = False,
) -> tuple[list[dict], list[dict]]:
    domains = domains or ["retail", "airline", "telecom"]
    tasks: list[dict] = []
    manifests: list[dict] = []
    position = 0
    while len(tasks) < count:
        index = start_index + position
        seed = _weighted_seed(index, domains, position)
        position += 1
        if seed.mode == CRM_AUXILIARY_TAG and not include_auxiliary:
            continue
        task_id = f"fgiso_v03_{len(tasks) + 1:06d}_{seed.domain}_{seed.family}"
        blueprint = deterministic_surface_blueprint(seed, index)
        task, manifest = compile_task_from_seed(
            task_id, seed, blueprint, apply_anti_hackbench=False
        )
        tasks.append(task)
        manifests.append(manifest)
    return tasks, manifests
