import { getRestaurant, getCategoryTree, isMenuClosed, isTooBusy, previewToken } from '@/lib/api.server';
import { requireSlugShape } from '@/lib/slug';
import { appUrl } from '@/lib/site';
import { homeIconUrl } from '@/lib/api';
import type { Metadata } from 'next';
import MenuNotOpen from '@/components/MenuNotOpen';
import PreviewBanner from '@/components/PreviewBanner';
import MenuTooBusy from '@/components/MenuTooBusy';
import { buildCSSVariables, buildFontFaces } from '@/lib/styles';
import type { RestaurantDetail, CategoryTree } from '@/lib/types';
import { RestaurantProvider } from './context';
import { redirect } from 'next/navigation';
import { headers } from 'next/headers';
import WifiRestrictionBlock from '@/components/WifiRestrictionBlock';
import { Suspense } from 'react';
import WifiRestrictionWrapper from '@/components/WifiRestrictionWrapper';
import ScreenshotBlocker from '@/components/ScreenshotBlocker';

/**
 * 홈 화면 아이콘을 매장 로고로 건다.
 *
 * 2026-12 Bidbar 제보: 메뉴판을 홈 화면에 추가·즐겨찾기 하면 iOS·맥은
 * bar-menu 로고(/apple-touch-icon.png)나 제목 첫 글자 'B' 를, 안드로이드
 * 태블릿은 다른 매장 로고를 띄웠다. 메뉴 페이지가 아이콘을 지정하지 않아
 * 기기가 알아서 고른 탓이다.
 *
 * layout 에 두는 이유: 손님이 카테고리 화면에서 추가해도 같은 아이콘이어야
 * 한다. 페이지의 generateMetadata 는 제목만 덮어쓰고 아이콘은 여기서 물려받는다.
 *
 * 로고가 없는 매장은 아무것도 걸지 않는다. 그때는 예전처럼 기기가 고른다.
 */
export async function generateMetadata({
  params,
}: {
  params: Promise<{ restaurantSlug: string }>;
}): Promise<Metadata> {
  const { restaurantSlug } = await params;
  requireSlugShape(restaurantSlug);
  try {
    const restaurant = await getRestaurant(restaurantSlug);
    if (!restaurant.site_settings?.logo_image) return {};
    return {
      icons: {
        icon: [{ url: homeIconUrl(restaurantSlug, 192), sizes: '192x192', type: 'image/png' }],
        apple: [{ url: homeIconUrl(restaurantSlug, 180), sizes: '180x180', type: 'image/png' }],
      },
      manifest: `/${restaurantSlug}/manifest.webmanifest`,
      // 홈 화면 아이콘 밑 이름. 안 주면 'Bidbar | 스마트 메뉴판' 이 잘려서 붙는다.
      // appleWebApp 으로 주지 않는다 — 그쪽은 standalone 모드 태그까지 따라 나가
      // 홈 화면에서 연 메뉴판이 주소창 없는 앱처럼 바뀐다.
      other: { 'apple-mobile-web-app-title': restaurant.name },
    };
  } catch {
    return {};
  }
}

export default async function RestaurantLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ restaurantSlug: string }>;
}) {
  const { restaurantSlug } = await params;
  // 매장 주소가 아니면 API 를 부르기 전에 끊는다 (lib/slug.ts 참고)
  requireSlugShape(restaurantSlug);

  if (restaurantSlug === 'admin') {
    // 호스트를 여기서 적지 않는다. 예전에는 localhost:8000 이 박혀 있어서,
    // 운영에서 /admin 을 연 사람이 **자기 컴퓨터의** 8000 번 포트로 보내졌다.
    // appUrl 이 호스트를 아는 유일한 자리다.
    redirect(appUrl('/admin/'));
  }

  // 402 분기보다 먼저 읽어야 한다. 미리보기로 들어왔는지는 그 분기에서도
  // 필요하고, layout 은 searchParams 를 못 받아 헤더가 유일한 통로다.
  const isPreview = (await previewToken()).length > 0;

  let restaurant: RestaurantDetail;
  let categoryTree: CategoryTree[];

  try {
    [restaurant, categoryTree] = await Promise.all([
      getRestaurant(restaurantSlug),
      getCategoryTree(restaurantSlug),
    ]);
  } catch (error) {
    // 결제 전 매장(402)은 없는 매장이 아니다. 여기서 '/' 로 보내면 매장 QR 을
    // 찍은 손님이 bar-menu 영업 페이지에 떨어진다. 레이아웃이 페이지보다 먼저
    // 돌기 때문에, 이 분기가 없으면 페이지 쪽 처리는 실행되지도 않는다.
    if (isMenuClosed(error)) {
      return <MenuNotOpen />;
    }
    // 붐벼서 잠깐 막힌 것은 '없는 매장' 이 아니다. '/' 로 보내면 QR 을 찍은
    // 손님이 메뉴판 대신 영업 페이지를 본다.
    if (isTooBusy(error)) {
      return <MenuTooBusy />;
    }
    redirect('/');
  }

  const settings = restaurant.site_settings;

  // x-pathname 헤더 확인 (QR 코드 인쇄 페이지 바이패스용)
  const headerList = await headers();
  const pathname = headerList.get('x-pathname') || '';
  const isQrPage = pathname.endsWith('/qr') || pathname.endsWith('/qr/');

  // 매장 와이파이(공인 IP) 접속 제한 확인
  if (!isQrPage && settings && settings.restrict_by_ip && settings.store_public_ip) {
    const xForwardedFor = headerList.get('x-forwarded-for');
    let clientIp = xForwardedFor 
      ? xForwardedFor.split(',')[0].trim() 
      : headerList.get('x-real-ip') || '127.0.0.1';

    // ::ffff: 접두사 제거 (IPv4-mapped IPv6 주소 노멀라이즈)
    if (clientIp.startsWith('::ffff:')) {
      clientIp = clientIp.substring(7);
    }

    // 로컬 접속(127.0.0.1, ::1) 및 매장 공인 IP 접속 여부 확인
    const isLocal = clientIp === '127.0.0.1' || 
                    clientIp === '::1' || 
                    clientIp === 'localhost';
    const ipMatches = clientIp === settings.store_public_ip;

    if (!isLocal && !ipMatches) {
      // 막힌 사람에게 매장 공인 IP를 주지 않는다. 아래 제거 코드가 이 return
      // **뒤에** 있어서, 하필 통과 못한 사람이 받는 화면에만 그 값이 그대로
      // 실려 나갔다. 게이트를 우회하려는 사람에게 정답을 알려 주는 셈이다.
      // SSID와 비밀번호는 남긴다 — 그 와이파이에 접속하라는 안내가 이 화면의
      // 용건이라, 그건 빼면 화면이 할 말을 잃는다.
      settings.store_public_ip = null;
      return <WifiRestrictionBlock settings={settings} clientIp={clientIp} slug={restaurantSlug} />;
    }
  }

  // 매장 공인 IP는 서버 사이드 대조에만 필요. 클라이언트 컨텍스트로 넘기기 전에 제거해
  // (1) 페이지 소스에 매장 IP가 노출되지 않게 하고 (2) X-Forwarded-For 위조 우회를 어렵게 한다.
  if (settings) {
    settings.store_public_ip = null;
  }

  const cssVars = buildCSSVariables(settings);
  const fontFaces = buildFontFaces(settings);

  return (
    <>
      {isPreview && !restaurant.menu_is_live && <PreviewBanner />}
      {(cssVars || fontFaces) && (
        <style dangerouslySetInnerHTML={{ __html: `${fontFaces}\n${cssVars}` }} />
      )}
      {!isQrPage && settings?.side_image && (
        <style dangerouslySetInnerHTML={{
          __html: `body { background: url('${settings.side_image}'); background-size: cover; background-position: center; background-attachment: fixed; }`
        }} />
      )}
      <RestaurantProvider restaurant={restaurant} categoryTree={categoryTree}>
        <div style={{ backgroundColor: isQrPage ? '#000000' : (settings?.background_color || '#000000'), minHeight: '100vh' }}>
          <Suspense fallback={<div style={{ color: '#fff', textAlign: 'center', padding: '2rem' }}>로딩 중...</div>}>
            <WifiRestrictionWrapper>
              <ScreenshotBlocker />
              {children}
            </WifiRestrictionWrapper>
          </Suspense>
        </div>
      </RestaurantProvider>
    </>
  );
}
