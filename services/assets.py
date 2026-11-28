import hashlib
import json
import shutil
from pathlib import Path

from PIL import Image

from config import ANIMALS, POSES, ROOT


def prepare_assets(root=ROOT):
    root = Path(root)
    source, target = root / 'Images', root / 'static' / 'assets'
    original = root / 'Original_Assets'
    original.mkdir(exist_ok=True)
    shutil.copytree(source, original / 'Images', dirs_exist_ok=True)
    prototype = root / 'Bible_Race_Prototype_V3.html'
    if prototype.exists():
        shutil.copy2(prototype, original / prototype.name)
    report = {'files': [], 'errors': [], 'notes': [
        'Supplied side/diagonal running poses retained with owner approval.',
        'Original Images folder is preserved; archival copies are in Original_Assets.',
        'Sprite canvases are 512x512, proportional, transparent, with a consistent bottom anchor.',
    ]}
    manifest = {'characters': {}, 'backgrounds': [], 'home': '/static/assets/ui/home_screen.webp'}
    for animal in ANIMALS:
        manifest['characters'][animal] = {}
        for pose in POSES:
            path = source / f'Bible_Race_{animal.title()}_PNG' / f'{animal}_{pose}.png'
            dest = target / 'characters' / animal / f'{animal}_{pose}.webp'
            try:
                with Image.open(path) as image:
                    image.load()
                    image = image.convert('RGBA')
                    alpha = image.getchannel('A')
                    box = alpha.point(lambda a: 255 if a > 16 else 0).getbbox()
                    if not box:
                        raise ValueError('Empty character image')
                    sprite = image.crop(box)
                    sprite.thumbnail((472, 472), Image.Resampling.LANCZOS)
                    canvas = Image.new('RGBA', (512, 512))
                    canvas.alpha_composite(sprite, ((512 - sprite.width) // 2, 496 - sprite.height))
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    canvas.save(dest, 'WEBP', lossless=True, method=4)
                    manifest['characters'][animal][pose] = {
                        'url': '/' + dest.relative_to(root).as_posix(),
                        'anchor': [0.5, 496 / 512], 'scale': 1,
                        'original_size': list(image.size), 'original_bounds': list(box),
                    }
            except (OSError, ValueError) as exc:
                report['errors'].append({'file': str(path.relative_to(root)), 'reason': str(exc)})
    for filename in ('zone_01_pastures.webp', 'zone_02_wilderness.webp',
                     'zone_03_mountains.webp', 'zone_04_destination.webp'):
        path = source / 'Bible_Race_Backgrounds_WebP' / filename
        dest = target / 'backgrounds' / filename
        try:
            with Image.open(path) as im:
                im.load()
                size = list(im.size)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
            manifest['backgrounds'].append({'url': '/' + dest.relative_to(root).as_posix(), 'size': size})
        except OSError as exc:
            report['errors'].append({'file': str(path), 'reason': str(exc)})
    home = target / 'ui' / 'home_screen.webp'
    home.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source / 'Bible Race_ HomeScreen.png') as im:
        im.save(home, 'WEBP', lossless=True, method=4)
    splash_original = original / 'Bible Race_ Adventure Loading Screen.png'
    if splash_original.exists():
        with Image.open(splash_original) as im:
            im.save(target / 'ui/splash_screen.webp', 'WEBP', lossless=True, method=4)
    powerups = source / 'Bible_Race_Powerups_WebP'
    if powerups.exists():
        shutil.copytree(powerups, target / 'powerups', dirs_exist_ok=True)
    for part in ('sfx', 'music'):
        directory = target / 'audio' / part
        directory.mkdir(parents=True, exist_ok=True)
        (directory / '.gitkeep').touch()
    for path in target.rglob('*'):
        if path.suffix.lower() not in ('.webp', '.png'):
            continue
        with Image.open(path) as im:
            im.load()
            report['files'].append({'path': path.relative_to(root).as_posix(), 'size': list(im.size),
                                    'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    (target / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    (root / 'data').mkdir(exist_ok=True)
    (root / 'data' / 'asset_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    if report['errors']:
        raise ValueError('Asset preparation failed. See data/asset_report.json')
    return report


def validate_assets(root=ROOT):
    root = Path(root)
    expected = [root / 'static/assets/ui/home_screen.webp', root / 'static/assets/ui/splash_screen.webp',
                root / 'static/vendor/socket.io.min.js']
    expected += [root / f'static/assets/characters/{a}/{a}_{p}.webp' for a in ANIMALS for p in POSES]
    expected += [root / 'static/assets/backgrounds' / name for name in (
        'zone_01_pastures.webp', 'zone_02_wilderness.webp', 'zone_03_mountains.webp', 'zone_04_destination.webp')]
    errors = []
    for path in expected:
        try:
            if path.suffix == '.js':
                if path.stat().st_size < 10000:
                    raise ValueError('Missing or incomplete Socket.IO client')
            else:
                with Image.open(path) as im:
                    im.load()
                    if 'characters' in path.parts and (im.size != (512, 512) or 'A' not in im.getbands()):
                        raise ValueError('Expected a transparent 512x512 character')
        except (OSError, ValueError) as exc:
            errors.append(f'{path.relative_to(root)}: {exc}')
    return errors
