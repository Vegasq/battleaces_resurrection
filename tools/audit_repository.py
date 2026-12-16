"""Audit staged/tracked content and reachable history before source publication.

This is a guard against common accidental inclusion, not a substitute for review.
Only Git objects are read, so ignored local runtime files are not inspected.
"""
from __future__ import annotations
import argparse
from pathlib import PurePosixPath
import hashlib
import re
import subprocess

ROOT_FILES = {".gitignore", ".gitattributes", "README.txt", "README.md", "AGENTS.md"}
SOURCE_DIRS = {"server", "client_patch", "tools", "tests", "docs", ".github"}
EXTENSIONS = {".py", ".cpp", ".cs", ".h", ".hpp", ".ps1", ".cmd", ".txt", ".json", ".yml", ".yaml", ".js", ".asm"}
DOC_SCREENSHOTS = {
    "docs/screenshots/client-installer.png": "50e00f44dd4c90548f11d7a7ba82977febeddeba6c140d167b85dd685e2b9f75",
    "docs/screenshots/server-dashboard.png": "d89b2b68b6a0fbff259f3169a4039f98460d2dff065069064ff07cd08d0ee28a",
}
DOC_MEDIA = {
    "docs/media/crabs-2026.gif": (11450491, "0a55bca8d973e006520c4621ad2a2cd1c3b87532d81b15ca953d8b6aff033b1f"),
    "docs/media/discord-server.webp": (14522, "20a8cc9fad8aa716d0f85c1782b0aab35ec22c95b53468a91779f9833e87ea83"),
    "docs/media/updates/ace-selection.webp": (91528, "0913d6abc427f6bb65ae47f948b04df2fb9b605794360eaa547c8f165ff6e9f0"),
    "docs/media/updates/contract-rewards.webp": (42556, "ad5ac1806d9f20ae806a6470f8a263d1bc9f43a3f7b53b0369c42e553aca16e3"),
    "docs/media/updates/contracts.webp": (40576, "5f290e8f5c39c2f227ed5680286d6fc4d1bac35ba2494523ac6c590a9ad3633c"),
    "docs/media/updates/daily-rewards.webp": (59716, "ad3f16c6acca46a86d3ce8890fc18a06bffc07b18a6da444776d13574297ef8c"),
    "docs/media/updates/desert.webp": (243284, "74d9d9fad563eb9935d5e21d33becf2d99e58dba31abd17b702122c88ba29b8d"),
    "docs/media/updates/hosting-060.webp": (85516, "809823b2ce904b46d54f7825c46513091815798c0c8af7d92d8c41e753f05702"),
    "docs/media/updates/hosting.webp": (84406, "2695d2490dd00ff08e01cd5640703913c2a5518863125e39df068e62b8e290e1"),
    "docs/media/updates/lan-060.webp": (89810, "0bc3ea6a19f20880d0739584e99371bda7ebe251f8e40144f93f1d198c0eb06c"),
    "docs/media/updates/main-menu-060.webp": (89384, "4833a65888ee460bfbf4ae29477ec2fd621adebcc2cffea245fb3a13d0eb068a"),
    "docs/media/updates/map-editor.webp": (272452, "1719fe339489154ae32bed4543d0a0b36d8f93c8e734d6c37f361506d4f993a7"),
    "docs/media/updates/online-games.webp": (57042, "5535a0da6bd7db96679f7fc64b1781c462e00bf0db002a3d348b18dbe330d090"),
    "docs/media/updates/play-060.webp": (79160, "d5d70bdbdd1ecbf026a2a61a5b64ddb61ce87be0aef1766511296a24044cb235"),
    "docs/media/updates/profile-060.webp": (87874, "2d3631038a4639fc5833aaeaf0e9ba7ad436792950e338eabf459d8593fe6b9e"),
    "docs/media/updates/progression.webp": (87134, "08ae4e3bfa4e7d024a52b39eaf64ba4ae1c7e7640f2e65d0b44539f67b719d4d"),
    "docs/media/updates/proving-grounds.webp": (82134, "afb3f489a3333f76c4f757d127e6a67e227753c1719252164615d559764269c5"),
    "docs/media/updates/ratings.webp": (63420, "b2aaab50c36383a812f2bc47ae46c960980606f6d14826fe57c86aa92ed8bd5b"),
    "docs/media/updates/replay-library-060.webp": (77692, "bc87d15685d09beee578287e214987c13e200e6397140ef280042a323212db81"),
    "docs/media/updates/replays-060.webp": (73078, "f881d8f16290a43353f38f735d874950500a0007e0cb46fadd06a7e6da8dd81b"),
    "docs/media/updates/replays.webp": (73006, "1aa0f4fbcd2319c4ac4f8a0e3628df2c608cfa6ac9985efe68b87e314fd30582"),
    "docs/media/updates/saved-server.webp": (24188, "abf1d2a245b13aa30fcc45bfc78aa863e6beb767c5c0ec87f0cea8cec3b457ed"),
    "docs/media/updates/server-setup.webp": (87310, "232f3f92c2e84490cfc067534aa6866b8748fef3004fbf93abc0681f4478dd2a"),
    "docs/media/updates/setup.webp": (84288, "6a487c9940198adefd16ae35d8159fb107232ec01e38175c943ec44b5635790f"),
    "docs/media/updates/solo-ai.webp": (418914, "0ca7d8f7e020166a65ad2d83960ae4a242d1e0deec5e507b97f318299e271ba6"),
    "docs/media/updates/war-credits.webp": (95494, "7e985a238d301caf0551c4b65ec8efa870ebac18fad131a90978357108e9c442"),
    "docs/media/updates/warpath.webp": (76748, "9a07a2bf559bf5f93e7b0368771a10e24eeff856e4bdbf9734214f70cac82ba5"),
}
NAMED_TEXT_SOURCES = {
    "docs/map-engineering.md",
    "docs/replay-browser.md",
    "tests/map_editor_sites.cjs",
    "tools/map_ui/index.html",
    "tools/map_ui/editor.css",
    "deploy/pages/archive.css",
    "deploy/pages/archive.js",
    "deploy/pages/archive.json",
    "deploy/pages/credits.html",
    "deploy/pages/players.css",
    "deploy/pages/players.html",
    "deploy/pages/players.js",
    "deploy/pages/timeline.css",
    "deploy/pages/timeline.js",
    "deploy/pages/timeline.json",
    "deploy/pages/index.html",
    "deploy/pages/layout.html",
    "deploy/pages/updates.json",
    "deploy/pages/updates.css",
    "deploy/pages/gallery.js",
    "deploy/pages/site.css",
    "deploy/pages/site.js",
    "deploy/linux/README.md",
    "deploy/linux/ba-server-supervise",
    "deploy/linux/battle-aces-server.service",
}
RUST_MANIFESTS = {"rust/snapshot-decoder/Cargo.toml", "rust/snapshot-decoder/Cargo.lock"}
FORBIDDEN_PARTS = {"local", "build", "dist", "assets", "fixtures", "captures", "original",
                   "backups", "metadata", "descriptors", "battle aces_data", "__pycache__", "target"}
SOURCE_FIXTURES = {
    "tests/fixtures/ads_caller181/callback.asm",
    "tests/fixtures/ads_caller181/host.cpp",
    "tests/fixtures/ads_watch471/host.cpp",
}

# Only exact, reviewed historical bytes may waive the named heuristic. The
# current index always uses inspect_content without exceptions. Review evidence
# and provenance are recorded in docs/repository-history-audit.txt.
HISTORICAL_REVIEWS: dict[tuple[str, int, str], str] = {
    ("deploy/pages/mark.svg", 207, "3365b56af473767d6e7c597a34a18a68a74985ffc9fa1993fa05288621ece06a"):
        "not an allowed source/documentation path",
    ("tools/verify_prediction_multiplayer.py", 270502, "c434521815a5d99c5b99f281680aab23a19859446e70fb4a34327fb1ec9562fc"):
        "source file over 256 KiB; review for embedded payload",
    ("tools/verify_prediction_multiplayer.py", 271482, "23b9c6b9fc08671e6568de7d876df5e7341bd3c708cba4d6479fbd09c77b6002"):
        "source file over 256 KiB; review for embedded payload",
    ("tools/verify_prediction_multiplayer.py", 272006, "872bd37fea2eeac4210dd3044fa22fc04b981b3514dea6c8bec5a62f1d193c29"):
        "source file over 256 KiB; review for embedded payload",
    ("tools/verify_prediction_multiplayer.py", 272778, "91d3ca5ab198ec6f823a980e6c706903d25b76637d260a0ee1d9a9449b8ec804"):
        "source file over 256 KiB; review for embedded payload",
    ("tools/verify_prediction_multiplayer.py", 272773, "395d7474baca90af4dee30f3c55a93bd7feb23fe8e6a3247db360652d501bf32"):
        "source file over 256 KiB; review for embedded payload",
    ("README.md", 6727, "68982d429db09847befa466c0d239da504c8924f4dab759bc4cc136039281f8e"):
        "developer-specific absolute path",
    ("README.md", 7246, "09ba338cddc466db9ab85ee04e3b21da62570aa49976fb108aaad3e6360cd14b"):
        "developer-specific absolute path",
    ("README.md", 7820, "b842ac0e5848e11980051dd2b7f9dd1fd81f03958e3b072c2440df182993295f"):
        "developer-specific absolute path",
    ("README.md", 8173, "7ded7f6a265b84f99120eb57a640fdf4809f5ecd3bf9d998727950309740f5bc"):
        "developer-specific absolute path",
}


def inspect_content(name: str, data: bytes) -> list[str]:
    if name in DOC_MEDIA:
        size, digest = DOC_MEDIA[name]
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            return ["unreviewed documentation media"]
        return []
    if name in DOC_SCREENSHOTS:
        if (len(data) > 128 * 1024 or not data.startswith(b"\x89PNG\r\n\x1a\n") or
                hashlib.sha256(data).hexdigest() != DOC_SCREENSHOTS[name]):
            return ["unreviewed documentation screenshot"]
        return []
    path = PurePosixPath(name)
    reasons = []
    rust_source = path.parts[:3] == ("rust", "snapshot-decoder", "src") and path.suffix == ".rs"
    if name not in ROOT_FILES | NAMED_TEXT_SOURCES | RUST_MANIFESTS and not rust_source and (path.parts[0] not in SOURCE_DIRS or path.suffix.lower() not in EXTENSIONS):
        reasons.append("not an allowed source/documentation path")
    if name not in SOURCE_FIXTURES and any(part.lower() in FORBIDDEN_PARTS for part in path.parts):
        reasons.append("runtime/capture/asset directory")
    if len(data) > 256 * 1024:
        reasons.append("source file over 256 KiB; review for embedded payload")
    if data.startswith((b"MZ", b"\x7fELF", b"PK\x03\x04", b"\x1f\x8b")) or b"\0" in data:
        reasons.append("binary or archive content")
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return reasons + ["not UTF-8 source"]
    if re.search(r"[A-Za-z0-9+/]{512,}={0,2}", content):
        reasons.append("long encoded payload")
    if re.search(r"(?:0x[0-9a-fA-F]{2}\s*,\s*){128}", content):
        reasons.append("large byte array")
    if re.search(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", content):
        reasons.append("private key")
    if re.search(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,})\b", content):
        reasons.append("GitHub credential")
    if re.search(r"(?<![A-Za-z0-9_-])ba1_[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])", content):
        reasons.append("player invite credential")
    if re.search(r"[A-Za-z]:[\\/](?:Users|games)[\\/]", content, re.I):
        reasons.append("developer-specific absolute path")
    return reasons


def inspect_historical_content(name: str, data: bytes) -> tuple[list[str], list[str]]:
    reasons = inspect_content(name, data)
    finding = HISTORICAL_REVIEWS.get((name, len(data), hashlib.sha256(data).hexdigest()))
    reviewed = [finding] if finding in reasons else []
    return [reason for reason in reasons if reason not in reviewed], reviewed


def git(*args):
    return subprocess.check_output(["git", *args])


def entries(tree=None):
    if tree is None:
        rows = git("ls-files", "--stage", "-z")
        for row in rows.split(b"\0"):
            if row:
                metadata, name = row.split(b"\t", 1)
                mode, oid, stage = metadata.split()
                if stage != b"0":
                    raise ValueError("unmerged index")
                yield mode, oid.decode(), name.decode("utf-8")
    else:
        for row in git("ls-tree", "-r", "-z", tree).split(b"\0"):
            if row:
                metadata, name = row.split(b"\t", 1)
                mode, kind, oid = metadata.split()
                if kind != b"blob":
                    raise ValueError("submodules are outside the source allowlist")
                yield mode, oid.decode(), name.decode("utf-8")


def audit(history=False, *, reviewed=None):
    failures, seen = [], set()
    trees = [None]
    if history:
        trees.extend(git("rev-list", "--all").decode().splitlines())
    for tree in trees:
        for mode, oid, name in entries(tree):
            if (mode, oid, name) in seen:
                continue
            seen.add((mode, oid, name))
            data = git("cat-file", "blob", oid)
            if tree is None:
                reasons = inspect_content(name, data)
            else:
                reasons, accepted = inspect_historical_content(name, data)
                if accepted and reviewed is not None:
                    reviewed.append({"path": name, "object": oid, "reasons": accepted})
            if mode not in (b"100644", b"100755"):
                reasons.append("symlink or unsupported file mode")
            if reasons:
                failures.append({"path": name, "object": oid, "reasons": reasons})
    return len(seen), failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    reviewed = []
    count, failures = audit(args.history, reviewed=reviewed)
    for item in reviewed:
        print("Reviewed history " + item["path"] + " (" + item["object"] + "): " + "; ".join(item["reasons"]))
    for item in failures:
        print(item["path"] + ": " + "; ".join(item["reasons"]))
    print(f"Audited {count} distinct source entries; {len(reviewed)} reviewed historical findings; {len(failures)} failures.")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
