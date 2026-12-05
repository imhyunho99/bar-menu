"""
매장 로고로 홈 화면 아이콘을 만든다.

손님이 메뉴판을 '홈 화면에 추가'·'즐겨찾기' 하면 기기가 아이콘을 고른다.
메뉴 페이지가 아이콘을 지정하지 않던 때는 기기마다 제멋대로였다 —
iOS·맥은 /apple-touch-icon.png(bar-menu 로고)나 제목 첫 글자 'B' 를,
안드로이드 태블릿은 다른 매장 로고를 띄웠다(2026-12 Bidbar 제보).

로고를 그대로 쓰지 못하는 이유: 사장님이 올린 로고는 정사각이 아니다.
bid 의 것은 192×341 세로 이미지 한가운데에 작은 마크가 있고 나머지는
검은 여백이다. 그대로 넣으면 기기가 정사각으로 욱여넣으면서 마크가
점처럼 작아진다. 그래서 여백을 걷어내고 마크 둘레에 숨 쉴 틈만 둔 채
정사각으로 다시 깐다. 바탕색은 로고의 귀퉁이 색을 따른다.
"""

from io import BytesIO

from PIL import Image, ImageChops

# 기기가 실제로 요구하는 크기만 받는다. 아무 숫자나 받으면 큰 값으로
# 서버 메모리를 두드릴 수 있다.
ALLOWED_SIZES = (180, 192, 512)
DEFAULT_SIZE = 180

# 마크 둘레 여백(한 변 대비). 안드로이드는 아이콘을 원·둥근 사각으로
# 잘라내므로 가장자리에 붙은 마크는 깎인다.
PADDING_RATIO = 0.14

# 귀퉁이 색과 이만큼 이상 달라야 '그림' 으로 본다. JPEG·WebP 압축 얼룩을
# 그림으로 잘못 세면 여백이 덜 걷힌다.
NOISE_THRESHOLD = 24


def _background(img):
    """로고의 바탕색. 투명하면 흰색 — iOS 는 투명 부분을 검게 칠한다."""
    corner = img.getpixel((0, 0))
    if corner[3] < 128:
        return (255, 255, 255, 255)
    return (corner[0], corner[1], corner[2], 255)


def _content_box(img, background):
    flat = Image.new('RGBA', img.size, background)
    flat.alpha_composite(img)
    diff = ImageChops.difference(flat.convert('RGB'), Image.new('RGB', img.size, background[:3]))
    mask = diff.convert('L').point(lambda v: 255 if v > NOISE_THRESHOLD else 0)
    return flat, mask.getbbox()


def build_home_icon(source, size=DEFAULT_SIZE):
    """로고 파일(경로나 파일 객체)을 받아 정사각 PNG 바이트를 돌려준다."""
    with Image.open(source) as opened:
        img = opened.convert('RGBA')

    background = _background(img)
    flat, box = _content_box(img, background)
    mark = flat.crop(box) if box else flat

    inner = round(size * (1 - 2 * PADDING_RATIO))
    scale = inner / max(mark.width, mark.height)
    resized = mark.resize(
        (max(1, round(mark.width * scale)), max(1, round(mark.height * scale))),
        Image.Resampling.LANCZOS,
    )

    canvas = Image.new('RGB', (size, size), background[:3])
    canvas.paste(
        resized.convert('RGB'),
        ((size - resized.width) // 2, (size - resized.height) // 2),
    )

    out = BytesIO()
    canvas.save(out, format='PNG', optimize=True)
    return out.getvalue()
