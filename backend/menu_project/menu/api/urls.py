from django.urls import path
from . import views

app_name = 'api'

urlpatterns = [
    # 레스토랑
    path('restaurants/', views.RestaurantListView.as_view(), name='restaurant-list'),
    path('restaurants/<slug:slug>/', views.RestaurantDetailView.as_view(), name='restaurant-detail'),

    # 카테고리
    path('restaurants/<slug:slug>/categories/', views.CategoryListView.as_view(), name='category-list'),
    path('restaurants/<slug:slug>/categories/<int:category_id>/', views.CategoryDetailView.as_view(), name='category-detail'),
    path('restaurants/<slug:slug>/category-tree/', views.CategoryTreeView.as_view(), name='category-tree'),

    # 검색
    path('restaurants/<slug:slug>/search/', views.SearchView.as_view(), name='search'),

    # 홈 화면 아이콘 (매장 로고를 정사각으로)
    path('restaurants/<slug:slug>/icon/', views.HomeIconView.as_view(), name='home-icon'),

    # QR 코드
    path('restaurants/<slug:slug>/qr/', views.QRCodeView.as_view(), name='qr-code'),

    # 주문 접수
    path('restaurants/<slug:slug>/orders/', views.OrderCreateView.as_view(), name='order-create'),

    # 제휴 문의
    path('contact/', views.ContactSubmitView.as_view(), name='contact-submit'),
]
