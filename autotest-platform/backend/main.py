import os
import sys

FROZEN = '__compiled__' in globals() or getattr(sys, 'frozen', False)


def _load_exe_env(exe_dir):
    env_path = os.path.join(exe_dir, '.env')
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding='utf-8') as f:
        for raw in f.read().splitlines():
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main():
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    if FROZEN:
        exe_dir = os.path.dirname(os.path.abspath(sys.argv[0] or sys.executable))
        _load_exe_env(exe_dir)
        os.environ.setdefault('MEDIA_ROOT', os.path.join(exe_dir, 'media'))
        os.environ.setdefault('LOG_FILE', os.path.join(exe_dir, 'logs', 'platform.log'))
        os.makedirs(os.environ['MEDIA_ROOT'], exist_ok=True)
        os.makedirs(os.path.dirname(os.environ['LOG_FILE']), exist_ok=True)
        args = sys.argv[1:]
        if not args:
            args = ['runserver']
        if args[0] == 'runserver':
            if '--noreload' not in args:
                args.append('--noreload')
            if '--skip-checks' not in args:
                args.append('--skip-checks')
        sys.argv = [sys.executable] + args
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
