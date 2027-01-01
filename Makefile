.PHONY: install run dev clean test reset help

install:
	pip install -r requirements.txt

run:
	python main.py

dev:
	BOTYARAENC_DEBUG=1 python main.py

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	find . -type f -name "*.tmp" -delete 2>/dev/null || true
	rm -rf build/ dist/ *.egg-info/

test:
	python -m unittest discover -s tests

reset:
	rm -f config.toml .default_password
	@echo "Config reset. Run 'make run' to start setup."

help:
	@echo "botyaraenc - Encryption CLI Tool"
	@echo ""
	@echo "Commands:"
	@echo "  make install  - Install dependencies"
	@echo "  make run      - Run the application"
	@echo "  make dev      - Run in debug mode"
	@echo "  make clean    - Clean cache files"
	@echo "  make test     - Run tests"
	@echo "  make reset    - Reset configuration"
	@echo "  make help     - Show this help"