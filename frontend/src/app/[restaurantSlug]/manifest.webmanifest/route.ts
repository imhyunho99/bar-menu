import { getRestaurant, homeIconUrl } from '@/lib/api';

/**
 * 매장별 웹 앱 매니페스트.
 *
 * 안드로이드(삼성 인터넷·크롬)는 '홈 화면에 추가' 할 때 <link rel="icon"> 보다
 * 매니페스트의 아이콘을 먼저 본다. 이게 없던 때 bid 태블릿에 다른 매장(소록)
 * 로고가 떴다 — 2026-12 Bidbar 제보. 아이콘을 거는 쪽은 ../layout.tsx.
 *
 * display 는 'browser' 로 둔다. standalone 으로 바꾸면 홈 화면에서 연 메뉴판이
 * 주소창 없는 앱이 되는데, 그건 아이콘과 별개의 결정이다.
 */
const SLUG = /^[a-z0-9][a-z0-9_-]*$/;

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ restaurantSlug: string }> },
) {
  const { restaurantSlug } = await params;
  if (!SLUG.test(restaurantSlug)) return new Response(null, { status: 404 });

  let restaurant;
  try {
    restaurant = await getRestaurant(restaurantSlug);
  } catch {
    return new Response(null, { status: 404 });
  }

  const hasLogo = Boolean(restaurant.site_settings?.logo_image);
  const background = restaurant.site_settings?.background_color || '#000000';

  return Response.json(
    {
      name: `${restaurant.name} | 스마트 메뉴판`,
      short_name: restaurant.name,
      start_url: `/${restaurantSlug}/`,
      scope: `/${restaurantSlug}/`,
      display: 'browser',
      background_color: background,
      theme_color: background,
      icons: hasLogo
        ? [
            { src: homeIconUrl(restaurantSlug, 192), sizes: '192x192', type: 'image/png' },
            { src: homeIconUrl(restaurantSlug, 512), sizes: '512x512', type: 'image/png' },
          ]
        : [],
    },
    {
      headers: {
        'Content-Type': 'application/manifest+json',
        'Cache-Control': 'public, max-age=3600',
      },
    },
  );
}
