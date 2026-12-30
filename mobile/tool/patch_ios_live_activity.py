#!/usr/bin/env python3
"""Adds the RunActivity widget extension (the run's Live Activity on the lock screen and in the Dynamic
Island) to the generated ios/ Xcode project. Safe to run repeatedly.

- Copies ios_live_activity/ (the widget and its Info.plist) and RunActivityAttributes.swift from
  packages/looprun_live_activity into ios/RunActivity/, every time, so they follow the repository.
- Adds the RunActivity target to ios/Runner.xcodeproj once, embedded in the app ("Embed Foundation
  Extensions", placed before "Thin Binary" so Flutter's build has no cycle). Its bundle id is the app's
  plus ".RunActivity"; it takes the app's DEVELOPMENT_TEAM, so the signing you set up in Xcode carries over.

Usage: python3 tool/patch_ios_live_activity.py [path/to/ios]
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sys
from pathlib import Path

TARGET = "RunActivity"
APPEX = f"{TARGET}.appex"
SOURCES = ["RunActivityWidget.swift", "RunActivityAttributes.swift"]
DEPLOYMENT_TARGET = "16.2"


def oid(name: str) -> str:
    """A stable 24-hex-digit object id, so the result is the same on every machine."""
    return hashlib.md5(f"looprun-live-activity:{name}".encode()).hexdigest()[:24].upper()


def add_to_section(text: str, section: str, entry: str) -> str:
    end = f"/* End {section} section */"
    if end in text:
        return text.replace(end, entry + end, 1)
    block = f"\n/* Begin {section} section */\n{entry}/* End {section} section */\n"
    marker = "\t};\n\trootObject"
    if marker not in text:
        raise SystemExit("patch_ios_live_activity: unexpected project.pbxproj layout")
    return text.replace(marker, block + marker, 1)


def add_to_list(text: str, owner_pattern: str, key: str, item: str, after: str | None = None) -> str:
    """Adds `item` to the `key = ( ... );` list inside the object whose header matches owner_pattern."""
    m = re.search(owner_pattern, text)
    if not m:
        raise SystemExit(f"patch_ios_live_activity: could not find {owner_pattern!r}")
    start = m.end()
    lm = re.compile(rf"(\n(\t+){key} = \(\n)(.*?)(\n\t+\);)", re.S).search(text, start)
    if not lm:
        raise SystemExit(f"patch_ios_live_activity: no {key} list after {owner_pattern!r}")
    indent = lm.group(2) + "\t"
    body = lm.group(3)
    line = f"{indent}{item},"
    if after is not None:
        lines = body.split("\n") if body else []
        for i, existing in enumerate(lines):
            if after in existing:
                lines.insert(i + 1, line)
                break
        else:
            lines.append(line)
        new_body = "\n".join(lines)
    else:
        new_body = f"{body}\n{line}" if body.strip() else line
    return text[: lm.start(3)] + new_body + text[lm.end(3):]


def runner_setting(text: str, runner_list: str, key: str) -> str | None:
    """The value of a build setting in the Runner target's configurations, if any sets it."""
    m = re.search(rf"{runner_list} /\* Build configuration list for PBXNativeTarget \"Runner\" \*/ = \{{.*?\}};", text, re.S)
    ids = re.findall(r"([0-9A-F]{24}) /\*", m.group(0)) if m else []
    for cid in ids[1:]:
        cm = re.search(rf"\n\t\t{cid} /\* \w+ \*/ = \{{.*?\n\t\t\}};", text, re.S)
        if cm:
            vm = re.search(rf"\n\t+{key} = (.+?);\n", cm.group(0))
            if vm:
                return vm.group(1).strip().strip('"')
    return None


def patch_project(text: str) -> str:
    runner = re.search(r"([0-9A-F]{24}) /\* Runner \*/ = \{\n\t+isa = PBXNativeTarget;", text)
    project = re.search(r"([0-9A-F]{24}) /\* Project object \*/ = \{\n\t+isa = PBXProject;", text)
    if not runner or not project:
        raise SystemExit("patch_ios_live_activity: Runner target not found in project.pbxproj")
    runner_id, project_id = runner.group(1), project.group(1)
    runner_list = re.search(
        rf"{runner_id} /\* Runner \*/ = \{{.*?buildConfigurationList = ([0-9A-F]{{24}})", text, re.S).group(1)
    bundle_id = runner_setting(text, runner_list, "PRODUCT_BUNDLE_IDENTIFIER") or "app.looprun.looprun"
    team = runner_setting(text, runner_list, "DEVELOPMENT_TEAM")
    generated = re.search(r"([0-9A-F]{24}) /\* Generated\.xcconfig \*/ = \{isa = PBXFileReference", text)
    main_group = re.search(r"mainGroup = ([0-9A-F]{24});", text).group(1)
    products = re.search(r"productRefGroup = ([0-9A-F]{24})", text).group(1)
    resources = re.search(
        rf"{runner_id} /\* Runner \*/ = \{{.*?buildPhases = \(.*?([0-9A-F]{{24}}) /\* Resources \*/", text, re.S)

    ids = {k: oid(k) for k in (
        "target", "appex", "group", "info", "config_list", "debug", "release", "profile",
        "sources_phase", "frameworks_phase", "resources_phase", "embed_phase", "appex_build",
        "proxy", "dependency", *[f"ref:{s}" for s in SOURCES], *[f"build:{s}" for s in SOURCES])}

    # Files
    for s in SOURCES:
        text = add_to_section(text, "PBXBuildFile",
            f"\t\t{ids['build:' + s]} /* {s} in Sources */ = {{isa = PBXBuildFile; fileRef = {ids['ref:' + s]} /* {s} */; }};\n")
        text = add_to_section(text, "PBXFileReference",
            f"\t\t{ids['ref:' + s]} /* {s} */ = {{isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = {s}; sourceTree = \"<group>\"; }};\n")
    text = add_to_section(text, "PBXBuildFile",
        f"\t\t{ids['appex_build']} /* {APPEX} in Embed Foundation Extensions */ = {{isa = PBXBuildFile; fileRef = {ids['appex']} /* {APPEX} */; settings = {{ATTRIBUTES = (RemoveHeadersOnCopy, ); }}; }};\n")
    text = add_to_section(text, "PBXFileReference",
        f"\t\t{ids['info']} /* Info.plist */ = {{isa = PBXFileReference; lastKnownFileType = text.plist.xml; path = Info.plist; sourceTree = \"<group>\"; }};\n"
        f"\t\t{ids['appex']} /* {APPEX} */ = {{isa = PBXFileReference; explicitFileType = \"wrapper.app-extension\"; includeInIndex = 0; path = {APPEX}; sourceTree = BUILT_PRODUCTS_DIR; }};\n")

    # Group
    children = "".join(f"\t\t\t\t{ids['ref:' + s]} /* {s} */,\n" for s in SOURCES)
    text = add_to_section(text, "PBXGroup",
        f"\t\t{ids['group']} /* {TARGET} */ = {{\n\t\t\tisa = PBXGroup;\n\t\t\tchildren = (\n{children}"
        f"\t\t\t\t{ids['info']} /* Info.plist */,\n\t\t\t);\n\t\t\tpath = {TARGET};\n\t\t\tsourceTree = \"<group>\";\n\t\t}};\n")
    text = add_to_list(text, rf"\n\t\t{main_group}( /\* .*? \*/)? = \{{", "children", f"{ids['group']} /* {TARGET} */")
    text = add_to_list(text, rf"\n\t\t{products} /\* Products \*/ = \{{", "children", f"{ids['appex']} /* {APPEX} */")

    # Build phases of the extension
    for key, isa, name in (("sources_phase", "PBXSourcesBuildPhase", "Sources"),
                           ("frameworks_phase", "PBXFrameworksBuildPhase", "Frameworks"),
                           ("resources_phase", "PBXResourcesBuildPhase", "Resources")):
        files = "".join(f"\t\t\t\t{ids['build:' + s]} /* {s} in Sources */,\n" for s in SOURCES) if key == "sources_phase" else ""
        text = add_to_section(text, isa,
            f"\t\t{ids[key]} /* {name} */ = {{\n\t\t\tisa = {isa};\n\t\t\tbuildActionMask = 2147483647;\n"
            f"\t\t\tfiles = (\n{files}\t\t\t);\n\t\t\trunOnlyForDeploymentPostprocessing = 0;\n\t\t}};\n")

    # Embedding in the app
    text = add_to_section(text, "PBXCopyFilesBuildPhase",
        f"\t\t{ids['embed_phase']} /* Embed Foundation Extensions */ = {{\n\t\t\tisa = PBXCopyFilesBuildPhase;\n"
        f"\t\t\tbuildActionMask = 2147483647;\n\t\t\tdstPath = \"\";\n\t\t\tdstSubfolderSpec = 13;\n"
        f"\t\t\tfiles = (\n\t\t\t\t{ids['appex_build']} /* {APPEX} in Embed Foundation Extensions */,\n\t\t\t);\n"
        f"\t\t\tname = \"Embed Foundation Extensions\";\n\t\t\trunOnlyForDeploymentPostprocessing = 0;\n\t\t}};\n")
    after = f"{resources.group(1)} /* Resources */" if resources else None
    text = add_to_list(text, rf"\n\t\t{runner_id} /\* Runner \*/ = \{{\n\t+isa = PBXNativeTarget;", "buildPhases",
                       f"{ids['embed_phase']} /* Embed Foundation Extensions */", after=after)
    text = add_to_section(text, "PBXContainerItemProxy",
        f"\t\t{ids['proxy']} /* PBXContainerItemProxy */ = {{\n\t\t\tisa = PBXContainerItemProxy;\n"
        f"\t\t\tcontainerPortal = {project_id} /* Project object */;\n\t\t\tproxyType = 1;\n"
        f"\t\t\tremoteGlobalIDString = {ids['target']};\n\t\t\tremoteInfo = {TARGET};\n\t\t}};\n")
    text = add_to_section(text, "PBXTargetDependency",
        f"\t\t{ids['dependency']} /* PBXTargetDependency */ = {{\n\t\t\tisa = PBXTargetDependency;\n"
        f"\t\t\ttarget = {ids['target']} /* {TARGET} */;\n\t\t\ttargetProxy = {ids['proxy']} /* PBXContainerItemProxy */;\n\t\t}};\n")
    text = add_to_list(text, rf"\n\t\t{runner_id} /\* Runner \*/ = \{{\n\t+isa = PBXNativeTarget;", "dependencies",
                       f"{ids['dependency']} /* PBXTargetDependency */")

    # The target
    text = add_to_section(text, "PBXNativeTarget",
        f"\t\t{ids['target']} /* {TARGET} */ = {{\n\t\t\tisa = PBXNativeTarget;\n"
        f"\t\t\tbuildConfigurationList = {ids['config_list']} /* Build configuration list for PBXNativeTarget \"{TARGET}\" */;\n"
        f"\t\t\tbuildPhases = (\n\t\t\t\t{ids['sources_phase']} /* Sources */,\n\t\t\t\t{ids['frameworks_phase']} /* Frameworks */,\n"
        f"\t\t\t\t{ids['resources_phase']} /* Resources */,\n\t\t\t);\n\t\t\tbuildRules = (\n\t\t\t);\n"
        f"\t\t\tdependencies = (\n\t\t\t);\n\t\t\tname = {TARGET};\n\t\t\tproductName = {TARGET};\n"
        f"\t\t\tproductReference = {ids['appex']} /* {APPEX} */;\n"
        f"\t\t\tproductType = \"com.apple.product-type.app-extension\";\n\t\t}};\n")
    text = add_to_list(text, rf"\n\t\t{project_id} /\* Project object \*/ = \{{", "targets", f"{ids['target']} /* {TARGET} */")

    # Build settings (Debug, Release and Profile, like the app)
    base = f"\t\t\tbaseConfigurationReference = {generated.group(1)} /* Generated.xcconfig */;\n" if generated else ""
    for key, name in (("debug", "Debug"), ("release", "Release"), ("profile", "Profile")):
        settings = {
            "APPLICATION_EXTENSION_API_ONLY": "YES",
            "CLANG_ENABLE_MODULES": "YES",
            "CODE_SIGN_STYLE": "Automatic",
            "CURRENT_PROJECT_VERSION": '"$(FLUTTER_BUILD_NUMBER)"',
            "INFOPLIST_FILE": f"{TARGET}/Info.plist",
            "IPHONEOS_DEPLOYMENT_TARGET": DEPLOYMENT_TARGET,
            "LD_RUNPATH_SEARCH_PATHS": '(\n\t\t\t\t\t"$(inherited)",\n\t\t\t\t\t"@executable_path/Frameworks",\n\t\t\t\t\t"@executable_path/../../Frameworks",\n\t\t\t\t)',
            "MARKETING_VERSION": '"$(FLUTTER_BUILD_NAME)"',
            "PRODUCT_BUNDLE_IDENTIFIER": f"{bundle_id}.{TARGET}",
            "PRODUCT_NAME": '"$(TARGET_NAME)"',
            "SKIP_INSTALL": "YES",
            "SWIFT_VERSION": "5.0",
            "TARGETED_DEVICE_FAMILY": '"1,2"',
        }
        if team:
            settings["DEVELOPMENT_TEAM"] = team
        if key == "debug":
            settings["SWIFT_ACTIVE_COMPILATION_CONDITIONS"] = "DEBUG"
            settings["SWIFT_OPTIMIZATION_LEVEL"] = '"-Onone"'
        body = "".join(f"\t\t\t\t{k} = {v};\n" for k, v in sorted(settings.items()))
        text = add_to_section(text, "XCBuildConfiguration",
            f"\t\t{ids[key]} /* {name} */ = {{\n\t\t\tisa = XCBuildConfiguration;\n{base}"
            f"\t\t\tbuildSettings = {{\n{body}\t\t\t}};\n\t\t\tname = {name};\n\t\t}};\n")
    text = add_to_section(text, "XCConfigurationList",
        f"\t\t{ids['config_list']} /* Build configuration list for PBXNativeTarget \"{TARGET}\" */ = {{\n"
        f"\t\t\tisa = XCConfigurationList;\n\t\t\tbuildConfigurations = (\n"
        f"\t\t\t\t{ids['debug']} /* Debug */,\n\t\t\t\t{ids['release']} /* Release */,\n\t\t\t\t{ids['profile']} /* Profile */,\n"
        f"\t\t\t);\n\t\t\tdefaultConfigurationIsVisible = 0;\n\t\t\tdefaultConfigurationName = Release;\n\t\t}};\n")
    return text


def main() -> int:
    here = Path(__file__).resolve().parent.parent
    ios = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "ios"
    pbx = ios / "Runner.xcodeproj" / "project.pbxproj"
    if not pbx.exists():
        print(f"patch_ios_live_activity: {pbx} not found (run tool/bootstrap.sh first)", file=sys.stderr)
        return 1
    dest = ios / TARGET
    dest.mkdir(exist_ok=True)
    shutil.copy2(here / "ios_live_activity" / "RunActivityWidget.swift", dest / "RunActivityWidget.swift")
    shutil.copy2(here / "ios_live_activity" / "Info.plist", dest / "Info.plist")
    shutil.copy2(
        here / "packages" / "looprun_live_activity" / "ios" / "looprun_live_activity" / "Sources"
        / "looprun_live_activity" / "RunActivityAttributes.swift",
        dest / "RunActivityAttributes.swift",
    )
    text = pbx.read_text()
    if APPEX in text:
        print("patch_ios_live_activity: RunActivity extension already in the project (sources refreshed)")
        return 0
    pbx.write_text(patch_project(text))
    print("patch_ios_live_activity: added the RunActivity widget extension (Live Activity)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
