import qrcode
from qrcode.image.styledpil import StyledPilImage
from qrcode.image.styles.moduledrawers import CircleModuleDrawer
from PIL import Image, ImageDraw
from io import BytesIO
import base64

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Q
from django.shortcuts import get_object_or_404

from ..models import Restaurant, SiteSettings, Category, MenuItem
from ..notifications import send_contact_notification
from .serializers import (
    RestaurantSerializer,
    RestaurantDetailSerializer,
    CategorySerializer,
    CategoryDetailSerializer,
    CategoryTreeSerializer,
    MenuItemSerializer,
    ContactSubmissionSerializer,
    OrderSerializer,
)


class RestaurantListView(APIView):
    """GET /api/v1/restaurants/ — 전체 레스토랑 목록"""

    def get(self, request):
        restaurants = Restaurant.objects.all().order_by('name')
        serializer = RestaurantSerializer(restaurants, many=True, context={'request': request})
        return Response(serializer.data)


class RestaurantDetailView(APIView):
    """GET /api/v1/restaurants/<slug>/ — 레스토랑 상세 (SiteSettings 포함)"""

    def get(self, request, slug):
        # 구독을 같이 끌어온다. 직렬화기가 menu_is_live 를 위해 보므로,
        # 안 걸면 손님 요청마다 쿼리가 한 번 더 나간다.
        restaurant = get_object_or_404(
            Restaurant.objects.select_related('subscription'), slug=slug
        )
        serializer = RestaurantDetailSerializer(restaurant, context={'request': request})
        return Response(serializer.data)


class CategoryListView(APIView):
    """GET /api/v1/restaurants/<slug>/categories/ — 최상위 카테고리 목록"""

    def get(self, request, slug):
        restaurant = get_object_or_404(Restaurant, slug=slug)
        categories = Category.objects.filter(
            parent=None,
            restaurant=restaurant
        ).distinct().order_by('priority', 'name')
        serializer = CategorySerializer(categories, many=True, context={'request': request})
        return Response(serializer.data)


class CategoryDetailView(APIView):
    """GET /api/v1/restaurants/<slug>/categories/<id>/ — 카테고리 상세 (하위 카테고리 or 메뉴 아이템)"""

    def get(self, request, slug, category_id):
        restaurant = get_object_or_404(Restaurant, slug=slug)
        category = get_object_or_404(
            Category.objects.prefetch_related('sub_categories'),
            id=category_id,
            restaurant=restaurant
        )
        serializer = CategoryDetailSerializer(category, context={'request': request})

        # 순환 네비게이션 정보 추가 (이전/다음 카테고리)
        response_data = serializer.data

        if not category.sub_categories.exists():
            all_menu_categories = Category.objects.filter(
                menu_items__is_available=True,
                restaurant=restaurant
            ).distinct().order_by('priority', 'name')
            menu_categories_list = list(all_menu_categories)

            current_index = None
            for i, cat in enumerate(menu_categories_list):
                if cat.id == category.id:
                    current_index = i
                    break

            prev_category = None
            next_category = None

            if current_index is not None and len(menu_categories_list) > 1:
                next_index = (current_index + 1) % len(menu_categories_list)
                next_category = menu_categories_list[next_index]
                prev_index = (current_index - 1 + len(menu_categories_list)) % len(menu_categories_list)
                prev_category = menu_categories_list[prev_index]

            response_data['prev_category'] = (
                {'id': prev_category.id, 'name': prev_category.name}
                if prev_category else None
            )
            response_data['next_category'] = (
                {'id': next_category.id, 'name': next_category.name}
                if next_category else None
            )

        return Response(response_data)


class CategoryTreeView(APIView):
    """GET /api/v1/restaurants/<slug>/category-tree/ — 사이드 메뉴용 전체 카테고리 트리"""

    def get(self, request, slug):
        restaurant = get_object_or_404(Restaurant, slug=slug)

        # 이 매장 카테고리를 한 번에 다 읽고 트리는 파이썬에서 세운다.
        # 손님이 메뉴판을 열 때마다 도는 경로라 건수가 카테고리 수를 따라가면
        # 안 된다. 깊이가 늘어도 쿼리는 그대로다.
        categories = list(
            Category.objects.filter(restaurant=restaurant).order_by('priority', 'name')
        )
        children_by_parent = {}
        for category in categories:
            children_by_parent.setdefault(category.parent_id, []).append(category)

        serializer = CategoryTreeSerializer(
            children_by_parent.get(None, []),
            many=True,
            context={'request': request, 'children_by_parent': children_by_parent},
        )
        return Response(serializer.data)


class SearchView(APIView):
    """GET /api/v1/restaurants/<slug>/search/?q= — 메뉴 및 카테고리 검색"""

    def get(self, request, slug):
        restaurant = get_object_or_404(Restaurant, slug=slug)
        query = request.GET.get('q', '').strip()

        if not query or len(query) < 2:
            return Response({'results': []})

        results = []

        # 카테고리 검색
        categories = Category.objects.filter(
            Q(name__icontains=query),
            restaurant=restaurant
        ).exclude(name__icontains='인트로').distinct()[:5]

        for category in categories:
            results.append({
                'type': 'category',
                'id': category.id,
                'title': category.name,
                'subtitle': '카테고리',
            })

        # 메뉴 검색
        menu_items = MenuItem.objects.filter(
            Q(name__icontains=query) |
            Q(name_en__icontains=query) |
            Q(description__icontains=query),
            is_available=True,
            restaurant=restaurant
        ).distinct()[:5]

        for item in menu_items:
            price_raw = str(item.price)
            cleaned = price_raw.replace(',', '')
            if cleaned.replace('.', '', 1).isdigit():
                price_formatted = f"₩{price_raw}"
            else:
                price_formatted = price_raw

            results.append({
                'type': 'menu',
                'id': item.id,
                'title': item.name,
                'subtitle': f'{item.category.name if item.category else "메뉴"} - {price_formatted}',
                'category_id': item.category.id if item.category else None,
            })

        return Response({'results': results[:8]})


def _qr_base_url(request):
    """
    QR 이 가리킬 주소의 앞부분.

    ?base_url= 을 그대로 믿던 자리다. 아무나 남의 도메인을 넣어 QR 을 받을 수
    있었고, 그 QR 에는 매장 로고까지 박혔다 — 우리 도메인이 발급한 진짜처럼
    보이는 피싱용 QR 을 우리 API 가 만들어 준 셈이다.

    이제 아는 주소만 받는다. 모르는 값이면 거절하지 않고 조용히 우리 주소로
    바꾼다. QR 을 보러 온 사장님에게 에러를 띄울 이유가 없고, 공격자에게는
    아무것도 안 준다.

    기본값이 요청 호스트가 아니라 CUSTOMER_SITE_URL 인 것도 의도다. 손님이
    실제로 보는 화면은 Next.js 이고, 요청 호스트(api.*)로 만들면 Django 가
    그리는 다른 화면을 가리키는 QR 이 인쇄된다.
    """
    from django.conf import settings

    configured = (getattr(settings, 'CUSTOMER_SITE_URL', '') or '').rstrip('/')
    host = request.get_host()
    protocol = 'https' if request.is_secure() else 'http'
    own = f'{protocol}://{host}'

    allowed = [u for u in (configured, own) if u]
    asked = (request.GET.get('base_url') or '').rstrip('/')
    # 정확히 같은 주소만 받는다. startswith 로 보면
    # develop.example.com.evil.test 가 통과한다.
    if asked in allowed:
        return asked
    return configured or own


class HomeIconView(APIView):
    """
    GET /api/v1/restaurants/<slug>/icon/?size=180 — 홈 화면 아이콘 PNG.

    손님 메뉴판(Next.js)의 <link rel="apple-touch-icon"> 와 manifest 가 이
    주소를 가리킨다. 왜 로고를 그대로 쓰지 않는지는 menu/home_icon.py 참고.
    로고가 없는 매장은 404 — 프론트는 로고가 있을 때만 이 주소를 건다.
    """

    def get(self, request, slug):
        from django.http import Http404, HttpResponse
        from ..home_icon import ALLOWED_SIZES, DEFAULT_SIZE, build_home_icon

        restaurant = get_object_or_404(Restaurant, slug=slug)
        site_settings = SiteSettings.objects.filter(restaurant=restaurant).first()
        if not site_settings or not site_settings.logo_image:
            raise Http404

        try:
            size = int(request.GET.get('size', DEFAULT_SIZE))
        except ValueError:
            size = DEFAULT_SIZE
        if size not in ALLOWED_SIZES:
            size = DEFAULT_SIZE

        try:
            with site_settings.logo_image.open('rb') as logo:
                png = build_home_icon(logo, size)
        except Exception:
            # 파일이 사라졌거나 깨졌다. 없는 아이콘으로 취급하면 기기가
            # 다른 후보로 넘어간다 — 500 보다 낫다.
            raise Http404

        response = HttpResponse(png, content_type='image/png')
        # 로고를 바꾸면 하루 안에 따라온다. 기기는 홈 화면에 추가하는 순간
        # 한 번 받아 가므로 이보다 길게 잡아도 얻는 게 없다.
        response['Cache-Control'] = 'public, max-age=86400'
        return response


class QRCodeView(APIView):
    """GET /api/v1/restaurants/<slug>/qr/?base_url= — QR 코드 이미지 (base64)"""

    def get(self, request, slug):
        restaurant = get_object_or_404(
            Restaurant.objects.select_related('subscription'), slug=slug
        )

        # 게이트가 이미 막지만 여기서도 본다. QR 은 인쇄해서 테이블에 붙이는
        # 물건이라 한 번 새면 회수할 수 없다 — 돈이 걸린 것은 두 겹으로 잠근다.
        # menu/qr_views.py 의 Django 쪽 화면도 같은 판단을 따로 한다.
        subscription = getattr(restaurant, 'subscription', None)
        if subscription is None or not subscription.menu_is_live():
            return Response(
                {'detail': '입금이 확인되면 QR을 발행해 드립니다.'},
                status=402,
            )

        # QR 은 손님 메뉴판 주소를 가리킨다.
        #
        # 한때 /<slug>/enter/ 였다. 그 화면에는 인트로 1시간 쿨다운이 따라가지
        # 않아서 QR 을 찍을 때마다 영상이 처음부터 나왔다. 영상을 /<slug> 로
        # 되돌리면서 QR 도 같이 되돌린다. qr_views.py(사장님이 인쇄하는 화면)와
        # **같은 주소**여야 한다 — 두 군데로 갈리면 한쪽만 고치게 된다.
        menu_url = f"{_qr_base_url(request)}/{slug}/"

        # 로고 이미지
        logo_img = None
        site_settings = SiteSettings.objects.filter(restaurant=restaurant).first()
        if site_settings:
            if site_settings.restrict_by_wifi_ssid and site_settings.wifi_ssid:
                import urllib.parse
                menu_url = f"{menu_url}?wifi={urllib.parse.quote(site_settings.wifi_ssid)}"
            if site_settings.logo_image:
                try:
                    logo_img = Image.open(site_settings.logo_image.path)
                except Exception:
                    logo_img = None
            # QR 코드 생성
        box_size = 10
        border = 4
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_H,
            box_size=box_size,
            border=border,
        )
        qr.add_data(menu_url)
        qr.make(fit=True)

        img = qr.make_image(
            image_factory=StyledPilImage,
            module_drawer=CircleModuleDrawer(),
            eye_drawer=CircleModuleDrawer(),
            embed_image=logo_img
        )

        img_pil = img.convert("RGB")
        draw = ImageDraw.Draw(img_pil)

        matrix_size = len(qr.modules)
        eye_positions = [
            (0, 0),
            (0, matrix_size - 7),
            (matrix_size - 7, 0)
        ]

        for r, c in eye_positions:
            x = (c + border) * box_size
            y = (r + border) * box_size
            width = 7 * box_size
            draw.rectangle([x, y, x + width, y + width], fill="white")
            ring_width = box_size
            draw.ellipse([x, y, x + width, y + width], outline="black", width=ring_width)
            dot_margin = 2 * box_size
            draw.ellipse([x + dot_margin, y + dot_margin, x + width - dot_margin, y + width - dot_margin], fill="black")

        buffer = BytesIO()
        img_pil.save(buffer, format='PNG')
        img_str = base64.b64encode(buffer.getvalue()).decode()

        return Response({
            'qr_image': img_str,
            'menu_url': menu_url,
        })


class ContactSubmitView(APIView):
    """POST /api/v1/contact/ — 제휴 문의 접수"""

    # 문의는 사람이 가끔 누르는 것이다. 쏟아지면 장난이다.
    throttle_scope = 'contact'

    def post(self, request):
        serializer = ContactSubmissionSerializer(data=request.data)
        if serializer.is_valid():
            submission = serializer.save()
            send_contact_notification(submission)
            return Response(
                {'status': 'success', 'message': '문의가 정상적으로 접수되었습니다. 확인 후 연락드리겠습니다.'},
                status=status.HTTP_201_CREATED
            )
        return Response(
            {'status': 'error', 'message': '모든 필드를 입력해 주세요.'},
            status=status.HTTP_400_BAD_REQUEST
        )


class OrderCreateView(APIView):
    """POST /api/v1/restaurants/<slug>/orders/ — 주문 접수"""

    # 주문은 손님이 누르는 것이다. 읽기만큼 열어 둘 이유가 없다.
    throttle_scope = 'orders'

    def post(self, request, slug):
        restaurant = get_object_or_404(Restaurant, slug=slug)
        data = request.data.copy()
        
        # Calculate total price on backend
        total_price = 0
        items_data = data.get('items', [])

        # 손님이 보낸 것이라 모양부터 본다.
        #
        # 예전에는 그냥 돌았다. items 가 문자열이면 AttributeError, quantity 가
        # 글자면 ValueError, menu_item 이 글자면 ValueError 가 **잡히지 않은 채**
        # 올라가 500 이 됐다. 500 은 Sentry 를 타고 Discord 로 간다 — 로그인도
        # 없이 아무나 사장님을 호출할 수 있었다는 뜻이다.
        if not isinstance(items_data, list) or not items_data:
            # 빈 주문도 여기서 막는다. 예전에는 201 이 나가고 항목 없는 주문이
            # 저장돼서, 주방에 아무것도 안 적힌 티켓이 떴다.
            return Response(
                {'status': 'error', 'message': '주문할 메뉴를 담아 주세요.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        for item in items_data:
            if not isinstance(item, dict):
                return Response(
                    {'status': 'error', 'message': '주문 형식이 올바르지 않습니다.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            try:
                menu_item = MenuItem.objects.get(id=item.get('menu_item'), restaurant=restaurant)
            except (MenuItem.DoesNotExist, ValueError, TypeError):
                return Response(
                    {'status': 'error', 'message': f"메뉴 ID {item.get('menu_item')} 존재하지 않습니다."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            item['name'] = menu_item.name

            # Strip currency and formatting symbols, convert to numeric value
            price_str = str(menu_item.price).replace('₩', '').replace(',', '').strip()
            try:
                price_val = int(float(price_str))
            except ValueError:
                price_val = 0

            item['price'] = price_val

            try:
                quantity = int(item.get('quantity', 1))
            except (TypeError, ValueError):
                return Response(
                    {'status': 'error', 'message': '수량은 숫자로 보내 주세요.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if quantity > 99:
                return Response(
                    {'status': 'error', 'message': '수량은 1~99 사이여야 합니다.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            if quantity < 1:
                quantity = 1
            item['quantity'] = quantity
            total_price += price_val * quantity
        
        data['total_price'] = total_price
        
        serializer = OrderSerializer(data=data, context={'request': request})
        if serializer.is_valid():
            order = serializer.save(restaurant=restaurant)
            
            # Payhere POS 주문 전송 연동 (실제 오류가 주문 플로우에 영향을 주지 않도록 예외 처리)
            try:
                from ..payhere_api import send_order_to_payhere
                send_order_to_payhere(order)
            except Exception as e:
                import logging
                logging.getLogger(__name__).error(f"Error in send_order_to_payhere: {e}")

            return Response(
                {
                    'status': 'success',
                    'message': '주문이 성공적으로 접수되었습니다.',
                    'order_id': order.id,
                    'total_price': order.total_price
                },
                status=status.HTTP_201_CREATED
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
