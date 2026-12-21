"""One spending limit per job for paid script corrections (stdlib only).

A call reserves its worst case first and is settled to reported usage afterwards.
Unreported or failed calls keep the full reservation. Prices come from the operator;
these figures bound list-price spend and are not billing records.
"""
from decimal import Decimal, InvalidOperation
import json

from ..state import StateError, atomic_write_json, read_json

_MILLION = Decimal(1_000_000)


def _amount(value):
    number = Decimal(str(value))
    if isinstance(value, bool) or not number.is_finite() or not 0 <= number <= 1000:
        raise ValueError("Invalid amount")
    return number


class CorrectionSpend:
    def __init__(self, job_dir, limit_usd="0", prices_json="{}"):
        self.path = job_dir / "correction_spend.json"
        self.calls, self.denial = [], ""
        try:
            self.limit = _amount(limit_usd)
            self.prices = {model: (_amount(p["input_per_million"]), _amount(p["output_per_million"]))
                           for model, p in json.loads(prices_json).items()}
            if self.path.exists():
                # Requeues share the limit with every earlier attempt of this job.
                self.calls = [{**c, "usd": str(_amount(c["usd"]))} for c in read_json(self.path)["calls"]]
        except (ValueError, TypeError, KeyError, AttributeError, InvalidOperation, StateError, OSError):
            self.limit, self.prices, self.denial = Decimal(0), {}, "invalid_spend_policy_or_record"

    @property
    def enabled(self):
        return self.limit > 0

    @property
    def governed(self):
        """Paid calls need a reservation: a limit is set, or the policy or record is damaged."""
        return self.enabled or self.denial == "invalid_spend_policy_or_record"

    @property
    def total(self):
        return sum((Decimal(c["usd"]) for c in self.calls), Decimal(0))

    def _save(self):
        atomic_write_json(self.path, {"schema_version": 1, "limit_usd": str(self.limit),
                                      "basis": "operator_list_prices_not_billing", "calls": self.calls})

    def reserve(self, purpose, model, prompt, max_output_tokens):
        """Return a call handle, or None when this call could exceed the limit."""
        if not self.enabled or model not in self.prices:
            self.denial = self.denial or ("model_not_priced" if self.enabled else "not_enabled")
            return None
        rate_in, rate_out = self.prices[model]
        # JSON prose averages about four bytes per token. Two is a safe upper bound.
        cost = (Decimal(len(prompt.encode()) // 2 + 64) * rate_in + max_output_tokens * rate_out) / _MILLION
        if self.total + cost > self.limit:
            self.denial = "limit_reached"
            return None
        call = {"purpose": purpose, "model": model, "usd": str(cost), "basis": "reserved"}
        self.calls.append(call)
        self._save()
        return call

    def settle(self, call, response):
        usage = getattr(response, "usage", None)
        tokens = [getattr(usage, k, None) for k in ("prompt_tokens", "completion_tokens")]
        if call is not None and all(type(t) is int and t >= 0 for t in tokens):
            rate_in, rate_out = self.prices[call["model"]]
            call.update(usd=str((tokens[0] * rate_in + tokens[1] * rate_out) / _MILLION), basis="reported_tokens")
            self._save()
