"""D-only runtime writes for legacy video entry points (Windows).

Reads remain unrestricted. C compatibility junctions are resolved before checking.
This is an accidental-write guard, not a security sandbox for arbitrary native code.
"""
import os
from pathlib import Path
import sys
import tempfile
import shlex

OUTPUT_ROOT = Path('D:/VideoStudio/output')
OUTPUT_FLAGS = {'-o', '--output', '--output-dir', '--output-root', '--out',
                '--root', '--work-dir', '--cache-dir', '--report', '--receipt'}
_active = False


def canonical_legacy_path(path):
    """Normalize only this checkout's verified old C alias, preserving inner links."""
    value = Path(path)
    root = Path(__file__).resolve().parent
    workspaces = OUTPUT_ROOT / 'legacy-workspaces'
    if os.name != 'nt' or not root.is_relative_to(workspaces):
        return value
    relative = root.relative_to(workspaces)
    base = Path('C:/Users/thank/Storage/Media Contents Projects')
    if relative.parts[0] == 'cloud':
        alias = base / '.codex-cloud-20261011' / Path(*relative.parts[1:])
    elif relative.parts[0] == 'synced':
        alias = Path('C:/Users/thank/Documents/Codex/2026-10-02/task/synced-checkouts') / Path(*relative.parts[1:])
    else:
        alias = base / relative
    if alias.resolve() == root:
        try:
            return root / value.absolute().relative_to(alias)
        except ValueError:
            pass
    return value


def checked_output(path):
    if isinstance(path, int) or path is None:
        return path
    value = Path(os.fsdecode(path)).resolve()
    base = OUTPUT_ROOT.resolve()
    if base.drive.lower() != 'd:' or not value.is_relative_to(base):
        raise PermissionError(f'Video output must stay on D: {value}; use {OUTPUT_ROOT}')
    return value


def check_child(executable, args):
    if isinstance(args, str):
        # Windows Popen audits the rendered command line, not the original list.
        args = [part.strip('"') for part in shlex.split(args, posix=False)]
    if not isinstance(args, (list, tuple)):
        return
    args = [os.fsdecode(a) for a in args]
    for index, arg in enumerate(args):
        key, separator, value = arg.partition('=')
        if key in OUTPUT_FLAGS:
            value = value if separator else (args[index + 1] if index + 1 < len(args) else '')
            if value and value != '-':
                checked_output(value)
    executable = executable or (args[0] if args else '')
    if Path(os.fsdecode(executable)).stem.lower() == 'ffmpeg' and args:
        value = args[-1]
        if value != '-' and not value.startswith(('pipe:', '-')):
            checked_output(value)


def _audit(event, args):
    if event == 'open':
        path, mode, flags = args
        if (mode and any(c in mode for c in 'wax+')) or (flags and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
            checked_output(path)
    elif event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.truncate', 'os.chmod', 'os.utime'}:
        checked_output(args[0])
    elif event in {'os.rename', 'os.link'}:
        checked_output(args[0]); checked_output(args[1])
    elif event == 'os.symlink':
        checked_output(args[1])
    elif event == 'subprocess.Popen':
        check_child(args[0], args[1])


def activate(project_file, require_project_on_d=False):
    global _active
    if os.name != 'nt' or _active:
        return
    root = Path(project_file).resolve().parent
    if require_project_on_d:
        checked_output(root)
    workspaces = OUTPUT_ROOT / 'legacy-workspaces'
    runtime_name = '__'.join(root.relative_to(workspaces).parts) if root.is_relative_to(workspaces) else root.name
    runtime = OUTPUT_ROOT / 'legacy-runtime' / runtime_name
    cache = runtime / 'cache'
    temporary = runtime / 'temp'
    for directory in (cache, temporary):
        checked_output(directory)
        directory.mkdir(parents=True, exist_ok=True)
    for key in ('TEMP', 'TMP', 'TMPDIR'):
        os.environ[key] = str(temporary)
    for key, child in {'UV_CACHE_DIR':'uv', 'PIP_CACHE_DIR':'pip', 'HF_HOME':'huggingface',
                       'HF_HUB_CACHE':'huggingface/hub', 'TORCH_HOME':'torch',
                       'XDG_CACHE_HOME':'xdg', 'MPLCONFIGDIR':'matplotlib',
                       'NUMBA_CACHE_DIR':'numba', 'npm_config_cache':'npm'}.items():
        os.environ[key] = str(cache / child)
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    sys.dont_write_bytecode = True
    tempfile.tempdir = str(temporary)
    sys.addaudithook(_audit)
    _active = True


activate(__file__)
