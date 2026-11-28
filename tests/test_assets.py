import hashlib
import json
from pathlib import Path

from PIL import Image

from config import ANIMALS, POSES, ROOT
from services.assets import validate_assets


def test_runtime_artwork_and_original_preservation():
    assert validate_assets() == []
    report = json.loads((ROOT/'data/asset_report.json').read_text(encoding='utf-8'))
    assert not report['errors']
    assert len(report['files']) == 68
    for animal in ANIMALS:
        for pose in POSES:
            original = Path('Images')/f'Bible_Race_{animal.title()}_PNG'/f'{animal}_{pose}.png'
            assert hashlib.sha256((ROOT/original).read_bytes()).digest() == hashlib.sha256((ROOT/'Original_Assets'/original).read_bytes()).digest()
            with Image.open(ROOT/f'static/assets/characters/{animal}/{animal}_{pose}.webp')as image:
                assert image.size == (512,512)
                assert image.getchannel('A').getextrema() == (0,255)
    for path in (ROOT/'Images/Bible_Race_Backgrounds_WebP').glob('*.webp'):
        assert path.read_bytes() == (ROOT/'static/assets/backgrounds'/path.name).read_bytes()
