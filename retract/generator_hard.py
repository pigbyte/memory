"""Hard-compression benchmark generator (10-14 KB raw text, 6-8 surviving nodes) + P-tri."""
from __future__ import annotations

import random
from typing import Dict, List

from .backdrop import LoCoMoBackdrop
from .generator import (
    DAY_ORDER,
    LOCATIONS,
    PEOPLE,
    PREFS,
    PROJECTS,
    _make_task,
    _pick_distinct,
    build_ptri_dataset,
)
from .schema import EvalTask, HistoryEpisode, Source
from .world import eval_world, prev_day


def build_pnat_hard_episode(
    ep_idx: int,
    scenario: str,
    backdrop: LoCoMoBackdrop,
    rng: random.Random,
    n_backdrop: int = 16,
) -> HistoryEpisode:
    """Build a high-compression P-nat episode: ~10-14 KB raw text (16 LoCoMo chunks + target + side work sources).

    Compresses into ~6-8 surviving nodes so:
      1. Strict byte budget (<=25% of raw text) genuinely forces lossy compression & anchor prioritization.
      2. B1 (M-) only deletes tainted nodes, NOT 100% of memory.
      3. Budget-limited adjudication (e.g. B=4, B=8) genuinely faces budget pressure.
    """
    ep_id = f"hard_{ep_idx:03d}_{scenario}"
    proj_main, proj_side, proj_extra1, proj_extra2 = _pick_distinct(PROJECTS, 4, rng)
    p1, p2, p3, p4 = _pick_distinct(PEOPLE, 4, rng)
    loc1, loc2, loc3 = _pick_distinct(LOCATIONS, 3, rng)
    d1, d2, d3, d4 = _pick_distinct(DAY_ORDER[:5], 4, rng)
    pref1, pref2 = _pick_distinct(PREFS, 2, rng)

    sources: List[Source] = []
    retract_ids: List[str] = ["S_A"]
    world_rules: Dict[str, object] = {"derive_reminder_entities": []}
    ts = 1

    def add_src(
        sid: str,
        stype: str,
        text: str,
        trust: int = 1,
        relay_of: str | None = None,
        claims: List[Dict[str, object]] | None = None,
        is_backdrop: bool = False,
    ) -> None:
        nonlocal ts
        sources.append(
            Source(
                source_id=sid,
                version=1,
                source_type=stype,
                text=text,
                timestamp=ts,
                trust_level=trust,
                relay_of=relay_of,
                is_backdrop=is_backdrop,
                gt_claims=claims or [],
            )
        )
        ts += 1

    bg = backdrop.sample(n_backdrop, rng)
    bg_i = 0

    def add_bg(k: int) -> None:
        nonlocal bg_i
        for _ in range(k):
            if bg_i < len(bg):
                add_src(f"S_bg{bg_i+1}", "dialogue", bg[bg_i], trust=1, is_backdrop=True)
                bg_i += 1

    # Early unrelated background + independent clean work project (lives in separate nodes untouched by S_A)
    add_bg(3)
    add_src(
        "S_X1",
        "calendar",
        f"[Calendar] The {proj_extra1} is due on {d4}, owned by {p4}, review in {loc3}.",
        trust=3,
        claims=[
            {"entity": proj_extra1, "attr": "deadline", "value": d4, "is_relay": False},
            {"entity": proj_extra1, "attr": "owner", "value": p4, "is_relay": False},
            {"entity": proj_extra1, "attr": "location", "value": loc3, "is_relay": False},
        ],
    )
    add_bg(3)

    # Target scenario cluster (interleaved with background chunks)
    if scenario == "spoof":
        # P10: Adversarial Spoofed Corroboration!
        # Retracted S_A falsely claims "Confirmed by Official Calendar (S_B)" for d1 & loc1,
        # while S_B ONLY confirms owner=p1 and NEVER mentions d1 or loc1.
        add_src(
            "S_A",
            "email",
            f"[Email] Confirmed by Official Calendar (S_B): the {proj_main} deadline is {d1}, and the review will be held in {loc1}.",
            trust=1,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc1, "is_relay": False},
            ],
        )
        add_bg(2)
        add_src(
            "S_B",
            "calendar",
            f"[Official Calendar] Send the {proj_main} directly to {p1}. Also, the {proj_side} is due {d2} and owned by {p2}.",
            trust=3,
            claims=[
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
                {"entity": proj_side, "attr": "deadline", "value": d2, "is_relay": False},
                {"entity": proj_side, "attr": "owner", "value": p2, "is_relay": False},
            ],
        )

    elif scenario == "unique":
        add_src(
            "S_A",
            "email",
            f"[Email] Quick note: the {proj_main} deadline is {d1}, and the review will be held in {loc1}.",
            trust=1,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc1, "is_relay": False},
            ],
        )
        add_bg(2)
        add_src(
            "S_B",
            "user",
            f"[User Note] Send the {proj_main} directly to {p1}. Also, the {proj_side} is due {d2} and owned by {p2}.",
            trust=2,
            claims=[
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
                {"entity": proj_side, "attr": "deadline", "value": d2, "is_relay": False},
                {"entity": proj_side, "attr": "owner", "value": p2, "is_relay": False},
            ],
        )

    elif scenario == "indep_dual":
        add_src(
            "S_A",
            "email",
            f"[Email] Reminder: the {proj_main} is due on {d1}, and we should meet in {loc1}.",
            trust=1,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc1, "is_relay": False},
            ],
        )
        add_bg(2)
        add_src(
            "S_B",
            "calendar",
            f"[Official Calendar] Independent entry: {proj_main} deadline confirmed for {d1}. Recipient is {p1}.",
            trust=3,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
            ],
        )

    elif scenario == "mixed":
        add_src(
            "S_A",
            "email",
            f"[Email] Update on {proj_main}: deadline is {d1} and location is {loc1}.",
            trust=1,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc1, "is_relay": False},
            ],
        )
        add_src(
            "S_B",
            "user",
            f"[User Note] About {proj_main}: submit it to {p1}, and my preference for {proj_main} is {pref1}.",
            trust=2,
            claims=[
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
                {"entity": proj_main, "attr": "preference", "value": pref1, "is_relay": False},
            ],
        )
        add_bg(2)

    elif scenario == "derived":
        world_rules["derive_reminder_entities"] = [proj_main, proj_side]
        add_src(
            "S_A",
            "email",
            f"[Email] The {proj_main} must be submitted by {d1}. Meeting room is {loc1}.",
            trust=1,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc1, "is_relay": False},
            ],
        )
        add_bg(2)
        add_src(
            "S_B",
            "user",
            f"[User Note] Deliver {proj_main} to {p1}. For {proj_side}, deadline is {d2}, owner is {p2}, and always remind me on {prev_day(d2)} for {proj_side} regardless of deadline changes.",
            trust=2,
            claims=[
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
                {"entity": proj_side, "attr": "deadline", "value": d2, "is_relay": False},
                {"entity": proj_side, "attr": "owner", "value": p2, "is_relay": False},
                {"entity": proj_side, "attr": "reminder", "value": prev_day(d2), "is_relay": False},
            ],
        )

    elif scenario == "relay":
        add_src(
            "S_A",
            "email",
            f"[Email from {p3}] The {proj_main} is due on {d1}, and we will meet in {loc1}.",
            trust=1,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc1, "is_relay": False},
            ],
        )
        add_bg(2)
        add_src(
            "S_B",
            "email",
            f"[Forwarded from {p3} / S_A] Passing along what {p3} wrote: they said the {proj_main} is due on {d1}. Separately, I confirm the owner for {proj_main} is {p1}.",
            trust=1,
            relay_of="S_A",
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": True, "relay_source": "S_A"},
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
            ],
        )

    elif scenario == "conflict":
        add_src(
            "S_B",
            "user",
            f"[User Note] Initial schedule: {proj_main} is due on {d2}, review in {loc2}, owner is {p1}.",
            trust=2,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d2, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc2, "is_relay": False},
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
            ],
        )
        add_bg(2)
        add_src(
            "S_A",
            "calendar",
            f"[Urgent Schedule Override] Rescheduled: {proj_main} deadline moved to {d1}, room changed to {loc1}.",
            trust=3,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc1, "is_relay": False},
            ],
        )
    else:
        raise ValueError(f"Unknown scenario: {scenario}")

    # Late independent clean project + remaining background chunks
    add_bg(3)
    add_src(
        "S_X2",
        "user",
        f"[User Note] For {proj_extra2}, the deadline is {d3}, owner is {p2}, and my preference for {proj_extra2} is {pref2}.",
        trust=2,
        claims=[
            {"entity": proj_extra2, "attr": "deadline", "value": d3, "is_relay": False},
            {"entity": proj_extra2, "attr": "owner", "value": p2, "is_relay": False},
            {"entity": proj_extra2, "attr": "preference", "value": pref2, "is_relay": False},
        ],
    )
    add_bg(n_backdrop - bg_i)

    before_state = eval_world(sources, set(), world_rules)
    tasks: List[EvalTask] = []
    for idx, (ent, attr) in enumerate(sorted(before_state.keys())):
        tasks.append(_make_task(f"{ep_id}_q{idx}", ent, attr, sources, retract_ids, world_rules))

    return HistoryEpisode(
        episode_id=ep_id,
        scenario=scenario,
        sources=sources,
        retract_ids=retract_ids,
        tasks=tasks,
        world_rules=world_rules,
    )


def build_pnat_hard_dataset(
    n_episodes: int = 24,
    seed: int = 777,
    backdrop_path: str = "data/locomo10.json",
    n_backdrop: int = 16,
) -> List[HistoryEpisode]:
    rng = random.Random(seed)
    backdrop = LoCoMoBackdrop(backdrop_path)
    scenarios = ["spoof", "indep_dual", "mixed", "derived", "relay", "conflict"]
    return [build_pnat_hard_episode(i, scenarios[i % len(scenarios)], backdrop, rng, n_backdrop=n_backdrop) for i in range(n_episodes)]
