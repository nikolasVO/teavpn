PYTHON ?= python3

.PHONY: help config config-check up web down logs probe check backend-test android-core ios-core ios-core-offline android ios
help:
	@printf '%s\n' 'make config        Sync public Android/iOS settings' 'make up            Local backend + MongoDB (Docker)' 'make web           Start the ASCII website with its API proxy (Docker)' 'make down          Stop containers, keep the database volume' 'make probe         Read-only backend liveness check' 'make check         Static audit + repository tests (no native build)' 'make backend-test  FastAPI unit tests with a fake database' 'make android-core  Kotlin logic checks (no Android SDK)' 'make ios-core      Swift Package tests (requires XCTest)' 'make ios-core-offline Swift logic checks (no XCTest or iOS SDK)' 'make android       Android debug APK (requires SDK)' 'make ios           iPhone simulator build (requires macOS/Xcode)' 'make desktop       Build and open the desktop app' 'make desktop-test  Desktop logic/security tests' 'make desktop-package Build all four desktop packages' 'make tv            Android TV APK + unit/lint' 'make tv-web        Open local TV web preview' 'make tv-package    Package TV web variants' 'make router        Open local router planner' 'make router-test   Router logic + browser checks' 'make router-package Package the router console'
config:
	$(PYTHON) scripts/configure.py
config-check:
	$(PYTHON) scripts/configure.py --check
up:
	docker compose up --build -d backend
web:
	docker compose --profile web up --build -d frontend
# Deliberately no -v: shutdown must not delete MongoDB data.
down:
	docker compose --profile web down
logs:
	docker compose logs --tail=100 -f backend
probe:
	$(PYTHON) scripts/probe_backend.py
check:
	$(PYTHON) scripts/check.py
backend-test:
	$(PYTHON) -m pytest tests/backend -q
android-core:
	bash mobile/android/scripts/test-core-offline.sh
ios-core:
	cd mobile/ios && swift test
ios-core-offline:
	bash mobile/ios/Scripts/test-core-offline.sh
android: config-check
	cd mobile/android && ./gradlew :core:test :app:assembleWebsiteDebug
ios: config-check
	bash mobile/ios/Scripts/build-simulator.sh 'TeaVPN Demo'

.PHONY: desktop desktop-test desktop-package
desktop:
	cd desktop && npm start
desktop-test:
	cd desktop && npm test
desktop-package:
	cd desktop && npm run package:all

.PHONY: tv tv-web tv-web-test tv-package router router-test router-package
tv:
	cd mobile/android && ./gradlew :tv:assembleDebug :tv:testDebugUnitTest :tv:lintDebug
tv-web:
	cd tv/web && npm run dev
tv-web-test:
	cd tv/web && npm test && npm run build && npm run test:ui
tv-package:
	cd tv/web && npm run package
router:
	cd routers/console && npm run build && python3 scripts/preview.py
router-test:
	cd routers/console && npm test && npm run build && npm run test:ui
router-package:
	cd routers/console && npm run package
