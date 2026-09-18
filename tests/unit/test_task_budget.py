import pytest

from job_radar.llm.budget import BudgetExhausted, TaskBudgetContext
from job_radar.llm.embedding import FakeEmbedding


@pytest.mark.asyncio
async def test_budget_context_rejects_calls_over_the_reserved_limit():
    budget = TaskBudgetContext(request_limit=1)
    budget.reserve("test")
    assert budget.view()["model_requests"] == 1
    with pytest.raises(BudgetExhausted):
        budget.reserve("one-more")


@pytest.mark.asyncio
async def test_embedding_reserves_task_budget_before_vector_work():
    budget = TaskBudgetContext(request_limit=1)
    vectors = await FakeEmbedding(8).embed_query("岗位分析", budget=budget)
    assert len(vectors) == 8
    assert budget.usages[0].operation == "embedding"
    with pytest.raises(BudgetExhausted):
        await FakeEmbedding(8).embed_query("第二次", budget=budget)


def test_budget_view_keeps_input_and_output_tokens_separate():
    budget = TaskBudgetContext(request_limit=1)
    budget.reserve("chat")
    budget.reconcile(input_tokens=12, output_tokens=5)

    view = budget.view()
    assert view["input_tokens"] == 12
    assert view["output_tokens"] == 5
    assert view["tokens"] == 17
