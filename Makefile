.PHONY: infra-up infra-down migrate format lint test eval-rag collect-ragas eval-ragas seed-interviews seed-boos-knowledge seed-demo run-web run

infra-up:
	docker compose up -d

infra-down:
	docker compose down

migrate:
	alembic upgrade head

format:
	ruff format .

lint:
	ruff check .

test:
	pytest -q

eval-rag:
	python evals/rag/evaluate.py

collect-ragas:
	python evals/ragas/collect.py --user-id $(USER_ID)

eval-ragas:
	python evals/ragas/evaluate.py

seed-interviews:
	python scripts/seed_interview_questions.py

seed-boos-knowledge:
	python scripts/seed_boos_ai_knowledge.py --user-id $(USER_ID)

seed-demo:
	python scripts/seed_demo.py

run-web:
	cd apps/web && npm run dev

run:
	uvicorn apps.api.main:app --reload
