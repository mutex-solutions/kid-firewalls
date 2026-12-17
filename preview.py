"""Interactive preview on an explicitly selected iOS Simulator."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import socket
import subprocess
import sys
import time
import uuid
import webbrowser


def main():
    os.umask(0o077)
    args = argparse.ArgumentParser(description=__doc__)
    mode = args.add_mutually_exclusive_group()
    mode.add_argument('--start', action='store_true')
    mode.add_argument('--check', action='store_true')
    args.add_argument('--simulator', default=os.environ.get('KIDFW_SIMULATOR'),
                      help='UUID of a dedicated, shut-down lab simulator')
    args.add_argument('--app', type=Path, default=os.environ.get('KIDFW_SIMULATOR_APP'),
                      help='Path to the simulator .app directory')
    options = args.parse_args()
    root = Path(__file__).resolve().parent
    sys.path.insert(0, str(root / 'backend'))
    import settings
    if sys.platform != 'darwin' or not options.simulator or not options.app:
        args.error('Specify --simulator and --app on macOS. For web-only use, run backend/console.py.')
    try:
        uid = str(uuid.UUID(options.simulator)).upper()
    except ValueError:
        args.error('Expected a simulator UUID.')
    sim = ['xcrun', 'simctl']
    devices = json.loads(subprocess.check_output(sim + ['list', '-j', 'devices', uid]))['devices']
    if not any(d['udid'].upper() == uid and d['isAvailable'] and d['state'] == 'Shutdown'
               for runtime, group in devices.items() if '.iOS-' in runtime for d in group):
        args.error('The selected iOS Simulator must be available and shut down.')
    app = options.app.expanduser().resolve(strict=True)
    admin_port = settings.port('admin_port')
    device_port = settings.port('device_port')
    if admin_port == 0 or admin_port == device_port or device_port != 18744:
        args.error('Use distinct fixed ports and the native client port 18744.')
    state = Path(settings.db_path() or Path.home() / '.local/state/kid-firewalls/console.sqlite')
    meta = plistlib.loads((app / 'Info.plist').read_bytes())
    if meta['CFBundleIdentifier'] != 'org.kidfw.lab' or meta['CFBundleSupportedPlatforms'] != ['iPhoneSimulator']:
        raise SystemExit('Not the expected simulator build.')
    if meta.get('CFBundleShortVersionString') != settings.VERSION:
        args.error('Simulator app version does not match this checkout.')
    if (app / 'family-policy.json').read_bytes() != (root / 'shared/contract/family-policy.json').read_bytes():
        raise SystemExit('Fixture mismatch.')
    for port in (device_port, admin_port):
        with socket.socket() as sock:
            # Match LabServer.allow_reuse_address after normal shutdown.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', port))
            sock.listen(1)
    print('Ready: selected iOS Simulator and local Family Console.', flush=True)
    if not options.start:
        return
    state.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    proc = subprocess.Popen([sys.executable, '-B', 'backend/console.py', '--db', str(state)], cwd=root, stdin=subprocess.DEVNULL)
    booted = False
    try:
        for _ in range(55):
            if proc.poll() is not None:
                raise SystemExit('Console could not start.')
            try:
                with socket.create_connection(('127.0.0.1', admin_port), timeout=1):
                    break
            except ConnectionRefusedError:
                time.sleep(0.1)
        else:
            raise SystemExit('Console not ready.')
        booted = True
        subprocess.run(sim + ['bootstatus', uid, '-b'], stdout=subprocess.DEVNULL, check=True, timeout=210)
        subprocess.run(sim + ['install', uid, str(app)], check=True, timeout=70)
        subprocess.run(['open', '-a', 'Simulator', '--args', '-CurrentDeviceUDID', uid], check=True)
        subprocess.run(sim + ['launch', uid, 'org.kidfw.lab'], check=True, stdout=subprocess.DEVNULL)
        webbrowser.open(f'http://127.0.0.1:{admin_port}/')
        print('Choose a synthetic iOS label. Revoke a prior row if needed, then pair with a fresh code. Unpair before Ctrl+C.', flush=True)
        proc.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=10)
        if booted:
            subprocess.run(sim + ['shutdown', uid], timeout=60, check=False)


if __name__ == '__main__':
    main()
