"""
홈 화면 아이콘은 그 매장 로고여야 한다.

2026-12 Bidbar 제보: 메뉴판을 홈 화면에 추가하면 iOS·맥은 bar-menu 로고나
글자 'B' 를, 안드로이드 태블릿은 소록 로고를 띄웠다. 메뉴 페이지가 아이콘을
지정하지 않아 기기가 알아서 고른 탓이다.
"""

import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from menu.home_icon import build_home_icon
from menu.models import Restaurant, SiteSettings


def _tall_logo_bytes():
    """bid 로고 모양: 세로로 긴 검은 바탕 한가운데 작은 흰 사각 마크."""
    img = Image.new('RGB', (192, 341), (0, 0, 0))
    for x in range(60, 132):
        for y in range(135, 207):
            img.putpixel((x, y), (255, 255, 255))
    out = BytesIO()
    img.save(out, format='PNG')
    return out.getvalue()


class BuildHomeIconTests(TestCase):
    def test_tall_logo_becomes_a_square_with_the_mark_filling_it(self):
        icon = Image.open(BytesIO(build_home_icon(BytesIO(_tall_logo_bytes()), 180)))

        self.assertEqual(icon.size, (180, 180))
        # 여백을 걷어냈으니 마크가 아이콘 대부분을 차지해야 한다.
        # 그대로 욱여넣었다면 72/341 ≈ 21% 였을 것이다.
        box = icon.convert('L').point(lambda v: 255 if v > 128 else 0).getbbox()
        self.assertGreater(box[2] - box[0], 180 * 0.6)
        # 바탕은 로고의 바탕색(검정)을 따른다.
        self.assertEqual(icon.getpixel((2, 2))[:3], (0, 0, 0))

    def test_transparent_logo_gets_a_white_background(self):
        """iOS 는 투명한 곳을 검게 칠한다. 어두운 로고가 사라진다."""
        img = Image.new('RGBA', (100, 100), (0, 0, 0, 0))
        for x in range(40, 60):
            for y in range(40, 60):
                img.putpixel((x, y), (20, 20, 20, 255))
        buf = BytesIO()
        img.save(buf, format='PNG')

        icon = Image.open(BytesIO(build_home_icon(BytesIO(buf.getvalue()), 180)))
        self.assertEqual(icon.getpixel((2, 2))[:3], (255, 255, 255))


class HomeIconViewTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media, ENFORCE_SUBSCRIPTION=False)
        override.enable()
        self.addCleanup(override.disable)

        self.restaurant = Restaurant.objects.create(name='비드바', slug='icon-bar')

    def _give_logo(self):
        settings = SiteSettings.objects.filter(restaurant=self.restaurant).first() \
            or SiteSettings(restaurant=self.restaurant)
        settings.logo_image = SimpleUploadedFile('logo.png', _tall_logo_bytes(), content_type='image/png')
        settings.save()

    def test_serves_a_square_png_of_the_store_logo(self):
        self._give_logo()
        response = self.client.get('/api/v1/restaurants/icon-bar/icon/?size=512')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertEqual(Image.open(BytesIO(response.content)).size, (512, 512))

    def test_unknown_size_falls_back_instead_of_rendering_anything_asked(self):
        self._give_logo()
        response = self.client.get('/api/v1/restaurants/icon-bar/icon/?size=9000')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Image.open(BytesIO(response.content)).size, (180, 180))

    def test_store_without_logo_has_no_icon(self):
        response = self.client.get('/api/v1/restaurants/icon-bar/icon/')
        self.assertEqual(response.status_code, 404)
