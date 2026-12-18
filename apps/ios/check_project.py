#!/usr/bin/env python3
"""Offline static checks for the KidFirewallLab Xcode project.

This does not compile Swift, resolve build settings via Xcode, or replace
xcodebuild. It parses project.pbxproj as an OpenStep-style property list,
checks object graph references and path resolution, and checks the shared
scheme XML against the project.
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.abspath(__file__))
PBXPROJ = os.path.join(ROOT, "KidFirewallLab.xcodeproj", "project.pbxproj")
SCHEME = os.path.join(
    ROOT, "KidFirewallLab.xcodeproj", "xcshareddata", "xcschemes",
    "KidFirewallLab.xcscheme",
)
ID_RE = re.compile(r"^[0-9A-F]{24}$")

EXPECTED_APP_FILES = [
    "KidFirewallLabApp.swift",
    "FamilyPolicy.swift",
    "en.lproj/Localizable.strings",
    "family-policy.json",
]
EXPECTED_TEST_FILES = [
    "Tests/FamilyPolicyTests.swift",
    "Tests/cases.json",
]


class PlistError(Exception):
    pass


class Parser:
    def __init__(self, text):
        self.s = text
        self.i = 0
        self.n = len(text)

    def ws(self):
        while self.i < self.n:
            c = self.s[self.i]
            if c in " \t\r\n":
                self.i += 1
            elif self.s.startswith("//", self.i):
                j = self.s.find("\n", self.i)
                self.i = self.n if j < 0 else j + 1
            elif self.s.startswith("/*", self.i):
                j = self.s.find("*/", self.i + 2)
                if j < 0:
                    raise PlistError("unterminated block comment")
                self.i = j + 2
            else:
                break

    def parse(self):
        self.ws()
        v = self.value()
        self.ws()
        if self.i != self.n:
            raise PlistError("trailing data at offset %d" % self.i)
        return v

    def value(self):
        self.ws()
        if self.i >= self.n:
            raise PlistError("unexpected end of input")
        c = self.s[self.i]
        if c == "{":
            return self.dict()
        if c == "(":
            return self.array()
        if c == '"':
            return self.quoted()
        return self.bare()

    def quoted(self):
        assert self.s[self.i] == '"'
        self.i += 1
        out = []
        while self.i < self.n:
            c = self.s[self.i]
            self.i += 1
            if c == '"':
                return "".join(out)
            if c == "\\":
                if self.i >= self.n:
                    break
                e = self.s[self.i]
                self.i += 1
                out.append({"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}.get(e, e))
            else:
                out.append(c)
        raise PlistError("unterminated string")

    def bare(self):
        start = self.i
        while self.i < self.n and self.s[self.i] not in " \t\r\n{}()=;,\"":
            if self.s.startswith("//", self.i) or self.s.startswith("/*", self.i):
                break
            self.i += 1
        if start == self.i:
            raise PlistError("expected token at offset %d" % self.i)
        return self.s[start:self.i]

    def dict(self):
        assert self.s[self.i] == "{"
        self.i += 1
        out = {}
        while True:
            self.ws()
            if self.i >= self.n:
                raise PlistError("unterminated dict")
            if self.s[self.i] == "}":
                self.i += 1
                return out
            k = self.value()
            self.ws()
            if self.i >= self.n or self.s[self.i] != "=":
                raise PlistError("expected '=' after key %r" % k)
            self.i += 1
            v = self.value()
            self.ws()
            if self.i >= self.n or self.s[self.i] != ";":
                raise PlistError("expected ';' after value for %r" % k)
            self.i += 1
            if k in out:
                raise PlistError("duplicate key %r" % k)
            out[k] = v

    def array(self):
        assert self.s[self.i] == "("
        self.i += 1
        out = []
        while True:
            self.ws()
            if self.i >= self.n:
                raise PlistError("unterminated array")
            if self.s[self.i] == ")":
                self.i += 1
                return out
            out.append(self.value())
            self.ws()
            if self.i < self.n and self.s[self.i] == ",":
                self.i += 1
            elif self.i < self.n and self.s[self.i] == ")":
                continue
            else:
                raise PlistError("expected ',' or ')' in array")
            self.i += 0


class Checker:
    def __init__(self):
        self.errors = []
        self.gaps = []
        self.notes = []

    def err(self, msg):
        self.errors.append(msg)

    def check(self, cond, msg):
        if not cond:
            self.err(msg)
        return cond


def collect_ids(value, out):
    if isinstance(value, dict):
        for v in value.values():
            collect_ids(v, out)
    elif isinstance(value, list):
        for v in value:
            collect_ids(v, out)
    elif isinstance(value, str) and ID_RE.match(value):
        out.add(value)


def main():
    ck = Checker()
    raw = open(PBXPROJ, "rb").read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        ck.err("project.pbxproj is not UTF-8: %s" % exc)
        text = raw.decode("utf-8", "replace")
    ck.check(text.startswith("// !$*UTF8*$!"), "missing UTF-8 plist header")
    try:
        root = Parser(text).parse()
    except PlistError as exc:
        ck.err("pbxproj parse failed: %s" % exc)
        root = {}
    ck.check(isinstance(root, dict), "pbxproj root is not a dict")
    objs = root.get("objects", {}) if isinstance(root, dict) else {}
    ck.check(isinstance(objs, dict) and bool(objs), "missing objects dict")
    if not isinstance(objs, dict):
        objs = {}
    root_id = root.get("rootObject")
    ck.check(root_id in objs, "rootObject missing")
    project = objs.get(root_id, {})
    ck.check(project.get("isa") == "PBXProject", "rootObject is not PBXProject")

    for oid, obj in objs.items():
        ck.check(isinstance(oid, str) and ID_RE.match(oid) is not None,
                 "bad object ID %r" % (oid,))
        if isinstance(obj, dict):
            ck.check("isa" in obj, "object %s lacks isa" % oid)

    refs = set()
    for oid, obj in objs.items():
        if oid == root_id or not isinstance(obj, dict):
            continue
        for k, v in obj.items():
            if k in ("remoteGlobalIDString",):
                continue
            collect_ids(v, refs)
    dangling = sorted(r for r in refs if r not in objs)
    ck.check(not dangling, "dangling object references: %s" % dangling)

    targets = project.get("targets", [])
    ck.check(isinstance(targets, list) and len(targets) == 2,
             "expected exactly two targets, got %r" % (targets,))
    tmap = {}
    tidmap = {}
    for tid in targets:
        t = objs.get(tid, {})
        tmap[t.get("name")] = t
        tidmap[t.get("name")] = tid
    app = tmap.get("KidFirewallLab")
    tests = tmap.get("KidFirewallLabTests")
    app_id = tidmap.get("KidFirewallLab")
    test_id = tidmap.get("KidFirewallLabTests")
    ck.check(app is not None, "missing KidFirewallLab target")
    ck.check(tests is not None, "missing KidFirewallLabTests target")
    if app is None or tests is None:
        return finish(ck)

    ck.check(app.get("productType") == "com.apple.product-type.application",
             "app productType wrong")
    ck.check(tests.get("productType") == "com.apple.product-type.bundle.unit-test",
             "test productType wrong")
    app_product = objs.get(app.get("productReference"), {})
    test_product = objs.get(tests.get("productReference"), {})
    ck.check(app_product.get("path") == "KidFirewallLab.app",
             "app product path wrong")
    ck.check(test_product.get("path") == "KidFirewallLabTests.xctest",
             "test product path wrong")
    ck.check(app_product.get("sourceTree") == "BUILT_PRODUCTS_DIR",
             "app product sourceTree wrong")
    ck.check(test_product.get("sourceTree") == "BUILT_PRODUCTS_DIR",
             "test product sourceTree wrong")

    # Build graph: parent group map for path resolution.
    parent = {}
    for oid, obj in objs.items():
        if isinstance(obj, dict) and obj.get("isa") in ("PBXGroup", "PBXVariantGroup"):
            for child in obj.get("children", []):
                parent[child] = oid
    main_group = project.get("mainGroup")
    products_group = project.get("productRefGroup")
    ck.check(main_group in objs, "mainGroup missing")
    ck.check(products_group in objs, "productRefGroup missing")

    def group_prefix(gid):
        obj = objs.get(gid, {})
        if gid == main_group:
            return ""
        p = obj.get("path")
        base = group_prefix(parent.get(gid, main_group)) if gid in parent else ""
        if p and p != ".":
            return os.path.normpath(os.path.join(base, p))
        return base

    resolved = {}

    def resolve_file_ref(fid):
        fr = objs.get(fid)
        if not isinstance(fr, dict) or fr.get("isa") != "PBXFileReference":
            ck.err("build file references non-file-ref %r" % fid)
            return None
        st = fr.get("sourceTree")
        path = fr.get("path", "")
        if st == "<group>":
            gid = parent.get(fid)
            if gid is None:
                ck.err("file ref %s has no parent group" % fid)
                return None
            rel = os.path.normpath(os.path.join(group_prefix(gid), path))
        elif st == "SOURCE_ROOT":
            rel = os.path.normpath(path)
        elif st == "BUILT_PRODUCTS_DIR":
            return None
        else:
            ck.err("unexpected sourceTree %r on %s" % (st, fid))
            return None
        resolved[fid] = rel
        return rel

    def phase_files(tid, isa):
        out = []
        for phid in objs.get(tid, {}).get("buildPhases", []):
            ph = objs.get(phid, {})
            if ph.get("isa") == isa:
                for bfid in ph.get("files", []):
                    bf = objs.get(bfid, {})
                    if bf.get("isa") != "PBXBuildFile":
                        ck.err("phase file %r is not PBXBuildFile" % bfid)
                        continue
                    out.append(bf.get("fileRef"))
        return out

    ck.check(app_id is not None and test_id is not None, "target IDs unresolved")

    app_sources = phase_files(app_id, "PBXSourcesBuildPhase")
    app_resources = phase_files(app_id, "PBXResourcesBuildPhase")
    test_sources = phase_files(test_id, "PBXSourcesBuildPhase")
    test_resources = phase_files(test_id, "PBXResourcesBuildPhase")

    def expand(fids):
        out = []
        for fid in fids:
            fo = objs.get(fid, {})
            if fo.get("isa") == "PBXVariantGroup":
                for child in fo.get("children", []):
                    r = resolve_file_ref(child)
                    if r:
                        out.append(r)
            else:
                r = resolve_file_ref(fid)
                if r:
                    out.append(r)
        return out

    app_src_paths = expand(app_sources)
    app_res_paths = expand(app_resources)
    test_src_paths = expand(test_sources)
    test_res_paths = expand(test_resources)
    ck.check(app_src_paths == ["KidFirewallLabApp.swift", "FamilyPolicy.swift"],
             "app source membership wrong: %s" % app_src_paths)
    ck.check(sorted(app_res_paths) == sorted(["Assets.xcassets", "en.lproj/Localizable.strings", "family-policy.json"]),
             "app resource membership wrong: %s" % app_res_paths)
    ck.check(test_src_paths == ["Tests/FamilyPolicyTests.swift"],
             "test source membership wrong: %s" % test_src_paths)
    ck.check(test_res_paths == ["Tests/cases.json"],
             "test resource membership wrong (cases.json must be in test bundle): %s" % test_res_paths)

    for rel in EXPECTED_APP_FILES + EXPECTED_TEST_FILES:
        if rel not in set(app_src_paths + app_res_paths + test_src_paths + test_res_paths):
            ck.err("expected contract-supplied file not wired into correct target: %s" % rel)
        full = os.path.join(ROOT, rel)
        if os.path.isfile(full):
            ck.notes.append("present: %s (%d bytes)" % (rel, os.path.getsize(full)))
        else:
            ck.gaps.append("contract-supplied file not present yet: %s" % rel)

    # No unexpected source/resource files.
    expected_refs = set(app_src_paths + app_res_paths + test_src_paths + test_res_paths)
    for fid, rel in resolved.items():
        if rel not in expected_refs:
            ck.err("unexpected file reference wired or loose: %s" % rel)

    # Build phases: no script phases, no frameworks, no rules.
    for oid, obj in objs.items():
        isa = obj.get("isa") if isinstance(obj, dict) else None
        ck.check(isa != "PBXShellScriptBuildPhase", "shell script build phase forbidden")
        ck.check(isa not in ("XCRemoteSwiftPackageReference", "XCSwiftPackageProductDependency",
                             "XCVersionGroup", "PBXReferenceProxy"),
                 "external/package object forbidden: %s" % isa)
        if isa in ("PBXFrameworksBuildPhase",):
            ck.check(obj.get("files") == [], "frameworks phase must be empty (no external deps)")
        if isa == "PBXNativeTarget":
            ck.check(obj.get("buildRules") == [], "custom build rules forbidden")
    ck.check("packageReferences" not in project, "project packageReferences must be absent")
    for target in (app, tests):
        ck.check("packageProductDependencies" not in target,
                 "target packageProductDependencies must be absent")

    # Test target dependency on app + hosted configuration + target attributes.
    deps = tests.get("dependencies", [])
    ck.check(len(deps) == 1, "test target must have exactly one dependency")
    if deps:
        dep = objs.get(deps[0], {})
        ck.check(dep.get("isa") == "PBXTargetDependency", "dependency is not PBXTargetDependency")
        ck.check(dep.get("target") == app_id, "test dependency target is not app target")
        proxy = objs.get(dep.get("targetProxy"), {})
        ck.check(proxy.get("isa") == "PBXContainerItemProxy", "missing target proxy")
        ck.check(proxy.get("containerPortal") == root_id, "proxy containerPortal wrong")
        ck.check(proxy.get("remoteGlobalIDString") == app_id, "proxy remoteGlobalIDString wrong")
        ck.check(proxy.get("proxyType") == "1", "proxyType must be 1 (target)")
    attrs = project.get("attributes", {}).get("TargetAttributes", {})
    ck.check(attrs.get(test_id, {}).get("TestTargetID") == app_id,
             "TargetAttributes.TestTargetID should point to app")

    # Build configurations.
    def configs_for(list_id):
        cl = objs.get(list_id, {})
        ck.check(cl.get("isa") == "XCConfigurationList", "bad config list %r" % list_id)
        out = {}
        for cid in cl.get("buildConfigurations", []):
            cfg = objs.get(cid, {})
            ck.check(cfg.get("isa") == "XCBuildConfiguration", "bad config %r" % cid)
            out[cfg.get("name")] = cfg.get("buildSettings", {})
        return out

    proj_cfg = configs_for(project.get("buildConfigurationList"))
    app_cfg = configs_for(app.get("buildConfigurationList"))
    test_cfg = configs_for(tests.get("buildConfigurationList"))
    for label, d in (("project", proj_cfg), ("app", app_cfg), ("test", test_cfg)):
        ck.check(set(d) == {"Debug", "Release"}, "%s configs must be Debug+Release" % label)

    for label, d in (("project", proj_cfg), ("app", app_cfg), ("test", test_cfg)):
        for cname in ("Debug", "Release"):
            s = d.get(cname, {})
            ck.check(s.get("IPHONEOS_DEPLOYMENT_TARGET") == "16.0",
                     "%s/%s deployment target must be 16.0" % (label, cname))
            ck.check(s.get("SWIFT_VERSION") == "5.0",
                     "%s/%s Swift version must be 5.0" % (label, cname))
            ck.check(s.get("TARGETED_DEVICE_FAMILY") == "1,2",
                     "%s/%s must support iPhone+iPad (1,2)" % (label, cname))
            for forbidden in ("DEVELOPMENT_TEAM", "PROVISIONING_PROFILE",
                              "PROVISIONING_PROFILE_SPECIFIER", "CODE_SIGN_ENTITLEMENTS",
                              "INFOPLIST_FILE", "CODE_SIGN_IDENTITY"):
                ck.check(forbidden not in s,
                         "%s/%s must not set %s" % (label, cname, forbidden))
    ck.check(proj_cfg["Debug"].get("ENABLE_TESTABILITY") == "YES",
             "project Debug ENABLE_TESTABILITY must be YES")
    ck.check(proj_cfg["Debug"].get("SWIFT_OPTIMIZATION_LEVEL") == "-Onone",
             "project Debug Swift optimization should be -Onone")
    ck.check(proj_cfg["Debug"].get("SWIFT_ACTIVE_COMPILATION_CONDITIONS") == "DEBUG",
             "project Debug Swift active compilation conditions should be DEBUG")
    ck.check(proj_cfg["Debug"].get("ONLY_ACTIVE_ARCH") == "YES",
             "project Debug ONLY_ACTIVE_ARCH should be YES for simulator")
    ck.check(proj_cfg["Debug"].get("SDKROOT") == "iphoneos", "SDKROOT should be iphoneos")
    ck.check(proj_cfg["Release"].get("SDKROOT") == "iphoneos", "Release SDKROOT should be iphoneos")
    for cname in ("Debug", "Release"):
        s = app_cfg[cname]
        ck.check(s.get("GENERATE_INFOPLIST_FILE") == "YES",
                 "app/%s must generate Info.plist" % cname)
        ck.check(s.get("PRODUCT_BUNDLE_IDENTIFIER") == "org.kidfw.lab",
                 "app/%s bundle ID wrong" % cname)
        ck.check(s.get("PRODUCT_NAME") == "$(TARGET_NAME)", "app/%s PRODUCT_NAME wrong" % cname)
        t = test_cfg[cname]
        ck.check(t.get("GENERATE_INFOPLIST_FILE") == "YES",
                 "test/%s must generate Info.plist" % cname)
        ck.check(t.get("PRODUCT_BUNDLE_IDENTIFIER") == "org.kidfw.lab.tests",
                 "test/%s bundle ID wrong" % cname)
        ck.check(t.get("TEST_HOST") ==
                 "$(BUILT_PRODUCTS_DIR)/KidFirewallLab.app/$(BUNDLE_EXECUTABLE_FOLDER_PATH)/KidFirewallLab",
                 "test/%s TEST_HOST wrong" % cname)
        ck.check(t.get("BUNDLE_LOADER") == "$(TEST_HOST)", "test/%s BUNDLE_LOADER wrong" % cname)
    for cname in ("Debug", "Release"):
        ck.check(app_cfg[cname].get("ENABLE_TESTABILITY") is None,
                 "app target should inherit Debug testability from project, not override")

    # Scheme XML.
    try:
        xroot = ET.parse(SCHEME).getroot()
    except Exception as exc:
        ck.err("scheme XML parse failed: %s" % exc)
        xroot = None
    if xroot is not None:
        ck.check(xroot.tag == "Scheme", "scheme root must be Scheme")
        refs_xml = xroot.findall(".//BuildableReference")
        ck.check(bool(refs_xml), "scheme has no BuildableReferences")
        for ref in refs_xml:
            bid = ref.get("BlueprintIdentifier")
            ck.check(bid in (app_id, test_id), "scheme unknown BlueprintIdentifier %r" % bid)
            ck.check(ref.get("ReferencedContainer") == "container:KidFirewallLab.xcodeproj",
                     "scheme ReferencedContainer wrong")
            target = objs.get(bid, {})
            expected_name = "KidFirewallLab.app" if bid == app_id else "KidFirewallLabTests.xctest"
            ck.check(ref.get("BlueprintName") == target.get("name"),
                     "scheme BlueprintName mismatch for %r" % bid)
            ck.check(ref.get("BuildableName") == expected_name,
                     "scheme BuildableName mismatch for %r" % bid)
            ck.check(ref.get("BuildableIdentifier") == "primary",
                     "scheme BuildableIdentifier should be primary")
        ba = xroot.find("BuildAction")
        ck.check(ba is not None and ba.get("buildImplicitDependencies") == "YES",
                 "scheme BuildAction missing/implicit deps off")
        entries = ba.findall("./BuildActionEntries/BuildActionEntry") if ba is not None else []
        app_entries = [e for e in entries if e.find("BuildableReference") is not None and
                       e.find("BuildableReference").get("BlueprintIdentifier") == app_id]
        test_entries = [e for e in entries if e.find("BuildableReference") is not None and
                        e.find("BuildableReference").get("BlueprintIdentifier") == test_id]
        ck.check(len(app_entries) == 1, "scheme needs one app BuildActionEntry")
        ck.check(len(test_entries) == 1, "scheme needs one test BuildActionEntry")
        if app_entries:
            ck.check(app_entries[0].get("buildForTesting") == "YES" and
                     app_entries[0].get("buildForRunning") == "YES",
                     "app BuildActionEntry flags wrong")
        if test_entries:
            ck.check(test_entries[0].get("buildForTesting") == "YES",
                     "test BuildActionEntry must buildForTesting")
        ta = xroot.find("TestAction")
        ck.check(ta is not None and ta.get("buildConfiguration") == "Debug",
                 "TestAction must use Debug")
        testables = ta.findall("./Testables/TestableReference") if ta is not None else []
        ck.check(len(testables) == 1, "scheme needs exactly one TestableReference")
        if testables:
            tref = testables[0].find("BuildableReference")
            ck.check(testables[0].get("skipped") == "NO", "test must not be skipped")
            ck.check(tref is not None and tref.get("BlueprintIdentifier") == test_id,
                     "TestableReference must point to test target")
        la = xroot.find("LaunchAction")
        ck.check(la is not None and la.get("buildConfiguration") == "Debug",
                 "LaunchAction must use Debug")
        lref = la.find("./BuildableProductRunnable/BuildableReference") if la is not None else None
        ck.check(lref is not None and lref.get("BlueprintIdentifier") == app_id,
                 "LaunchAction must launch app")
        pa = xroot.find("ProfileAction")
        ck.check(pa is not None and pa.get("buildConfiguration") == "Release",
                 "ProfileAction must use Release")
        aa = xroot.find("ArchiveAction")
        ck.check(aa is not None and aa.get("buildConfiguration") == "Release",
                 "ArchiveAction must use Release")
        ck.check(xroot.find("AnalyzeAction") is not None and
                 xroot.find("AnalyzeAction").get("buildConfiguration") == "Debug",
                 "AnalyzeAction must use Debug")

    return finish(ck)


def finish(ck):
    for n in ck.notes:
        print("OK    " + n)
    for g in ck.gaps:
        print("GAP   " + g)
    for e in ck.errors:
        print("FAIL  " + e)
    print("STATIC_CHECK: %s (%d failure(s), %d supplied-file gap(s))" %
          ("PASS" if not ck.errors else "FAIL", len(ck.errors), len(ck.gaps)))
    return 0 if not ck.errors else 1


if __name__ == "__main__":
    sys.exit(main())
