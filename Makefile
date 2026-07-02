.PHONY: help setup data pipeline tests clean up down logs psql shell api

help:
	@echo "Sales ETL Pipeline - Available commands:"
	@echo "  make setup     - Create virtual env and install requirements"
	@echo "  make data      - Generate 30 days of sample data"
	@echo "  make pipeline  - Run the ETL pipeline manually for today"
	@echo "  make tests     - Run the test suite"
	@echo "  make clean     - Remove generated data, logs, and python cache"
	@echo ""
	@echo "Docker commands:"
	@echo "  make up        - Start all Docker services (Airflow, Postgres, Mock API)"
	@echo "  make down      - Stop all Docker services"
	@echo "  make down-v    - Stop all Docker services AND remove volumes (reset DB)"
	@echo "  make logs      - Tail Airflow scheduler logs"
	@echo "  make psql      - Open psql shell to the data warehouse"
	@echo "  make shell     - Open bash shell in the Airflow webserver container"
	@echo "  make api       - Test the Mock API (curl)"

setup:
	python -m venv .venv
	.venv/Scripts/pip install -r requirements.txt
	@echo "Setup complete. Run '.venv/Scripts/activate' to activate the virtual environment."

data:
	python scripts/generate_sample_data.py --days 30

pipeline:
	python run_pipeline.py

tests:
	pytest tests/ -v

clean:
	rm -rf data/raw/*.csv data/processed/*.csv data/errors/*.csv
	rm -rf data/tmp_xcom/*.parquet
	rm -rf logs/*.log logs/*.txt
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	@echo "Cleaned generated files and caches."

up:
	docker-compose up -d
	@echo "Services started. Airflow UI will be available at http://localhost:8080 shortly."

down:
	docker-compose down

down-v:
	docker-compose down -v
	@echo "Services stopped and volumes destroyed."

logs:
	docker-compose logs -f airflow-sched

psql:
	docker-compose exec postgres psql -U etl_user -d sales_dw

shell:
	docker-compose exec airflow-web bash

api:
	curl -s "http://localhost:5001/sales/schema" | jq || curl -s "http://localhost:5001/sales/schema"
