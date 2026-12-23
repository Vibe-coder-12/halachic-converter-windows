# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['halachic_converter.py'],
    pathex=[],
    binaries=[],
    datas=[('app.ico', '.')],  # window icon (the app now uses the Windows font, not Inter)
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # numpy and PIL get pulled in by other libraries but the app uses neither (CustomTkinter
    # only needs PIL for pictures). Leaving them out makes the exe much smaller, so it
    # unpacks and starts faster.
    excludes=['numpy', 'PIL'],
    noarchive=False,
    optimize=0,
)


def _wanted(dest):
    """Leave out data files the app never uses: a one-file exe unpacks every file each
    time it starts, so ~1,350 small files here cost seconds. Tcl's own time-zone data
    and message translations aren't used, and the time-zone library (pytz) is only used
    for UK time, for the price's "Checked:" line."""
    dest = dest.replace('\\', '/')
    if dest.startswith(('_tcl_data/tzdata/', '_tcl_data/msgs/', '_tk_data/msgs/')):
        return False
    if dest.startswith('pytz/zoneinfo/') and dest != 'pytz/zoneinfo/Europe/London':
        return False
    return True


a.datas = [entry for entry in a.datas if _wanted(entry[0])]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Halachic Converter',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX-packed files are more often wrongly flagged by antivirus
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['app.ico'],
)
