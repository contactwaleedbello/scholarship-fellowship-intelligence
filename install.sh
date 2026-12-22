#!/usr/bin/env bash
# Install the SFI skill. Usage: ./install.sh            copy into ~/.claude/skills/ (Claude Code)
#                                 ./install.sh --zip [FILE]   build the upload zip (default dist/scholarship-fellowship-intelligence.zip)
#                                 ./install.sh --verify-zip   check the committed zip matches the skill folder
#                                 ./install.sh --uninstall remove the installed skill (never touches ~/sfi-data)
set -eu
NAME=scholarship-fellowship-intelligence
HERE=$(cd "$(dirname "$0")" && pwd)
SRC="$HERE/$NAME"
DEST_ROOT=${SFI_SKILLS_DIR:-$HOME/.claude/skills}
DEST="$DEST_ROOT/$NAME"
[ -f "$SRC/SKILL.md" ] || { echo "Cannot find $SRC/SKILL.md. Run this script from the cloned repository." >&2; exit 1; }
case "${1:-}" in
  --uninstall) rm -rf "${DEST:?}"; echo "Removed $DEST. Your data folder (~/sfi-data) was not touched."; exit 0;;
  --zip|--verify-zip)
    MODE=$1; OUT=${2:-$HERE/dist/$NAME.zip}
    python3 -I - "$MODE" "$SRC" "$OUT" <<'PY'
import io, os, re, sys, zipfile
mode, src, out = sys.argv[1:4]
base = os.path.dirname(src)
def build():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        names = []
        for r, d, fs in os.walk(src):
            d[:] = sorted(x for x in d if x != "__pycache__")
            for f in sorted(fs):
                if f.endswith(".pyc") or f == ".DS_Store": continue
                names.append(os.path.join(r, f))
        for p in names:   # fixed time and mode, so the same files always give the same bytes
            zi = zipfile.ZipInfo(os.path.relpath(p, base), (2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o755 if p.endswith(".sh") else 0o644) << 16
            z.writestr(zi, open(p, "rb").read())
    return buf.getvalue()
data = build()
if mode == "--zip":
    os.makedirs(os.path.dirname(out), exist_ok=True); open(out, "wb").write(data); print("Wrote", out)
else:
    if not os.path.exists(out): sys.exit("No zip at %s. Run ./install.sh --zip first." % out)
    if open(out, "rb").read() != data: sys.exit("STALE: %s does not match the skill folder. Run ./install.sh --zip and commit it." % out)
    print("Zip matches the skill folder.")
# Upload rules from the claude.ai help page: one skill folder at the root, same name as the skill, SKILL.md present,
# valid name and description.
z = zipfile.ZipFile(out if mode == "--verify-zip" else io.BytesIO(data))
roots = {n.split("/")[0] for n in z.namelist()}
bad = []
if len(roots) != 1: bad.append("zip root must be one folder, found %s" % sorted(roots))
root = sorted(roots)[0]
t = z.read(root + "/SKILL.md").decode() if root + "/SKILL.md" in z.namelist() else ""
m = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", t)
if not m: bad.append("SKILL.md front matter not readable")
else:
    nm, desc = m.group(1), m.group(2)
    if nm != root: bad.append("folder %r does not match skill name %r" % (root, nm))
    if not re.fullmatch(r"[a-z0-9-]{1,64}", nm): bad.append("skill name has invalid characters")
    if len(desc) > 1026: bad.append("description over 1024 characters")
size = sum(i.file_size for i in z.infolist())
print("Upload checks: %s. %d files, %.1f MB unpacked, %.1f MB zipped." % ("FAILED: " + "; ".join(bad) if bad else "all passed", len(z.namelist()), size/1e6, os.path.getsize(out)/1e6 if mode == "--verify-zip" else len(data)/1e6))
sys.exit(1 if bad else 0)
PY
    exit $?;;
  "") ;;
  *) echo "Unknown option: $1" >&2; exit 2;;
esac
command -v python3 >/dev/null || { echo "Python 3.11 or newer is required. Install Python first." >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || { echo "Python 3.11 or newer is required (you have $(python3 --version))." >&2; exit 1; }
mkdir -p "$DEST_ROOT"
rm -rf "${DEST:?}"
cp -r "$SRC" "$DEST"
find "$DEST" \( -name __pycache__ -o -name '*.pyc' -o -name .DS_Store \) -prune -exec rm -rf {} + 2>/dev/null || true
python3 -I "$DEST/scripts/check_no_candidate_data.py" --skill-dir "$DEST" | tail -1
echo "Installed to $DEST"
echo "Next: start Claude Code in any folder and ask, for example: \"Use the scholarship-fellowship-intelligence skill. Check whether I am eligible for <programme>.\""
