.PHONY: start stop restart update install ip

start:
	python app.py

stop:
	pkill -f "python app.py" || true
	lsof -ti :5001 | xargs kill -9 2>/dev/null || true

restart:
	pkill -f "python app.py" || true
	lsof -ti :5001 | xargs kill -9 2>/dev/null || true
	sleep 1
	python app.py

# Get the latest version from GitHub, then restart. If the download fails, Lloid keeps running as it is.
update:
	git pull --ff-only origin main
	$(MAKE) restart

install:
	pip install -r requirements.txt

ip:
	@echo "Local:   http://127.0.0.1:5001"
	@echo "Network: http://$$(ipconfig getifaddr en0 || ipconfig getifaddr en1):5001"
