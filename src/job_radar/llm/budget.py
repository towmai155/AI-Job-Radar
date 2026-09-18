"""Task-scoped accounting for every model or embedding request.

The object deliberately records requests, not invented prices: providers that do
not return token usage remain ``unknown``.  It is safe to pass through nested
services in a single task.
"""

from __future__ import annotations

from dataclasses import dataclass, field


class BudgetExhausted(RuntimeError):
    pass


@dataclass
class ModelUsage:
    operation: str
    reserved: int
    tokens: int | None = None
    estimated: bool = False
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass
class TaskBudgetContext:
    """A small, explicit budget passed from task orchestration to services."""

    request_limit: int = 24
    requests_used: int = 0
    usages: list[ModelUsage] = field(default_factory=list)

    def reserve(self, operation: str, count: int = 1) -> None:
        if self.requests_used + count > self.request_limit:
            raise BudgetExhausted("任务的模型调用预算已用完")
        self.requests_used += count
        self.usages.append(ModelUsage(operation=operation, reserved=count))

    def reconcile(
        self,
        *,
        tokens: int | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        estimated: bool = False,
    ) -> None:
        if self.usages:
            usage = self.usages[-1]
            usage.tokens = (
                tokens
                if tokens is not None
                else (
                    input_tokens + output_tokens
                    if input_tokens is not None and output_tokens is not None
                    else None
                )
            )
            usage.input_tokens = input_tokens
            usage.output_tokens = output_tokens
            usage.estimated = estimated

    def view(self) -> dict[str, object]:
        known = sum(item.tokens or 0 for item in self.usages if item.tokens is not None)
        known_input = sum(
            item.input_tokens or 0 for item in self.usages if item.input_tokens is not None
        )
        known_output = sum(
            item.output_tokens or 0 for item in self.usages if item.output_tokens is not None
        )
        return {
            "model_requests": self.requests_used,
            "model_request_limit": self.request_limit,
            "tokens": known if any(item.tokens is not None for item in self.usages) else None,
            "input_tokens": (
                known_input
                if any(item.input_tokens is not None for item in self.usages)
                else None
            ),
            "output_tokens": (
                known_output
                if any(item.output_tokens is not None for item in self.usages)
                else None
            ),
            "usage_state": "known" if self.usages and all(item.tokens is not None for item in self.usages) else "unknown",
        }
