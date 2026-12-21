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
    "docs/media/lore/wasp.webp": (42416, "9ebfddeac4656958df70d21cc48148cc975cef22dfe4d631bf413e15218fc987"),
    "docs/media/lore/valkyrie.webp": (52554, "0f7f6652055fdc73248a52d2da18b31417ae1a12badea066d7aaeec49a25b76c"),
    "docs/media/lore/turret.webp": (40968, "2fca32cab72305659baad21ca492b88694dce77a489886ec96bf6e07bce2ab8e"),
    "docs/media/lore/swift-shocker.webp": (61606, "4b24b8bd1c3808863e104bd26ac5c9b25eb9f350f831782a8935eca4d98af919"),
    "docs/media/lore/stinger.webp": (63312, "e09460a9f8f7384de9127604584578b76e89fc81edcb108cfd05a79c6db86cae"),
    "docs/media/lore/sniper.webp": (38178, "6975e937b1bb9ba7ff835c128f0ba0f7363cd327454a2111c7e2018ac59a6628"),
    "docs/media/lore/shocker.webp": (66268, "7d737e9508799614909aa90695c5ab608e817e28847dfb60cf1476477b183fb7"),
    "docs/media/lore/shade.webp": (45848, "d15e9771f3cff9747f6356eb479a3ed75d461f553a8dca626c222fe88f6c62e9"),
    "docs/media/lore/scorpion.webp": (48166, "9c79cd830d2d751d233e5d7b1faed3a946ec485e068ea7108480917679cee5a5"),
    "docs/media/lore/recall-shocker.webp": (58118, "80aa0ef00765ca1c460967ee7233befc6e8e60d563df2325e33b2610cdc511c0"),
    "docs/media/lore/recall-hunter.webp": (59230, "945f33d0466fa03ab9db69dfc20a42f85554917a5cdabf508684e0d327635876"),
    "docs/media/lore/recall.webp": (52832, "0d8cef9e16aa3459aaaff921db1a0d019b67a672e867a6683cf4ed1430a7a9de"),
    "docs/media/lore/predator.webp": (74970, "17e62603de81ea7ac689c3e79ffb991b760631a571c24c0c22fa7bc67d4d2d3f"),
    "docs/media/lore/mortar.webp": (64046, "76265371dd51b3daa28f903c6be41b5224b329a04f5fcc58d3a5fb0deaf85396"),
    "docs/media/lore/missilebot.webp": (63916, "6afc597efeee7302765796bc1b147a9dd43a9a410dd006c1e8cd7f31a2f61fb7"),
    "docs/media/lore/mammoth.webp": (82858, "cb044462cd4610e2327659f8af0cd1286b1d69bd4266f000c5866c78efa5a366"),
    "docs/media/lore/locust.webp": (61656, "292c98cc613d6d774143614abca35d844e0a8d5aa3836515980813908cc15d75"),
    "docs/media/lore/kraken.webp": (114834, "30acea4224eb9d7a2d92160e3adfc216b9a579f60dbc73568c3c3fd7ca9d3842"),
    "docs/media/lore/knight.webp": (61228, "cf7495fe967925ca04370c2f370dbbe26d62c205ff18ee655103a0837866585b"),
    "docs/media/lore/king-crab.webp": (77048, "128e971ad5a4a5c3b0e3b3d8f7fc681696613537a5ab2896e7675306d099e58e"),
    "docs/media/lore/katbus.webp": (55192, "2fc67cf716d119325cc4aa0f3d35637685122b30ca14739f8615cfdcf25e7162"),
    "docs/media/lore/hunter.webp": (51014, "9e85bd06e814b9dbfa99756dbfd0d2b1137a496551ab4b1e85458d99e0d7620f"),
    "docs/media/lore/hornet.webp": (45820, "48475061354501d8d63a99797dde143fbe0c7455fdf2f166960e2cd45a3e8a0a"),
    "docs/media/lore/heavy-hunter.webp": (53160, "dcfda63683733ffb9f986bfa53a75d52f6472f2badee8c26d269de6f32ef194c"),
    "docs/media/lore/heavy-ballista.webp": (67688, "bc8d89660ec6d52d8cb0d4f9039c48878620ca21386477f8857bb6d00780f605"),
    "docs/media/lore/gunbot.webp": (44180, "ae47dbd5a1a9129fe859a7288cb823f42ab19ddcb9f0e1416aff88fb6fa7a4f9"),
    "docs/media/lore/guardian-shield.webp": (52562, "0886f2de1a8d3ab9cdd81e28efc4498d1f7ad679651082cfd69277353ada1cb3"),
    "docs/media/lore/gargantua.webp": (71806, "962c5b755ff89ed9efd2cae98ed7049246d0f7e79073b1926eb3bc9030bd092d"),
    "docs/media/lore/flak-turret.webp": (49356, "9a0037aaa1f97ba4584c658901740f6ba0b85d9789ec14f65efd57aa1b99a3bf"),
    "docs/media/lore/falcon.webp": (41536, "7564ead159aeb6fd26b068436161d4bbfdec5c9938c258a9d8678fd6fe98d0f5"),
    "docs/media/lore/dragonfly.webp": (37036, "b18d054493778771d6300987aa88acb7f5ae96a987c50f8063de36b7060bfc54"),
    "docs/media/lore/destroyer.webp": (64416, "e9f969ef83d8c59b408313c143148365a7dc67d0f212cc52434cf7ae040eec73"),
    "docs/media/lore/crusader.webp": (79982, "25f801f4aaae01aea28b14f9b18278969e9404fde3b6362695ec030c2c75ae39"),
    "docs/media/lore/crossbow.webp": (64702, "db156c3036e20095fc9ce3a902b9e15ece3e15a9e0a15df34014fd3d0e2fff1a"),
    "docs/media/lore/crab.webp": (56728, "46a9bb663a12df7cbb909fb0c2bb974625c7e66d816763a24783f84dd373210a"),
    "docs/media/lore/butterfly.webp": (58020, "bb2638517d812b0c335e8b2aa780feb57b3b1ab373f32e84aaacfcb8f25976df"),
    "docs/media/lore/bulwark.webp": (65108, "39a4fe0011363b2b11073fc53bd63ce43c5b8b1264c79b8669012cf3ba0eb0a3"),
    "docs/media/lore/bomber.webp": (47786, "e8ee2bc7946d20b9a5a3fd8fb2f2d81807832db05ba0c87fa3416e2c10cedb19"),
    "docs/media/lore/blink-hunter.webp": (63098, "42c8de80cc194561923ed4483c1d0f8b476da470f22a11d35fdfdb44652b6d3e"),
    "docs/media/lore/blink.webp": (59086, "388a7e8b0790e43483f205a3fe5adaeec9516ce8b99a29319f3b537c39bb71a9"),
    "docs/media/lore/blaster.webp": (51298, "2c685bb0a04aba3b84935b14c75af45a0fe61404f378d5f4e0094ab7a529bfcb"),
    "docs/media/lore/behemoth.webp": (75252, "a4b8f070df2dbd5464d6e587901d07a015bd4a82d7e68865dde4b47867f279c9"),
    "docs/media/lore/beetle.webp": (47800, "30bdb67e422ace4779cd32b95857b26da3ba0899f4512e5c19fd8a20e50f08d0"),
    "docs/media/lore/ballista.webp": (64746, "2bb374c65e44b0bbe77b9bbc3868dcf1ff50626c06eb002883a2ac58ded7fcbb"),
    "docs/media/lore/assaultbot.webp": (52610, "840eff280dd2f428b05894a481e3c78b70ccdd92b1d2bf13d6c44f5f3d8e1739"),
    "docs/media/lore/artillery.webp": (50444, "5f38a204259b76df0429b62397e9fb7f58ebf9298781291de79b4afd11b38ab4"),
    "docs/media/lore/airship.webp": (44414, "fc7a84966d816f38606dcfffef66a009d405c69a331dc173c5d21d11e418a63e"),
    "docs/media/lore/advancedbot.webp": (50896, "9c1094fae740a5d7cf8cbc23beaf9c2a9e8fb5ab4c1362e5dd6f17eee6fb58d2"),
    "docs/media/lore/advanced-recall.webp": (67264, "1c62c475366027a8436bc1b06e1f32d243d9dbb7158fc19efbd64d77fa24eeec"),
    "docs/media/lore/advanced-mortar.webp": (66194, "2077f44f2472cbe5bcadeb78bf00997de80411db2cc4f844526c378c0f7bc2b2"),
    "docs/media/lore/advanced-destroyer.webp": (66352, "d18c5b6e88f9f21bad492241e2f96cedde970796c57fc1e11088e3c8c7a3772a"),
    "docs/media/lore/advanced-blink.webp": (77648, "f808622bcb7ae7c5a8a8c2a8f1b6eaa7bcfd22bfae62911e660cb226a906afa6"),
    "docs/media/crabs-2026.gif": (11450491, "0a55bca8d973e006520c4621ad2a2cd1c3b87532d81b15ca953d8b6aff033b1f"),
    "docs/media/discord-server.webp": (14522, "20a8cc9fad8aa716d0f85c1782b0aab35ec22c95b53468a91779f9833e87ea83"),
    "docs/media/updates/ace-selection.webp": (91528, "0913d6abc427f6bb65ae47f948b04df2fb9b605794360eaa547c8f165ff6e9f0"),
    "docs/media/updates/contract-rewards.webp": (42556, "ad5ac1806d9f20ae806a6470f8a263d1bc9f43a3f7b53b0369c42e553aca16e3"),
    "docs/media/updates/contracts.webp": (40576, "5f290e8f5c39c2f227ed5680286d6fc4d1bac35ba2494523ac6c590a9ad3633c"),
    "docs/media/updates/daily-rewards.webp": (59716, "ad3f16c6acca46a86d3ce8890fc18a06bffc07b18a6da444776d13574297ef8c"),
    "docs/media/updates/desert.webp": (243284, "74d9d9fad563eb9935d5e21d33becf2d99e58dba31abd17b702122c88ba29b8d"),
    "docs/media/updates/beginner-070.webp": (193672, "30ae7742552cf82c4f1f5408995009d841b046989b5a89a8a9e94ffe13c39e8a"),
    "docs/media/updates/hosting-070.webp": (210270, "6757955369dd06eb9ff71d4362f0d13f986a2e0d6ebbf9a5e28a08f27b2a432c"),
    "docs/media/updates/versions-070.webp": (193106, "7a9af51e7bd5e6c1dc54891fa00e40af1b421b439f5a074b78163e932a184fe8"),
    "docs/media/updates/credits-070.webp": (195826, "14f7074fe2e33612f68016cbb7f0d6c4e916349adf44bfcd9559c426dd2c04ab"),
    "docs/media/updates/hosting-060.webp": (85516, "809823b2ce904b46d54f7825c46513091815798c0c8af7d92d8c41e753f05702"),
    "docs/media/updates/hosting.webp": (84406, "2695d2490dd00ff08e01cd5640703913c2a5518863125e39df068e62b8e290e1"),
    "docs/media/updates/lan-060.webp": (89810, "0bc3ea6a19f20880d0739584e99371bda7ebe251f8e40144f93f1d198c0eb06c"),
    "docs/media/updates/main-menu-060.webp": (89384, "4833a65888ee460bfbf4ae29477ec2fd621adebcc2cffea245fb3a13d0eb068a"),
    "docs/media/updates/map-editor.webp": (272452, "1719fe339489154ae32bed4543d0a0b36d8f93c8e734d6c37f361506d4f993a7"),
    "docs/media/updates/online-games.webp": (57042, "5535a0da6bd7db96679f7fc64b1781c462e00bf0db002a3d348b18dbe330d090"),
    "docs/media/updates/server-report-072.webp": (47596, "bdc27ac1d69e8f38cdc022ceeed0857e2d961fe9ee726eefe38a8e1d8603bd8f"),
    "docs/media/updates/player-mmr-071.webp": (189602, "8e17605feb25d4149221d752784ec8ba8696f28e1fa469b48f67dfdca2e45966"),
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
    "deploy/pages/lore/en-US.json",
    "deploy/pages/lore/de-DE.json",
    "deploy/pages/lore/es-419.json",
    "deploy/pages/lore/es-ES.json",
    "deploy/pages/lore/fr-FR.json",
    "deploy/pages/lore/ja-JP.json",
    "deploy/pages/lore/ko-KR.json",
    "deploy/pages/lore/pt-BR.json",
    "deploy/pages/lore/zh-CN.json",
    "deploy/pages/lore.css",
    "deploy/pages/lore.js",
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
