// D106: photos taken of one place in this visit ("같은 장소에 사진 더 추가"). Kept in sessionStorage; "끝내기" saves it
// as the place's photos_per_scan. shortcut: lost when the tab closes, upgrade if visits must survive that.
const key = (placeId: string) => `places-photos-${placeId}`;

function store(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function photosThisVisit(placeId: string): number {
  return Number(store()?.getItem(key(placeId)) ?? 0) || 0;
}

export function addPhotoThisVisit(placeId: string): void {
  store()?.setItem(key(placeId), String(photosThisVisit(placeId) + 1));
}

export function endVisit(placeId: string): number {
  const n = photosThisVisit(placeId);
  store()?.removeItem(key(placeId));
  return n;
}
