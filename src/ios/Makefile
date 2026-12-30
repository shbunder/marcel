# The iPhone app. Run on a Mac with Xcode: `make -C src/ios check` from the repo root.
#
# Why not `xcodebuild test` or a scheme with a destination: on the owner's Mac xcodebuild lists no simulator as a
# destination when the SDK is newer than the installed simulator runtime. Nothing here needs a destination: the app
# is built with `-target … -sdk iphonesimulator`, each package's tests are built with SwiftPM for the simulator, and
# they run on a booted simulator through a small runner that carries the Keychain entitlement an app has.
# See README.md.

DEVELOPER_DIR ?= /Applications/Xcode.app/Contents/Developer
export DEVELOPER_DIR

BUILD   := $(CURDIR)/.build
ARCH    := $(shell uname -m)
SDK     := $(shell DEVELOPER_DIR=$(DEVELOPER_DIR) xcrun --sdk iphonesimulator --show-sdk-path)
SDK_VER := $(shell DEVELOPER_DIR=$(DEVELOPER_DIR) xcrun --sdk iphonesimulator --show-sdk-version)
PLAT    := $(DEVELOPER_DIR)/Platforms/iPhoneSimulator.platform/Developer
TRIPLE  := $(ARCH)-apple-ios18.0-simulator
RUNNER  := $(BUILD)/runner/SimTestRunner
# The simulator everything runs on. Pick one with `SIM=<udid>`, either exported in the shell or given on the command
# line (`make -C src/ios test SIM=<udid>`); both work. Without it, "Marcel Dev" is used, made on first use.
# `?=` keeps a SIM given from outside; a plain `=` here would overwrite it. Looked up when a recipe needs it
# (recursive), so `make app` and `make clean` never create one. A name instead of an id: `MARCEL_SIMULATOR`, which
# must name a simulator that already exists (a name that does not is refused, not created).
# The tests and `boot` refuse "Marcel Dev": they need a choice (require-simulator below). `make run` does not.
# SIM_GIVEN reads SIM without expanding it, so it is taken before `SIM ?=` below fills it in.
SIM_GIVEN := $(strip $(value SIM))
# MARCEL_SIMULATOR is passed to the script explicitly: a command-line name is a make variable, which the $(shell) does not
# see unless it is handed over. If the script refuses (a name that does not exist), it says why above; make then stops.
SIM     ?= $(or $(shell DEVELOPER_DIR=$(DEVELOPER_DIR) MARCEL_SIMULATOR='$(MARCEL_SIMULATOR)' python3 scripts/simulator.py $(SDK_VER)),$(error No simulator to use, see the message above))
# Which Marcel: the family's, or Marcel Test beside it with `EDITION=test` (MAR-356; README.md, "Marcel Test"). Each is
# built in a folder of its own, so building one never leaves the other half-built.
EDITION ?= family
ifeq ($(EDITION),test)
EDITION_FLAGS := -xcconfig Config/MarcelTest.xcconfig
XCODE_OUT := $(BUILD)/xcode-test
BUNDLE_ID := com.shbunder.marceltest
else ifeq ($(EDITION),family)
EDITION_FLAGS :=
XCODE_OUT := $(BUILD)/xcode
BUNDLE_ID := com.shbunder.marcel
else
$(error EDITION is "$(EDITION)": it must be family or test)
endif
APP_PATH := $(XCODE_OUT)/Debug-iphonesimulator/Marcel.app

# Every package with tests, by its package name, and the folder it lives in.
PACKAGES := PixelKit AvatarKit MarcelCore MarcelChat MarcelWelcome MarcelWidget
path_PixelKit      := PixelKit
path_AvatarKit     := AvatarKit
path_MarcelCore    := MarcelCore
path_MarcelChat    := Marcel/Chat
path_MarcelWelcome := Marcel/Welcome
path_MarcelWidget  := Marcel/Widget
# The packages whose tests compare pictures with the PNGs in their `__Snapshots__` folder.
SNAPSHOT_PACKAGES := PixelKit AvatarKit MarcelWelcome MarcelWidget
# The packages with a class `InDutchTests`, run in Dutch by `make test-dutch`.
DUTCH_PACKAGES := MarcelCore MarcelChat MarcelWelcome

.PHONY: check app app-test run run-demo screenshot reset test test-scripts test-dutch strings journeys boot \
  start-simulator require-simulator stop \
  clean $(addprefix test-,$(PACKAGES)) $(addprefix dutch-,$(DUTCH_PACKAGES)) \
  $(addprefix record-,$(SNAPSHOT_PACKAGES))

# Stops the tests and `boot` unless the simulator was chosen: SIM or MARCEL_SIMULATOR, in the shell or on the command
# line. Without one they would use "Marcel Dev", which may be paired with the live Marcel. It runs before anything
# else in those recipes, so nothing is built and no simulator is asked for. `make run` does not need it.
CHOSEN := $(SIM_GIVEN)$(strip $(MARCEL_SIMULATOR))
require-simulator:
	@[ -n '$(CHOSEN)' ] || { echo 'No simulator chosen, so the tests stop here. Choose one: make -C src/ios test SIM=<udid>, or export MARCEL_SIMULATOR="Marcel App Test". "Marcel Dev" is not used for tests. See src/ios/README.md, "The simulator".' >&2; exit 1; }

check: require-simulator app strings app-test test-scripts test test-dutch

# Marcel Test, for the simulator, so that a change that breaks only its build is seen here and not on the iPhone.
app-test:
	@$(MAKE) --no-print-directory app EDITION=test

# The app and its packages, for the simulator. SWIFT_ENABLE_EXPLICIT_MODULES=NO: a target build otherwise fails to
# order the package modules ("unable to resolve module dependency"). COMPILER_INDEX_STORE_ENABLE=NO: with Xcode 27 the
# build otherwise leaves about 2,000 index files in a folder called `-Xcc` inside Marcel.xcodeproj.
app:
	xcodebuild build -quiet -project Marcel.xcodeproj -target Marcel -sdk iphonesimulator -configuration Debug \
	  $(EDITION_FLAGS) SYMROOT=$(XCODE_OUT) ARCHS=$(ARCH) SWIFT_ENABLE_EXPLICIT_MODULES=NO COMPILER_INDEX_STORE_ENABLE=NO

# Every text the app shows has Dutch (MAR-250): each catalog is complete, and no English is left out of one. Reads what
# the compiler marked for translation in the last `make app`, so it runs after it. See README.md, "Languages".
strings:
	@python3 scripts/strings.py

# Start the simulator and wait until it is ready. Needs a chosen simulator (require-simulator).
boot: require-simulator start-simulator

start-simulator:
	@udid=$(SIM) && echo "Simulator: $$udid" && xcrun simctl bootstatus $$udid -b >/dev/null

# Try the app: build it, boot the simulator, show the Simulator window, install and launch. `ARGS` are passed to the
# app. A Mac whose Xcode has no Simulator app still runs it, without a window: look with `make screenshot`.
# It uses "Marcel Dev" when nothing is chosen, so it does not need require-simulator. `EDITION=test` runs Marcel Test
# beside the family's app (README.md, "Marcel Test"); `reset` takes that one away then.
run: app start-simulator
	@udid=$(SIM) && \
	  { open -a Simulator --args -CurrentDeviceUDID $$udid 2>/dev/null || \
	    echo "No Simulator app on this Mac: the app runs without a window. See it with: make screenshot"; } && \
	  xcrun simctl install $$udid $(APP_PATH) && \
	  xcrun simctl launch --terminate-running-process $$udid $(BUNDLE_ID) $(ARGS)

# The same, starting as already paired and sending one message by itself (README.md, "The demo switch").
# Debug builds only; it keeps nothing, so the next plain launch is a normal one.
run-demo:
	@$(MAKE) --no-print-directory run ARGS=-MarcelDemo

# A picture of what the simulator shows now.
screenshot:
	@mkdir -p $(BUILD) && xcrun simctl io $(SIM) screenshot $(BUILD)/screenshot.png 2>/dev/null && \
	  echo "$(BUILD)/screenshot.png"

# Take the app off the simulator, so the next `make run` starts at the welcome screen again.
reset:
	-xcrun simctl uninstall $(SIM) $(BUNDLE_ID)

stop:
	-xcrun simctl shutdown $(SIM)

$(RUNNER): Tools/SimTestRunner/main.swift Tools/SimTestRunner/entitlements.plist Tools/SimTestRunner/Info.plist
	@mkdir -p $(dir $@)
	SDKROOT=$(SDK) xcrun --sdk iphonesimulator swiftc -target $(TRIPLE) -sdk $(SDK) \
	  -F $(PLAT)/Library/Frameworks -I $(PLAT)/usr/lib -L $(PLAT)/usr/lib \
	  -Xlinker -rpath -Xlinker $(PLAT)/Library/Frameworks -Xlinker -rpath -Xlinker $(PLAT)/Library/PrivateFrameworks \
	  -Xlinker -rpath -Xlinker $(PLAT)/usr/lib \
	  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __entitlements -Xlinker Tools/SimTestRunner/entitlements.plist \
	  -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker Tools/SimTestRunner/Info.plist \
	  Tools/SimTestRunner/main.swift -o $@
	codesign --force -s - $@

# One package's tests: built with SwiftPM for the simulator in a scratch folder of its own, then run inside the
# booted simulator. `make test-MarcelCore` runs one; `make test` runs them all; `TESTS=SomeTests` runs one class.
# Xcode 27's SwiftPM puts the bundle in `<scratch>/debug/<Package>Tests.xctest`; Xcode 26's put it in
# `<scratch>/<arch>-apple-ios-simulator/debug/<Package>PackageTests.xctest`.
$(addprefix test-,$(PACKAGES)): test-%: require-simulator $(RUNNER) boot
	@echo "== $*"
	@swift build --quiet --package-path $(path_$*) --scratch-path $(BUILD)/spm/$* --build-tests \
	  --triple $(TRIPLE) --sdk $(SDK) -Xswiftc -F -Xswiftc $(PLAT)/Library/Frameworks \
	  -Xlinker -F -Xlinker $(PLAT)/Library/Frameworks
	@bundle=$(BUILD)/spm/$*/debug/$*Tests.xctest; \
	  [ -d $$bundle ] || bundle=$(BUILD)/spm/$*/$(ARCH)-apple-ios-simulator/debug/$*PackageTests.xctest; \
	  xcrun simctl spawn $(SIM) $(RUNNER) $$bundle $(TESTS)

test: $(addprefix test-,$(PACKAGES))

# The tests that read the screens in Dutch, run as on a phone set to Dutch (MAR-250). Every other test runs in English,
# whatever the simulator's language. The class `InDutchTests` of each package that has one; in English they skip.
test-dutch: $(addprefix dutch-,$(DUTCH_PACKAGES))

$(addprefix dutch-,$(DUTCH_PACKAGES)): dutch-%: require-simulator
	@echo "== $* in Dutch"
	@SIMCTL_CHILD_MARCEL_LANGUAGE=nl $(MAKE) --no-print-directory test-$* TESTS=InDutchTests

# The tests of the scripts in scripts/ (hands.py, which taps and reads the app in the simulator, journeys.py, and
# iphone.py, which puts Marcel Test on the iPhone), and that Marcel Test shares no name with the family's Marcel.
# No simulator or iPhone needed.
test-scripts:
	@echo "== scripts"
	@cd scripts && python3 -m unittest --quiet test_hands test_journeys test_makefile test_simulator test_strings \
	  test_editions test_iphone

# The twenty-three fixed journeys through the app, each against a stand-in backend of its own, in a simulator of its own
# ("Marcel Journeys" unless MARCEL_SIMULATOR names another). `JOURNEYS="comes-back 5"` runs some. See
# docs/testing-the-app.md.
journeys:
	@python3 scripts/journeys.py $(JOURNEYS)

# Re-record a package's reference pictures after a deliberate change to how something looks, then check them again.
# The recording run fails by design. Look at the new PNGs before committing them.
$(addprefix record-,$(SNAPSHOT_PACKAGES)): record-%:
	-@SIMCTL_CHILD_$(shell echo $* | tr a-z A-Z)_RECORD=1 $(MAKE) --no-print-directory test-$*
	@$(MAKE) --no-print-directory test-$*

clean:
	rm -rf $(BUILD)
