"""Build a release of the plugin: the same source in its two editions.

    python tools/build_release.py --version 0.5.0 [--out dist] [--edition standard|plus|both]

    dist/autograph_4d_0.5.0.zip        Autograph 4D: the panels, in Panels > Autograph 4D
    dist/autograph_4d_plus_0.5.0.zip   Autograph 4D+: the same, and replace mode (Autograph's own
                                       panels show them, with a "4D" button in each tab bar)
                                       with the other extras of the plus edition
    dist/standard/autograph_4d/        the two editions unpacked, to install and to test
    dist/plus/autograph_4d/            (tools/test-release.ps1)
    dist/SHA256SUMS.txt

Both zips hold one folder, ``autograph_4d``, that goes into Autograph's start-up scripts folder
(Documents/Maxon/Autograph/Python). The editions are two builds of one plugin: one of them is
installed at a time, and they share their settings and presets.

What makes an edition (see plugins/autograph_4d/ap_build.py):
- ap_build.py is written with the edition's name, the version and the commit;
- the standard edition leaves out the files of PLUS_ONLY (replace mode, the viewer layout,
  the palettes).
Before anything is written the build checks that every Python file parses and that nothing in
the standard edition needs a file it does not hold. Afterwards it reads each zip back.

Needs Python 3.9 or newer and nothing else. Autograph's own will do
(tools/build-release.ps1 finds it). Without --version the tag at HEAD is taken ("v0.5.0").
"""
import argparse
import ast
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = "autograph_4d"                         # the folder's name, in the source and in every zip
SOURCE = os.path.join(ROOT, "plugins", PLUGIN)
EDITIONS = {                                    # edition -> the middle of its zip's name
    "standard": "",
    "plus": "_plus",
}
# What only the plus edition holds: files, and folders (with their slash). Paths below the
# plugin's folder, with forward slashes.
PLUS_ONLY = ("ap_takeover.py", "vw_backend.py", "qml/takeover/",             # replace mode, the viewer layout
             "pal_backend.py", "pal_commands.py", "pal_store.py", "qml/palette/", "qml/icons/pal_panel.svg")    # palettes
# their module names: imported only behind the edition's switch
PLUS_MODULES = ("ap_takeover", "vw_backend", "pal_backend", "pal_commands", "pal_store")
PLUS_OWN = PLUS_MODULES                         # a module of the plus edition may import another one freely
SWITCH = re.compile(r"\bap_build\.(PLUS|REPLACE_MODE)\b")      # what an `if` asks that is the edition's switch
SKIP_DIRS = {"__pycache__", ".git", ".idea", ".vscode"}
SKIP_FILES = re.compile(r"(\.py[cod]|\.bak|\.tmp|\.swp|\.log|~)$|^(\.DS_Store|Thumbs\.db|desktop\.ini)$")
VERSION_FORM = re.compile(r"^[0-9]+(\.[0-9]+){1,3}([.+-][0-9A-Za-z.+-]+)?$")
BUILD_INFO = "ap_build.py"


class BuildError(Exception):
    """The release cannot be built; the text says why."""


def git(*args):
    """A git command's output for this repository, '' when git or the repository is not there."""
    try:
        done = subprocess.run(("git", "-C", ROOT) + args, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def version_of_head():
    """The version a tag at HEAD names ("v0.5.0" -> "0.5.0"), or ''."""
    tag = git("describe", "--tags", "--exact-match")
    return tag[1:] if tag.startswith("v") else tag


def commit_of_head():
    """The short id of HEAD, with a "+" when the plugin's folder has changes that are not
    committed; '' without git."""
    commit = git("rev-parse", "--short", "HEAD")
    if commit and git("status", "--porcelain", "--", "plugins/" + PLUGIN):
        commit += "+"
    return commit


def source_files():
    """The plugin's files as paths below its folder, with forward slashes, sorted."""
    found = []
    for folder, dirs, names in os.walk(SOURCE):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            if not SKIP_FILES.search(name):
                found.append(os.path.relpath(os.path.join(folder, name), SOURCE).replace(os.sep, "/"))
    return sorted(found)


def plus_only(path):
    return any(path == p or (p.endswith("/") and path.startswith(p)) for p in PLUS_ONLY)


def files_of(edition, files):
    return files if edition == "plus" else [f for f in files if not plus_only(f)]


def read(path):
    with open(os.path.join(SOURCE, path.replace("/", os.sep)), "rb") as f:
        return f.read()


def build_info(edition, version, commit):
    """ap_build.py for a release: the source's file with its three values set."""
    text = read(BUILD_INFO).decode("utf-8")
    for name, value in (("EDITION", edition), ("VERSION", version), ("COMMIT", commit)):
        text, n = re.subn(r'(?m)^%s = "[^"\n]*"' % name, lambda m: '%s = "%s"' % (name, value), text)
        if n != 1:
            raise BuildError('%s: one line `%s = "..."` is expected, %d found' % (BUILD_INFO, name, n))
    return text.encode("utf-8")


def _behind_switch(node, parents):
    """Whether an import sits inside ``if ap_build.PLUS:`` (or an ``if`` that asks it, or
    ``ap_build.REPLACE_MODE``, which is the same switch)."""
    while node in parents:
        node = parents[node]
        if isinstance(node, ast.If) and SWITCH.search(ast.unparse(node.test)):
            return True
    return False


def check(edition, files, info):
    """Raise BuildError when the edition would not load: a Python file that does not parse, or
    (standard) something that needs a file the edition does not hold."""
    problems = []
    for path in files:
        if not path.endswith(".py"):
            continue
        source = info if path == BUILD_INFO else read(path)
        try:
            tree = ast.parse(source.decode("utf-8-sig"), path)
        except SyntaxError as e:
            problems.append("%s does not parse: %s" % (path, e))
            continue
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            for name in names:
                if path[:-3] in PLUS_OWN:
                    continue        # the file itself is left out of the standard edition
                if name.split(".")[0] in PLUS_MODULES and not _behind_switch(node, parents):
                    problems.append("%s line %d imports %s outside `if ap_build.PLUS:`; the standard edition "
                                    "does not hold that module" % (path, node.lineno, name))
    if edition == "standard":
        # QML names other files in quoted texts (an import, a Loader's source). One that has a
        # folder of PLUS_ONLY in its path would not be found.
        folders = {p.rstrip("/").rsplit("/", 1)[-1] for p in PLUS_ONLY if p.endswith("/")}
        for path in files:
            if not path.endswith((".qml", ".js")):
                continue
            text = read(path).decode("utf-8-sig")
            for number, line in enumerate(text.splitlines(), 1):
                code = line.split("//", 1)[0]
                for quoted in re.findall(r'"([^"\n]*)"|\'([^\'\n]*)\'', code):
                    value = quoted[0] or quoted[1]
                    parts = value.replace("\\", "/").split("/")
                    if len(parts) > 1 and folders & set(parts):     # a path, not a word that happens to be a folder's name
                        problems.append("%s line %d names %r, which the standard edition does not hold" % (path, number, value))
    if problems:
        raise BuildError("the %s edition would not load:\n  " % edition + "\n  ".join(problems))


def write_edition(edition, version, commit, out, files):
    """Write the edition's zip and its unpacked folder; return (zip path, number of files)."""
    info = build_info(edition, version, commit)
    files = files_of(edition, files)
    check(edition, files, info)
    folder = os.path.join(out, edition, PLUGIN)
    unpacked = os.path.join(out, edition)
    if os.path.isdir(unpacked):
        if set(os.listdir(unpacked)) - {PLUGIN}:      # not what an earlier build left there
            raise BuildError("%s holds other things than an earlier build: it is not replaced" % unpacked)
        shutil.rmtree(unpacked)
    zip_path = os.path.join(out, "%s%s_%s.zip" % (PLUGIN, EDITIONS[edition], version))
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in files:
            data = info if path == BUILD_INFO else read(path)
            # forward slashes, whatever the system: a zip with backslashes unpacks into one
            # flat folder of oddly named files on macOS
            z.writestr(zipfile.ZipInfo.from_file(os.path.join(SOURCE, path.replace("/", os.sep)), PLUGIN + "/" + path), data,
                       zipfile.ZIP_DEFLATED, 9)
            target = os.path.join(folder, path.replace("/", os.sep))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(data)
    verify(edition, version, zip_path, files)
    return zip_path, len(files)


def verify(edition, version, zip_path, files):
    """Read the zip back: its files are the edition's, in one folder, and it says what it is."""
    with zipfile.ZipFile(zip_path) as z:
        bad = z.testzip()
        if bad:
            raise BuildError("%s: %s is damaged" % (zip_path, bad))
        names = sorted(n for n in z.namelist() if not n.endswith("/"))
        info = z.read(PLUGIN + "/" + BUILD_INFO).decode("utf-8")
    want = sorted(PLUGIN + "/" + f for f in files)
    if names != want:
        raise BuildError("%s holds other files than it should: %s" % (zip_path, sorted(set(names) ^ set(want))[:8]))
    if any("\\" in n for n in names):
        raise BuildError("%s has names with backslashes" % zip_path)
    held = [n for n in names if plus_only(n[len(PLUGIN) + 1:])]
    if (edition == "plus") != bool(held):
        raise BuildError("%s: the %s edition %s" % (zip_path, edition, "lacks its own files" if edition == "plus"
                                                    else "holds %s" % held[:4]))
    if 'EDITION = "%s"' % edition not in info or 'VERSION = "%s"' % version not in info:
        raise BuildError("%s: %s does not name the %s edition, version %s" % (zip_path, BUILD_INFO, edition, version))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the release zips of Autograph 4D: the standard and the plus edition.")
    parser.add_argument("--version", default="", help='the release\'s version, "0.5.0"; default: the tag at HEAD')
    parser.add_argument("--out", default=os.path.join(ROOT, "dist"), help="where the zips go (default: dist)")
    parser.add_argument("--edition", default="both", choices=sorted(EDITIONS) + ["both"])
    args = parser.parse_args(argv)
    try:
        version = args.version[1:] if args.version[:1] in ("v", "V") else args.version      # "v0.5.0" is a tag's name
        version = version or version_of_head()
        if not version:
            raise BuildError("no version: give --version 0.5.0, or build at a commit that has a tag like v0.5.0")
        if not VERSION_FORM.match(version):
            raise BuildError("%r is no version (0.5.0, 0.5.0-beta1)" % version)
        if not os.path.isfile(os.path.join(SOURCE, "init.py")):
            raise BuildError("no plugin in %s" % SOURCE)
        commit = commit_of_head()
        out = os.path.abspath(args.out)
        os.makedirs(out, exist_ok=True)
        files = source_files()
        missing = [p for p in PLUS_ONLY if not any(plus_only(f) and (f == p or f.startswith(p)) for f in files)]
        if missing:
            raise BuildError("PLUS_ONLY names what the source does not hold: %s" % missing)
        built = []
        for edition in (sorted(EDITIONS, reverse=True) if args.edition == "both" else [args.edition]):
            zip_path, count = write_edition(edition, version, commit, out, files)
            built.append((edition, zip_path, count))
        sums = os.path.join(out, "SHA256SUMS.txt")
        with open(sums, "w", encoding="utf-8", newline="\n") as f:
            for _edition, zip_path, _count in built:
                f.write("%s  %s\n" % (sha256(zip_path), os.path.basename(zip_path)))
    except BuildError as e:
        print("NOT BUILT: %s" % e)
        return 1
    print("Autograph 4D %s%s" % (version, " (commit %s)" % commit if commit else ""))
    if commit.endswith("+"):
        print("  note: the plugin's folder has changes that are not committed")
    for edition, zip_path, count in built:
        print("  %-8s %3d files  %7d bytes  %s" % (edition, count, os.path.getsize(zip_path), zip_path))
    print("  unpacked in %s; checksums in %s" % (os.path.join(out, "<edition>", PLUGIN), sums))
    return 0


if __name__ == "__main__":
    sys.exit(main())
