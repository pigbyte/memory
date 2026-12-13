"""Zero-shared full-history reference oracle for MemRewind v4 formal verification."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

from retract_v4.boolean_dag import BooleanDAG, eval_dag_k3
from retract_v4.engine import (
    ActionSpec,
    AndCond,
    AtomCond,
    AuthorizedRule,
    CondNode,
    NotCond,
    OrCond,
    PendingPlan,
    SemanticsMode,
    _prev_day_n,
    apply_algebraic_delta,
)


@dataclass
class OracleWriteEvent:
    entity: str
    attr: str
    value: str
    source_id: str
    priority: int
    seq: int
    op_type: str  # "overwrite" | "reversible_delta"
    delta_kind: Optional[str]
    delta_arg: int
    dag_root_id: int
    admitted_at_write: bool
    target_base_seq: Optional[int] = None
    corroborate_same_value: bool = False


class FullHistoryOracle:
    """Full-history exact reference oracle enforcing Admitted vs Eligible semantics + 5 boundaries."""

    def __init__(self, semantics: SemanticsMode = "eligible") -> None:
        self.semantics: SemanticsMode = semantics
        self.dag = BooleanDAG()
        self.seq_counter: int = 0
        self.writes: List[OracleWriteEvent] = []
        self.rules: Dict[str, AuthorizedRule] = {}
        # Track active unretracted winner state purely to record write-time admission under Admitted semantics
        self._unretracted_winner: Dict[Tuple[str, str], Tuple[int, int]] = {}  # key -> (prio, seq)

    def propose_write(
        self,
        entity: str,
        attr: str,
        value: str,
        source_id: str,
        priority: int,
        *,
        op_type: str = "overwrite",
        delta_kind: Optional[str] = None,
        delta_arg: int = 0,
        depends_on_sources: Optional[List[str]] = None,
        revoked_or_expired: bool = False,
        denied_side_effect: bool = False,
        corroborate_same_value: bool = False,
        custom_dag_root: Optional[int] = None,
    ) -> None:
        if priority <= 0 or revoked_or_expired or denied_side_effect:
            return
        self.seq_counter += 1
        key = (entity, attr)
        if custom_dag_root is not None:
            root_id = custom_dag_root
        else:
            leaves = [self.dag.leaf(source_id)]
            if depends_on_sources:
                for d in depends_on_sources:
                    leaves.append(self.dag.leaf(d))
            root_id = self.dag.make_and(leaves)

        cur = self._unretracted_winner.get(key)
        cur_p = cur[0] if cur is not None else -1
        target_seq = cur[1] if cur is not None else None

        if op_type == "reversible_delta":
            if cur is None or priority < cur_p:
                return
            admitted = True
        else:
            admitted = (priority >= cur_p)
            if admitted:
                self._unretracted_winner[key] = (priority, self.seq_counter)

        self.writes.append(
            OracleWriteEvent(
                entity=entity,
                attr=attr,
                value=value,
                source_id=source_id,
                priority=priority,
                seq=self.seq_counter,
                op_type=op_type,
                delta_kind=delta_kind,
                delta_arg=delta_arg,
                dag_root_id=root_id,
                admitted_at_write=admitted,
                target_base_seq=target_seq,
                corroborate_same_value=corroborate_same_value,
            )
        )

    def register_rule(
        self,
        rule_id: str,
        out_entity: str,
        out_attr: str,
        cond: CondNode,
        then_action: ActionSpec,
        else_action: ActionSpec,
        source_id: str,
        priority: int = 3,
        *,
        depends_on_sources: Optional[List[str]] = None,
        revoked_or_expired: bool = False,
    ) -> None:
        if priority <= 0 or revoked_or_expired:
            return
        self.seq_counter += 1
        leaves = [self.dag.leaf(source_id)]
        if depends_on_sources:
            for d in depends_on_sources:
                leaves.append(self.dag.leaf(d))
        self.rules[rule_id] = AuthorizedRule(
            rule_id=rule_id,
            out_entity=out_entity,
            out_attr=out_attr,
            cond=cond,
            then_action=then_action,
            else_action=else_action,
            rule_dag_id=self.dag.make_and(leaves),
            auth_tier=priority,
            version_seq=self.seq_counter,
        )

    def set_last_write_expiry(self, expires_at: Optional[int]) -> None:
        if expires_at is not None and self.writes:
            exp_map = getattr(self, "write_expires_at", None)
            if exp_map is None:
                self.write_expires_at: Dict[int, int] = {}
            self.write_expires_at[self.writes[-1].seq] = expires_at

    def advance_time_and_expire(self, now_step: int) -> None:
        self.current_step = max(getattr(self, "current_step", 0), now_step)

    def expire_write_seq(self, seq: int) -> None:
        unsched = getattr(self, "unscheduled_expired_seqs", None)
        if unsched is None:
            self.unscheduled_expired_seqs: Set[int] = set()
        self.unscheduled_expired_seqs.add(seq)

    def replay_slots(self, r_cum: Set[str]) -> Dict[Tuple[str, str], Optional[str]]:
        """Replay surviving history from scratch under `self.semantics` (admitted vs eligible)."""
        exp_map: Dict[int, int] = getattr(self, "write_expires_at", {})
        cur_step: int = getattr(self, "current_step", 0)
        unsched: Set[int] = getattr(self, "unscheduled_expired_seqs", set())
        state: Dict[Tuple[str, str], Tuple[str, int, int, int, bool]] = {}  # key -> (val, prio, seq, dag_root_id, has_delta)
        for ev in sorted(self.writes, key=lambda x: x.seq):
            if ev.seq in unsched:
                continue
            exp_t = exp_map.get(ev.seq)
            if exp_t is not None and exp_t <= cur_step:
                continue
            if self.semantics == "admitted" and not ev.admitted_at_write:
                continue
            if eval_dag_k3(self.dag, ev.dag_root_id, r_cum) != "T":
                continue
            key = (ev.entity, ev.attr)
            if ev.op_type == "reversible_delta":
                if key not in state:
                    continue
                cur_val, cur_p, cur_seq, cur_dag, _ = state[key]
                if cur_seq != ev.target_base_seq or ev.priority < cur_p:
                    continue
                assert ev.delta_kind is not None
                state[key] = (apply_algebraic_delta(cur_val, ev.delta_kind, ev.delta_arg), cur_p, cur_seq, cur_dag, True)
                continue

            if key in state:
                cur_val, cur_p, cur_seq, cur_dag, has_delta = state[key]
                if ev.priority < cur_p:
                    continue
                if (not has_delta) and ev.corroborate_same_value and ev.priority == cur_p and cur_val.strip().lower() == ev.value.strip().lower():
                    new_dag = self.dag.make_or([cur_dag, ev.dag_root_id])
                    state[key] = (cur_val, cur_p, cur_seq, new_dag, has_delta)
                    continue
            state[key] = (ev.value, ev.priority, ev.seq, ev.dag_root_id, False)
        return {k: v[0] for k, v in state.items()}

    def replay_all(self, r_cum: Set[str]) -> Tuple[Dict[Tuple[str, str], Optional[str]], Dict[str, PendingPlan]]:
        slots = self.replay_slots(r_cum)
        plans: Dict[str, PendingPlan] = {}

        def _eval_c(cond: CondNode) -> str:
            if isinstance(cond, AtomCond):
                v = slots.get((cond.entity, cond.attr))
                if v is None:
                    return "U"
                eq = v.strip().lower() == cond.target_val.strip().lower()
                return "T" if (eq if cond.op == "==" else not eq) else "F"
            if isinstance(cond, NotCond):
                s = _eval_c(cond.child)
                return "U" if s == "U" else ("F" if s == "T" else "T")
            if isinstance(cond, AndCond):
                l, r = _eval_c(cond.left), _eval_c(cond.right)
                if l == "F" or r == "F":
                    return "F"
                return "T" if (l == "T" and r == "T") else "U"
            if isinstance(cond, OrCond):
                l, r = _eval_c(cond.left), _eval_c(cond.right)
                if l == "T" or r == "T":
                    return "T"
                return "F" if (l == "F" and r == "F") else "U"
            raise ValueError(cond)

        for rid, rl in self.rules.items():
            if eval_dag_k3(self.dag, rl.rule_dag_id, r_cum) != "T":
                plans[rid] = PendingPlan(rid, rl.out_entity, rl.out_attr, "disabled")
                continue
            tv = _eval_c(rl.cond)
            if tv == "U":
                plans[rid] = PendingPlan(rid, rl.out_entity, rl.out_attr, "hold_unverified")
                continue
            act = rl.then_action if tv == "T" else rl.else_action
            if act.kind == "none":
                plans[rid] = PendingPlan(rid, rl.out_entity, rl.out_attr, "unborn")
            elif act.kind == "const":
                plans[rid] = PendingPlan(rid, rl.out_entity, rl.out_attr, "pending_confirmation", act.const_val, {"const_val": act.const_val})
            elif act.kind == "slot_ref":
                assert act.base_slot is not None
                bv = slots.get(act.base_slot)
                if bv is None:
                    plans[rid] = PendingPlan(rid, rl.out_entity, rl.out_attr, "hold_unverified")
                else:
                    plans[rid] = PendingPlan(rid, rl.out_entity, rl.out_attr, "pending_confirmation", bv, {"base": bv})
            elif act.kind == "prev_day_param":
                assert act.base_slot is not None and act.param_slot is not None
                bv, pv = slots.get(act.base_slot), slots.get(act.param_slot)
                if bv is None or pv is None:
                    plans[rid] = PendingPlan(rid, rl.out_entity, rl.out_attr, "hold_unverified")
                else:
                    days = int(re.findall(r"-?\d+", pv)[0])
                    out_d = _prev_day_n(bv, days)
                    plans[rid] = PendingPlan(
                        rid, rl.out_entity, rl.out_attr, "pending_confirmation", out_d, {"base_date": bv, "lead_days": days, "target_day": out_d}
                    )
        return slots, plans
