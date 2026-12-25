"""Rules: match a bank description, then fill in its category, merchant, kind or method.

Saving or deleting a rule runs every rule again over imported rows that nobody has confirmed.
"""

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from kinbudget_api.db import Db
from kinbudget_api.models import Category, MatchType, Rule, Status, Transaction
from kinbudget_api.routers.common import found
from kinbudget_api.schemas import RuleFields, RuleIn, RuleOut, RulePreview, RuleSaved
from kinbudget_api.services import card_payments, ledger

router = APIRouter(prefix="/api/rules", tags=["rules"])

PREVIEW_EXAMPLES = 8


def rule_out(rule: Rule) -> RuleOut:
    own = RuleOut.model_fields.keys() - {"merchant"}
    return RuleOut(
        **{name: getattr(rule, name) for name in own},
        merchant=rule.merchant.name if rule.merchant else None,
    )


def _imported(session: Session) -> list[Transaction]:
    """Rows that came from a statement, newest first. Rules only ever touch these."""
    return list(
        session.scalars(
            select(Transaction)
            .where(Transaction.statement_line_id.is_not(None))
            .order_by(Transaction.date.desc(), Transaction.id.desc())
        )
    )


def _reclassify(session: Session) -> int:
    """Run all rules again, then pair any card payments the new classification makes certain."""
    changed = ledger.apply_rules(session, _imported(session))
    card_payments.auto_pair(session)
    return changed


def _save(session: Session, rule: Rule, body: RuleIn) -> RuleSaved:
    if body.category_id:
        found(session, Category, body.category_id)
    merchant = ledger.merchant_named(session, body.merchant)
    for name, value in body.model_dump(exclude={"merchant"}).items():
        setattr(rule, name, value)
    rule.merchant_id = merchant.id if merchant else None
    session.add(rule)
    session.flush()
    session.refresh(rule)
    return RuleSaved(rule=rule_out(rule), changed=_reclassify(session))


@router.get("")
def rules(session: Db) -> list[RuleOut]:
    return [rule_out(rule) for rule in ledger.ordered_rules(session)]


@router.get("/suggestion")
def suggestion(transaction_id: int, session: Db) -> dict[str, str]:
    """A pattern for a new rule: the description without the reference numbers at its end."""
    item = found(session, Transaction, transaction_id)
    return {"pattern": ledger.suggest_pattern(item.description)}


@router.post("/preview")
def preview_rule(body: RuleFields, session: Db) -> RulePreview:
    """How many imported rows a pattern would match, before it is saved."""
    return _preview(session, body.match_type, body.pattern)


def _preview(session: Session, match_type: MatchType, pattern: str) -> RulePreview:
    matching = [
        t for t in _imported(session) if ledger.rule_matches(match_type, pattern, t.description)
    ]
    return RulePreview(
        matching=len(matching),
        confirmed=sum(t.status is Status.CONFIRMED for t in matching),
        examples=list(dict.fromkeys(t.description for t in matching))[:PREVIEW_EXAMPLES],
    )


@router.post("", status_code=201)
def create_rule(body: RuleIn, session: Db) -> RuleSaved:
    return _save(session, Rule(), body)


@router.put("/{rule_id}")
def update_rule(rule_id: int, body: RuleIn, session: Db) -> RuleSaved:
    return _save(session, found(session, Rule, rule_id), body)


@router.delete("/{rule_id}", status_code=204)
def delete_rule(rule_id: int, session: Db) -> None:
    session.delete(found(session, Rule, rule_id))
    session.flush()
    _reclassify(session)
