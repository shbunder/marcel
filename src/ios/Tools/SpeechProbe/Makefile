# The throwaway speech test app of MAR-318. Never lands; not part of Marcel's app.
# make test       the word-error measure's tests, on the Mac
# make sim        builds the app for the simulator
# make phone      builds the app for an iPhone (needs the Mac's Apple Development certificate)

DEVELOPER_DIR ?= /Applications/Xcode.app/Contents/Developer
export DEVELOPER_DIR
BUILD := $(CURDIR)/.build

.PHONY: test sim phone clean
test:
	@mkdir -p $(BUILD)
	xcrun swiftc -O SpeechProbe/WordError.swift Tests/main.swift -o $(BUILD)/word-error-tests
	$(BUILD)/word-error-tests

sim:
	xcodebuild build -quiet -project SpeechProbe.xcodeproj -target SpeechProbe -sdk iphonesimulator \
	  -configuration Debug SYMROOT=$(BUILD)/xcode COMPILER_INDEX_STORE_ENABLE=NO

phone:
	xcodebuild build -quiet -project SpeechProbe.xcodeproj -target SpeechProbe -sdk iphoneos \
	  -configuration Debug SYMROOT=$(BUILD)/xcode COMPILER_INDEX_STORE_ENABLE=NO -allowProvisioningUpdates

clean:
	rm -rf $(BUILD)
