// Whether an answer means the server can't be reached. A proxy, or the phone itself, answers
// 502, 503 or 504 for a server that's away. Shelf answers 502 too when something it asks
// (MusicBrainz, Last.fm, a podcast, a plugin) doesn't answer, with why in `detail`: that's a
// message to show, and Shelf is still there.

export function unreachable(status, text) {
  if (status !== 502 && status !== 503 && status !== 504) return false;
  try {
    const body = JSON.parse(text);
    return !(body && typeof body.detail === "string");
  } catch {
    return true; // not JSON: someone else's page
  }
}
