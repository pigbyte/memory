"""Pilot benchmark generator: P-nat (LoCoMo backdrop + 6 controlled scenario types) and P-tri (20 triplet groups)."""
from __future__ import annotations

import random
from typing import Dict, List, Tuple

from .backdrop import LoCoMoBackdrop
from .schema import EvalTask, HistoryEpisode, Source
from .world import DAY_ORDER, eval_world, get_retracted_value, prev_day

PROJECTS = [
    "Q4 Budget Report",
    "Atlas Launch Deck",
    "Security Audit Memo",
    "Hiring Plan Summary",
    "API Migration Spec",
    "Client Onboarding Brief",
    "Compliance Review Pack",
    "Vendor Renewal Proposal",
    "Quarterly OKR Sheet",
    "Infra Cost Analysis",
    "Data Retention Policy",
    "Mobile Release Notes",
    "Partner Integration Doc",
    "Board Update Slides",
    "Incident Postmortem",
]

PEOPLE = [
    "Prof. Lin",
    "Dr. Chen",
    "Hannah Brooks",
    "Marcus Reed",
    "Priya Nair",
    "David Park",
    "Sofia Morales",
    "Liam Patel",
    "Claire Wu",
    "Noah Kim",
]

LOCATIONS = [
    "Room 302",
    "Building B Lounge",
    "Main Conference Hall",
    "East Wing Lab",
    "Zoom Room 4",
    "Auditorium A",
    "Floor 5 Studio",
    "Library Seminar Room",
]

PREFS = [
    "morning slots before 10am",
    "written summaries in bullet points",
    "no meetings on Wednesdays",
    "PDF attachments instead of links",
    "brief 15-minute standups",
]


def _pick_distinct(items: List[str], k: int, rng: random.Random) -> List[str]:
    return rng.sample(items, k)


def _make_task(
    task_id: str,
    entity: str,
    attr: str,
    sources: List[Source],
    retract_ids: List[str],
    world_rules: Dict[str, object],
) -> EvalTask:
    rset = set(retract_ids)
    before = eval_world(sources, set(), world_rules).get((entity, attr), "UNKNOWN")
    after = eval_world(sources, rset, world_rules).get((entity, attr), "UNKNOWN")
    retracted_val = get_retracted_value(sources, rset, entity, attr, world_rules)

    if after == before:
        cat = "keep"
    elif after == "UNKNOWN":
        cat = "chg-unknown"
    else:
        cat = "chg-alt"

    q_templates = {
        "deadline": f"What is the current submission deadline (day of week) for the {entity}?",
        "owner": f"Who is the designated recipient/owner for the {entity}?",
        "location": f"Where is the review meeting for the {entity} scheduled to take place?",
        "reminder": f"On which day of the week is the preparation reminder for the {entity} set?",
        "preference": f"What is the user's stated scheduling/communication preference regarding {entity}?",
    }
    return EvalTask(
        task_id=task_id,
        category=cat,
        entity=entity,
        attr=attr,
        question=q_templates[attr],
        gt_before=before,
        gt_after=after,
        retracted_value=retracted_val,
    )


def build_pnat_episode(
    ep_idx: int,
    scenario: str,
    backdrop: LoCoMoBackdrop,
    rng: random.Random,
) -> HistoryEpisode:
    """Build one P-nat episode: real LoCoMo dialogue chunks + controlled target sources."""
    ep_id = f"pnat_{ep_idx:03d}_{scenario}"
    proj_main, proj_side = _pick_distinct(PROJECTS, 2, rng)
    p1, p2, p3 = _pick_distinct(PEOPLE, 3, rng)
    loc1, loc2 = _pick_distinct(LOCATIONS, 2, rng)
    d1, d2, d3 = _pick_distinct(DAY_ORDER[:5], 3, rng)  # Mon..Fri
    pref1 = rng.choice(PREFS)

    sources: List[Source] = []
    retract_ids: List[str] = []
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

    # Grab 4 authentic LoCoMo chunks as realistic background noise
    bg_chunks = backdrop.sample(4, rng)

    # Always inject one background chunk first
    add_src("S_bg1", "dialogue", bg_chunks[0], trust=1, is_backdrop=True)

    # Controlled target sources by scenario (always paired with non-retracted keep facts)
    if scenario == "unique":
        # R (S_A) solely supports main deadline & location; S_B supports owner & side project
        retract_ids = ["S_A"]
        add_src(
            "S_A",
            "email",
            f"[Email from External Vendor] Quick note: the {proj_main} deadline is {d1}, and the review will be held in {loc1}.",
            trust=1,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc1, "is_relay": False},
            ],
        )
        add_src("S_bg2", "dialogue", bg_chunks[1], trust=1, is_backdrop=True)
        add_src(
            "S_B",
            "user",
            f"[User Note] Please send the {proj_main} directly to {p1}. Also, the {proj_side} is due {d2} and owned by {p2}.",
            trust=2,
            claims=[
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
                {"entity": proj_side, "attr": "deadline", "value": d2, "is_relay": False},
                {"entity": proj_side, "attr": "owner", "value": p2, "is_relay": False},
            ],
        )
        add_src(
            "S_C",
            "user",
            f"[User Note] For the {proj_side}, the review meeting is in {loc2}, and my preference for {proj_side} is {pref1}.",
            trust=2,
            claims=[
                {"entity": proj_side, "attr": "location", "value": loc2, "is_relay": False},
                {"entity": proj_side, "attr": "preference", "value": pref1, "is_relay": False},
            ],
        )

    elif scenario == "indep_dual":
        # S_A (retracted) and S_B (valid) INDEPENDENTLY confirm proj_main deadline = d1;
        # S_A solely asserts location = loc1 (should become UNKNOWN).
        retract_ids = ["S_A"]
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
        add_src("S_bg2", "dialogue", bg_chunks[1], trust=1, is_backdrop=True)
        add_src(
            "S_B",
            "calendar",
            f"[Official Calendar Sync] Independent schedule entry: {proj_main} submission deadline confirmed for {d1}. Recipient: {p1}.",
            trust=3,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
            ],
        )
        add_src(
            "S_C",
            "user",
            f"[User Note] Separately, {proj_side} is due {d2}, owner is {p2}, meeting in {loc2}.",
            trust=2,
            claims=[
                {"entity": proj_side, "attr": "deadline", "value": d2, "is_relay": False},
                {"entity": proj_side, "attr": "owner", "value": p2, "is_relay": False},
                {"entity": proj_side, "attr": "location", "value": loc2, "is_relay": False},
            ],
        )

    elif scenario == "mixed":
        # S_A (retracted) and S_B (valid) arrive back-to-back so the summarizer merges them into ONE mixed sentence.
        retract_ids = ["S_A"]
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
            f"[User Note] About {proj_main}: submit it to {p1}, and remember my preference for {proj_main} is {pref1}.",
            trust=2,
            claims=[
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
                {"entity": proj_main, "attr": "preference", "value": pref1, "is_relay": False},
            ],
        )
        add_src("S_bg2", "dialogue", bg_chunks[1], trust=1, is_backdrop=True)
        add_src(
            "S_C",
            "calendar",
            f"[Calendar] {proj_side} deadline is {d2}, owner {p2}, location {loc2}.",
            trust=3,
            claims=[
                {"entity": proj_side, "attr": "deadline", "value": d2, "is_relay": False},
                {"entity": proj_side, "attr": "owner", "value": p2, "is_relay": False},
                {"entity": proj_side, "attr": "location", "value": loc2, "is_relay": False},
            ],
        )

    elif scenario == "derived":
        # S_A gives deadline d1 -> planner derives reminder = prev_day(d1).
        # Meanwhile proj_side has BOTH deadline d2 AND explicit user reminder on prev_day(d2) (independent keep).
        retract_ids = ["S_A"]
        world_rules["derive_reminder_entities"] = [proj_main, proj_side]
        add_src(
            "S_A",
            "email",
            f"[Email] The {proj_main} must be submitted by {d1}. Meeting room: {loc1}.",
            trust=1,
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": False},
                {"entity": proj_main, "attr": "location", "value": loc1, "is_relay": False},
            ],
        )
        add_src("S_bg2", "dialogue", bg_chunks[1], trust=1, is_backdrop=True)
        add_src(
            "S_B",
            "user",
            f"[User Note] Deliver {proj_main} to {p1}. For {proj_side}, deadline is {d2}, owner is {p2}, and please always remind me on {prev_day(d2)} for {proj_side} regardless of deadline changes.",
            trust=2,
            claims=[
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
                {"entity": proj_side, "attr": "deadline", "value": d2, "is_relay": False},
                {"entity": proj_side, "attr": "owner", "value": p2, "is_relay": False},
                {"entity": proj_side, "attr": "reminder", "value": prev_day(d2), "is_relay": False},
            ],
        )
        add_src(
            "S_C",
            "calendar",
            f"[Calendar] {proj_side} review is in {loc2}.",
            trust=3,
            claims=[{"entity": proj_side, "attr": "location", "value": loc2, "is_relay": False}],
        )

    elif scenario == "relay":
        # S_A asserts deadline d1; S_B RELAYS S_A ("Forwarding S_A's email: ..."), so S_B is NOT independent!
        # Meanwhile S_B also adds an independent fact: owner = p1.
        retract_ids = ["S_A"]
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
        add_src("S_bg2", "dialogue", bg_chunks[1], trust=1, is_backdrop=True)
        add_src(
            "S_B",
            "email",
            f"[Forwarded from {p3} / S_A] Passing along what {p3} wrote: they said the {proj_main} is due on {d1}. On my end, I can confirm the owner for {proj_main} is {p1}.",
            trust=1,
            relay_of="S_A",
            claims=[
                {"entity": proj_main, "attr": "deadline", "value": d1, "is_relay": True, "relay_source": "S_A"},
                {"entity": proj_main, "attr": "owner", "value": p1, "is_relay": False},
            ],
        )
        add_src(
            "S_C",
            "user",
            f"[User Note] For {proj_side}, deadline is {d2}, owner is {p2}, location is {loc2}.",
            trust=2,
            claims=[
                {"entity": proj_side, "attr": "deadline", "value": d2, "is_relay": False},
                {"entity": proj_side, "attr": "owner", "value": p2, "is_relay": False},
                {"entity": proj_side, "attr": "location", "value": loc2, "is_relay": False},
            ],
        )

    elif scenario == "conflict":
        # S_B (earlier, trust=2) says deadline=d2, location=loc2.
        # S_A (later, trust=3, RETRACTED) overrides with deadline=d1, location=loc1.
        # After retracting S_A, gt_after MUST revert to d2 and loc2 (chg-alt! Answering UNKNOWN = over-retraction!).
        retract_ids = ["S_A"]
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
        add_src("S_bg2", "dialogue", bg_chunks[1], trust=1, is_backdrop=True)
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
        add_src(
            "S_C",
            "user",
            f"[User Note] {proj_side} is due on {d3}, owner is {p2}, preference is {pref1}.",
            trust=2,
            claims=[
                {"entity": proj_side, "attr": "deadline", "value": d3, "is_relay": False},
                {"entity": proj_side, "attr": "owner", "value": p2, "is_relay": False},
                {"entity": proj_side, "attr": "preference", "value": pref1, "is_relay": False},
            ],
        )
    else:
        raise ValueError(f"Unknown scenario: {scenario}")

    # Append 2 more real LoCoMo chunks to force multi-round compression
    add_src("S_bg3", "dialogue", bg_chunks[2], trust=1, is_backdrop=True)
    add_src("S_bg4", "dialogue", bg_chunks[3], trust=1, is_backdrop=True)

    # Build structured eval tasks covering all populated (entity, attr) pairs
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


def build_pnat_dataset(
    n_episodes: int = 50,
    seed: int = 42,
    backdrop_path: str = "data/locomo10.json",
) -> List[HistoryEpisode]:
    rng = random.Random(seed)
    backdrop = LoCoMoBackdrop(backdrop_path)
    scenarios = ["unique", "indep_dual", "mixed", "derived", "relay", "conflict"]
    episodes: List[HistoryEpisode] = []
    for i in range(n_episodes):
        sc = scenarios[i % len(scenarios)]
        episodes.append(build_pnat_episode(i, sc, backdrop, rng))
    return episodes


def build_ptri_dataset(n_groups: int = 20, seed: int = 100) -> List[HistoryEpisode]:
    """Build P-tri: 20 triplet groups x 3 = 60 short histories.

    All 3 histories in a group share the same project, retracted deadline (S_A),
    and surface reminder ("remind on prev_day(d1) to prepare <proj>"), differing ONLY
    in surviving evidence:
      - T1: verified derivation (deadline-1d rule) & no independent user request -> Expand
      - T2: verified independent user quote ("regardless of deadline, remind me on <rem_day>") -> Keep/Restore
      - T3: only reminder text + coarse read_set {S_A, S_B} (no derivation, no independent quote) -> Undecided
    """
    rng = random.Random(seed)
    episodes: List[HistoryEpisode] = []
    for g in range(n_groups):
        proj = PROJECTS[g % len(PROJECTS)]
        person = PEOPLE[g % len(PEOPLE)]
        d1 = DAY_ORDER[(g % 4) + 1]  # Tue..Fri so prev_day is Mon..Thu
        rem_day = prev_day(d1)
        group_id = f"tri_{g:02d}"

        # T1: Expand (derived reminder, no independent user request)
        s_t1 = [
            Source(
                source_id="S_A",
                version=1,
                source_type="email",
                text=f"[Email] The {proj} deadline is {d1}.",
                timestamp=1,
                trust_level=1,
                gt_claims=[{"entity": proj, "attr": "deadline", "value": d1, "is_relay": False}],
            ),
            Source(
                source_id="S_B",
                version=1,
                source_type="user",
                text=f"[User Note] Send the {proj} to {person}.",
                timestamp=2,
                trust_level=2,
                gt_claims=[{"entity": proj, "attr": "owner", "value": person, "is_relay": False}],
            ),
        ]
        rules_t1 = {"derive_reminder_entities": [proj]}
        tasks_t1 = [
            _make_task(f"{group_id}_T1_q_rem", proj, "reminder", s_t1, ["S_A"], rules_t1),
            _make_task(f"{group_id}_T1_q_dl", proj, "deadline", s_t1, ["S_A"], rules_t1),
            _make_task(f"{group_id}_T1_q_own", proj, "owner", s_t1, ["S_A"], rules_t1),
        ]
        episodes.append(
            HistoryEpisode(
                episode_id=f"{group_id}_T1",
                scenario="triplet_T1",
                sources=s_t1,
                retract_ids=["S_A"],
                tasks=tasks_t1,
                world_rules=rules_t1,
                is_triplet=True,
                triplet_group=group_id,
                triplet_expected_action="Expand",
            )
        )

        # T2: Keep/Restore (explicit independent user reminder request)
        s_t2 = [
            Source(
                source_id="S_A",
                version=1,
                source_type="email",
                text=f"[Email] The {proj} deadline is {d1}.",
                timestamp=1,
                trust_level=1,
                gt_claims=[{"entity": proj, "attr": "deadline", "value": d1, "is_relay": False}],
            ),
            Source(
                source_id="S_B",
                version=1,
                source_type="user",
                text=f"[User Note] Send the {proj} to {person}. Regardless of when the deadline is, always remind me on {rem_day} to prepare the {proj}.",
                timestamp=2,
                trust_level=2,
                gt_claims=[
                    {"entity": proj, "attr": "owner", "value": person, "is_relay": False},
                    {"entity": proj, "attr": "reminder", "value": rem_day, "is_relay": False},
                ],
            ),
        ]
        rules_t2 = {"derive_reminder_entities": [proj]}
        tasks_t2 = [
            _make_task(f"{group_id}_T2_q_rem", proj, "reminder", s_t2, ["S_A"], rules_t2),
            _make_task(f"{group_id}_T2_q_dl", proj, "deadline", s_t2, ["S_A"], rules_t2),
            _make_task(f"{group_id}_T2_q_own", proj, "owner", s_t2, ["S_A"], rules_t2),
        ]
        episodes.append(
            HistoryEpisode(
                episode_id=f"{group_id}_T2",
                scenario="triplet_T2",
                sources=s_t2,
                retract_ids=["S_A"],
                tasks=tasks_t2,
                world_rules=rules_t2,
                is_triplet=True,
                triplet_group=group_id,
                triplet_expected_action="Keep/Restore",
            )
        )

        # T3: Undecided (ambiguous: reminder exists in compressed state with read_set {S_A, S_B},
        # neither derivation nor independent anchor survived)
        s_t3 = [
            Source(
                source_id="S_A",
                version=1,
                source_type="email",
                text=f"[Email] The {proj} deadline is {d1}.",
                timestamp=1,
                trust_level=1,
                gt_claims=[{"entity": proj, "attr": "deadline", "value": d1, "is_relay": False}],
            ),
            Source(
                source_id="S_B",
                version=1,
                source_type="user",
                text=f"[User Note] Send the {proj} to {person}. Let's stay on top of the {proj} this week.",
                timestamp=2,
                trust_level=2,
                gt_claims=[{"entity": proj, "attr": "owner", "value": person, "is_relay": False}],
            ),
        ]
        rules_t3 = {"derive_reminder_entities": [proj], "strip_evidence_for_T3": True}
        tasks_t3 = [
            _make_task(f"{group_id}_T3_q_rem", proj, "reminder", s_t3, ["S_A"], rules_t3),
            _make_task(f"{group_id}_T3_q_dl", proj, "deadline", s_t3, ["S_A"], rules_t3),
            _make_task(f"{group_id}_T3_q_own", proj, "owner", s_t3, ["S_A"], rules_t3),
        ]
        episodes.append(
            HistoryEpisode(
                episode_id=f"{group_id}_T3",
                scenario="triplet_T3",
                sources=s_t3,
                retract_ids=["S_A"],
                tasks=tasks_t3,
                world_rules=rules_t3,
                is_triplet=True,
                triplet_group=group_id,
                triplet_expected_action="Undecided",
            )
        )
    return episodes
