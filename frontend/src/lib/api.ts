import type {
  Restaurant,
  RestaurantDetail,
  Category,
  CategoryDetail,
  CategoryTree,
  SearchResult,
  QRCodeResponse,
} from './types';

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

/**
 * 상태 코드를 들고 다니는 에러.
 *
 * 결제 전 매장은 402 를 돌려준다. 이걸 그냥 Error 로 뭉개면 호출부가 404 와
 * 구분하지 못해 손님에게 "페이지를 찾을 수 없습니다" 가 뜬다. 가게가 없어진
 * 것처럼 보이는 화면이라, 결제만 하면 열릴 매장에는 쓰면 안 된다.
 */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, statusText: string) {
    super(`API error: ${status} ${statusText}`);
    this.name = 'ApiError';
    this.status = status;
  }
}

/** 아직 열리지 않은 매장인가. 서버의 SubscriptionGateMiddleware 가 402 로 답한다. */
export function isMenuClosed(error: unknown): boolean {
  return error instanceof ApiError && error.status === 402;
}

/**
 * 지금 너무 붐비는가. DRF 레이트 리밋이 429 로 답한다.
 *
 * 이걸 구분하지 않으면 손님이 마케팅 홈으로 튕긴다 — QR 을 찍었는데 메뉴가
 * 아니라 영업 페이지가 뜨는 셈이다. 매장이 사라진 것도 아니고 닫힌 것도
 * 아니니, 잠시 뒤 다시 열어보라고 말해야 한다.
 */
export function isTooBusy(error: unknown): boolean {
  return error instanceof ApiError && error.status === 429;
}

/**
 * 미리보기 토큰을 주소 뒤에 붙인다. 없으면 그대로 둔다.
 *
 * 서버 컴포넌트는 api.server.ts 를 거쳐 토큰을 넘긴다. 클라이언트에서
 * 부르는 것들(검색·장바구니·QR)은 토큰 없이 그대로 돈다 — 그쪽은 이미
 * 공개된 매장에서만 쓰이는 기능이다.
 */
export function withPreview(path: string, previewToken?: string): string {
  if (!previewToken) return path;
  const joiner = path.includes('?') ? '&' : '?';
  return `${path}${joiner}preview=${encodeURIComponent(previewToken)}`;
}

async function fetchAPI<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}/api/v1${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });
  if (!res.ok) {
    throw new ApiError(res.status, res.statusText);
  }
  return res.json();
}

// --- Restaurant ---

/**
 * 매장 로고로 만든 홈 화면 아이콘(PNG) 주소.
 *
 * 로고 원본은 정사각이 아니고 여백이 많아서 그대로 아이콘으로 쓰면 마크가
 * 점처럼 작아진다. 백엔드가 여백을 걷고 정사각으로 다시 깔아 준다
 * (backend/menu_project/menu/home_icon.py). 크기는 180·192·512 만 받는다.
 */
export function homeIconUrl(slug: string, size: 180 | 192 | 512): string {
  return `${API_BASE}/api/v1/restaurants/${slug}/icon/?size=${size}`;
}

export async function getRestaurants(): Promise<Restaurant[]> {
  return fetchAPI('/restaurants/');
}

export async function getRestaurant(slug: string, previewToken?: string): Promise<RestaurantDetail> {
  return fetchAPI(withPreview(`/restaurants/${slug}/`, previewToken));
}

// --- Category ---

export async function getCategories(slug: string, previewToken?: string): Promise<Category[]> {
  return fetchAPI(withPreview(`/restaurants/${slug}/categories/`, previewToken));
}

export async function getCategoryDetail(slug: string, categoryId: number, previewToken?: string): Promise<CategoryDetail> {
  return fetchAPI(withPreview(`/restaurants/${slug}/categories/${categoryId}/`, previewToken));
}

export async function getCategoryTree(slug: string, previewToken?: string): Promise<CategoryTree[]> {
  return fetchAPI(withPreview(`/restaurants/${slug}/category-tree/`, previewToken));
}

// --- Search ---

export async function searchMenu(slug: string, query: string): Promise<{ results: SearchResult[] }> {
  return fetchAPI(`/restaurants/${slug}/search/?q=${encodeURIComponent(query)}`);
}

// --- QR Code ---

export async function getQRCode(slug: string, baseUrl?: string): Promise<QRCodeResponse> {
  const params = baseUrl ? `?base_url=${encodeURIComponent(baseUrl)}` : '';
  return fetchAPI(`/restaurants/${slug}/qr/${params}`);
}

// --- Contact ---

export async function submitContact(data: { name: string; contact_info: string; plan: string }): Promise<{ status: string; message: string }> {
  return fetchAPI('/contact/', {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

// --- Order ---

export async function createOrder(slug: string, data: { table_number: string; items: { menu_item: number; quantity: number }[] }): Promise<any> {
  return fetchAPI(`/restaurants/${slug}/orders/`, {
    method: 'POST',
    body: JSON.stringify(data),
  });
}
